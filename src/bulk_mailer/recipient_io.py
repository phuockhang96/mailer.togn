"""Excel (.xlsx) and CSV (.csv) import/export for recipients and send reports."""

from __future__ import annotations

import csv
import re
import unicodedata
import uuid
from collections.abc import Sequence
from pathlib import Path

from openpyxl import Workbook, load_workbook

from bulk_mailer.models import Recipient, SendResult
from bulk_mailer.validators import sanitize_csv_cell

EMAIL_HEADER_ALIASES = {"email", "mail", "e_mail", "dia_chi_email", "dia_chi_mail"}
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


def _row_to_recipient(headers: list[str], values: list[str]) -> Recipient | None:
    email = ""
    full_name = ""
    contract_number = ""
    extras: list[tuple[str, str]] = []

    for key, raw_val in zip(headers, values):
        val = (raw_val or "").strip()
        if not key:
            continue
        if key in EMAIL_HEADER_ALIASES and not email:
            email = val
        elif key in NAME_HEADER_ALIASES and not full_name:
            full_name = val
        elif key in CONTRACT_HEADER_ALIASES and not contract_number:
            contract_number = val
        else:
            extras.append((key, val))

    if not email and not full_name and not contract_number:
        return None

    return Recipient(
        id=uuid.uuid4().hex,
        email=email,
        full_name=full_name,
        contract_number=contract_number,
        extra_fields=tuple(extras),
    )


def _rows_to_recipients(headers: list[str], data_rows: Sequence[list[str]]) -> list[Recipient]:
    recipients: list[Recipient] = []
    for row in data_rows:
        padded = row + [""] * max(0, len(headers) - len(row))
        rec = _row_to_recipient(headers, padded)
        if rec is not None:
            recipients.append(rec)
    return recipients


def import_recipients_from_csv(path: Path) -> list[Recipient]:
    """Import recipients from a UTF-8 / UTF-8-BOM CSV file."""
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows:
        return []
    headers = [normalize_header(col) for col in rows[0]]
    return _rows_to_recipients(headers, rows[1:])


def import_recipients_from_xlsx(path: Path) -> list[Recipient]:
    """Import recipients from the active sheet of an Excel (.xlsx) workbook."""
    wb = load_workbook(filename=path, read_only=True, data_only=True)
    try:
        ws = wb.active
        raw_rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()

    if not raw_rows:
        return []
    headers = [normalize_header("" if col is None else str(col)) for col in raw_rows[0]]
    data_rows = [["" if cell is None else str(cell) for cell in row] for row in raw_rows[1:]]
    return _rows_to_recipients(headers, data_rows)


def import_recipients(path: Path) -> list[Recipient]:
    """Import recipients from either .xlsx or .csv based on file extension."""
    suffix = path.suffix.lower()
    if suffix == ".xlsx":
        return import_recipients_from_xlsx(path)
    if suffix == ".csv":
        return import_recipients_from_csv(path)
    raise ValueError(f"Định dạng file không hỗ trợ: {suffix} (chỉ hỗ trợ .xlsx và .csv)")


def export_sample_xlsx(path: Path) -> None:
    """Create a sample Excel template file ready for user data entry."""
    wb = Workbook()
    try:
        ws = wb.active
        ws.title = "DanhSachGuiMail"
        ws.append(["Email", "Tên người nhận", "Số hợp đồng"])
        ws.append(["khachhang1@example.com", "Nguyễn Văn An", "HD-2026-001"])
        ws.append(["khachhang2@example.com", "Trần Thị Bình", "HD-2026-002"])
        ws.append(["khachhang3@example.com", "Lê Minh Châu", "HD-2026-003"])
        wb.save(path)
    finally:
        wb.close()


def export_sample_csv(path: Path) -> None:
    """Create a sample UTF-8-BOM CSV template file (opens cleanly in Windows Excel)."""
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Email", "Tên người nhận", "Số hợp đồng"])
        writer.writerow(["khachhang1@example.com", "Nguyễn Văn An", "HD-2026-001"])
        writer.writerow(["khachhang2@example.com", "Trần Thị Bình", "HD-2026-002"])


def _report_rows(results: Sequence[SendResult]) -> list[list[str]]:
    status_labels = {
        "sent": "Thành công",
        "failed": "Thất bại",
        "cancelled": "Đã hủy",
        "pending": "Chờ gửi",
    }
    rows = [["Email người nhận", "Tên người nhận", "Số hợp đồng", "Tài khoản gửi", "Trạng thái", "Chi tiết lỗi"]]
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
