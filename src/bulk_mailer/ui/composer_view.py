"""Tab 3: Email template composer, placeholder customization, and live per-recipient preview."""

from __future__ import annotations

import logging
import tempfile
import webbrowser
from pathlib import Path
from tkinter import messagebox
from typing import TYPE_CHECKING

import customtkinter as ctk

from bulk_mailer.models import EmailTemplate, PlaceholderConfig, Recipient
from bulk_mailer.template_engine import render_email_for_recipient, sanitize_html_for_preview
from bulk_mailer.ui.theme import (
    COLOR_CARD,
    COLOR_MUTED,
    COLOR_PRIMARY,
    COLOR_PRIMARY_HOVER,
    COLOR_SUCCESS,
    COLOR_SUCCESS_HOVER,
    FONT_BODY,
    FONT_MONO,
    FONT_SECTION,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    set_entry_text,
)

if TYPE_CHECKING:
    from bulk_mailer.ui.app import BulkMailerApp

logger = logging.getLogger(__name__)

SAMPLE_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="vi">
<body style="font-family: 'Segoe UI', Arial, sans-serif; color: #1f2937; line-height: 1.6;">
  <div style="max-width: 600px; margin: 0 auto; border: 1px solid #e5e7eb; border-radius: 8px; padding: 24px;">
    <h2 style="color: #2563eb; margin-top: 0;">Thông báo Hợp đồng {{so_hop_dong}}</h2>
    <p>Kính gửi <strong>{{ten_nguoi_nhan}}</strong>,</p>
    <p>Chúng tôi trân trọng thông báo về hợp đồng số <strong>{{so_hop_dong}}</strong> của quý khách.</p>
    <p>Nếu có bất kỳ thắc mắc nào, vui lòng phản hồi lại email này để được hỗ trợ nhanh nhất.</p>
    <hr style="border: none; border-top: 1px solid #e5e7eb; margin: 20px 0;">
    <p style="font-size: 13px; color: #6b7280;">Trân trọng,<br>Phòng Chăm sóc Khách hàng</p>
  </div>
</body>
</html>"""


class ComposerView(ctk.CTkFrame):
    """Compose shared email content with customizable Name & Contract placeholders and live preview."""

    def __init__(self, master: ctk.CTkFrame, app: BulkMailerApp) -> None:
        super().__init__(master, fg_color="transparent")
        self._app = app
        self._preview_index = 0
        self._debounce_job: str | None = None
        self._preview_temp_files: list[Path] = []

        self.grid_columnconfigure(0, weight=6)
        self.grid_columnconfigure(1, weight=5)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self._build_editor_panel()
        self._build_preview_panel()
        self._load_from_state()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(16, 6))
        ctk.CTkLabel(header, text="3. Soạn mẫu email & Tùy chọn thay thế biến", font=FONT_TITLE).pack(
            anchor="w"
        )
        ctk.CTkLabel(
            header,
            text="Nội dung giống nhau cho mọi email — app tự động thay Tên người nhận và Số hợp đồng theo từng người.",
            font=FONT_BODY,
            text_color=COLOR_MUTED,
        ).pack(anchor="w", pady=(2, 0))

    def _build_editor_panel(self) -> None:
        panel = ctk.CTkScrollableFrame(self, fg_color=COLOR_CARD, corner_radius=12)
        panel.grid(row=1, column=0, sticky="nsew", padx=(20, 10), pady=(4, 20))
        panel.grid_columnconfigure(0, weight=1)

        self._build_subject_section(panel)
        self._build_body_section(panel)
        self._build_placeholder_options(panel)

        ctk.CTkButton(
            panel,
            text="Lưu mẫu nội dung & tùy chọn",
            fg_color=COLOR_SUCCESS,
            hover_color=COLOR_SUCCESS_HOVER,
            command=self._save_explicit,
        ).grid(row=6, column=0, sticky="ew", padx=12, pady=(0, 12))

    def _build_subject_section(self, panel: ctk.CTkScrollableFrame) -> None:
        subj_head = ctk.CTkFrame(panel, fg_color="transparent")
        subj_head.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 4))
        ctk.CTkLabel(subj_head, text="Tiêu đề email (Subject):", font=FONT_SUBTITLE).pack(side="left")
        ctk.CTkButton(
            subj_head, text="+ Số HĐ", width=80, height=26, command=lambda: self._insert_subject("contract")
        ).pack(side="right", padx=(4, 0))
        ctk.CTkButton(
            subj_head, text="+ Tên", width=70, height=26, command=lambda: self._insert_subject("name")
        ).pack(side="right")

        self._subject_entry = ctk.CTkEntry(panel, font=FONT_BODY)
        self._subject_entry.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 10))
        self._subject_entry.bind("<KeyRelease>", lambda _e: self._schedule_preview())

    def _build_body_section(self, panel: ctk.CTkScrollableFrame) -> None:
        body_head = ctk.CTkFrame(panel, fg_color="transparent")
        body_head.grid(row=2, column=0, sticky="ew", padx=12, pady=(4, 4))
        ctk.CTkLabel(body_head, text="Nội dung email:", font=FONT_SUBTITLE).pack(side="left")

        self._format_var = ctk.StringVar(value="Plain Text")
        ctk.CTkSegmentedButton(
            body_head,
            values=["Plain Text", "HTML"],
            variable=self._format_var,
            command=lambda _v: self._sync_and_preview(),
        ).pack(side="right")

        insert_bar = ctk.CTkFrame(panel, fg_color="transparent")
        insert_bar.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 6))
        ctk.CTkButton(
            insert_bar,
            text="+ Chèn Tên người nhận",
            height=28,
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=lambda: self._insert_body("name"),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            insert_bar,
            text="+ Chèn Số hợp đồng",
            height=28,
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=lambda: self._insert_body("contract"),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            insert_bar,
            text="Nạp mẫu HTML đẹp",
            height=28,
            fg_color="gray45",
            hover_color="gray35",
            command=self._load_sample_html,
        ).pack(side="right")

        self._body_text = ctk.CTkTextbox(panel, height=220, font=FONT_MONO)
        self._body_text.grid(row=4, column=0, sticky="ew", padx=12, pady=(0, 12))
        self._body_text.bind("<KeyRelease>", lambda _e: self._schedule_preview())

    def _build_placeholder_options(self, panel: ctk.CTkScrollableFrame) -> None:
        opt_box = ctk.CTkFrame(panel, corner_radius=10, border_width=1)
        opt_box.grid(row=5, column=0, sticky="ew", padx=12, pady=(4, 12))
        opt_box.grid_columnconfigure((1, 3), weight=1)

        ctk.CTkLabel(
            opt_box, text="Tùy chọn thay thế Tên & Số hợp đồng", font=FONT_SUBTITLE
        ).grid(row=0, column=0, columnspan=4, sticky="w", padx=12, pady=(10, 6))

        ctk.CTkLabel(opt_box, text="Biến Tên:", font=FONT_SMALL).grid(row=1, column=0, sticky="w", padx=(12, 4), pady=4)
        self._name_token_entry = ctk.CTkEntry(opt_box, font=FONT_MONO)
        self._name_token_entry.grid(row=1, column=1, sticky="ew", padx=4, pady=4)
        self._name_token_entry.bind("<KeyRelease>", lambda _e: self._schedule_preview())

        ctk.CTkLabel(opt_box, text="Mặc định nếu trống:", font=FONT_SMALL).grid(row=1, column=2, sticky="w", padx=(10, 4), pady=4)
        self._default_name_entry = ctk.CTkEntry(opt_box, font=FONT_BODY)
        self._default_name_entry.grid(row=1, column=3, sticky="ew", padx=(4, 12), pady=4)
        self._default_name_entry.bind("<KeyRelease>", lambda _e: self._schedule_preview())

        ctk.CTkLabel(opt_box, text="Biến Số HĐ:", font=FONT_SMALL).grid(row=2, column=0, sticky="w", padx=(12, 4), pady=4)
        self._contract_token_entry = ctk.CTkEntry(opt_box, font=FONT_MONO)
        self._contract_token_entry.grid(row=2, column=1, sticky="ew", padx=4, pady=4)
        self._contract_token_entry.bind("<KeyRelease>", lambda _e: self._schedule_preview())

        ctk.CTkLabel(opt_box, text="Mặc định nếu trống:", font=FONT_SMALL).grid(row=2, column=2, sticky="w", padx=(10, 4), pady=4)
        self._default_contract_entry = ctk.CTkEntry(opt_box, font=FONT_BODY)
        self._default_contract_entry.grid(row=2, column=3, sticky="ew", padx=(4, 12), pady=4)
        self._default_contract_entry.bind("<KeyRelease>", lambda _e: self._schedule_preview())

        self._fallback_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            opt_box,
            text="Cho phép dùng giá trị mặc định nếu người nhận thiếu Tên hoặc Số HĐ (tắt để chặn gửi nhầm)",
            variable=self._fallback_var,
            font=FONT_SMALL,
            command=self._sync_and_preview,
        ).grid(row=3, column=0, columnspan=4, sticky="w", padx=12, pady=(6, 10))

    def _build_preview_panel(self) -> None:
        panel = ctk.CTkFrame(self, fg_color=COLOR_CARD, corner_radius=12)
        panel.grid(row=1, column=1, sticky="nsew", padx=(10, 20), pady=(4, 20))
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(3, weight=1)

        head = ctk.CTkFrame(panel, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 6))
        ctk.CTkLabel(head, text="Xem trước từng email (Preview)", font=FONT_SECTION).pack(side="left")

        nav = ctk.CTkFrame(panel, fg_color="transparent")
        nav.grid(row=1, column=0, sticky="ew", padx=14, pady=4)
        ctk.CTkButton(nav, text="< Trước", width=74, command=self._prev_recipient).pack(side="left")
        self._preview_pos_label = ctk.CTkLabel(nav, text="Dữ liệu mẫu", font=FONT_BODY)
        self._preview_pos_label.pack(side="left", expand=True)
        ctk.CTkButton(nav, text="Sau >", width=74, command=self._next_recipient).pack(side="right")

        self._preview_meta = ctk.CTkLabel(
            panel, text="", font=FONT_SMALL, text_color=COLOR_MUTED, justify="left", wraplength=400
        )
        self._preview_meta.grid(row=2, column=0, sticky="ew", padx=14, pady=(4, 8))

        self._preview_box = ctk.CTkTextbox(panel, font=FONT_BODY, state="disabled")
        self._preview_box.grid(row=3, column=0, sticky="nsew", padx=14, pady=(0, 10))

        self._browser_preview_btn = ctk.CTkButton(
            panel,
            text="Mở xem trước HTML trên trình duyệt",
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._open_html_in_browser,
        )
        self._browser_preview_btn.grid(row=4, column=0, sticky="ew", padx=14, pady=(0, 12))

    def _load_from_state(self) -> None:
        tpl = self._app.app_state.template
        cfg = self._app.app_state.placeholder_config
        set_entry_text(self._subject_entry, tpl.subject)
        self._body_text.delete("1.0", "end")
        self._body_text.insert("1.0", tpl.body)
        self._format_var.set("HTML" if tpl.is_html else "Plain Text")

        set_entry_text(self._name_token_entry, cfg.name_token)
        set_entry_text(self._contract_token_entry, cfg.contract_token)
        set_entry_text(self._default_name_entry, cfg.default_name)
        set_entry_text(self._default_contract_entry, cfg.default_contract)
        self._fallback_var.set(cfg.allow_empty_fallback)

    def _collect_template_and_config(self) -> tuple[EmailTemplate, PlaceholderConfig]:
        template = EmailTemplate(
            subject=self._subject_entry.get(),
            body=self._body_text.get("1.0", "end-1c"),
            is_html=self._format_var.get() == "HTML",
        )
        config = PlaceholderConfig(
            name_token=self._name_token_entry.get().strip() or "{{ten_nguoi_nhan}}",
            contract_token=self._contract_token_entry.get().strip() or "{{so_hop_dong}}",
            default_name=self._default_name_entry.get(),
            default_contract=self._default_contract_entry.get(),
            allow_empty_fallback=self._fallback_var.get(),
        )
        return template, config

    def _schedule_preview(self) -> None:
        if self._debounce_job is not None:
            self.after_cancel(self._debounce_job)
        self._debounce_job = self.after(150, self._sync_and_preview)

    def _insert_subject(self, kind: str) -> None:
        _, cfg = self._collect_template_and_config()
        token = cfg.name_token if kind == "name" else cfg.contract_token
        self._subject_entry.insert("insert", token)
        self._sync_and_preview()

    def _insert_body(self, kind: str) -> None:
        _, cfg = self._collect_template_and_config()
        token = cfg.name_token if kind == "name" else cfg.contract_token
        self._body_text.insert("insert", token)
        self._sync_and_preview()

    def _load_sample_html(self) -> None:
        _, cfg = self._collect_template_and_config()
        sample = (
            SAMPLE_HTML_TEMPLATE.replace("{{ten_nguoi_nhan}}", cfg.name_token)
            .replace("{{so_hop_dong}}", cfg.contract_token)
        )
        self._format_var.set("HTML")
        self._body_text.delete("1.0", "end")
        self._body_text.insert("1.0", sample)
        self._sync_and_preview()

    def _save_explicit(self) -> None:
        template, config = self._collect_template_and_config()
        self._app.update_template(template, config)
        self._render_preview()
        messagebox.showinfo("Đã lưu", "Đã lưu mẫu email và tùy chọn thay thế biến.")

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
                email="khachhang1@example.com",
                full_name="Nguyễn Văn An",
                contract_number="HD-2026-001",
            )
            return sample, "Dữ liệu mẫu (chưa nhập danh sách)"

        self._preview_index = max(0, min(self._preview_index, len(recipients) - 1))
        rec = recipients[self._preview_index]
        return rec, f"Người nhận {self._preview_index + 1} / {len(recipients)}"

    def _prev_recipient(self) -> None:
        if self._app.recipients:
            self._preview_index = (self._preview_index - 1) % len(self._app.recipients)
        self._render_preview()

    def _next_recipient(self) -> None:
        if self._app.recipients:
            self._preview_index = (self._preview_index + 1) % len(self._app.recipients)
        self._render_preview()

    def _render_preview(self) -> None:
        template, config = self._collect_template_and_config()
        recipient, pos_text = self._current_preview_recipient()
        self._preview_pos_label.configure(text=pos_text)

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
                    f"Gửi tới: {recipient.email}  |  Tên: {recipient.full_name or '(trống)'}  |  Số HĐ: {recipient.contract_number or '(trống)'}\n"
                    f"Tiêu đề: {rendered.subject}"
                ),
                text_color=COLOR_MUTED,
            )
            self._preview_box.insert("1.0", rendered.body)
        except ValueError as exc:
            self._preview_meta.configure(
                text=f"⚠ Không thể tạo email cho {recipient.email}: {exc}",
                text_color="#DC2626",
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
