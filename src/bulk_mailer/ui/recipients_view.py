"""Tab 2: Dynamic Excel/CSV recipient list & inline editor (Liquid Glass)."""

from __future__ import annotations

import uuid
from pathlib import Path
from tkinter import Event, filedialog, messagebox, ttk
from typing import TYPE_CHECKING

import customtkinter as ctk

from bulk_mailer.models import DEFAULT_EXCEL_COLUMNS, Recipient
from bulk_mailer.recipient_io import export_sample_xlsx, import_recipients_with_headers
from bulk_mailer.template_engine import render_email_for_recipient
from bulk_mailer.ui.theme import (
    COLOR_DANGER,
    COLOR_DANGER_HOVER,
    COLOR_MUTED,
    COLOR_NEUTRAL_BTN,
    COLOR_NEUTRAL_BTN_HOVER,
    COLOR_NEUTRAL_BTN_TEXT,
    COLOR_PRIMARY,
    COLOR_PRIMARY_HOVER,
    COLOR_SUCCESS,
    COLOR_SUCCESS_HOVER,
    COLOR_TEXT,
    FONT_BODY,
    FONT_SMALL,
    FONT_TITLE,
    RADIUS_BUTTON,
    glass_card,
    glass_entry,
    set_entry_text,
)
from bulk_mailer.validators import validate_email

if TYPE_CHECKING:
    from bulk_mailer.ui.app import BulkMailerApp


class RecipientsView(ctk.CTkFrame):
    """Import any Excel/CSV table and auto-bind columns to email placeholders."""

    def __init__(self, master: ctk.CTkFrame, app: BulkMailerApp) -> None:
        super().__init__(master, fg_color="transparent")
        self._app = app
        self._editing_id: str | None = None
        self._table_columns: tuple[str, ...] = DEFAULT_EXCEL_COLUMNS

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self._build_header()
        self._build_toolbar()
        self._build_entry_bar()
        self._build_table()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=22, pady=(18, 6))
        ctk.CTkLabel(
            header, text="2. Dữ liệu Excel & Danh sách gửi", font=FONT_TITLE, text_color=COLOR_TEXT
        ).pack(anchor="w")
        self._stats_label = ctk.CTkLabel(header, text="", font=FONT_BODY, text_color=COLOR_MUTED)
        self._stats_label.pack(anchor="w", pady=(3, 0))

    def _build_toolbar(self) -> None:
        bar = glass_card(self)
        bar.grid(row=1, column=0, sticky="ew", padx=22, pady=6)

        ctk.CTkButton(
            bar,
            text="Nạp file Excel (.xlsx) / CSV",
            height=36,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._import_file,
        ).pack(side="left", padx=(14, 8), pady=12)

        ctk.CTkButton(
            bar,
            text="Tải file Excel mẫu (5 cột)",
            height=36,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_SUCCESS,
            hover_color=COLOR_SUCCESS_HOVER,
            command=self._export_sample,
        ).pack(side="left", padx=6, pady=12)

        ctk.CTkButton(
            bar,
            text="Xóa dòng chọn",
            height=36,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_DANGER,
            hover_color=COLOR_DANGER_HOVER,
            command=self._delete_selected,
        ).pack(side="left", padx=6, pady=12)

        ctk.CTkButton(
            bar,
            text="Xóa tất cả",
            height=36,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=self._clear_all,
        ).pack(side="right", padx=14, pady=12)

    def _build_entry_bar(self) -> None:
        form = glass_card(self)
        form.grid(row=2, column=0, sticky="ew", padx=22, pady=6)
        form.grid_columnconfigure((0, 1, 2, 3, 4), weight=1)

        labels = [
            ("Họ và tên", "Nguyễn Văn An"),
            ("Số CMND/CCCD", "024194010339"),
            ("Ngày tháng năm sinh", "21/06/1994"),
            ("Tên công ty", "Công ty TNHH ABC"),
            ("Email cty *", "hr@company.vn"),
        ]
        entries: list[ctk.CTkEntry] = []
        for idx, (label, placeholder) in enumerate(labels):
            ctk.CTkLabel(form, text=label, font=FONT_SMALL, text_color=COLOR_MUTED).grid(
                row=0, column=idx, sticky="w", padx=(14 if idx == 0 else 6, 6), pady=(10, 2)
            )
            entry = glass_entry(form, placeholder_text=placeholder)
            entry.grid(row=1, column=idx, sticky="ew", padx=(14 if idx == 0 else 6, 6), pady=(0, 12))
            entries.append(entry)

        (
            self._name_entry,
            self._id_entry,
            self._dob_entry,
            self._company_entry,
            self._email_entry,
        ) = entries

        btn_box = ctk.CTkFrame(form, fg_color="transparent")
        btn_box.grid(row=1, column=5, padx=(6, 14), pady=(0, 12))
        self._save_btn = ctk.CTkButton(
            btn_box,
            text="Thêm dòng",
            width=105,
            height=34,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._add_or_update,
        )
        self._save_btn.pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btn_box,
            text="Hủy",
            width=56,
            height=34,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=self._reset_entry,
        ).pack(side="left")

    def _build_table(self) -> None:
        wrapper = glass_card(self)
        wrapper.grid(row=3, column=0, sticky="nsew", padx=22, pady=(6, 22))
        wrapper.grid_columnconfigure(0, weight=1)
        wrapper.grid_rowconfigure(1, weight=1)

        self._table_hint = ctk.CTkLabel(
            wrapper,
            text="Chỉ cần nạp file Excel — app tự khớp toàn bộ cột [Họ và tên], [Số CMND/CCCD], [Ngày tháng năm sinh], [Tên công ty] với nội dung mẫu. Nhấp đúp dòng để sửa.",
            font=FONT_SMALL,
            text_color=COLOR_MUTED,
        )
        self._table_hint.grid(row=0, column=0, sticky="w", padx=14, pady=(10, 4))

        self._table_container = ctk.CTkFrame(wrapper, fg_color="transparent")
        self._table_container.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 12))
        self._table_container.grid_columnconfigure(0, weight=1)
        self._table_container.grid_rowconfigure(0, weight=1)

        self._tree: ttk.Treeview | None = None
        self._rebuild_treeview(DEFAULT_EXCEL_COLUMNS)

    def _rebuild_treeview(self, excel_cols: tuple[str, ...]) -> None:
        for child in self._table_container.winfo_children():
            child.destroy()

        self._table_columns = excel_cols or DEFAULT_EXCEL_COLUMNS
        col_ids = ["stt", *[f"col_{i}" for i in range(len(self._table_columns))], "check"]

        tree = ttk.Treeview(
            self._table_container,
            columns=col_ids,
            show="headings",
            selectmode="extended",
            style="Glass.Treeview",
        )
        tree.heading("stt", text="#")
        tree.column("stt", width=44, anchor="center", stretch=False)

        for idx, col_name in enumerate(self._table_columns):
            cid = f"col_{idx}"
            tree.heading(cid, text=col_name)
            width = 230 if "công ty" in col_name.lower() or "email" in col_name.lower() else 145
            tree.column(cid, width=width, anchor="w")

        tree.heading("check", text="Khớp mẫu")
        tree.column("check", width=155, anchor="w")

        y_scroll = ttk.Scrollbar(self._table_container, orient="vertical", command=tree.yview)
        x_scroll = ttk.Scrollbar(self._table_container, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=y_scroll.set, xscrollcommand=x_scroll.set)

        tree.grid(row=0, column=0, sticky="nsew")
        y_scroll.grid(row=0, column=1, sticky="ns")
        x_scroll.grid(row=1, column=0, sticky="ew")
        tree.bind("<Double-1>", self._on_double_click)
        self._tree = tree

    def _add_or_update(self) -> None:
        full_name = self._name_entry.get().strip()
        id_number = self._id_entry.get().strip()
        dob = self._dob_entry.get().strip()
        company = self._company_entry.get().strip()
        email = self._email_entry.get().strip()

        if not validate_email(email):
            messagebox.showerror("Email không hợp lệ", "Vui lòng nhập địa chỉ Email cty hợp lệ.")
            return

        new_cols = (
            ("Họ và tên", full_name),
            ("Số CMND/CCCD", id_number),
            ("Ngày tháng năm sinh", dob),
            ("Tên công ty", company),
            ("Email cty", email),
        )

        if self._editing_id:
            updated_list = []
            for rec in self._app.recipients:
                if rec.id == self._editing_id:
                    merged = dict(rec.columns)
                    for k, v in new_cols:
                        merged[k] = v
                    updated_list.append(
                        Recipient(
                            id=rec.id,
                            email=email,
                            full_name=full_name,
                            contract_number=id_number,
                            extra_fields=rec.extra_fields,
                            columns=tuple(merged.items()),
                        )
                    )
                else:
                    updated_list.append(rec)
            self._app.set_recipients(updated_list)
        else:
            new_rec = Recipient(
                id=uuid.uuid4().hex,
                email=email,
                full_name=full_name,
                contract_number=id_number,
                columns=new_cols,
            )
            self._app.set_recipients([*self._app.recipients, new_rec])

        self._reset_entry()
        self.refresh()

    def _on_double_click(self, event: Event) -> None:  # type: ignore[type-arg]
        if self._tree is None or self._tree.identify_region(event.x, event.y) != "cell":
            return
        rec_id = self._tree.identify_row(event.y)
        if not rec_id:
            return
        for rec in self._app.recipients:
            if rec.id == rec_id:
                self._editing_id = rec.id
                col_map = rec.column_dict()
                set_entry_text(self._name_entry, col_map.get("Họ và tên", rec.full_name))
                set_entry_text(self._id_entry, col_map.get("Số CMND/CCCD", rec.contract_number))
                set_entry_text(self._dob_entry, col_map.get("Ngày tháng năm sinh", ""))
                set_entry_text(self._company_entry, col_map.get("Tên công ty", ""))
                set_entry_text(self._email_entry, rec.email)
                self._save_btn.configure(text="Cập nhật")
                break

    def _delete_selected(self) -> None:
        if self._tree is None:
            return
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
        self._app.set_recipients([], columns=DEFAULT_EXCEL_COLUMNS)
        self._reset_entry()
        self.refresh()

    def _import_file(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Chọn file Excel (.xlsx, .xls) hoặc CSV (.csv)",
            filetypes=[
                ("Excel & CSV", "*.xlsx *.xls *.xlsm *.csv"),
                ("Excel", "*.xlsx *.xls *.xlsm"),
                ("CSV", "*.csv"),
            ],
        )
        if not file_path:
            return
        try:
            headers, imported = import_recipients_with_headers(Path(file_path))
        except Exception as exc:
            messagebox.showerror("Lỗi đọc file", f"Không thể nạp file:\n{exc}")
            return

        if not imported:
            messagebox.showwarning("File trống", "Không tìm thấy dòng dữ liệu nào trong file.")
            return

        if self._app.recipients:
            replace_all = messagebox.askyesnocancel(
                "Nạp danh sách từ Excel",
                f"Đọc được {len(imported)} dòng ({len(headers)} cột).\n\n"
                "- Chọn Yes: Thay thế toàn bộ danh sách hiện tại\n"
                "- Chọn No: Nối thêm vào cuối danh sách hiện tại",
            )
            if replace_all is None:
                return
            combined = imported if replace_all else [*self._app.recipients, *imported]
            new_cols = headers if replace_all else self._app.excel_columns
        else:
            combined = imported
            new_cols = headers

        self._app.set_recipients(combined, columns=new_cols or DEFAULT_EXCEL_COLUMNS)
        self.refresh()
        cols_preview = ", ".join(f"[{h}]" for h in new_cols)
        messagebox.showinfo(
            "Nạp Excel thành công",
            f"Đã nạp {len(imported)} người nhận.\n"
            f"Các biến cột sẵn sàng tự động điền:\n{cols_preview}",
        )

    def _export_sample(self) -> None:
        file_path = filedialog.asksaveasfilename(
            title="Lưu file Excel mẫu",
            defaultextension=".xlsx",
            initialfile="mau_danh_sach_welcome_vina.xlsx",
            filetypes=[("Excel Workbook", "*.xlsx")],
        )
        if not file_path:
            return
        try:
            export_sample_xlsx(Path(file_path))
            messagebox.showinfo("Đã lưu file mẫu", f"File mẫu 5 cột đã được tạo tại:\n{file_path}")
        except OSError as exc:
            messagebox.showerror("Lỗi lưu file", str(exc))

    def _reset_entry(self) -> None:
        self._editing_id = None
        for entry in (
            self._name_entry,
            self._id_entry,
            self._dob_entry,
            self._company_entry,
            self._email_entry,
        ):
            set_entry_text(entry, "")
        self._save_btn.configure(text="Thêm dòng")

    def refresh(self) -> None:
        target_cols = self._app.excel_columns or DEFAULT_EXCEL_COLUMNS
        if self._tree is None or target_cols != self._table_columns:
            self._rebuild_treeview(target_cols)

        assert self._tree is not None
        for item in self._tree.get_children():
            self._tree.delete(item)

        tpl = self._app.app_state.template
        cfg = self._app.app_state.placeholder_config
        valid_count = 0
        invalid_count = 0

        for idx, rec in enumerate(self._app.recipients, start=1):
            col_map = rec.column_dict()
            row_values: list[object] = [idx]
            for col_name in self._table_columns:
                if col_name in col_map:
                    row_values.append(col_map[col_name])
                elif col_name == "Họ và tên":
                    row_values.append(rec.full_name)
                elif col_name == "Số CMND/CCCD":
                    row_values.append(rec.contract_number)
                elif col_name == "Email cty":
                    row_values.append(rec.email)
                else:
                    row_values.append("")

            status_text = "✓ Sẵn sàng gửi"
            if not validate_email(rec.email):
                status_text = "⚠ Email không hợp lệ"
                invalid_count += 1
            else:
                try:
                    render_email_for_recipient(tpl, rec, cfg)
                    valid_count += 1
                except ValueError as exc:
                    status_text = f"⚠ {exc}"
                    invalid_count += 1

            row_values.append(status_text)
            self._tree.insert("", "end", iid=rec.id, values=tuple(row_values))

        total = len(self._app.recipients)
        self._stats_label.configure(
            text=f"Tổng: {total} dòng Excel  •  Sẵn sàng: {valid_count}  •  Cần kiểm tra: {invalid_count}"
        )
