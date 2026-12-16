import pytest

from bulk_mailer.models import MailAccount, Recipient, SendConfig
from bulk_mailer.validators import (
    sanitize_csv_cell,
    sanitize_header_value,
    validate_account,
    validate_email,
    validate_recipient,
    validate_send_config,
)


class TestValidateEmail:
    @pytest.mark.parametrize(
        "email",
        [
            "user@example.com",
            "nguyen.van.a+hd01@company.vn",
            "sales_team@sub.domain.co.uk",
        ],
    )
    def test_accepts_valid_emails(self, email: str) -> None:
        assert validate_email(email) is True

    @pytest.mark.parametrize(
        "email",
        [
            "",
            "   ",
            "invalid-email",
            "@example.com",
            "user@",
            "user@domain",
            "user name@example.com",
            "user@example.com\r\nBcc: evil@attacker.com",
        ],
    )
    def test_rejects_invalid_emails(self, email: str) -> None:
        assert validate_email(email) is False


class TestSanitizers:
    def test_sanitize_header_value_strips_crlf_and_nul(self) -> None:
        raw = "Thông báo hợp đồng\r\nBcc: attacker@evil.com\n\x00\x0b\u2028\u2029"
        cleaned = sanitize_header_value(raw)
        assert "\r" not in cleaned
        assert "\n" not in cleaned
        assert "\x00" not in cleaned
        assert "\x0b" not in cleaned
        assert "\u2028" not in cleaned
        assert "\u2029" not in cleaned
        assert "Thông báo hợp đồng" in cleaned

    @pytest.mark.parametrize(
        "dangerous",
        ["=CMD()", "+1+1", "-2+3", "@SUM(A1)", "\t=1+1", "\n=1+1", "  =HYPERLINK()"],
    )
    def test_sanitize_csv_cell_prefixes_formula_triggers(self, dangerous: str) -> None:
        result = sanitize_csv_cell(dangerous)
        assert result.startswith("'")

    def test_sanitize_csv_cell_leaves_normal_values_unchanged(self) -> None:
        assert sanitize_csv_cell("Nguyễn Văn A") == "Nguyễn Văn A"
        assert sanitize_csv_cell("HD-2026-001") == "HD-2026-001"


class TestDomainValidation:
    def test_validate_account_rejects_invalid_port_and_host(self) -> None:
        bad = MailAccount(
            id="acc-1",
            email="sender@gmail.com",
            display_name="Sender",
            smtp_host="",
            smtp_port=70000,
            security="STARTTLS",
        )
        errors = validate_account(bad)
        assert any("SMTP" in e for e in errors)
        assert any("Cổng" in e or "port" in e.lower() for e in errors)

    def test_validate_account_accepts_valid_gmail_account(self) -> None:
        good = MailAccount(
            id="acc-1",
            email="sender@gmail.com",
            display_name="Phòng Hợp Đồng",
            smtp_host="smtp.gmail.com",
            smtp_port=587,
            security="STARTTLS",
        )
        assert validate_account(good) == []

    def test_validate_recipient_flags_bad_email_and_missing_fields(self) -> None:
        rec = Recipient(id="r-1", email="bad", full_name="", contract_number="")
        errors = validate_recipient(rec, require_name=True, require_contract=True)
        assert len(errors) == 3

    def test_validate_send_config_rejects_inverted_delay_and_bad_timeout(self) -> None:
        bad = SendConfig(delay_min_seconds=10.0, delay_max_seconds=2.0, timeout_seconds=0)
        errors = validate_send_config(bad)
        assert len(errors) == 2

    def test_validate_send_config_rejects_nan_and_inf(self) -> None:
        nan_cfg = SendConfig(delay_min_seconds=float("nan"), delay_max_seconds=float("inf"))
        errors = validate_send_config(nan_cfg)
        assert any("hữu hạn" in e for e in errors)

    def test_validate_account_blocks_cleartext_none_for_remote_host(self) -> None:
        remote_none = MailAccount(
            id="acc-none",
            email="sender@company.vn",
            display_name="Sender",
            smtp_host="smtp.company.vn",
            smtp_port=25,
            security="NONE",
        )
        local_none = MailAccount(
            id="acc-local",
            email="sender@company.vn",
            display_name="Sender",
            smtp_host="localhost",
            smtp_port=1025,
            security="NONE",
        )
        assert any("NONE" in e for e in validate_account(remote_none))
        assert validate_account(local_none) == []

    def test_validate_send_config_accepts_valid_config(self) -> None:
        assert validate_send_config(SendConfig(delay_min_seconds=1.0, delay_max_seconds=3.0)) == []
