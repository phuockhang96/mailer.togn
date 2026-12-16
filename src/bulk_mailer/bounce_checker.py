"""IMAP bounce / Delivery Status Notification (DSN) detector for sent campaigns."""

from __future__ import annotations

import datetime as dt
import email
import imaplib
import logging
import re
import ssl
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from email.header import decode_header
from email.message import Message
from typing import Protocol

import certifi
from keyring.errors import KeyringError

from bulk_mailer.credential_store import CredentialStore
from bulk_mailer.models import MailAccount

logger = logging.getLogger(__name__)

SMTP_TO_IMAP_MAP: dict[str, str] = {
    "smtp.gmail.com": "imap.gmail.com",
    "smtp.office365.com": "outlook.office365.com",
    "smtp-mail.outlook.com": "outlook.office365.com",
    "smtp.mail.yahoo.com": "imap.mail.yahoo.com",
    "smtp.zoho.com": "imap.zoho.com",
    "smtp.zoho.eu": "imap.zoho.eu",
}

BOUNCE_SENDER_KEYWORDS = (
    "mailer-daemon",
    "mail delivery subsystem",
    "postmaster",
    "mail-daemon",
)
BOUNCE_SUBJECT_KEYWORDS = (
    "delivery status notification",
    "undelivered mail",
    "undeliverable",
    "returned mail",
    "failure notice",
    "mail delivery failed",
    "không thể gửi",
)

SMTP_CODE_RE = re.compile(r"\b(5\d{2}\s+5\.\d+\.\d+|5\d{2}|4\d{2}\s+4\.\d+\.\d+)\b")
EMAIL_EXTRACT_RE = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


@dataclass(frozen=True)
class BounceNotice:
    recipient_email: str
    sender_account_email: str
    reason: str
    smtp_code: str = ""


class ImapClient(Protocol):
    def __enter__(self) -> ImapClient: ...
    def __exit__(self, exc_type: object, exc: object, tb: object) -> object: ...
    def login(self, user: str, password: str) -> tuple[str, list[bytes]]: ...
    def select(self, mailbox: str = "INBOX", readonly: bool = False) -> tuple[str, list[bytes]]: ...
    def search(self, charset: str | None, *criteria: str) -> tuple[str, list[bytes]]: ...
    def fetch(self, message_set: str, message_parts: str) -> tuple[str, list[object]]: ...
    def logout(self) -> tuple[str, list[bytes]]: ...


ImapFactory = Callable[[str, int, float], ImapClient]


def default_imap_factory(host: str, port: int, timeout: float) -> ImapClient:
    context = ssl.create_default_context(cafile=certifi.where())
    return imaplib.IMAP4_SSL(host, port, ssl_context=context, timeout=timeout)


def derive_imap_host(smtp_host: str) -> str:
    """Derive standard IMAP host from an SMTP host."""
    cleaned = smtp_host.strip().lower()
    if cleaned in SMTP_TO_IMAP_MAP:
        return SMTP_TO_IMAP_MAP[cleaned]
    if cleaned.startswith("smtp."):
        return "imap." + cleaned[5:]
    return cleaned


def _decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts: list[str] = []
    for chunk, charset in decode_header(value):
        if isinstance(chunk, bytes):
            parts.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            parts.append(chunk)
    return "".join(parts)


def _is_bounce_message(msg: Message) -> bool:
    sender = _decode_mime_header(msg.get("From")).lower()
    subject = _decode_mime_header(msg.get("Subject")).lower()
    content_type = (msg.get_content_type() or "").lower()
    if content_type == "multipart/report":
        return True
    if any(k in sender for k in BOUNCE_SENDER_KEYWORDS):
        return True
    if any(k in subject for k in BOUNCE_SUBJECT_KEYWORDS):
        return True
    return False


def _extract_body_and_dsn_text(msg: Message) -> tuple[str, list[str], str]:
    """Return combined text, DSN Final-Recipient emails, and DSN Diagnostic-Code."""
    text_chunks: list[str] = []
    dsn_recipients: list[str] = []
    dsn_diagnostic = ""

    parts = list(msg.walk()) if msg.is_multipart() else [msg]
    for part in parts:
        ctype = (part.get_content_type() or "").lower()
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            continue
        charset = part.get_content_charset() or "utf-8"
        decoded = payload.decode(charset, errors="replace")

        if ctype in ("message/delivery-status", "text/rfc822-headers"):
            for line in decoded.splitlines():
                lower_line = line.lower()
                if lower_line.startswith("final-recipient:") or lower_line.startswith("original-recipient:"):
                    for found in EMAIL_EXTRACT_RE.findall(line):
                        dsn_recipients.append(found.lower())
                elif lower_line.startswith("diagnostic-code:") and not dsn_diagnostic:
                    dsn_diagnostic = line.split(":", 1)[1].strip()
            text_chunks.append(decoded)
        elif ctype in ("text/plain", "text/html"):
            text_chunks.append(decoded)

    return "\n".join(text_chunks), dsn_recipients, dsn_diagnostic


def _friendly_bounce_reason(raw_text: str, dsn_diagnostic: str) -> tuple[str, str]:
    combined = f"{dsn_diagnostic}\n{raw_text}"
    lower = combined.lower()
    code_match = SMTP_CODE_RE.search(combined)
    smtp_code = code_match.group(1) if code_match else ""

    if "5.1.1" in lower or "does not exist" in lower or "user unknown" in lower or "không tìm thấy địa chỉ" in lower or "nosuchuser" in lower:
        prefix = f"{smtp_code} - " if smtp_code else "550 5.1.1 - "
        return f"{prefix}Địa chỉ email không tồn tại", smtp_code or "550 5.1.1"
    if "5.2.2" in lower or "mailbox full" in lower or "over quota" in lower or "hộp thư đầy" in lower:
        return f"{smtp_code or '552'} - Hộp thư người nhận đã đầy", smtp_code or "552"
    if "blocked" in lower or "spam" in lower or "5.7." in lower or "policy" in lower:
        return f"{smtp_code or '550'} - Bị máy chủ nhận chặn / từ chối", smtp_code or "550"
    if dsn_diagnostic:
        return dsn_diagnostic[:160], smtp_code
    return (f"{smtp_code} - Thư bị trả lại (Bounce)" if smtp_code else "Thư bị máy chủ trả lại (Bounce)"), smtp_code


def parse_bounce_message(
    raw_bytes: bytes,
    target_emails: set[str],
    sender_account_email: str,
) -> list[BounceNotice]:
    """Parse one raw RFC822 message and return matching BounceNotice records."""
    msg = email.message_from_bytes(raw_bytes)
    if not _is_bounce_message(msg):
        return []

    body_text, dsn_recipients, dsn_diagnostic = _extract_body_and_dsn_text(msg)
    normalized_targets = {e.strip().lower() for e in target_emails if e.strip()}

    matched_emails: list[str] = []
    for addr in dsn_recipients:
        if addr in normalized_targets and addr not in matched_emails:
            matched_emails.append(addr)

    if not matched_emails:
        for addr in EMAIL_EXTRACT_RE.findall(body_text):
            low = addr.lower()
            if low in normalized_targets and low not in matched_emails:
                matched_emails.append(low)

    if not matched_emails:
        return []

    reason, smtp_code = _friendly_bounce_reason(body_text, dsn_diagnostic)
    return [
        BounceNotice(
            recipient_email=addr,
            sender_account_email=sender_account_email,
            reason=reason,
            smtp_code=smtp_code,
        )
        for addr in matched_emails
    ]


class BounceCheckerService:
    """Checks sender accounts' INBOX via IMAP for asynchronous delivery bounces."""

    def __init__(
        self,
        credential_store: CredentialStore,
        *,
        imap_factory: ImapFactory = default_imap_factory,
    ) -> None:
        self._creds = credential_store
        self._imap_factory = imap_factory

    def check_bounces(
        self,
        *,
        accounts: Sequence[MailAccount],
        target_emails: Sequence[str],
        since_date: dt.date | None = None,
        timeout: float = 15.0,
    ) -> tuple[dict[str, BounceNotice], list[str]]:
        """Scan each sender account's INBOX for bounce notices matching target_emails.

        Returns (mapping of lowercased recipient email -> BounceNotice, list of non-fatal warnings).
        """
        targets = {e.strip().lower() for e in target_emails if e.strip()}
        if not targets:
            return {}, []

        # Use yesterday as IMAP SINCE boundary to handle timezone differences safely
        query_date = (since_date or dt.date.today()) - dt.timedelta(days=1)
        imap_date_str = query_date.strftime("%d-%b-%Y")

        found: dict[str, BounceNotice] = {}
        warnings: list[str] = []

        for acc in accounts:
            try:
                password = self._creds.get_password(acc.id)
            except KeyringError as exc:
                warnings.append(f"{acc.email}: không đọc được mật khẩu ({exc})")
                continue
            if not password:
                continue

            imap_host = derive_imap_host(acc.smtp_host)
            try:
                notices = self._scan_account(
                    account=acc,
                    imap_host=imap_host,
                    password=password,
                    targets=targets,
                    imap_date_str=imap_date_str,
                    timeout=timeout,
                )
                for notice in notices:
                    found[notice.recipient_email] = notice
            except (imaplib.IMAP4.error, OSError, ssl.SSLError, TimeoutError) as exc:
                logger.warning("IMAP bounce check failed for %s (%s): %s", acc.email, imap_host, exc)
                warnings.append(f"{acc.email}: không kiểm tra được hộp thư IMAP ({exc})")

        return found, warnings

    def _scan_account(
        self,
        *,
        account: MailAccount,
        imap_host: str,
        password: str,
        targets: set[str],
        imap_date_str: str,
        timeout: float,
    ) -> list[BounceNotice]:
        notices: list[BounceNotice] = []
        with self._imap_factory(imap_host, 993, timeout) as client:
            client.login(account.login_username, password)
            status, _ = client.select("INBOX", readonly=True)
            if status != "OK":
                return []

            status, data = client.search(None, "SINCE", imap_date_str)
            if status != "OK" or not data or not data[0]:
                return []

            # Inspect most recent 60 messages to stay fast even on large inboxes
            msg_ids = data[0].split()[-60:]
            for msg_id in reversed(msg_ids):
                id_str = msg_id.decode("ascii", errors="ignore")
                if not id_str:
                    continue
                fetch_status, msg_data = client.fetch(id_str, "(RFC822)")
                if fetch_status != "OK" or not msg_data:
                    continue
                raw_bytes = self._extract_raw_bytes(msg_data)
                if raw_bytes:
                    notices.extend(parse_bounce_message(raw_bytes, targets, account.email))
        return notices

    @staticmethod
    def _extract_raw_bytes(msg_data: list[object]) -> bytes | None:
        for item in msg_data:
            if isinstance(item, tuple) and len(item) >= 2 and isinstance(item[1], bytes):
                return item[1]
        return None
