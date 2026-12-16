"""Immutable domain models for Windows Bulk Mailer."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

SecurityMode = Literal["STARTTLS", "SSL", "NONE"]
SendMode = Literal["round_robin", "single"]
SendStatus = Literal["pending", "sent", "bounced", "failed", "cancelled"]

DEFAULT_EXCEL_COLUMNS: tuple[str, ...] = (
    "Họ và tên",
    "Số CMND/CCCD",
    "Ngày tháng năm sinh",
    "Tên công ty",
    "Email cty",
)

WELCOME_VINA_SUBJECT = "Đề nghị hỗ trợ phối hợp xác minh nhân sự - [Họ và tên] ([Số CMND/CCCD])"

WELCOME_VINA_BODY = (
    "Kính gửi: [Tên công ty]\n\n"
    "Lời đầu tiên, Phòng Giải Pháp – Công ty TNHH Mua Bán Nợ Welcome Vina (WELCOME VINA DTC) "
    "xin gửi tới Quý Công ty lời chúc sức khỏe và lời chào trân trọng.\n"
    "Bằng thư điện tử này, WELCOME VINA DTC kính đề nghị Quý Công ty xem xét, hỗ trợ phối hợp "
    "liên quan đến một trường hợp nhân sự như sau:\n\n"
    "Hiện nay, WELCOME VINA DTC là đơn vị nhận chuyển nhượng và sở hữu hợp pháp toàn bộ quyền, "
    "lợi ích đối với khoản vay của ÔNG/BÀ [Họ và tên] (Số CMND/CCCD: [Số CMND/CCCD], "
    "sinh ngày: [Ngày tháng năm sinh], phát sinh từ Hợp đồng tín dụng đã ký kết với "
    "Công ty Tài chính TNHH Ngân hàng TMCP Sài Gòn – Hà Nội (SHB Finance – nay là "
    "Công ty Tài chính Tín dụng tiêu dùng TNHH Một thành viên SFinance). "
    "Kể từ khi tiếp nhận khoản vay, chúng tôi đã nhiều lần liên hệ và làm việc với "
    "ÔNG/BÀ [Họ và tên] để trao đổi phương án hoàn tất nghĩa vụ tài chính còn tồn đọng, "
    "tuy nhiên đến nay vẫn chưa nhận được sự phối hợp giải quyết.\n"
    "Căn cứ thông tin do ÔNG/BÀ [Họ và tên] cung cấp trong hồ sơ vay, chúng tôi được biết "
    "ÔNG/BÀ hiện đang công tác tại Quý Công ty. Vì vậy, WELCOME VINA DTC kính nhờ Quý Công ty hỗ trợ:\n"
    "• Xác minh tình trạng công tác hiện tại của ÔNG/BÀ [Họ và tên] tại đơn vị;\n"
    "• Chuyển thông báo này đến ÔNG/BÀ [Họ và tên] để kịp thời nắm bắt thông tin và chủ động "
    "liên hệ với chúng tôi nhằm giải quyết dứt điểm nghĩa vụ hợp đồng trước khi các bước xử lý "
    "tiếp theo được thực hiện theo quy định.\n\n"
    "Rất mong nhận được sự quan tâm và phản hồi từ Quý Công ty trong thời gian sớm nhất. "
    "Mọi thông tin trao đổi, vui lòng liên hệ qua đầu mối:\n"
    "CÔNG TY TNHH MUA BÁN NỢ WELCOME VINA\n"
    "• Người liên hệ: Ông Huy – Trưởng nhóm Giải pháp (SĐT: 0395.235.532)"
)


@dataclass(frozen=True)
class SmtpPreset:
    name: str
    smtp_host: str
    smtp_port: int
    security: SecurityMode
    note: str


SMTP_PRESETS: tuple[SmtpPreset, ...] = (
    SmtpPreset(
        name="Gmail (SSL 465 - Khuyên dùng)",
        smtp_host="smtp.gmail.com",
        smtp_port=465,
        security="SSL",
        note="Dùng App Password 16 ký tự (bật Xác minh 2 bước trong Google Account). Cổng 465 SSL ổn định hơn khi mạng chặn cổng 587.",
    ),
    SmtpPreset(
        name="Gmail (STARTTLS 587)",
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        security="STARTTLS",
        note="Dùng App Password 16 ký tự (bật Xác minh 2 bước trong Google Account).",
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
    smtp_port: int = 465
    security: SecurityMode = "SSL"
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
    columns: tuple[tuple[str, str], ...] = ()

    def column_dict(self) -> dict[str, str]:
        return dict(self.columns)


@dataclass(frozen=True)
class PlaceholderConfig:
    name_token: str = "{{ten_nguoi_nhan}}"
    contract_token: str = "{{so_hop_dong}}"
    default_name: str = "Quý khách"
    default_contract: str = ""
    allow_empty_fallback: bool = False


@dataclass(frozen=True)
class EmailTemplate:
    subject: str = WELCOME_VINA_SUBJECT
    body: str = WELCOME_VINA_BODY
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
