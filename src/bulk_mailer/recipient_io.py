"""Excel (.xlsx) and CSV (.csv) import/export for dynamic-column recipients and send reports."""

from __future__ import annotations

import csv
import datetime as dt
import re
import unicodedata
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook

from bulk_mailer.models import DEFAULT_EXCEL_COLUMNS, Recipient, SendResult
from bulk_mailer.validators import sanitize_csv_cell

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


def import_recipients_with_headers(path: Path) -> tuple[tuple[str, ...], list[Recipient]]:
    """Import recipients and preserve original Excel/CSV column headers."""
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        return _import_xlsx_with_headers(path)
    if suffix == ".csv":
        return _import_csv_with_headers(path)
    raise ValueError(f"Định dạng file không hỗ trợ: {suffix} (chỉ hỗ trợ .xlsx và .csv)")


def _import_csv_with_headers(path: Path) -> tuple[tuple[str, ...], list[Recipient]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        return (), []
    raw_headers = [col.strip() for col in rows[0]]
    clean_headers = tuple(h for h in raw_headers if h)
    return clean_headers, _rows_to_recipients(raw_headers, rows[1:])


def _import_xlsx_with_headers(path: Path) -> tuple[tuple[str, ...], list[Recipient]]:
    wb = load_workbook(filename=path, read_only=True, data_only=True)
    try:
        ws = wb.active
        raw_rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not raw_rows:
        return (), []
    raw_headers = [_format_cell_value(col) for col in raw_rows[0]]
    clean_headers = tuple(h for h in raw_headers if h)
    data_rows = [[_format_cell_value(cell) for cell in row] for row in raw_rows[1:]]
    return clean_headers, _rows_to_recipients(raw_headers, data_rows)


def import_recipients_from_csv(path: Path) -> list[Recipient]:
    """Import recipients from a UTF-8 / UTF-8-BOM CSV file."""
    _, recipients = _import_csv_with_headers(path)
    return recipients


def import_recipients_from_xlsx(path: Path) -> list[Recipient]:
    """Import recipients from the active sheet of an Excel (.xlsx) workbook."""
    _, recipients = _import_xlsx_with_headers(path)
    return recipients


def import_recipients(path: Path) -> list[Recipient]:
    """Import recipients from either .xlsx or .csv based on file extension."""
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
        # Format every cell as text '@' so leading zeros in CCCD stay intact in Excel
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
        "sent": "Thành công",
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
