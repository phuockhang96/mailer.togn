"""Excel (.xlsx/.xls), HTML/XML spreadsheet, and CSV import/export for recipients and reports."""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
import unicodedata
import uuid
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Sequence
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import xlrd
from openpyxl import Workbook, load_workbook

from bulk_mailer.models import DEFAULT_EXCEL_COLUMNS, Recipient, SendResult
from bulk_mailer.validators import sanitize_csv_cell

ZIP_MAGIC = b"PK\x03\x04"
OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

EMAIL_HEADER_ALIASES = {
    "email",
    "mail",
    "e_mail",
    "email_cty",
    "email_cong_ty",
    "mail_cty",
    "mail_cong_ty",
    "company_email",
    "dia_chi_email",
    "dia_chi_mail",
    "email_nhan",
    "email_nguoi_nhan",
}
NAME_HEADER_ALIASES = {
    "ten",
    "ho_ten",
    "ho_va_ten",
    "ten_nguoi_nhan",
    "nguoi_nhan",
    "khach_hang",
    "ten_khach_hang",
    "name",
    "full_name",
    "recipient_name",
}
CONTRACT_HEADER_ALIASES = {
    "so_hop_dong",
    "hop_dong",
    "ma_hop_dong",
    "so_hd",
    "ma_hd",
    "so_cmnd_cccd",
    "cmnd_cccd",
    "so_cccd",
    "so_cmnd",
    "cccd",
    "cmnd",
    "contract",
    "contract_number",
    "contract_no",
    "contract_id",
}
CCCD_HEADER_ALIASES = {"so_cmnd_cccd", "cmnd_cccd", "so_cccd", "cccd"}


class _HtmlTableParser(HTMLParser):
    """Extract rows from HTML <table> files commonly exported with .xls/.xlsx extension."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._current_row: list[str] | None = None
        self._current_cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower == "tr":
            self._current_row = []
        elif lower in ("td", "th") and self._current_row is not None:
            self._current_cell = []
        elif lower == "br" and self._current_cell is not None:
            self._current_cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in ("td", "th") and self._current_cell is not None and self._current_row is not None:
            self._current_row.append("".join(self._current_cell).strip())
            self._current_cell = None
        elif lower == "tr" and self._current_row is not None:
            if any(cell for cell in self._current_row):
                self.rows.append(self._current_row)
            self._current_row = None

    def handle_data(self, data: str) -> None:
        if self._current_cell is not None:
            self._current_cell.append(data)


def normalize_header(header: str) -> str:
    """Convert Vietnamese or English column names to ASCII snake_case keys."""
    replaced = header.strip().replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFKD", replaced)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", ascii_only.lower()).strip("_")
    return cleaned


def _format_cell_value(cell: Any) -> str:
    """Convert Excel/CSV cell values cleanly, preserving dates as dd/mm/YYYY and stripping mailto:."""
    if cell is None:
        return ""
    if isinstance(cell, (dt.datetime, dt.date)):
        return cell.strftime("%d/%m/%Y")
    if isinstance(cell, float) and cell.is_integer():
        return str(int(cell))
    text = str(cell).strip()
    if text.lower().startswith("mailto:"):
        return text[7:].strip()
    return text


def _row_to_recipient(raw_headers: list[str], values: list[str]) -> Recipient | None:
    email = ""
    full_name = ""
    contract_number = ""
    extras: list[tuple[str, str]] = []
    columns: list[tuple[str, str]] = []

    for orig_header, raw_val in zip(raw_headers, values):
        clean_header = orig_header.strip()
        key = normalize_header(clean_header)
        val = (raw_val or "").strip()
        if not key:
            continue
        if key in CCCD_HEADER_ALIASES and val.isdigit() and 10 <= len(val) <= 11:
            val = val.zfill(12)
        columns.append((clean_header, val))

        if key in EMAIL_HEADER_ALIASES and not email:
            email = val[7:].strip() if val.lower().startswith("mailto:") else val
        elif key in NAME_HEADER_ALIASES and not full_name:
            full_name = val
        elif key in CONTRACT_HEADER_ALIASES and not contract_number:
            contract_number = val
        else:
            extras.append((key, val))

    if not any(v for _, v in columns):
        return None

    return Recipient(
        id=uuid.uuid4().hex,
        email=email,
        full_name=full_name,
        contract_number=contract_number,
        extra_fields=tuple(extras),
        columns=tuple(columns),
    )


def _rows_to_recipients(raw_headers: list[str], data_rows: Sequence[list[str]]) -> list[Recipient]:
    recipients: list[Recipient] = []
    for row in data_rows:
        padded = row + [""] * max(0, len(raw_headers) - len(row))
        rec = _row_to_recipient(raw_headers, padded)
        if rec is not None:
            recipients.append(rec)
    return recipients


def _finalize_table_rows(rows: list[list[str]]) -> tuple[tuple[str, ...], list[Recipient]]:
    non_empty = [r for r in rows if any(cell.strip() for cell in r)]
    if not non_empty:
        return (), []
    raw_headers = [col.strip() for col in non_empty[0]]
    clean_headers = tuple(h for h in raw_headers if h)
    return clean_headers, _rows_to_recipients(raw_headers, non_empty[1:])


def _decode_text_bytes(raw_bytes: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "utf-8", "cp1258", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw_bytes.decode("utf-8", errors="replace")


def _import_xlsx_with_headers(path: Path) -> tuple[tuple[str, ...], list[Recipient]]:
    wb = load_workbook(filename=path, read_only=True, data_only=True)
    try:
        ws = wb.active
        raw_rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not raw_rows:
        return (), []
    rows = [[_format_cell_value(cell) for cell in row] for row in raw_rows]
    return _finalize_table_rows(rows)


def _format_xls_cell(cell: xlrd.sheet.Cell, datemode: int) -> str:
    if cell.ctype == xlrd.XL_CELL_EMPTY:
        return ""
    if cell.ctype == xlrd.XL_CELL_DATE:
        try:
            date_tuple = xlrd.xldate_as_tuple(cell.value, datemode)
            return dt.date(date_tuple[0], date_tuple[1], date_tuple[2]).strftime("%d/%m/%Y")
        except Exception:
            return _format_cell_value(cell.value)
    return _format_cell_value(cell.value)


def _import_xls_with_headers(path: Path) -> tuple[tuple[str, ...], list[Recipient]]:
    try:
        book = xlrd.open_workbook(filename=str(path))
    except xlrd.XLRDError as exc:
        if "encrypt" in str(exc).lower():
            raise ValueError(
                "File Excel này đang đặt mật khẩu bảo vệ hoặc mã hóa nội bộ.\n"
                "Hãy mở file trong Excel → File → Save As → chọn Excel Workbook (*.xlsx) "
                "(không đặt mật khẩu) rồi nạp lại."
            ) from exc
        raise ValueError(f"Không thể đọc file Excel định dạng .xls: {exc}") from exc

    try:
        sheet = book.sheet_by_index(0)
        rows = [
            [_format_xls_cell(sheet.cell(r, c), book.datemode) for c in range(sheet.ncols)]
            for r in range(sheet.nrows)
        ]
    finally:
        book.release_resources()

    return _finalize_table_rows(rows)


def _import_html_table(text: str) -> tuple[tuple[str, ...], list[Recipient]]:
    parser = _HtmlTableParser()
    parser.feed(text)
    parser.close()
    return _finalize_table_rows(parser.rows)


def _import_spreadsheetml_xml(text: str) -> tuple[tuple[str, ...], list[Recipient]]:
    root = ET.fromstring(text)
    rows: list[list[str]] = []
    for elem in root.iter():
        if elem.tag.lower().endswith("row"):
            row_vals: list[str] = []
            for cell in elem:
                if cell.tag.lower().endswith("cell"):
                    data_text = "".join(
                        d.text or "" for d in cell.iter() if d.tag.lower().endswith("data")
                    ).strip()
                    row_vals.append(_format_cell_value(data_text))
            if any(row_vals):
                rows.append(row_vals)
    return _finalize_table_rows(rows)


def _import_csv_text(text: str) -> tuple[tuple[str, ...], list[Recipient]]:
    sample = text[:4096]
    delimiter = ","
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        if "\t" in sample.splitlines()[0] if sample.splitlines() else False:
            delimiter = "\t"
        elif ";" in (sample.splitlines()[0] if sample.splitlines() else ""):
            delimiter = ";"

    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    return _finalize_table_rows(rows)


def _import_csv_with_headers(path: Path) -> tuple[tuple[str, ...], list[Recipient]]:
    return _import_csv_text(_decode_text_bytes(path.read_bytes()))


def import_recipients_with_headers(path: Path) -> tuple[tuple[str, ...], list[Recipient]]:
    """Smartly import recipients by inspecting actual file bytes (.xlsx, .xls, HTML, XML, CSV)."""
    if path.name.startswith("~$"):
        raise ValueError(
            f"'{path.name}' là file tạm đang mở của Excel.\n"
            "Hãy chọn file Excel chính (không có ký tự ~$ ở đầu tên)."
        )

    suffix = path.suffix.lower()
    if suffix not in (".xlsx", ".xlsm", ".xls", ".csv", ".txt"):
        raise ValueError(
            f"Định dạng file không hỗ trợ: {suffix} (hỗ trợ .xlsx, .xls, .csv)"
        )

    raw_bytes = path.read_bytes()
    if not raw_bytes:
        return (), []

    # 1. Real Office Open XML (.xlsx / .xlsm) is a ZIP archive
    if raw_bytes.startswith(ZIP_MAGIC) or zipfile.is_zipfile(path):
        return _import_xlsx_with_headers(path)

    # 2. Legacy Excel (.xls) or encrypted OLE2 compound file
    if raw_bytes.startswith(OLE2_MAGIC):
        return _import_xls_with_headers(path)

    # 3. Text-based exports misnamed as .xls/.xlsx (HTML table, SpreadsheetML XML, CSV/TSV)
    text = _decode_text_bytes(raw_bytes)
    head = text.lstrip()[:512].lower()

    if head.startswith("<?xml") or "<workbook" in head:
        try:
            return _import_spreadsheetml_xml(text)
        except ET.ParseError:
            pass

    if "<table" in head or "<html" in head or "<!doctype html" in head:
        return _import_html_table(text)

    if suffix in (".csv", ".txt") or any(sep in head for sep in (",", ";", "\t")):
        return _import_csv_text(text)

    raise ValueError(
        "File không đúng chuẩn Excel (.xlsx/.xls) hoặc bị hỏng.\n"
        "Hãy mở file này trong Microsoft Excel → File → Save As → chọn Excel Workbook (*.xlsx) rồi nạp lại."
    )


def import_recipients_from_csv(path: Path) -> list[Recipient]:
    """Import recipients from a UTF-8 / UTF-8-BOM CSV file."""
    _, recipients = _import_csv_with_headers(path)
    return recipients


def import_recipients_from_xlsx(path: Path) -> list[Recipient]:
    """Import recipients from the active sheet of an Excel (.xlsx) workbook."""
    _, recipients = _import_xlsx_with_headers(path)
    return recipients


def import_recipients(path: Path) -> list[Recipient]:
    """Import recipients from .xlsx, .xls, HTML/XML Excel export, or .csv."""
    _, recipients = import_recipients_with_headers(path)
    return recipients


def export_sample_xlsx(path: Path) -> None:
    """Create a sample Excel template matching the 5-column Welcome Vina structure."""
    wb = Workbook()
    try:
        ws = wb.active
        ws.title = "Trang tính1"
        ws.append(list(DEFAULT_EXCEL_COLUMNS))
        sample_rows = [
            [
                "Nguyễn Văn An",
                "024194010339",
                "21/06/1994",
                "Công ty TNHH Sản xuất Minh Long Việt Nam",
                "hr@example.com",
            ],
            [
                "Trần Thị Bình",
                "002099001739",
                "15/05/1999",
                "Công ty Cổ phần Thương mại Vĩnh Thịnh",
                "contact@example.com",
            ],
        ]
        for row in sample_rows:
            ws.append(row)
        for row_cells in ws.iter_rows(min_row=1, max_row=len(sample_rows) + 1, min_col=1, max_col=5):
            for cell in row_cells:
                cell.number_format = "@"
        wb.save(path)
    finally:
        wb.close()


def export_sample_csv(path: Path) -> None:
    """Create a sample UTF-8-BOM CSV template file (opens cleanly in Windows Excel)."""
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(list(DEFAULT_EXCEL_COLUMNS))
        writer.writerow(
            [
                "Nguyễn Văn An",
                "024194010339",
                "21/06/1994",
                "Công ty TNHH Sản xuất Minh Long Việt Nam",
                "hr@example.com",
            ]
        )
        writer.writerow(
            [
                "Trần Thị Bình",
                "002099001739",
                "15/05/1999",
                "Công ty Cổ phần Thương mại Vĩnh Thịnh",
                "contact@example.com",
            ]
        )


def _report_rows(results: Sequence[SendResult]) -> list[list[str]]:
    status_labels = {
        "sent": "Đã gửi đi",
        "bounced": "Bị trả lại (Bounce)",
        "failed": "Thất bại",
        "cancelled": "Đã hủy",
        "pending": "Chờ gửi",
    }
    rows = [
        [
            "Email nhận",
            "Họ và tên",
            "Số CMND/CCCD / HĐ",
            "Tài khoản gửi",
            "Trạng thái",
            "Chi tiết lỗi",
        ]
    ]
    for res in results:
        rows.append(
            [
                sanitize_csv_cell(res.recipient_email),
                sanitize_csv_cell(res.recipient_name),
                sanitize_csv_cell(res.contract_number),
                sanitize_csv_cell(res.sender_email),
                status_labels.get(res.status, res.status),
                sanitize_csv_cell(res.error_message),
            ]
        )
    return rows


def export_report_csv(path: Path, results: Sequence[SendResult]) -> None:
    """Export send results to a UTF-8-BOM CSV report."""
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerows(_report_rows(results))


def export_report_xlsx(path: Path, results: Sequence[SendResult]) -> None:
    """Export send results to an Excel (.xlsx) report."""
    wb = Workbook()
    try:
        ws = wb.active
        ws.title = "BaoCaoGuiMail"
        for row in _report_rows(results):
            ws.append(row)
        wb.save(path)
    finally:
        wb.close()
