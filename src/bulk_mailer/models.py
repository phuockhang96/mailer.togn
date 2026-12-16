"""Immutable domain models for Windows Bulk Mailer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

SecurityMode = Literal["STARTTLS", "SSL", "NONE"]
SendMode = Literal["round_robin", "single"]
SendStatus = Literal["pending", "sent", "failed", "cancelled"]


@dataclass(frozen=True)
class SmtpPreset:
    name: str
    smtp_host: str
    smtp_port: int
    security: SecurityMode
    note: str


SMTP_PRESETS: tuple[SmtpPreset, ...] = (
    SmtpPreset(
        name="Gmail",
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        security="STARTTLS",
        note="Dùng App Password 16 ký tự (bật xác minh 2 bước trong Google Account).",
    ),
    SmtpPreset(
        name="Outlook / Office 365",
        smtp_host="smtp.office365.com",
        smtp_port=587,
        security="STARTTLS",
        note="Dùng mật khẩu ứng dụng / SMTP AUTH đã bật trên tài khoản Microsoft.",
    ),
    SmtpPreset(
        name="Yahoo Mail",
        smtp_host="smtp.mail.yahoo.com",
        smtp_port=465,
        security="SSL",
        note="Tạo App Password trong phần Account Security của Yahoo.",
    ),
    SmtpPreset(
        name="Zoho Mail",
        smtp_host="smtp.zoho.com",
        smtp_port=587,
        security="STARTTLS",
        note="Dùng App Password nếu tài khoản bật 2FA.",
    ),
    SmtpPreset(
        name="SMTP Tùy chỉnh (Mail công ty)",
        smtp_host="",
        smtp_port=587,
        security="STARTTLS",
        note="Nhập SMTP host, cổng và chế độ bảo mật do bộ phận IT cung cấp.",
    ),
)


@dataclass(frozen=True)
class MailAccount:
    id: str
    email: str
    display_name: str
    smtp_host: str
    smtp_port: int = 587
    security: SecurityMode = "STARTTLS"
    username: str = ""
    enabled: bool = True
    max_per_run: int = 100

    @property
    def login_username(self) -> str:
        return self.username.strip() or self.email.strip()


@dataclass(frozen=True)
class Recipient:
    id: str
    email: str
    full_name: str
    contract_number: str
    extra_fields: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class PlaceholderConfig:
    name_token: str = "{{ten_nguoi_nhan}}"
    contract_token: str = "{{so_hop_dong}}"
    default_name: str = "Quý khách"
    default_contract: str = ""
    allow_empty_fallback: bool = False


@dataclass(frozen=True)
class EmailTemplate:
    subject: str = "Thông báo hợp đồng số {{so_hop_dong}}"
    body: str = (
        "Kính gửi {{ten_nguoi_nhan}},\n\n"
        "Chúng tôi xin gửi thông báo liên quan đến hợp đồng số {{so_hop_dong}}.\n"
        "Vui lòng kiểm tra thông tin và phản hồi lại email này nếu cần hỗ trợ.\n\n"
        "Trân trọng,\nPhòng Chăm sóc Khách hàng"
    )
    is_html: bool = False


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    body: str
    is_html: bool


@dataclass(frozen=True)
class SendConfig:
    mode: SendMode = "round_robin"
    selected_account_id: str = ""
    delay_min_seconds: float = 2.0
    delay_max_seconds: float = 5.0
    timeout_seconds: float = 20.0


@dataclass(frozen=True)
class SendResult:
    recipient_id: str
    recipient_email: str
    recipient_name: str
    contract_number: str
    sender_email: str
    status: SendStatus
    error_message: str = ""


@dataclass(frozen=True)
class SendSummary:
    total: int
    sent: int
    failed: int
    cancelled: int
    results: tuple[SendResult, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class AppState:
    accounts: tuple[MailAccount, ...] = ()
    template: EmailTemplate = field(default_factory=EmailTemplate)
    placeholder_config: PlaceholderConfig = field(default_factory=PlaceholderConfig)
    send_config: SendConfig = field(default_factory=SendConfig)
