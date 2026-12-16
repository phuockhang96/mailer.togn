from email.message import EmailMessage

from bulk_mailer.bounce_checker import (
    BounceCheckerService,
    derive_imap_host,
    parse_bounce_message,
)
from bulk_mailer.credential_store import InMemoryCredentialStore
from bulk_mailer.models import MailAccount


def _make_gmail_bounce_bytes(failed_email: str) -> bytes:
    msg = EmailMessage()
    msg["From"] = "Mail Delivery Subsystem <mailer-daemon@googlemail.com>"
    msg["To"] = "shoppoxi@gmail.com"
    msg["Subject"] = "Delivery Status Notification (Failure)"
    msg.set_content(
        f"Không tìm thấy địa chỉ\n"
        f"Thư của bạn không được gửi đến {failed_email} vì không thể tìm thấy địa chỉ.\n"
        f"550 5.1.1 The email account that you tried to reach does not exist. "
        f"https://support.google.com/mail/?p=NoSuchUser"
    )
    return msg.as_bytes()


class FakeImapClient:
    def __init__(self, messages: dict[str, bytes]) -> None:
        self._messages = messages

    def __enter__(self) -> "FakeImapClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        pass

    def login(self, user: str, password: str):
        return "OK", [b"Logged in"]

    def select(self, mailbox: str = "INBOX", readonly: bool = False):
        return "OK", [b"1"]

    def search(self, charset, *criteria):
        ids = " ".join(self._messages.keys()).encode("ascii")
        return "OK", [ids]

    def fetch(self, message_set: str, message_parts: str):
        raw = self._messages[message_set]
        return "OK", [(b"1 (RFC822)", raw)]

    def logout(self):
        return "BYE", [b"bye"]


class TestBounceChecker:
    def test_derive_imap_host_maps_common_providers(self) -> None:
        assert derive_imap_host("smtp.gmail.com") == "imap.gmail.com"
        assert derive_imap_host("smtp.office365.com") == "outlook.office365.com"
        assert derive_imap_host("smtp.company.vn") == "imap.company.vn"

    def test_parse_bounce_message_detects_gmail_550_no_such_user(self) -> None:
        raw = _make_gmail_bounce_bytes("cbhabc24@gmail.com")
        notices = parse_bounce_message(
            raw,
            target_emails={"cbhabc24@gmail.com", "dchi87877@gmail.com"},
            sender_account_email="shoppoxi@gmail.com",
        )

        assert len(notices) == 1
        assert notices[0].recipient_email == "cbhabc24@gmail.com"
        assert "550 5.1.1" in notices[0].reason
        assert "không tồn tại" in notices[0].reason.lower()

    def test_ignores_normal_non_bounce_emails(self) -> None:
        normal = EmailMessage()
        normal["From"] = "hr@company.vn"
        normal["To"] = "shoppoxi@gmail.com"
        normal["Subject"] = "Re: Xác minh nhân sự"
        normal.set_content("Đã nhận được thư cho cbhabc24@gmail.com.")

        notices = parse_bounce_message(
            normal.as_bytes(),
            target_emails={"cbhabc24@gmail.com"},
            sender_account_email="shoppoxi@gmail.com",
        )
        assert notices == []

    def test_bounce_checker_service_scans_inbox_via_imap(self) -> None:
        creds = InMemoryCredentialStore()
        creds.set_password("acc-1", "app-pass")
        acc = MailAccount(
            id="acc-1",
            email="shoppoxi@gmail.com",
            display_name="Shop",
            smtp_host="smtp.gmail.com",
            smtp_port=465,
            security="SSL",
        )
        fake_messages = {"101": _make_gmail_bounce_bytes("cbhabc24@gmail.com")}
        service = BounceCheckerService(
            creds,
            imap_factory=lambda host, port, timeout: FakeImapClient(fake_messages),
        )

        found, warnings = service.check_bounces(
            accounts=[acc],
            target_emails=["cbhabc24@gmail.com", "dchi87877@gmail.com"],
        )

        assert warnings == []
        assert "cbhabc24@gmail.com" in found
        assert "dchi87877@gmail.com" not in found
        assert "không tồn tại" in found["cbhabc24@gmail.com"].reason.lower()
