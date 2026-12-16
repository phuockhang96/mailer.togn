"""Input validation and security sanitization helpers."""

from __future__ import annotations

import math
import re

from bulk_mailer.models import MailAccount, Recipient, SendConfig

EMAIL_REGEX = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$"
)
HOST_REGEX = re.compile(r"^[A-Za-z0-9.-]+$")
HEADER_CONTROL_REGEX = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029]+")
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
LOOPBACK_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
MIN_PORT = 1
MAX_PORT = 65535
MAX_DELAY_SECONDS = 3600.0


def validate_email(email: str) -> bool:
    """Return True if email has a safe, valid syntax with no header injection."""
    if not email or HEADER_CONTROL_REGEX.search(email):
        return False
    stripped = email.strip()
    if len(stripped) > 254:
        return False
    return bool(EMAIL_REGEX.match(stripped))


def sanitize_header_value(value: str) -> str:
    """Remove all ASCII control characters and Unicode line breaks from email headers."""
    return HEADER_CONTROL_REGEX.sub(" ", value).strip()


def sanitize_csv_cell(value: str) -> str:
    """Neutralize spreadsheet formula injection when exporting CSV/Excel reports."""
    if not value:
        return ""
    cleaned = value.replace("\x00", "")
    stripped = cleaned.lstrip(" \t\r\n")
    if cleaned.startswith(FORMULA_PREFIXES) or stripped.startswith(("=", "+", "-", "@")):
        return f"'{cleaned}"
    return cleaned


def validate_account(account: MailAccount) -> list[str]:
    """Validate SMTP account configuration and return Vietnamese error messages."""
    errors: list[str] = []
    if not validate_email(account.email):
        errors.append("Địa chỉ email tài khoản không hợp lệ.")
    host = account.smtp_host.strip()
    if not host or not HOST_REGEX.match(host):
        errors.append("Máy chủ SMTP (host) không hợp lệ.")
    if not (MIN_PORT <= account.smtp_port <= MAX_PORT):
        errors.append(f"Cổng SMTP phải nằm trong khoảng {MIN_PORT}–{MAX_PORT}.")
    if account.security not in ("STARTTLS", "SSL", "NONE"):
        errors.append("Chế độ bảo mật SMTP không hợp lệ.")
    elif account.security == "NONE" and host.lower() not in LOOPBACK_HOSTS:
        errors.append("Chế độ không mã hóa (NONE) chỉ cho phép với máy chủ cục bộ (localhost/127.0.0.1). Hãy chọn STARTTLS hoặc SSL.")
    if account.max_per_run < 1:
        errors.append("Giới hạn số mail mỗi đợt phải lớn hơn hoặc bằng 1.")
    return errors


def validate_recipient(
    recipient: Recipient,
    *,
    require_name: bool = False,
    require_contract: bool = False,
) -> list[str]:
    """Validate a recipient row and return Vietnamese error messages."""
    errors: list[str] = []
    if not validate_email(recipient.email):
        errors.append("Email người nhận không hợp lệ.")
    if require_name and not recipient.full_name.strip():
        errors.append("Thiếu tên người nhận.")
    if require_contract and not recipient.contract_number.strip():
        errors.append("Thiếu số hợp đồng.")
    return errors


def validate_send_config(config: SendConfig) -> list[str]:
    """Validate batch sending delay, timeout, and mode settings."""
    errors: list[str] = []
    if config.mode not in ("round_robin", "single"):
        errors.append("Chế độ gửi không hợp lệ.")
    if not (
        math.isfinite(config.delay_min_seconds) and math.isfinite(config.delay_max_seconds)
    ):
        errors.append("Thời gian delay phải là số hữu hạn hợp lệ.")
    else:
        if config.delay_min_seconds < 0 or config.delay_max_seconds < 0:
            errors.append("Thời gian delay không được nhỏ hơn 0.")
        elif config.delay_min_seconds > config.delay_max_seconds:
            errors.append("Delay tối thiểu không được lớn hơn delay tối đa.")
        if config.delay_max_seconds > MAX_DELAY_SECONDS:
            errors.append(f"Delay tối đa không được vượt quá {int(MAX_DELAY_SECONDS)} giây.")
    if not math.isfinite(config.timeout_seconds) or config.timeout_seconds <= 0:
        errors.append("Timeout kết nối SMTP phải là số hữu hạn lớn hơn 0.")
    return errors
