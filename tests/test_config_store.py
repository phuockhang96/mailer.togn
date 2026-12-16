import json
from pathlib import Path

from bulk_mailer.config_store import ConfigStore
from bulk_mailer.models import AppState, EmailTemplate, MailAccount, PlaceholderConfig, SendConfig


class TestConfigStore:
    def test_saves_and_loads_app_state_without_storing_passwords(self, tmp_path: Path) -> None:
        config_file = tmp_path / "config.json"
        store = ConfigStore(config_file)

        state = AppState(
            accounts=(
                MailAccount(
                    id="acc-1",
                    email="sales@company.vn",
                    display_name="Phòng Kinh Doanh",
                    smtp_host="smtp.gmail.com",
                    smtp_port=587,
                    security="STARTTLS",
                    enabled=True,
                    max_per_run=50,
                ),
            ),
            template=EmailTemplate(
                subject="Hợp đồng {{so_hop_dong}}",
                body="Kính gửi {{ten_nguoi_nhan}}",
                is_html=True,
            ),
            placeholder_config=PlaceholderConfig(
                name_token="[TEN]",
                contract_token="[SO_HD]",
                default_name="Quý khách",
                default_contract="N/A",
                allow_empty_fallback=True,
            ),
            send_config=SendConfig(
                mode="round_robin",
                selected_account_id="",
                delay_min_seconds=2.0,
                delay_max_seconds=5.0,
            ),
        )

        store.save(state)
        raw_text = config_file.read_text(encoding="utf-8")
        assert "password" not in raw_text.lower()

        loaded = store.load()
        assert loaded == state

    def test_returns_default_state_when_file_missing_or_corrupt(self, tmp_path: Path) -> None:
        missing_store = ConfigStore(tmp_path / "missing.json")
        default_state = missing_store.load()
        assert default_state.accounts == ()
        assert "[Họ và tên]" in default_state.template.body
        assert "[Tên công ty]" in default_state.template.body
        assert "[Số CMND/CCCD]" in default_state.template.body
        assert "[Ngày tháng năm sinh]" in default_state.template.body

        corrupt_file = tmp_path / "corrupt.json"
        corrupt_file.write_text("{not valid json", encoding="utf-8")
        corrupt_store = ConfigStore(corrupt_file)
        assert corrupt_store.load().accounts == ()
        assert (tmp_path / "corrupt.json.corrupt").exists()

        list_file = tmp_path / "list.json"
        list_file.write_text("[]", encoding="utf-8")
        assert ConfigStore(list_file).load().accounts == ()
