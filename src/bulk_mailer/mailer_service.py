"""SMTP transport, connection testing, and multi-account bulk sending engine."""

from __future__ import annotations

import logging
import random
import smtplib
import ssl
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from email.message import EmailMessage
from email.utils import formataddr
from threading import Event
from typing import Protocol

import certifi
from keyring.errors import KeyringError

from bulk_mailer.account_rotator import AccountRotator
from bulk_mailer.credential_store import CredentialStore
from bulk_mailer.models import (
    EmailTemplate,
    MailAccount,
    PlaceholderConfig,
    Recipient,
    SendConfig,
    SendResult,
    SendStatus,
    SendSummary,
)
from bulk_mailer.template_engine import html_to_plain_text, render_email_for_recipient
from bulk_mailer.validators import (
    sanitize_header_value,
    validate_account,
    validate_email,
    validate_send_config,
)

logger = logging.getLogger(__name__)
AUTH_ERROR_CODES = frozenset({534, 535})


class SmtpClient(Protocol):
    def __enter__(self) -> SmtpClient: ...
    def __exit__(self, exc_type: object, exc: object, tb: object) -> object: ...
    def ehlo(self) -> object: ...
    def starttls(self, *, context: ssl.SSLContext | None = None) -> object: ...
    def login(self, user: str, password: str) -> object: ...
    def send_message(self, msg: EmailMessage) -> object: ...
    def close(self) -> None: ...


SmtpFactory = Callable[[str, int, str, float], SmtpClient]


def _create_ssl_context() -> ssl.SSLContext:
    """Build a verified TLS context using certifi CA bundle for reliable Windows/macOS delivery."""
    return ssl.create_default_context(cafile=certifi.where())


def default_smtp_factory(host: str, port: int, security: str, timeout: float) -> SmtpClient:
    """Create a real smtplib client according to security mode."""
    if security == "SSL":
        return smtplib.SMTP_SSL(
            host,
            port,
            timeout=timeout,
            context=_create_ssl_context(),
        )
    return smtplib.SMTP(host, port, timeout=timeout)


def build_email_message(
    *,
    account: MailAccount,
    recipient: Recipient,
    subject: str,
    body: str,
    is_html: bool,
) -> EmailMessage:
    """Build a standards-compliant EmailMessage with UTF-8 encoding."""
    msg = EmailMessage()
    sender_name = sanitize_header_value(account.display_name)
    sender_email = sanitize_header_value(account.email)
    msg["From"] = formataddr((sender_name, sender_email)) if sender_name else sender_email
    msg["To"] = sanitize_header_value(recipient.email)
    msg["Subject"] = sanitize_header_value(subject)

    if is_html:
        plain_fallback = html_to_plain_text(body) or "Vui lòng xem email bằng trình duyệt hỗ trợ HTML."
        msg.set_content(plain_fallback, subtype="plain", charset="utf-8")
        msg.add_alternative(body, subtype="html", charset="utf-8")
    else:
        msg.set_content(body, subtype="plain", charset="utf-8")

    return msg


@contextmanager
def _authenticated_client(
    account: MailAccount,
    password: str,
    timeout: float,
    smtp_factory: SmtpFactory,
) -> Iterator[SmtpClient]:
    """Open, authenticate, and guarantee closing of an SMTP connection."""
    client = smtp_factory(account.smtp_host.strip(), account.smtp_port, account.security, timeout)
    try:
        with client:
            client.ehlo()
            if account.security == "STARTTLS":
                client.starttls(context=_create_ssl_context())
                client.ehlo()
            client.login(account.login_username, password)
            yield client
    except Exception:
        close_fn = getattr(client, "close", None)
        if callable(close_fn):
            try:
                close_fn()
            except OSError:
                pass
        raise


def _is_auth_error(exc: Exception) -> bool:
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return True
    smtp_code = getattr(exc, "smtp_code", None)
    if smtp_code in AUTH_ERROR_CODES:
        return True
    lower = str(exc).lower()
    return "535" in lower or "534" in lower or "authentication" in lower


def _friendly_smtp_error(exc: Exception) -> str:
    text = str(exc)
    if _is_auth_error(exc):
        return (
            f"Đăng nhập SMTP thất bại ({text}). "
            "Với Gmail/Outlook, hãy dùng App Password (Mật khẩu ứng dụng) thay vì mật khẩu thường."
        )
    return f"Lỗi SMTP: {text}"


def _make_result(
    recipient: Recipient,
    status: SendStatus,
    sender_email: str = "",
    error_message: str = "",
) -> SendResult:
    return SendResult(
        recipient_id=recipient.id,
        recipient_email=recipient.email,
        recipient_name=recipient.full_name,
        contract_number=recipient.contract_number,
        sender_email=sender_email,
        status=status,
        error_message=error_message,
    )


class BulkMailerService:
    """Coordinates multi-account SMTP authentication, personalization, and throttled sending."""

    def __init__(
        self,
        credential_store: CredentialStore,
        *,
        smtp_factory: SmtpFactory = default_smtp_factory,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self._creds = credential_store
        self._smtp_factory = smtp_factory
        self._sleep = sleep_fn

    def test_connection(
        self,
        account: MailAccount,
        password_override: str | None = None,
        timeout: float = 15.0,
    ) -> tuple[bool, str]:
        """Verify SMTP host, TLS/SSL handshake, and credentials."""
        errors = validate_account(account)
        if errors:
            return False, " ".join(errors)

        try:
            password = (
                password_override
                if password_override is not None
                else self._creds.get_password(account.id)
            )
        except KeyringError as exc:
            logger.exception("Keyring lookup failed for account %s", account.id)
            return False, f"Không thể đọc mật khẩu từ kho bảo mật hệ điều hành: {exc}"

        if not password:
            return False, "Chưa nhập mật khẩu / App Password cho tài khoản này."

        try:
            with _authenticated_client(account, password, timeout, self._smtp_factory):
                pass
            return True, f"Kết nối thành công tới {account.smtp_host}:{account.smtp_port} ({account.email})."
        except (smtplib.SMTPException, OSError, ssl.SSLError, TimeoutError, RuntimeError) as exc:
            logger.warning("SMTP connection test failed for %s: %s", account.email, exc)
            return False, _friendly_smtp_error(exc)

    def _preload_passwords(self, accounts: Sequence[MailAccount]) -> dict[str, str]:
        passwords: dict[str, str] = {}
        for acc in accounts:
            if not acc.enabled:
                continue
            try:
                pw = self._creds.get_password(acc.id)
            except KeyringError:
                logger.exception("Keyring error reading password for %s", acc.email)
                pw = None
            if pw:
                passwords[acc.id] = pw
        return passwords

    def send_batch(
        self,
        *,
        accounts: Sequence[MailAccount],
        recipients: Sequence[Recipient],
        template: EmailTemplate,
        placeholder_config: PlaceholderConfig,
        send_config: SendConfig,
        on_progress: Callable[[SendResult], None] | None = None,
        pause_event: Event | None = None,
        cancel_event: Event | None = None,
    ) -> SendSummary:
        """Send personalized emails to all recipients using configured account rotation."""
        cfg_errors = validate_send_config(send_config)
        if cfg_errors:
            raise ValueError(" ".join(cfg_errors))

        selected_id = send_config.selected_account_id if send_config.mode == "single" else ""
        rotator = AccountRotator(accounts, selected_account_id=selected_id)
        passwords = self._preload_passwords(accounts)

        results: list[SendResult] = []
        sent = 0
        failed = 0
        cancelled = 0

        for idx, recipient in enumerate(recipients):
            self._wait_while_paused(pause_event, cancel_event)

            if cancel_event is not None and cancel_event.is_set():
                res = _make_result(recipient, "cancelled", error_message="Đã hủy bởi người dùng.")
                cancelled += 1
            else:
                res = self._send_one(
                    rotator=rotator,
                    passwords=passwords,
                    recipient=recipient,
                    template=template,
                    placeholder_config=placeholder_config,
                    timeout=send_config.timeout_seconds,
                )
                if res.status == "sent":
                    sent += 1
                else:
                    failed += 1

            results.append(res)
            if on_progress:
                on_progress(res)

            if idx < len(recipients) - 1 and res.status == "sent":
                self._wait_delay(send_config, cancel_event)

        return SendSummary(
            total=len(recipients),
            sent=sent,
            failed=failed,
            cancelled=cancelled,
            results=tuple(results),
        )

    def _send_one(
        self,
        *,
        rotator: AccountRotator,
        passwords: dict[str, str],
        recipient: Recipient,
        template: EmailTemplate,
        placeholder_config: PlaceholderConfig,
        timeout: float,
    ) -> SendResult:
        if not validate_email(recipient.email):
            return _make_result(recipient, "failed", error_message="Email người nhận không hợp lệ.")

        try:
            rendered = render_email_for_recipient(template, recipient, placeholder_config)
        except ValueError as exc:
            return _make_result(recipient, "failed", error_message=str(exc))

        account = rotator.next_account()
        if account is None:
            return _make_result(
                recipient, "failed", error_message="Tất cả tài khoản gửi đã đạt giới hạn hoặc tạm lỗi."
            )

        account_errors = validate_account(account)
        if account_errors:
            rotator.mark_unavailable(account.id)
            return _make_result(
                recipient,
                "failed",
                sender_email=account.email,
                error_message=" ".join(account_errors),
            )

        password = passwords.get(account.id)
        if not password:
            rotator.mark_unavailable(account.id)
            return _make_result(
                recipient,
                "failed",
                sender_email=account.email,
                error_message=f"Thiếu mật khẩu cho tài khoản {account.email}.",
            )

        try:
            msg = build_email_message(
                account=account,
                recipient=recipient,
                subject=rendered.subject,
                body=rendered.body,
                is_html=rendered.is_html,
            )
            with _authenticated_client(account, password, timeout, self._smtp_factory) as client:
                client.send_message(msg)
            rotator.record_sent(account.id)
            return _make_result(recipient, "sent", sender_email=account.email)
        except (smtplib.SMTPException, OSError, ssl.SSLError, TimeoutError, RuntimeError, ValueError) as exc:
            logger.warning("Failed sending to %s via %s: %s", recipient.email, account.email, exc)
            if _is_auth_error(exc):
                rotator.mark_unavailable(account.id)
            return _make_result(
                recipient,
                "failed",
                sender_email=account.email,
                error_message=_friendly_smtp_error(exc),
            )

    def _wait_while_paused(self, pause_event: Event | None, cancel_event: Event | None) -> None:
        if pause_event is None:
            return
        while pause_event.is_set():
            if cancel_event is not None and cancel_event.is_set():
                return
            self._sleep(0.2)

    def _wait_delay(self, send_config: SendConfig, cancel_event: Event | None) -> None:
        delay = random.uniform(send_config.delay_min_seconds, send_config.delay_max_seconds)
        if delay <= 0:
            return
        elapsed = 0.0
        while elapsed < delay:
            if cancel_event is not None and cancel_event.is_set():
                return
            chunk = min(0.2, delay - elapsed)
            self._sleep(chunk)
            elapsed += chunk
