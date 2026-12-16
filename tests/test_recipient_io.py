import pytest
from pathlib import Path

from openpyxl import Workbook
import datetime as dt

from bulk_mailer.models import Recipient, SendResult
from bulk_mailer.recipient_io import (
    export_report_csv,
    export_report_xlsx,
    export_sample_csv,
    export_sample_xlsx,
    import_recipients,
    import_recipients_from_csv,
    import_recipients_from_xlsx,
    import_recipients_with_headers,
)


class TestRecipientIO:
    def test_imports_vietnamese_headers_from_csv(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "danh_sach.csv"
        csv_file.write_text(
            "Email,Tên người nhận,Số hợp đồng,Ghi chú\n"
            "a@example.com,Nguyễn Văn A,HD-001,Ưu tiên\n"
            "b@example.com,Trần Thị B,HD-002,\n",
            encoding="utf-8-sig",
        )

        recipients = import_recipients_from_csv(csv_file)

        assert len(recipients) == 2
        assert recipients[0].email == "a@example.com"
        assert recipients[0].full_name == "Nguyễn Văn A"
        assert recipients[0].contract_number == "HD-001"
        assert dict(recipients[0].extra_fields)["ghi_chu"] == "Ưu tiên"

    def test_exports_and_reimports_sample_xlsx(self, tmp_path: Path) -> None:
        xlsx_file = tmp_path / "mau_danh_sach.xlsx"
        export_sample_xlsx(xlsx_file)

        recipients = import_recipients_from_xlsx(xlsx_file)

        assert len(recipients) >= 2
        assert recipients[0].email
        assert recipients[0].full_name
        assert recipients[0].contract_number

    def test_exports_sending_report_csv_and_xlsx_with_formula_protection(
        self, tmp_path: Path
    ) -> None:
        results = [
            SendResult(
                recipient_id="r1",
                recipient_email="a@example.com",
                recipient_name="=CMD()",
                contract_number="HD-001",
                sender_email="sender1@gmail.com",
                status="sent",
                error_message="",
            ),
            SendResult(
                recipient_id="r2",
                recipient_email="b@example.com",
                recipient_name="Trần B",
                contract_number="HD-002",
                sender_email="sender2@gmail.com",
                status="failed",
                error_message="SMTP Auth failed",
            ),
        ]

        csv_out = tmp_path / "report.csv"
        xlsx_out = tmp_path / "report.xlsx"
        export_report_csv(csv_out, results)
        export_report_xlsx(xlsx_out, results)

        csv_text = csv_out.read_text(encoding="utf-8-sig")
        assert "'=CMD()" in csv_text
        assert "SMTP Auth failed" in csv_text
        assert xlsx_out.exists()

    def test_import_recipients_dispatches_csv_xlsx_and_rejects_unknown(self, tmp_path: Path) -> None:
        csv_file = tmp_path / "sample.csv"
        xlsx_file = tmp_path / "sample.xlsx"
        export_sample_csv(csv_file)
        export_sample_xlsx(xlsx_file)

        assert len(import_recipients(csv_file)) == 2
        assert len(import_recipients(xlsx_file)) == 2

        with pytest.raises(ValueError, match="không hỗ trợ"):
            import_recipients(tmp_path / "bad.txt")

    def test_imports_welcome_vina_excel_structure_with_dates_and_mailto(self, tmp_path: Path) -> None:
        xlsx_file = tmp_path / "welcome_vina.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(["Họ và tên", "Số CMND/CCCD", "Ngày tháng năm sinh", "Tên công ty", "Email cty"])
        ws.append([
            "Dương Thị Yến",
            "024194010339",
            dt.date(1994, 6, 21),
            "Công ty TNHH Heng Li New Materials Việt Nam",
            "mailto:dchi87877@gmail.com",
        ])
        wb.save(xlsx_file)
        wb.close()

        headers, recipients = import_recipients_with_headers(xlsx_file)

        assert headers == ("Họ và tên", "Số CMND/CCCD", "Ngày tháng năm sinh", "Tên công ty", "Email cty")
        assert len(recipients) == 1
        rec = recipients[0]
        assert rec.email == "dchi87877@gmail.com"
        assert rec.full_name == "Dương Thị Yến"
        assert rec.contract_number == "024194010339"
        col_map = rec.column_dict()
        assert col_map["Ngày tháng năm sinh"] == "21/06/1994"
        assert col_map["Tên công ty"] == "Công ty TNHH Heng Li New Materials Việt Nam"
