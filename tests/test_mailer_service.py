from threading import Event

from bulk_mailer.credential_store import InMemoryCredentialStore
from bulk_mailer.mailer_service import BulkMailerService, build_email_message
from bulk_mailer.models import (
    EmailTemplate,
    MailAccount,
    PlaceholderConfig,
    Recipient,
    SendConfig,
)


class FakeSMTPClient:
    def __init__(self, host: str, port: int, timeout: float = 15.0) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.started_tls = False
        self.logged_in_as: tuple[str, str] | None = None
        self.sent_messages: list[object] = []
        self.closed = False

    def __enter__(self) -> "FakeSMTPClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.closed = True

    def ehlo(self) -> None:
        pass

    def starttls(self, context=None) -> None:
        self.started_tls = True

    def login(self, user: str, password: str) -> None:
        if password == "wrong-pass":
            raise RuntimeError("535 Authentication failed")
        self.logged_in_as = (user, password)

    def send_message(self, msg) -> None:
        self.sent_messages.append(msg)

    def close(self) -> None:
        self.closed = True


def _account(acc_id: str, email: str) -> MailAccount:
    return MailAccount(
        id=acc_id,
        email=email,
        display_name=f"Sender {acc_id}",
        smtp_host="smtp.gmail.com",
        smtp_port=587,
        security="STARTTLS",
        enabled=True,
        max_per_run=10,
    )


class TestBulkMailerService:
    def test_build_email_message_includes_html_and_plain_fallback(self) -> None:
        acc = _account("a1", "sender1@gmail.com")
        rec = Recipient(id="r1", email="khach@example.com", full_name="An", contract_number="HD-1")
        msg = build_email_message(
            account=acc,
            recipient=rec,
            subject="Hợp đồng HD-1",
            body="<p>Xin chào <b>An</b></p>",
            is_html=True,
        )

        assert msg["To"] == "khach@example.com"
        assert "sender1@gmail.com" in msg["From"]
        assert msg["Subject"] == "Hợp đồng HD-1"
        assert msg.is_multipart()

    def test_sends_batch_rotating_accounts_with_personalized_content(self) -> None:
        created_clients: list[FakeSMTPClient] = []

        def smtp_factory(host: str, port: int, security: str, timeout: float):
            client = FakeSMTPClient(host, port, timeout)
            created_clients.append(client)
            return client

        creds = InMemoryCredentialStore()
        creds.set_password("a1", "pass-1")
        creds.set_password("a2", "pass-2")

        accounts = [_account("a1", "s1@gmail.com"), _account("a2", "s2@gmail.com")]
        recipients = [
            Recipient(id="r1", email="k1@example.com", full_name="Nguyễn A", contract_number="HD-01"),
            Recipient(id="r2", email="k2@example.com", full_name="Trần B", contract_number="HD-02"),
            Recipient(id="r3", email="k3@example.com", full_name="Lê C", contract_number="HD-03"),
        ]
        template = EmailTemplate(
            subject="HĐ {{so_hop_dong}}",
            body="Chào {{ten_nguoi_nhan}}, hợp đồng {{so_hop_dong}}",
            is_html=False,
        )
        config = SendConfig(
            mode="round_robin",
            selected_account_id="",
            delay_min_seconds=0.0,
            delay_max_seconds=0.0,
        )

        service = BulkMailerService(creds, smtp_factory=smtp_factory, sleep_fn=lambda _: None)
        events = []
        summary = service.send_batch(
            accounts=accounts,
            recipients=recipients,
            template=template,
            placeholder_config=PlaceholderConfig(),
            send_config=config,
            on_progress=events.append,
        )

        assert summary.total == 3
        assert summary.sent == 3
        assert summary.failed == 0
        assert [r.sender_email for r in summary.results] == [
            "s1@gmail.com",
            "s2@gmail.com",
            "s1@gmail.com",
        ]
        assert len(events) == 3

        all_messages = [m for c in created_clients for m in c.sent_messages]
        assert [m["Subject"] for m in all_messages] == ["HĐ HD-01", "HĐ HD-02", "HĐ HD-03"]
        assert "Nguyễn A" in all_messages[0].get_content()
        assert "Trần B" in all_messages[1].get_content()

    def test_respects_cancel_event_mid_batch(self) -> None:
        creds = InMemoryCredentialStore()
        creds.set_password("a1", "pass-1")
        cancel_event = Event()

        def smtp_factory(host: str, port: int, security: str, timeout: float):
            return FakeSMTPClient(host, port, timeout)

        service = BulkMailerService(creds, smtp_factory=smtp_factory, sleep_fn=lambda _: None)
        recipients = [
            Recipient(id="r1", email="k1@example.com", full_name="A", contract_number="HD-1"),
            Recipient(id="r2", email="k2@example.com", full_name="B", contract_number="HD-2"),
        ]

        def on_progress(_res):
            cancel_event.set()

        summary = service.send_batch(
            accounts=[_account("a1", "s1@gmail.com")],
            recipients=recipients,
            template=EmailTemplate(subject="HĐ {{so_hop_dong}}", body="{{ten_nguoi_nhan}}"),
            placeholder_config=PlaceholderConfig(),
            send_config=SendConfig(delay_min_seconds=0.0, delay_max_seconds=0.0),
            on_progress=on_progress,
            cancel_event=cancel_event,
        )

        assert summary.sent == 1
        assert summary.cancelled == 1

    def test_test_connection_reports_auth_failure_cleanly_and_closes_socket(self) -> None:
        creds = InMemoryCredentialStore()
        creds.set_password("a1", "wrong-pass")
        clients: list[FakeSMTPClient] = []

        def factory(h: str, p: int, s: str, t: float) -> FakeSMTPClient:
            c = FakeSMTPClient(h, p, t)
            clients.append(c)
            return c

        service = BulkMailerService(creds, smtp_factory=factory)

        ok, message = service.test_connection(_account("a1", "s1@gmail.com"))

        assert ok is False
        assert clients[0].closed is True
        assert "535" in message or "Đăng nhập" in message or "App Password" in message

    def test_handles_invalid_recipient_missing_contract_and_exhausted_quota(self) -> None:
        creds = InMemoryCredentialStore()
        creds.set_password("a1", "pass-1")
        acc = MailAccount(
            id="a1",
            email="s1@gmail.com",
            display_name="S1",
            smtp_host="smtp.gmail.com",
            smtp_port=587,
            security="STARTTLS",
            enabled=True,
            max_per_run=1,
        )
        recipients = [
            Recipient(id="r1", email="bad-email", full_name="A", contract_number="HD-1"),
            Recipient(id="r2", email="k2@example.com", full_name="B", contract_number=""),
            Recipient(id="r3", email="k3@example.com", full_name="C", contract_number="HD-3"),
            Recipient(id="r4", email="k4@example.com", full_name="D", contract_number="HD-4"),
        ]
        service = BulkMailerService(
            creds,
            smtp_factory=lambda h, p, s, t: FakeSMTPClient(h, p, t),
            sleep_fn=lambda _: None,
        )

        summary = service.send_batch(
            accounts=[acc],
            recipients=recipients,
            template=EmailTemplate(subject="HĐ {{so_hop_dong}}", body="Chào {{ten_nguoi_nhan}}"),
            placeholder_config=PlaceholderConfig(allow_empty_fallback=False),
            send_config=SendConfig(delay_min_seconds=0.0, delay_max_seconds=0.0),
        )

        assert summary.sent == 1
        assert summary.failed == 3
        assert "không hợp lệ" in summary.results[0].error_message
        assert "số hợp đồng" in summary.results[1].error_message
        assert summary.results[2].status == "sent"
        assert "giới hạn" in summary.results[3].error_message

    def test_marks_account_unavailable_on_auth_failure_and_uses_next_account(self) -> None:
        creds = InMemoryCredentialStore()
        creds.set_password("a1", "wrong-pass")
        creds.set_password("a2", "good-pass")
        accounts = [_account("a1", "bad@gmail.com"), _account("a2", "good@gmail.com")]
        recipients = [
            Recipient(id="r1", email="k1@example.com", full_name="A", contract_number="HD-1"),
            Recipient(id="r2", email="k2@example.com", full_name="B", contract_number="HD-2"),
            Recipient(id="r3", email="k3@example.com", full_name="C", contract_number="HD-3"),
        ]
        service = BulkMailerService(
            creds,
            smtp_factory=lambda h, p, s, t: FakeSMTPClient(h, p, t),
            sleep_fn=lambda _: None,
        )

        summary = service.send_batch(
            accounts=accounts,
            recipients=recipients,
            template=EmailTemplate(subject="HĐ {{so_hop_dong}}", body="{{ten_nguoi_nhan}}"),
            placeholder_config=PlaceholderConfig(),
            send_config=SendConfig(delay_min_seconds=0.0, delay_max_seconds=0.0),
        )

        assert summary.results[0].status == "failed"
        assert summary.results[1].status == "sent"
        assert summary.results[1].sender_email == "good@gmail.com"
        assert summary.results[2].status == "sent"
        assert summary.results[2].sender_email == "good@gmail.com"
