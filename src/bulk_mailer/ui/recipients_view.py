"""Tab 2: Recipient list management (manual entry + Excel/CSV import)."""

from __future__ import annotations

import uuid
from pathlib import Path
from tkinter import Event, filedialog, messagebox, ttk
from typing import TYPE_CHECKING

import customtkinter as ctk

from bulk_mailer.models import Recipient
from bulk_mailer.recipient_io import export_sample_xlsx, import_recipients
from bulk_mailer.ui.theme import (
    COLOR_CARD,
    COLOR_DANGER,
    COLOR_DANGER_HOVER,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_PRIMARY_HOVER,
    COLOR_SUCCESS,
    COLOR_SUCCESS_HOVER,
    FONT_BODY,
    FONT_SMALL,
    FONT_TITLE,
    set_entry_text,
)
from bulk_mailer.validators import validate_email

if TYPE_CHECKING:
    from bulk_mailer.ui.app import BulkMailerApp


class RecipientsView(ctk.CTkFrame):
    """Manage recipients with individual names and contract numbers."""

    def __init__(self, master: ctk.CTkFrame, app: BulkMailerApp) -> None:
        super().__init__(master, fg_color="transparent")
        self._app = app
        self._editing_id: str | None = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self._build_header()
        self._build_toolbar()
        self._build_entry_bar()
        self._build_table()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 6))
        ctk.CTkLabel(header, text="2. Danh sách người nhận & Số hợp đồng", font=FONT_TITLE).pack(
            anchor="w"
        )
        self._stats_label = ctk.CTkLabel(header, text="", font=FONT_BODY, text_color=COLOR_MUTED)
        self._stats_label.pack(anchor="w", pady=(2, 0))

    def _build_toolbar(self) -> None:
        bar = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=10)
        bar.grid(row=1, column=0, sticky="ew", padx=20, pady=6)

        ctk.CTkButton(
            bar,
            text="Import Excel (.xlsx) / CSV",
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._import_file,
        ).pack(side="left", padx=(12, 6), pady=10)

        ctk.CTkButton(
            bar,
            text="Tải file Excel mẫu",
            fg_color=COLOR_SUCCESS,
            hover_color=COLOR_SUCCESS_HOVER,
            command=self._export_sample,
        ).pack(side="left", padx=6, pady=10)

        ctk.CTkButton(
            bar,
            text="Xóa dòng đang chọn",
            fg_color=COLOR_DANGER,
            hover_color=COLOR_DANGER_HOVER,
            command=self._delete_selected,
        ).pack(side="left", padx=6, pady=10)

        ctk.CTkButton(
            bar,
            text="Xóa toàn bộ",
            fg_color="gray45",
            hover_color="gray35",
            command=self._clear_all,
        ).pack(side="right", padx=12, pady=10)

    def _build_entry_bar(self) -> None:
        form = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=10)
        form.grid(row=2, column=0, sticky="ew", padx=20, pady=6)
        form.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkLabel(form, text="Email người nhận *", font=FONT_SMALL).grid(
            row=0, column=0, sticky="w", padx=(12, 6), pady=(8, 2)
        )
        ctk.CTkLabel(form, text="Tên người nhận (thay thế)", font=FONT_SMALL).grid(
            row=0, column=1, sticky="w", padx=6, pady=(8, 2)
        )
        ctk.CTkLabel(form, text="Số hợp đồng (thay thế)", font=FONT_SMALL).grid(
            row=0, column=2, sticky="w", padx=6, pady=(8, 2)
        )

        self._email_entry = ctk.CTkEntry(form, placeholder_text="khachhang@example.com")
        self._email_entry.grid(row=1, column=0, sticky="ew", padx=(12, 6), pady=(0, 10))

        self._name_entry = ctk.CTkEntry(form, placeholder_text="Nguyễn Văn An")
        self._name_entry.grid(row=1, column=1, sticky="ew", padx=6, pady=(0, 10))

        self._contract_entry = ctk.CTkEntry(form, placeholder_text="HD-2026-001")
        self._contract_entry.grid(row=1, column=2, sticky="ew", padx=6, pady=(0, 10))

        self._save_btn = ctk.CTkButton(
            form,
            text="Thêm vào danh sách",
            width=150,
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._add_or_update,
        )
        self._save_btn.grid(row=1, column=3, padx=(6, 6), pady=(0, 10))

        ctk.CTkButton(
            form,
            text="Hủy sửa",
            width=75,
            fg_color="gray45",
            hover_color="gray35",
            command=self._reset_entry,
        ).grid(row=1, column=4, padx=(0, 12), pady=(0, 10))

    def _build_table(self) -> None:
        wrapper = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=12)
        wrapper.grid(row=3, column=0, sticky="nsew", padx=20, pady=(6, 20))
        wrapper.grid_columnconfigure(0, weight=1)
        wrapper.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            wrapper,
            text="Nhấp đúp (double-click) vào một dòng bất kỳ để sửa nhanh Tên người nhận hoặc Số hợp đồng.",
            font=FONT_SMALL,
            text_color=COLOR_MUTED,
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(8, 4))

        table_container = ctk.CTkFrame(wrapper, fg_color="transparent")
        table_container.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        table_container.grid_columnconfigure(0, weight=1)
        table_container.grid_rowconfigure(0, weight=1)

        columns = ("stt", "email", "full_name", "contract_number", "check")
        self._tree = ttk.Treeview(table_container, columns=columns, show="headings", selectmode="extended")
        self._tree.heading("stt", text="#")
        self._tree.heading("email", text="Email người nhận")
        self._tree.heading("full_name", text="Tên người nhận")
        self._tree.heading("contract_number", text="Số hợp đồng")
        self._tree.heading("check", text="Kiểm tra")

        self._tree.column("stt", width=48, anchor="center", stretch=False)
        self._tree.column("email", width=260, anchor="w")
        self._tree.column("full_name", width=210, anchor="w")
        self._tree.column("contract_number", width=160, anchor="w")
        self._tree.column("check", width=170, anchor="w")

        y_scroll = ttk.Scrollbar(table_container, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=y_scroll.set)
        self._tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        self._tree.bind("<Double-1>", self._on_double_click)

    def _add_or_update(self) -> None:
        email = self._email_entry.get().strip()
        full_name = self._name_entry.get().strip()
        contract_number = self._contract_entry.get().strip()

        if not validate_email(email):
            messagebox.showerror("Email không hợp lệ", "Vui lòng nhập địa chỉ email người nhận hợp lệ.")
            return

        if self._editing_id:
            updated_list = [
                Recipient(
                    id=rec.id,
                    email=email,
                    full_name=full_name,
                    contract_number=contract_number,
                    extra_fields=rec.extra_fields,
                )
                if rec.id == self._editing_id
                else rec
                for rec in self._app.recipients
            ]
            self._app.set_recipients(updated_list)
        else:
            new_rec = Recipient(
                id=uuid.uuid4().hex,
                email=email,
                full_name=full_name,
                contract_number=contract_number,
            )
            self._app.set_recipients([*self._app.recipients, new_rec])

        self._reset_entry()
        self.refresh()

    def _on_double_click(self, event: Event) -> None:  # type: ignore[type-arg]
        if self._tree.identify_region(event.x, event.y) != "cell":
            return
        rec_id = self._tree.identify_row(event.y)
        if not rec_id:
            return
        for rec in self._app.recipients:
            if rec.id == rec_id:
                self._editing_id = rec.id
                set_entry_text(self._email_entry, rec.email)
                set_entry_text(self._name_entry, rec.full_name)
                set_entry_text(self._contract_entry, rec.contract_number)
                self._save_btn.configure(text="Cập nhật dòng")
                break

    def _delete_selected(self) -> None:
        selected = set(self._tree.selection())
        if not selected:
            messagebox.showinfo("Chưa chọn dòng", "Hãy chọn ít nhất 1 dòng trong bảng để xóa.")
            return
        remaining = [r for r in self._app.recipients if r.id not in selected]
        self._app.set_recipients(remaining)
        if self._editing_id in selected:
            self._reset_entry()
        self.refresh()

    def _clear_all(self) -> None:
        if not self._app.recipients:
            return
        if not messagebox.askyesno("Xác nhận", "Xóa toàn bộ danh sách người nhận hiện tại?"):
            return
        self._app.set_recipients([])
        self._reset_entry()
        self.refresh()

    def _import_file(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Chọn file Excel (.xlsx) hoặc CSV (.csv)",
            filetypes=[("Excel & CSV", "*.xlsx *.csv"), ("Excel", "*.xlsx"), ("CSV", "*.csv")],
        )
        if not file_path:
            return
        try:
            imported = import_recipients(Path(file_path))
        except Exception as exc:
            messagebox.showerror("Lỗi đọc file", f"Không thể import file:\n{exc}")
            return

        if not imported:
            messagebox.showwarning("File trống", "Không tìm thấy dòng dữ liệu nào trong file.")
            return

        if self._app.recipients:
            replace_all = messagebox.askyesnocancel(
                "Import danh sách",
                f"Đọc được {len(imported)} người nhận.\n\n"
                "- Chọn Yes: Thay thế toàn bộ danh sách hiện tại\n"
                "- Chọn No: Nối thêm vào cuối danh sách hiện tại",
            )
            if replace_all is None:
                return
            combined = imported if replace_all else [*self._app.recipients, *imported]
        else:
            combined = imported

        self._app.set_recipients(combined)
        self.refresh()
        messagebox.showinfo("Import thành công", f"Đã nạp {len(imported)} người nhận.")

    def _export_sample(self) -> None:
        file_path = filedialog.asksaveasfilename(
            title="Lưu file Excel mẫu",
            defaultextension=".xlsx",
            initialfile="mau_danh_sach_hop_dong.xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
        )
        if not file_path:
            return
        try:
            export_sample_xlsx(Path(file_path))
            messagebox.showinfo("Đã lưu file mẫu", f"File mẫu đã được tạo tại:\n{file_path}")
        except OSError as exc:
            messagebox.showerror("Lỗi lưu file", str(exc))

    def _reset_entry(self) -> None:
        self._editing_id = None
        for entry in (self._email_entry, self._name_entry, self._contract_entry):
            set_entry_text(entry, "")
        self._save_btn.configure(text="Thêm vào danh sách")

    def refresh(self) -> None:
        for item in self._tree.get_children():
            self._tree.delete(item)

        valid_count = 0
        invalid_count = 0
        for idx, rec in enumerate(self._app.recipients, start=1):
            issues: list[str] = []
            if not validate_email(rec.email):
                issues.append("Email lỗi")
            if not rec.full_name.strip():
                issues.append("Thiếu tên")
            if not rec.contract_number.strip():
                issues.append("Thiếu số HĐ")

            if issues:
                invalid_count += 1
                status_text = "⚠ " + ", ".join(issues)
            else:
                valid_count += 1
                status_text = "✓ Hợp lệ"

            self._tree.insert(
                "",
                "end",
                iid=rec.id,
                values=(idx, rec.email, rec.full_name, rec.contract_number, status_text),
            )

        total = len(self._app.recipients)
        self._stats_label.configure(
            text=f"Tổng: {total} người nhận | Hợp lệ: {valid_count} | Cần kiểm tra: {invalid_count}"
        )
