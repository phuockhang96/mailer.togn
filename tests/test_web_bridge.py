"""Tests for MailerWebBridge powering the mailer.togn pywebview UI."""

import time
from pathlib import Path

from bulk_mailer.bounce_checker import BounceCheckerService, BounceNotice
from bulk_mailer.config_store import ConfigStore
from bulk_mailer.credential_store import InMemoryCredentialStore
from bulk_mailer.mailer_service import BulkMailerService
from bulk_mailer.recipient_io import export_sample_xlsx
from bulk_mailer.web_bridge import MailerWebBridge


class DummySMTP:
    def __init__(self, *args, **kwargs) -> None:
        self.sent = []

    def __enter__(self) -> "DummySMTP":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        pass

    def ehlo(self) -> None:
        pass

    def starttls(self, context=None) -> None:
        pass

    def login(self, user: str, password: str) -> None:
        pass

    def send_message(self, msg) -> None:
        self.sent.append(msg)

    def close(self) -> None:
        pass


def test_web_bridge_end_to_end_accounts_excel_preview_and_template(tmp_path: Path) -> None:
    creds = InMemoryCredentialStore()
    mailer = BulkMailerService(creds, smtp_factory=lambda *a: DummySMTP(), sleep_fn=lambda _: None)
    bridge = MailerWebBridge(
        config_store=ConfigStore(tmp_path / "config.json"),
        credential_store=creds,
        mailer_service=mailer,
    )

    init_state = bridge.get_initial_state()
    assert init_state["appName"] == "mailer.togn"
    assert init_state["version"] == "3.0.0"

    # Save & test account
    saved = bridge.save_account(
        {
            "email": "sender@gmail.com",
            "display_name": "WELCOME VINA",
            "password": "abcd efgh ijkl mnop",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 465,
            "security": "SSL",
            "max_per_run": 50,
            "enabled": True,
        }
    )
    assert saved["ok"] is True
    assert len(saved["accounts"]) == 1
    assert saved["accounts"][0]["has_password"] is True

    test_res = bridge.test_account_connection(saved["accounts"][0])
    assert test_res["ok"] is True

    # Import sample Excel
    xlsx_path = tmp_path / "sample.xlsx"
    export_sample_xlsx(xlsx_path)
    imp = bridge.import_excel_from_path(str(xlsx_path))
    assert imp["ok"] is True
    assert imp["importedCount"] == 2
    assert "Họ và tên" in imp["excelColumns"]

    # Live preview renders bracket placeholders
    pv = bridge.preview_email(
        {
            "subject": init_state["template"]["subject"],
            "body": init_state["template"]["body"],
            "is_html": False,
            "index": 0,
        }
    )
    assert pv["ok"] is True
    assert pv["senderEmail"] == "sender@gmail.com"
    assert "Nguyễn Văn An" in pv["body"]
    assert "024194010339" in pv["body"]
    assert "[Họ và tên]" not in pv["body"]

    # Upsert & delete recipient
    added = bridge.upsert_recipient(
        {
            "email": "extra@example.com",
            "full_name": "Phạm C",
            "contract_number": "012345678901",
            "columns": {
                "Họ và tên": "Phạm C",
                "Số CMND/CCCD": "012345678901",
                "Ngày tháng năm sinh": "01/01/1995",
                "Tên công ty": "Công ty XYZ",
                "Email cty": "extra@example.com",
            },
        }
    )
    assert added["ok"] is True
    assert len(added["recipients"]) == 3

    del_res = bridge.delete_recipients([added["recipients"][-1]["id"]])
    assert del_res["ok"] is True
    assert len(del_res["recipients"]) == 2

    # Save template & toggle/delete account
    save_tpl = bridge.save_template(
        {"subject": "Hello [Họ và tên]", "body": "<p>[Tên công ty]</p>", "is_html": True}
    )
    assert save_tpl["ok"] is True
    html_pv = bridge.preview_email(
        {"subject": "Hello [Họ và tên]", "body": "<p>[Tên công ty]</p>", "is_html": True, "index": 0}
    )
    assert html_pv["ok"] is True
    assert "Content-Security-Policy" in html_pv["safeHtml"]

    acc_id = saved["savedId"]
    assert bridge.toggle_account(acc_id, False)["accounts"][0]["enabled"] is False
    assert bridge.delete_account(acc_id)["accounts"] == []
    assert bridge.clear_recipients()["recipients"] == []
    bridge.shutdown()


def test_web_bridge_send_batch_and_bounce_check_flow(tmp_path: Path) -> None:
    creds = InMemoryCredentialStore()
    mailer = BulkMailerService(creds, smtp_factory=lambda *a: DummySMTP(), sleep_fn=lambda _: None)

    class FakeBounceChecker(BounceCheckerService):
        def check_bounces(self, *, accounts, target_emails, since_date=None, timeout=15.0):
            return (
                {
                    "hr@example.com": BounceNotice(
                        recipient_email="hr@example.com",
                        sender_account_email="sender@gmail.com",
                        reason="550 5.1.1 - Địa chỉ email không tồn tại",
                        smtp_code="550 5.1.1",
                    )
                },
                [],
            )

    bridge = MailerWebBridge(
        config_store=ConfigStore(tmp_path / "config.json"),
        credential_store=creds,
        mailer_service=mailer,
        bounce_checker=FakeBounceChecker(creds),
    )

    # Validation guard when no accounts
    assert bridge.start_sending({})["ok"] is False

    saved = bridge.save_account(
        {
            "email": "sender@gmail.com",
            "display_name": "WELCOME VINA",
            "password": "app-password-1234",
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 465,
            "security": "SSL",
            "max_per_run": 50,
            "enabled": True,
        }
    )
    assert saved["ok"] is True

    # Guard when no recipients
    assert bridge.start_sending({})["ok"] is False

    xlsx_path = tmp_path / "sample.xlsx"
    export_sample_xlsx(xlsx_path)
    assert bridge.import_excel_from_path(str(xlsx_path))["ok"] is True

    # Start batch send
    started = bridge.start_sending(
        {
            "mode": "round_robin",
            "delay_min_seconds": 0,
            "delay_max_seconds": 0,
            "auto_check_bounce": False,
        }
    )
    assert started["ok"] is True
    assert started["total"] == 2

    # Wait for background worker to finish
    for _ in range(50):
        st = bridge.get_send_status()
        if not st["isSending"]:
            break
        time.sleep(0.02)

    st = bridge.get_send_status()
    assert st["processed"] == 2
    assert st["sent"] == 2

    # Trigger IMAP bounce check
    assert bridge.check_bounces_now()["ok"] is True
    for _ in range(50):
        st = bridge.get_send_status()
        if not st["isCheckingBounces"]:
            break
        time.sleep(0.02)

    st = bridge.get_send_status()
    assert st["bounced"] == 1
    assert st["sent"] == 1
    assert bridge.toggle_pause()["ok"] is False
    assert bridge.cancel_sending()["ok"] is True
    bridge.shutdown()
