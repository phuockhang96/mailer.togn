"""Tab 1: Multi-account SMTP login and management view (Liquid Glass)."""

from __future__ import annotations

import queue
import threading
import uuid
from dataclasses import replace
from tkinter import messagebox
from typing import TYPE_CHECKING

import customtkinter as ctk
from keyring.errors import KeyringError

from bulk_mailer.models import SMTP_PRESETS, MailAccount, SecurityMode, SmtpPreset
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
    FONT_SECTION,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    RADIUS_BUTTON,
    glass_card,
    glass_entry,
    glass_subcard,
    set_entry_text,
)
from bulk_mailer.validators import validate_account

if TYPE_CHECKING:
    from bulk_mailer.ui.app import BulkMailerApp


def _parse_security_mode(value: str) -> SecurityMode:
    if value == "SSL":
        return "SSL"
    if value == "NONE":
        return "NONE"
    return "STARTTLS"


class AccountsView(ctk.CTkFrame):
    """Manage multiple SMTP sender accounts with secure password storage."""

    def __init__(self, master: ctk.CTkFrame, app: BulkMailerApp) -> None:
        super().__init__(master, fg_color="transparent")
        self._app = app
        self._editing_id: str | None = None
        self._show_password = False
        self._test_generation = 0
        self._test_queue: queue.Queue[tuple[int, bool, str]] = queue.Queue()
        self._poll_job: str | None = None
        self._closing = False

        self.grid_columnconfigure(0, weight=5)
        self.grid_columnconfigure(1, weight=7)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()
        self._build_form_panel()
        self._build_list_panel()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=22, pady=(18, 10))
        header.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            header, text="1. Tài khoản gửi email (SMTP)", font=FONT_TITLE, text_color=COLOR_TEXT
        ).grid(row=0, column=0, sticky="w")
        self._summary_label = ctk.CTkLabel(header, text="", font=FONT_BODY, text_color=COLOR_MUTED)
        self._summary_label.grid(row=1, column=0, sticky="w", pady=(3, 0))

    def _build_form_panel(self) -> None:
        card = glass_card(self, scrollable=True)
        card.grid(row=1, column=0, sticky="nsew", padx=(22, 10), pady=(4, 22))
        card.grid_columnconfigure(1, weight=1)

        self._form_title = ctk.CTkLabel(
            card, text="Thêm tài khoản gửi mới", font=FONT_SECTION, text_color=COLOR_TEXT
        )
        self._form_title.grid(row=0, column=0, columnspan=2, sticky="w", padx=14, pady=(10, 8))

        self._build_preset_selector(card)
        self._build_account_inputs(card)
        self._build_form_actions(card)
        self._apply_preset(SMTP_PRESETS[0])

    def _build_preset_selector(self, card: ctk.CTkBaseClass) -> None:
        ctk.CTkLabel(card, text="Nhà cung cấp:", font=FONT_BODY, text_color=COLOR_TEXT).grid(
            row=1, column=0, sticky="w", padx=14, pady=6
        )
        preset_names = [p.name for p in SMTP_PRESETS]
        self._preset_var = ctk.StringVar(value=preset_names[0])
        ctk.CTkOptionMenu(
            card,
            values=preset_names,
            variable=self._preset_var,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_PRIMARY,
            button_color=COLOR_PRIMARY_HOVER,
            command=self._on_preset_changed,
        ).grid(row=1, column=1, sticky="ew", padx=14, pady=6)

        self._preset_note = ctk.CTkLabel(
            card,
            text=SMTP_PRESETS[0].note,
            font=FONT_SMALL,
            text_color=COLOR_MUTED,
            wraplength=340,
            justify="left",
        )
        self._preset_note.grid(row=2, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 8))

    def _build_account_inputs(self, card: ctk.CTkBaseClass) -> None:
        self._email_entry = self._add_field(card, 3, "Email gửi *:", "vd: hopdong@gmail.com")
        self._name_entry = self._add_field(card, 4, "Tên hiển thị:", "vd: WELCOME VINA DTC")

        ctk.CTkLabel(card, text="App Password *:", font=FONT_BODY, text_color=COLOR_TEXT).grid(
            row=5, column=0, sticky="w", padx=14, pady=6
        )
        pw_frame = ctk.CTkFrame(card, fg_color="transparent")
        pw_frame.grid(row=5, column=1, sticky="ew", padx=14, pady=6)
        pw_frame.grid_columnconfigure(0, weight=1)
        self._password_entry = glass_entry(pw_frame, show="•", placeholder_text="Mật khẩu ứng dụng 16 ký tự")
        self._password_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        self._toggle_pw_btn = ctk.CTkButton(
            pw_frame,
            text="Hiện",
            width=56,
            height=34,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=self._toggle_password_visibility,
        )
        self._toggle_pw_btn.grid(row=0, column=1)

        self._host_entry = self._add_field(card, 6, "SMTP Host *:", "smtp.gmail.com")
        self._port_entry = self._add_field(card, 7, "Cổng (Port) *:", "465")

        ctk.CTkLabel(card, text="Bảo mật:", font=FONT_BODY, text_color=COLOR_TEXT).grid(
            row=8, column=0, sticky="w", padx=14, pady=6
        )
        self._security_var = ctk.StringVar(value="SSL")
        ctk.CTkSegmentedButton(
            card,
            values=["SSL", "STARTTLS", "NONE"],
            variable=self._security_var,
            corner_radius=RADIUS_BUTTON,
            selected_color=COLOR_PRIMARY,
            selected_hover_color=COLOR_PRIMARY_HOVER,
        ).grid(row=8, column=1, sticky="ew", padx=14, pady=6)

        self._username_entry = self._add_field(
            card, 9, "Username (tùy chọn):", "Để trống sẽ dùng địa chỉ Email"
        )
        self._max_run_entry = self._add_field(card, 10, "Giới hạn / đợt:", "100")

        self._enabled_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            card,
            text="Bật tài khoản này khi gửi hàng loạt",
            variable=self._enabled_var,
            font=FONT_BODY,
            text_color=COLOR_TEXT,
        ).grid(row=11, column=0, columnspan=2, sticky="w", padx=14, pady=(8, 10))

    def _build_form_actions(self, card: ctk.CTkBaseClass) -> None:
        self._test_status_label = ctk.CTkLabel(
            card, text="", font=FONT_SMALL, wraplength=350, justify="left"
        )
        self._test_status_label.grid(row=12, column=0, columnspan=2, sticky="w", padx=14, pady=(0, 8))

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.grid(row=13, column=0, columnspan=2, sticky="ew", padx=14, pady=(4, 14))
        btn_row.grid_columnconfigure((0, 1, 2), weight=1)

        ctk.CTkButton(
            btn_row,
            text="Lưu tài khoản",
            height=36,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._save_account,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 6))

        self._test_btn = ctk.CTkButton(
            btn_row,
            text="Test kết nối",
            height=36,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_SUCCESS,
            hover_color=COLOR_SUCCESS_HOVER,
            command=self._test_form_account,
        )
        self._test_btn.grid(row=0, column=1, sticky="ew", padx=3)

        ctk.CTkButton(
            btn_row,
            text="Làm mới",
            height=36,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=self._reset_form,
        ).grid(row=0, column=2, sticky="ew", padx=(6, 0))

    def _build_list_panel(self) -> None:
        container = glass_card(self)
        container.grid(row=1, column=1, sticky="nsew", padx=(10, 22), pady=(4, 22))
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(
            container, text="Danh sách tài khoản đã đăng nhập", font=FONT_SECTION, text_color=COLOR_TEXT
        ).grid(row=0, column=0, sticky="w", padx=18, pady=(14, 6))
        self._list_frame = ctk.CTkScrollableFrame(container, fg_color="transparent")
        self._list_frame.grid(row=1, column=0, sticky="nsew", padx=12, pady=(0, 14))
        self._list_frame.grid_columnconfigure(0, weight=1)

    def _add_field(
        self, parent: ctk.CTkBaseClass, row: int, label: str, placeholder: str
    ) -> ctk.CTkEntry:
        ctk.CTkLabel(parent, text=label, font=FONT_BODY, text_color=COLOR_TEXT).grid(
            row=row, column=0, sticky="w", padx=14, pady=6
        )
        entry = glass_entry(parent, placeholder_text=placeholder)
        entry.grid(row=row, column=1, sticky="ew", padx=14, pady=6)
        return entry

    def _toggle_password_visibility(self) -> None:
        self._show_password = not self._show_password
        self._password_entry.configure(show="" if self._show_password else "•")
        self._toggle_pw_btn.configure(text="Ẩn" if self._show_password else "Hiện")

    def _on_preset_changed(self, preset_name: str) -> None:
        for preset in SMTP_PRESETS:
            if preset.name == preset_name:
                self._apply_preset(preset)
                break

    def _apply_preset(self, preset: SmtpPreset) -> None:
        self._preset_note.configure(text=preset.note)
        set_entry_text(self._host_entry, preset.smtp_host)
        set_entry_text(self._port_entry, str(preset.smtp_port))
        self._security_var.set(preset.security)

    def _parse_form_account(self) -> tuple[MailAccount | None, str, str]:
        try:
            port = int(self._port_entry.get().strip() or "0")
        except ValueError:
            return None, "", "Cổng SMTP phải là số nguyên (vd: 465 hoặc 587)."
        try:
            max_per_run = int(self._max_run_entry.get().strip() or "100")
        except ValueError:
            return None, "", "Giới hạn số mail mỗi đợt phải là số nguyên."

        acc_id = self._editing_id or f"acc-{uuid.uuid4().hex}"
        account = MailAccount(
            id=acc_id,
            email=self._email_entry.get().strip(),
            display_name=self._name_entry.get().strip(),
            smtp_host=self._host_entry.get().strip(),
            smtp_port=port,
            security=_parse_security_mode(self._security_var.get()),
            username=self._username_entry.get().strip(),
            enabled=self._enabled_var.get(),
            max_per_run=max_per_run,
        )
        errors = validate_account(account)
        if errors:
            return None, "", "\n".join(errors)
        return account, self._password_entry.get(), ""

    def _save_account(self) -> None:
        account, raw_password, error = self._parse_form_account()
        if error or account is None:
            messagebox.showerror("Thông tin chưa hợp lệ", error)
            return

        has_existing_pw = bool(self._editing_id and self._app.credential_store.has_password(account.id))
        if not raw_password and not has_existing_pw:
            messagebox.showerror("Thiếu mật khẩu", "Vui lòng nhập App Password / mật khẩu SMTP.")
            return

        if raw_password:
            try:
                self._app.credential_store.set_password(account.id, raw_password)
            except KeyringError as exc:
                messagebox.showerror(
                    "Lỗi lưu mật khẩu",
                    f"Không thể lưu mật khẩu vào kho bảo mật hệ điều hành:\n{exc}",
                )
                return

        self._app.upsert_account(account)
        self._reset_form()
        self.refresh()

    def _test_form_account(self) -> None:
        account, raw_password, error = self._parse_form_account()
        if error or account is None:
            messagebox.showerror("Thông tin chưa hợp lệ", error)
            return

        password: str | None = raw_password or None
        if password is None:
            try:
                password = self._app.credential_store.get_password(account.id)
            except KeyringError as exc:
                messagebox.showerror("Lỗi đọc mật khẩu", str(exc))
                return
        self._run_connection_test(account, password)

    def _run_connection_test(self, account: MailAccount, password: str | None) -> None:
        self._test_generation += 1
        generation = self._test_generation
        self._test_btn.configure(state="disabled")
        self._test_status_label.configure(
            text=f"Đang kiểm tra kết nối SMTP cho {account.email}...", text_color=COLOR_MUTED
        )

        def worker() -> None:
            try:
                ok, msg = self._app.mailer_service.test_connection(account, password_override=password)
            except Exception as exc:
                ok, msg = False, f"Lỗi không mong muốn khi kiểm tra kết nối: {exc}"
            self._test_queue.put((generation, ok, msg))

        threading.Thread(target=worker, daemon=True).start()
        if self._poll_job is None:
            self._poll_job = self.after(100, self._poll_test_results)

    def _poll_test_results(self) -> None:
        self._poll_job = None
        if self._closing or not self.winfo_exists():
            return

        resolved_latest = False
        while True:
            try:
                generation, ok, msg = self._test_queue.get_nowait()
            except queue.Empty:
                break
            if generation == self._test_generation:
                self._test_btn.configure(state="normal")
                self._test_status_label.configure(
                    text=msg, text_color=COLOR_SUCCESS if ok else COLOR_DANGER
                )
                resolved_latest = True

        if not resolved_latest:
            self._poll_job = self.after(100, self._poll_test_results)

    def _edit_account(self, account: MailAccount) -> None:
        self._editing_id = account.id
        self._form_title.configure(text=f"Sửa tài khoản: {account.email}")
        set_entry_text(self._email_entry, account.email)
        set_entry_text(self._name_entry, account.display_name)
        set_entry_text(self._password_entry, "")
        self._password_entry.configure(placeholder_text="Để trống để giữ nguyên mật khẩu đã lưu")
        set_entry_text(self._host_entry, account.smtp_host)
        set_entry_text(self._port_entry, str(account.smtp_port))
        self._security_var.set(account.security)
        set_entry_text(self._username_entry, account.username)
        set_entry_text(self._max_run_entry, str(account.max_per_run))
        self._enabled_var.set(account.enabled)
        self._test_status_label.configure(text="")

    def _delete_account(self, account: MailAccount) -> None:
        if not messagebox.askyesno("Xác nhận xóa", f"Xóa tài khoản {account.email}?"):
            return
        try:
            self._app.delete_account(account.id)
        except KeyringError as exc:
            messagebox.showwarning(
                "Cảnh báo kho mật khẩu",
                f"Đã xóa tài khoản nhưng không thể xóa mật khẩu khỏi kho hệ điều hành:\n{exc}",
            )
        if self._editing_id == account.id:
            self._reset_form()
        self.refresh()

    def _toggle_account_enabled(self, account: MailAccount, new_val: bool) -> None:
        self._app.upsert_account(replace(account, enabled=new_val))
        self.refresh()

    def _reset_form(self) -> None:
        self._editing_id = None
        self._form_title.configure(text="Thêm tài khoản gửi mới")
        for entry in (self._email_entry, self._name_entry, self._password_entry, self._username_entry):
            set_entry_text(entry, "")
        self._password_entry.configure(placeholder_text="Mật khẩu ứng dụng 16 ký tự")
        set_entry_text(self._max_run_entry, "100")
        self._enabled_var.set(True)
        self._test_status_label.configure(text="")
        self._on_preset_changed(self._preset_var.get())

    def shutdown(self) -> None:
        self._closing = True
        if self._poll_job is not None:
            self.after_cancel(self._poll_job)
            self._poll_job = None

    def refresh(self) -> None:
        for child in self._list_frame.winfo_children():
            child.destroy()

        accounts = self._app.app_state.accounts
        enabled = [a for a in accounts if a.enabled]
        capacity = sum(a.max_per_run for a in enabled)
        self._summary_label.configure(
            text=f"Tổng: {len(accounts)} tài khoản  •  Đang bật: {len(enabled)}  •  Sức chứa: {capacity} mail/đợt"
        )

        if not accounts:
            ctk.CTkLabel(
                self._list_frame,
                text="Chưa có tài khoản nào.\nHãy thêm 1 hoặc nhiều tài khoản Gmail/Outlook/SMTP ở bảng bên trái.",
                font=FONT_BODY,
                text_color=COLOR_MUTED,
                justify="center",
            ).grid(row=0, column=0, pady=48)
            return

        for idx, acc in enumerate(accounts):
            self._render_account_card(idx, acc)

    def _test_saved_account(self, account: MailAccount) -> None:
        try:
            password = self._app.credential_store.get_password(account.id)
        except KeyringError as exc:
            messagebox.showerror("Lỗi đọc mật khẩu", str(exc))
            return
        self._run_connection_test(account, password)

    def _render_account_card(self, row: int, acc: MailAccount) -> None:
        card = glass_subcard(self._list_frame)
        card.grid(row=row, column=0, sticky="ew", pady=6, padx=4)
        card.grid_columnconfigure(0, weight=1)

        title = f"{acc.email}" + (f"  ({acc.display_name})" if acc.display_name else "")
        ctk.CTkLabel(card, text=title, font=FONT_SUBTITLE, text_color=COLOR_TEXT).grid(
            row=0, column=0, sticky="w", padx=14, pady=(10, 2)
        )

        has_pw = self._app.credential_store.has_password(acc.id)
        pw_badge = "✓ Đã lưu mật khẩu" if has_pw else "⚠ Thiếu mật khẩu"
        meta = f"{acc.smtp_host}:{acc.smtp_port} ({acc.security})  •  {acc.max_per_run} mail/đợt  •  {pw_badge}"
        ctk.CTkLabel(card, text=meta, font=FONT_SMALL, text_color=COLOR_MUTED).grid(
            row=1, column=0, sticky="w", padx=14, pady=(0, 10)
        )

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.grid(row=0, column=1, rowspan=2, padx=12, pady=10)

        switch_var = ctk.BooleanVar(value=acc.enabled)
        ctk.CTkSwitch(
            actions,
            text="Bật",
            variable=switch_var,
            width=60,
            progress_color=COLOR_PRIMARY,
            command=lambda a=acc, v=switch_var: self._toggle_account_enabled(a, v.get()),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            actions,
            text="Test",
            width=56,
            height=30,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_SUCCESS,
            hover_color=COLOR_SUCCESS_HOVER,
            command=lambda a=acc: self._test_saved_account(a),
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            actions,
            text="Sửa",
            width=52,
            height=30,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=lambda a=acc: self._edit_account(a),
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            actions,
            text="Xóa",
            width=52,
            height=30,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_DANGER,
            hover_color=COLOR_DANGER_HOVER,
            command=lambda a=acc: self._delete_account(a),
        ).pack(side="left", padx=(3, 0))
