"""Tab 3: Dynamic Excel-bound email composer & live per-recipient preview (Liquid Glass)."""

from __future__ import annotations

import logging
import tempfile
import webbrowser
from pathlib import Path
from tkinter import messagebox
from typing import TYPE_CHECKING

import customtkinter as ctk

from bulk_mailer.models import (
    DEFAULT_EXCEL_COLUMNS,
    WELCOME_VINA_BODY,
    WELCOME_VINA_SUBJECT,
    EmailTemplate,
    PlaceholderConfig,
    Recipient,
)
from bulk_mailer.template_engine import (
    detect_placeholders,
    render_email_for_recipient,
    sanitize_html_for_preview,
)
from bulk_mailer.ui.theme import (
    COLOR_CHIP_BG,
    COLOR_CHIP_BORDER,
    COLOR_CHIP_HOVER,
    COLOR_CHIP_TEXT,
    COLOR_DANGER,
    COLOR_INPUT_BG,
    COLOR_INPUT_BORDER,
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
    FONT_CHIP,
    FONT_MONO,
    FONT_SECTION,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    RADIUS_BUTTON,
    RADIUS_INPUT,
    RADIUS_PILL,
    glass_card,
    glass_entry,
    glass_subcard,
    set_entry_text,
)

if TYPE_CHECKING:
    from bulk_mailer.ui.app import BulkMailerApp

logger = logging.getLogger(__name__)

SAMPLE_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="vi">
<body style="font-family: 'Segoe UI', Arial, sans-serif; color: #1f2937; line-height: 1.65;">
  <div style="max-width: 660px; margin: 0 auto; border: 1px solid #dbeafe; border-radius: 12px; padding: 26px; background: #ffffff;">
    <h2 style="color: #0a84ff; margin-top: 0;">Đề nghị phối hợp xác minh nhân sự</h2>
    <p><strong>Kính gửi: [Tên công ty]</strong></p>
    <p>Lời đầu tiên, Phòng Giải Pháp – Công ty TNHH Mua Bán Nợ Welcome Vina (WELCOME VINA DTC) xin gửi tới Quý Công ty lời chúc sức khỏe và lời chào trân trọng.</p>
    <p>Hiện nay, WELCOME VINA DTC là đơn vị nhận chuyển nhượng khoản vay của <strong>ÔNG/BÀ [Họ và tên]</strong> (Số CMND/CCCD: <strong>[Số CMND/CCCD]</strong>, sinh ngày: <strong>[Ngày tháng năm sinh]</strong>).</p>
    <p>Kính nhờ Quý Công ty xác minh tình trạng công tác hiện tại và chuyển thông báo này tới <strong>ÔNG/BÀ [Họ và tên]</strong>.</p>
    <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 20px 0;">
    <p style="font-size: 13px; color: #4b5563;"><strong>CÔNG TY TNHH MUA BÁN NỢ WELCOME VINA</strong><br>Người liên hệ: Ông Huy – Trưởng nhóm Giải pháp (SĐT: 0395.235.532)</p>
  </div>
</body>
</html>"""


class ComposerView(ctk.CTkFrame):
    """Compose email content with dynamic [Excel Column] chips and live per-row preview."""

    def __init__(self, master: ctk.CTkFrame, app: BulkMailerApp) -> None:
        super().__init__(master, fg_color="transparent")
        self._app = app
        self._preview_index = 0
        self._debounce_job: str | None = None
        self._preview_temp_files: list[Path] = []
        self._rendered_chip_columns: tuple[str, ...] = ()

        self.grid_columnconfigure(0, weight=6)
        self.grid_columnconfigure(1, weight=5)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self._build_editor_panel()
        self._build_preview_panel()
        self._load_from_state()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=22, pady=(18, 6))
        ctk.CTkLabel(
            header, text="3. Soạn mẫu email & Khớp cột Excel tự động", font=FONT_TITLE, text_color=COLOR_TEXT
        ).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text="Đặt tên cột Excel trong dấu ngoặc vuông [Tên cột] — app tự điền đúng dữ liệu từng dòng khi gửi.",
            font=FONT_BODY,
            text_color=COLOR_MUTED,
        ).pack(anchor="w", pady=(3, 0))

    def _build_editor_panel(self) -> None:
        panel = glass_card(self, scrollable=True)
        panel.grid(row=1, column=0, sticky="nsew", padx=(22, 10), pady=(4, 22))
        panel.grid_columnconfigure(0, weight=1)

        self._build_subject_section(panel)
        self._build_column_chips_section(panel)
        self._build_body_section(panel)
        self._build_options_section(panel)

        ctk.CTkButton(
            panel,
            text="Lưu mẫu nội dung",
            height=38,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_SUCCESS,
            hover_color=COLOR_SUCCESS_HOVER,
            command=self._save_explicit,
        ).grid(row=7, column=0, sticky="ew", padx=14, pady=(4, 14))

    def _build_subject_section(self, panel: ctk.CTkBaseClass) -> None:
        subj_head = ctk.CTkFrame(panel, fg_color="transparent")
        subj_head.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 4))
        ctk.CTkLabel(
            subj_head, text="Tiêu đề email (Subject):", font=FONT_SUBTITLE, text_color=COLOR_TEXT
        ).pack(side="left")

        ctk.CTkButton(
            subj_head,
            text="Nạp mẫu Welcome Vina",
            height=28,
            corner_radius=RADIUS_PILL,
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._load_welcome_vina_template,
        ).pack(side="right", padx=(6, 0))
        ctk.CTkButton(
            subj_head,
            text="Mẫu HTML đẹp",
            height=28,
            corner_radius=RADIUS_PILL,
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=self._load_sample_html,
        ).pack(side="right")

        self._subject_entry = glass_entry(panel, font=FONT_BODY)
        self._subject_entry.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 10))
        self._subject_entry.bind("<KeyRelease>", lambda _e: self._schedule_preview())

    def _build_column_chips_section(self, panel: ctk.CTkBaseClass) -> None:
        box = glass_subcard(panel)
        box.grid(row=2, column=0, sticky="ew", padx=14, pady=(0, 10))
        box.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            box,
            text="Bấm vào tên cột Excel để chèn nhanh vào nội dung (hoặc giữ Shift để chèn vào Tiêu đề):",
            font=FONT_SMALL,
            text_color=COLOR_MUTED,
        ).grid(row=0, column=0, sticky="w", padx=12, pady=(8, 4))

        self._chips_frame = ctk.CTkFrame(box, fg_color="transparent")
        self._chips_frame.grid(row=1, column=0, sticky="ew", padx=10, pady=(0, 8))

        self._match_badge = ctk.CTkLabel(
            box, text="", font=FONT_SMALL, text_color=COLOR_SUCCESS, justify="left", wraplength=540
        )
        self._match_badge.grid(row=2, column=0, sticky="w", padx=12, pady=(0, 8))

    def _build_body_section(self, panel: ctk.CTkBaseClass) -> None:
        body_head = ctk.CTkFrame(panel, fg_color="transparent")
        body_head.grid(row=3, column=0, sticky="ew", padx=14, pady=(2, 4))
        ctk.CTkLabel(
            body_head, text="Nội dung email:", font=FONT_SUBTITLE, text_color=COLOR_TEXT
        ).pack(side="left")

        self._format_var = ctk.StringVar(value="Plain Text")
        ctk.CTkSegmentedButton(
            body_head,
            values=["Plain Text", "HTML"],
            variable=self._format_var,
            corner_radius=RADIUS_BUTTON,
            selected_color=COLOR_PRIMARY,
            selected_hover_color=COLOR_PRIMARY_HOVER,
            command=lambda _v: self._sync_and_preview(),
        ).pack(side="right")

        self._body_text = ctk.CTkTextbox(
            panel,
            height=290,
            font=FONT_MONO,
            fg_color=COLOR_INPUT_BG,
            border_color=COLOR_INPUT_BORDER,
            border_width=1,
            corner_radius=RADIUS_INPUT,
        )
        self._body_text.grid(row=4, column=0, sticky="ew", padx=14, pady=(0, 12))
        self._body_text.bind("<KeyRelease>", lambda _e: self._schedule_preview())

    def _build_options_section(self, panel: ctk.CTkBaseClass) -> None:
        opt_box = glass_subcard(panel)
        opt_box.grid(row=5, column=0, sticky="ew", padx=14, pady=(0, 10))
        opt_box.grid_columnconfigure(0, weight=1)

        self._fallback_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            opt_box,
            text="Cho phép bỏ trống giá trị nếu một ô Excel bị thiếu (tắt để tự chặn gửi nhầm email thiếu thông tin)",
            variable=self._fallback_var,
            font=FONT_SMALL,
            text_color=COLOR_TEXT,
            command=self._sync_and_preview,
        ).grid(row=0, column=0, sticky="w", padx=12, pady=10)

    def _build_preview_panel(self) -> None:
        panel = glass_card(self)
        panel.grid(row=1, column=1, sticky="nsew", padx=(10, 22), pady=(4, 22))
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(3, weight=1)

        head = ctk.CTkFrame(panel, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=16, pady=(14, 6))
        ctk.CTkLabel(
            head, text="Xem trước từng email (Live Preview)", font=FONT_SECTION, text_color=COLOR_TEXT
        ).pack(side="left")

        nav = ctk.CTkFrame(panel, fg_color="transparent")
        nav.grid(row=1, column=0, sticky="ew", padx=16, pady=4)
        ctk.CTkButton(
            nav,
            text="< Trước",
            width=82,
            height=30,
            corner_radius=RADIUS_PILL,
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=self._prev_recipient,
        ).pack(side="left")
        self._preview_pos_label = ctk.CTkLabel(
            nav, text="Dữ liệu mẫu", font=FONT_SUBTITLE, text_color=COLOR_TEXT
        )
        self._preview_pos_label.pack(side="left", expand=True)
        ctk.CTkButton(
            nav,
            text="Sau >",
            width=82,
            height=30,
            corner_radius=RADIUS_PILL,
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=self._next_recipient,
        ).pack(side="right")

        meta_card = glass_subcard(panel)
        meta_card.grid(row=2, column=0, sticky="ew", padx=16, pady=(6, 10))
        meta_card.grid_columnconfigure(0, weight=1)
        self._preview_meta = ctk.CTkLabel(
            meta_card, text="", font=FONT_SMALL, text_color=COLOR_MUTED, justify="left", wraplength=410
        )
        self._preview_meta.grid(row=0, column=0, sticky="ew", padx=12, pady=10)

        self._preview_box = ctk.CTkTextbox(
            panel,
            font=FONT_BODY,
            state="disabled",
            fg_color=COLOR_INPUT_BG,
            border_color=COLOR_INPUT_BORDER,
            border_width=1,
            corner_radius=RADIUS_INPUT,
        )
        self._preview_box.grid(row=3, column=0, sticky="nsew", padx=16, pady=(0, 12))

        self._browser_preview_btn = ctk.CTkButton(
            panel,
            text="Mở xem trước HTML trên trình duyệt",
            height=36,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._open_html_in_browser,
        )
        self._browser_preview_btn.grid(row=4, column=0, sticky="ew", padx=16, pady=(0, 14))

    def _rebuild_column_chips(self) -> None:
        cols = self._app.excel_columns or DEFAULT_EXCEL_COLUMNS
        if cols == self._rendered_chip_columns:
            return
        self._rendered_chip_columns = cols

        for child in self._chips_frame.winfo_children():
            child.destroy()

        row_frame: ctk.CTkFrame | None = None
        for idx, col_name in enumerate(cols):
            if idx % 3 == 0:
                row_frame = ctk.CTkFrame(self._chips_frame, fg_color="transparent")
                row_frame.pack(fill="x", pady=2)
            assert row_frame is not None
            token = f"[{col_name}]"
            btn = ctk.CTkButton(
                row_frame,
                text=f"+ {token}",
                height=28,
                corner_radius=RADIUS_PILL,
                font=FONT_CHIP,
                fg_color=COLOR_CHIP_BG,
                hover_color=COLOR_CHIP_HOVER,
                border_color=COLOR_CHIP_BORDER,
                border_width=1,
                text_color=COLOR_CHIP_TEXT,
                command=lambda t=token: self._insert_token_into_body(t),
            )
            btn.pack(side="left", padx=(0, 6))
            btn.bind("<Shift-Button-1>", lambda _e, t=token: self._insert_token_into_subject(t))

    def _insert_token_into_body(self, token: str) -> None:
        self._body_text.insert("insert", token)
        self._sync_and_preview()

    def _insert_token_into_subject(self, token: str) -> str:
        self._subject_entry.insert("insert", token)
        self._sync_and_preview()
        return "break"

    def _load_from_state(self) -> None:
        tpl = self._app.app_state.template
        cfg = self._app.app_state.placeholder_config
        set_entry_text(self._subject_entry, tpl.subject)
        self._body_text.delete("1.0", "end")
        self._body_text.insert("1.0", tpl.body)
        self._format_var.set("HTML" if tpl.is_html else "Plain Text")
        self._fallback_var.set(cfg.allow_empty_fallback)

    def _collect_template_and_config(self) -> tuple[EmailTemplate, PlaceholderConfig]:
        template = EmailTemplate(
            subject=self._subject_entry.get(),
            body=self._body_text.get("1.0", "end-1c"),
            is_html=self._format_var.get() == "HTML",
        )
        prev_cfg = self._app.app_state.placeholder_config
        config = PlaceholderConfig(
            name_token=prev_cfg.name_token,
            contract_token=prev_cfg.contract_token,
            default_name=prev_cfg.default_name,
            default_contract=prev_cfg.default_contract,
            allow_empty_fallback=self._fallback_var.get(),
        )
        return template, config

    def _schedule_preview(self) -> None:
        if self._debounce_job is not None:
            self.after_cancel(self._debounce_job)
        self._debounce_job = self.after(150, self._sync_and_preview)

    def _load_welcome_vina_template(self) -> None:
        self._format_var.set("Plain Text")
        set_entry_text(self._subject_entry, WELCOME_VINA_SUBJECT)
        self._body_text.delete("1.0", "end")
        self._body_text.insert("1.0", WELCOME_VINA_BODY)
        self._sync_and_preview()

    def _load_sample_html(self) -> None:
        self._format_var.set("HTML")
        set_entry_text(self._subject_entry, WELCOME_VINA_SUBJECT)
        self._body_text.delete("1.0", "end")
        self._body_text.insert("1.0", SAMPLE_HTML_TEMPLATE)
        self._sync_and_preview()

    def _save_explicit(self) -> None:
        template, config = self._collect_template_and_config()
        self._app.update_template(template, config)
        self._render_preview()
        messagebox.showinfo("Đã lưu", "Đã lưu mẫu nội dung email.")

    def _sync_and_preview(self) -> None:
        self._debounce_job = None
        template, config = self._collect_template_and_config()
        self._app.update_template(template, config, persist=False)
        self._render_preview()

    def _current_preview_recipient(self) -> tuple[Recipient, str]:
        recipients = self._app.recipients
        if not recipients:
            sample = Recipient(
                id="sample",
                email="dchi87877@gmail.com",
                full_name="Dương Thị Yến",
                contract_number="024194010339",
                columns=(
                    ("Họ và tên", "Dương Thị Yến"),
                    ("Số CMND/CCCD", "024194010339"),
                    ("Ngày tháng năm sinh", "21/06/1994"),
                    ("Tên công ty", "Công ty TNHH Heng Li New Materials Việt Nam"),
                    ("Email cty", "dchi87877@gmail.com"),
                ),
            )
            return sample, "Dữ liệu mẫu (chưa nạp Excel)"

        self._preview_index = max(0, min(self._preview_index, len(recipients) - 1))
        rec = recipients[self._preview_index]
        return rec, f"Dòng {self._preview_index + 1} / {len(recipients)}"

    def _prev_recipient(self) -> None:
        if self._app.recipients:
            self._preview_index = (self._preview_index - 1) % len(self._app.recipients)
        self._render_preview()

    def _next_recipient(self) -> None:
        if self._app.recipients:
            self._preview_index = (self._preview_index + 1) % len(self._app.recipients)
        self._render_preview()

    def _render_preview(self) -> None:
        self._rebuild_column_chips()
        template, config = self._collect_template_and_config()
        recipient, pos_text = self._current_preview_recipient()
        self._preview_pos_label.configure(text=pos_text)

        used_tokens = detect_placeholders(template, config)
        if used_tokens:
            self._match_badge.configure(
                text="✓ Biến đang dùng trong mẫu: " + ", ".join(used_tokens),
                text_color=COLOR_SUCCESS,
            )
        else:
            self._match_badge.configure(
                text="Chưa chèn biến nào — bấm các nút [Tên cột] ở trên để tự điền dữ liệu Excel.",
                text_color=COLOR_MUTED,
            )

        enabled_accounts = [a for a in self._app.app_state.accounts if a.enabled]
        if enabled_accounts:
            sender_preview = enabled_accounts[self._preview_index % len(enabled_accounts)].email
        else:
            sender_preview = "(Chưa bật tài khoản gửi)"

        self._preview_box.configure(state="normal")
        self._preview_box.delete("1.0", "end")
        try:
            rendered = render_email_for_recipient(template, recipient, config)
            self._preview_meta.configure(
                text=(
                    f"Gửi từ (dự kiến): {sender_preview}\n"
                    f"Gửi tới: {recipient.email}\n"
                    f"Tiêu đề: {rendered.subject}"
                ),
                text_color=COLOR_MUTED,
            )
            self._preview_box.insert("1.0", rendered.body)
        except ValueError as exc:
            self._preview_meta.configure(
                text=f"⚠ Không thể tạo email cho {recipient.email}: {exc}",
                text_color=COLOR_DANGER,
            )
            self._preview_box.insert("1.0", str(exc))
        self._preview_box.configure(state="disabled")

        self._browser_preview_btn.configure(state="normal" if template.is_html else "disabled")

    def _cleanup_temp_previews(self) -> None:
        remaining: list[Path] = []
        for path in self._preview_temp_files:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                remaining.append(path)
        self._preview_temp_files = remaining

    def _open_html_in_browser(self) -> None:
        template, config = self._collect_template_and_config()
        recipient, _ = self._current_preview_recipient()
        try:
            rendered = render_email_for_recipient(template, recipient, config)
        except ValueError as exc:
            messagebox.showerror("Không thể xem trước", str(exc))
            return

        self._cleanup_temp_previews()
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                prefix="bulk_mailer_preview_",
                suffix=".html",
                delete=False,
            ) as tmp:
                tmp.write(sanitize_html_for_preview(rendered.body))
                preview_path = Path(tmp.name)
            self._preview_temp_files.append(preview_path)
            webbrowser.open(preview_path.as_uri())
        except OSError as exc:
            logger.exception("Failed creating HTML preview temp file")
            messagebox.showerror("Lỗi xem trước HTML", f"Không thể tạo file xem trước:\n{exc}")

    def shutdown(self) -> None:
        if self._debounce_job is not None:
            self.after_cancel(self._debounce_job)
            self._debounce_job = None
        self._cleanup_temp_previews()

    def refresh(self) -> None:
        self._render_preview()
