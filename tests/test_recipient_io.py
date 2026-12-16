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
            import_recipients(tmp_path / "bad.pdf")

    def test_imports_html_table_xml_and_csv_even_when_named_xlsx(self, tmp_path: Path) -> None:
        html_as_xlsx = tmp_path / "web_export.xlsx"
        html_as_xlsx.write_text(
            "<html><body><table>"
            "<tr><th>Họ và tên</th><th>Số CMND/CCCD</th><th>Ngày tháng năm sinh</th><th>Tên công ty</th><th>Email cty</th></tr>"
            "<tr><td>Dương Thị Yến</td><td>024194010339</td><td>21/06/1994</td><td>Công ty TNHH Heng Li</td><td>dchi87877@gmail.com</td></tr>"
            "</table></body></html>",
            encoding="utf-8",
        )
        headers, recs = import_recipients_with_headers(html_as_xlsx)
        assert headers[0] == "Họ và tên"
        assert len(recs) == 1
        assert recs[0].email == "dchi87877@gmail.com"
        assert recs[0].contract_number == "024194010339"

        xml_as_xlsx = tmp_path / "spreadsheetml.xlsx"
        xml_as_xlsx.write_text(
            '<?xml version="1.0"?><Workbook><Worksheet><Table>'
            "<Row><Cell><Data>Họ và tên</Data></Cell><Cell><Data>Email cty</Data></Cell></Row>"
            "<Row><Cell><Data>Nguyễn Văn Hoành</Data></Cell><Cell><Data>cbhabc24@gmail.com</Data></Cell></Row>"
            "</Table></Worksheet></Workbook>",
            encoding="utf-8",
        )
        _, xml_recs = import_recipients_with_headers(xml_as_xlsx)
        assert len(xml_recs) == 1
        assert xml_recs[0].full_name == "Nguyễn Văn Hoành"

        csv_as_xlsx = tmp_path / "renamed_csv.xlsx"
        csv_as_xlsx.write_text(
            "Họ và tên;Số CMND/CCCD;Email cty\nHồ Thị Tiển;084189001591;lelam07070707@gmail.com\n",
            encoding="utf-8-sig",
        )
        _, csv_recs = import_recipients_with_headers(csv_as_xlsx)
        assert len(csv_recs) == 1
        assert csv_recs[0].email == "lelam07070707@gmail.com"

        lock_file = tmp_path / "~$danhsach.xlsx"
        lock_file.write_bytes(b"lock")
        with pytest.raises(ValueError, match="file tạm"):
            import_recipients_with_headers(lock_file)

    def test_imports_welcome_vina_excel_structure_with_dates_and_mailto(self, tmp_path: Path) -> None:
        xlsx_file = tmp_path / "welcome_vina.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(["Họ và tên", "Số CMND/CCCD", "Ngày tháng năm sinh", "Tên công ty", "Email cty"])
        ws.append([
            "Dương Thị Yến",
            24194010339,
            dt.date(1994, 6, 21),
            "Công ty TNHH Heng Li New Materials Việt Nam",
            "mailto:dchi87877@gmail.com",
        ])
        ws.append([
            "Nguyễn Văn Hoành",
            2099001739,
            dt.date(1999, 5, 15),
            "Công ty TNHH Seojin Việt Nam",
            "cbhabc24@gmail.com",
        ])
        wb.save(xlsx_file)
        wb.close()

        headers, recipients = import_recipients_with_headers(xlsx_file)

        assert headers == ("Họ và tên", "Số CMND/CCCD", "Ngày tháng năm sinh", "Tên công ty", "Email cty")
        assert len(recipients) == 2
        rec = recipients[0]
        assert rec.email == "dchi87877@gmail.com"
        assert rec.full_name == "Dương Thị Yến"
        assert rec.contract_number == "024194010339"
        assert recipients[1].contract_number == "002099001739"
        col_map = rec.column_dict()
        assert col_map["Số CMND/CCCD"] == "024194010339"
        assert col_map["Ngày tháng năm sinh"] == "21/06/1994"
        assert col_map["Tên công ty"] == "Công ty TNHH Heng Li New Materials Việt Nam"
