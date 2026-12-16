"""Tab 4: Bulk sending control, rotation, IMAP bounce detection, and report export (Liquid Glass)."""

from __future__ import annotations

import datetime as dt
import queue
import threading
from dataclasses import replace
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import TYPE_CHECKING

import customtkinter as ctk

from bulk_mailer.bounce_checker import BounceNotice
from bulk_mailer.models import MailAccount, Recipient, SendConfig, SendMode, SendResult, SendSummary
from bulk_mailer.recipient_io import export_report_csv, export_report_xlsx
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
    COLOR_WARNING,
    COLOR_WARNING_HOVER,
    FONT_BODY,
    FONT_SMALL,
    FONT_SUBTITLE,
    FONT_TITLE,
    RADIUS_BUTTON,
    glass_card,
    glass_entry,
    set_entry_text,
)
from bulk_mailer.validators import validate_send_config

if TYPE_CHECKING:
    from bulk_mailer.ui.app import BulkMailerApp

AUTO_BOUNCE_DELAY_MS = 15_000


def _parse_send_mode(value: str) -> SendMode:
    return "single" if value == "single" else "round_robin"


class SendView(ctk.CTkFrame):
    """Run, monitor, pause/cancel, detect IMAP bounces, retry, and export campaigns."""

    def __init__(self, master: ctk.CTkFrame, app: BulkMailerApp) -> None:
        super().__init__(master, fg_color="transparent")
        self._app = app
        self._is_sending = False
        self._is_checking_bounces = False
        self._closing = False
        self._poll_job: str | None = None
        self._auto_bounce_job: str | None = None
        self._pause_event = threading.Event()
        self._cancel_event = threading.Event()
        self._event_queue: queue.Queue[tuple[str, object]] = queue.Queue()
        self._results: list[SendResult] = []
        self._row_iids: list[str] = []
        self._run_accounts: list[MailAccount] = []
        self._run_date: dt.date = dt.date.today()
        self._total_in_run = 0
        self._processed_in_run = 0
        self._sent_in_run = 0
        self._failed_in_run = 0
        self._label_to_account_id: dict[str, str] = {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(3, weight=1)

        self._build_header()
        self._build_config_card()
        self._build_controls_and_progress()
        self._build_log_table()
        self._load_config()

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=22, pady=(18, 6))
        ctk.CTkLabel(
            header, text="4. Gửi hàng loạt & Kiểm tra mail trả lại", font=FONT_TITLE, text_color=COLOR_TEXT
        ).pack(anchor="w")
        self._overview_label = ctk.CTkLabel(header, text="", font=FONT_BODY, text_color=COLOR_MUTED)
        self._overview_label.pack(anchor="w", pady=(3, 0))

    def _build_config_card(self) -> None:
        card = glass_card(self)
        card.grid(row=1, column=0, sticky="ew", padx=22, pady=6)
        card.grid_columnconfigure(1, weight=1)

        self._build_mode_row(card)
        self._build_delay_row(card)

    def _build_mode_row(self, card: ctk.CTkBaseClass) -> None:
        ctk.CTkLabel(
            card, text="Chế độ nhiều tài khoản:", font=FONT_SUBTITLE, text_color=COLOR_TEXT
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(12, 6))
        self._mode_var = ctk.StringVar(value="round_robin")
        mode_frame = ctk.CTkFrame(card, fg_color="transparent")
        mode_frame.grid(row=0, column=1, columnspan=3, sticky="w", padx=8, pady=(12, 6))

        ctk.CTkRadioButton(
            mode_frame,
            text="Tự động xoay vòng tất cả tài khoản đang bật",
            variable=self._mode_var,
            value="round_robin",
            text_color=COLOR_TEXT,
            command=self._on_mode_change,
        ).pack(side="left", padx=(0, 16))
        ctk.CTkRadioButton(
            mode_frame,
            text="Chỉ dùng 1 tài khoản:",
            variable=self._mode_var,
            value="single",
            text_color=COLOR_TEXT,
            command=self._on_mode_change,
        ).pack(side="left", padx=(0, 8))

        self._single_acc_var = ctk.StringVar(value="(Chưa có tài khoản)")
        self._single_acc_menu = ctk.CTkOptionMenu(
            mode_frame,
            values=["(Chưa có tài khoản)"],
            variable=self._single_acc_var,
            width=250,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_PRIMARY,
            button_color=COLOR_PRIMARY_HOVER,
        )
        self._single_acc_menu.pack(side="left")

    def _build_delay_row(self, card: ctk.CTkBaseClass) -> None:
        ctk.CTkLabel(
            card, text="Delay giữa mỗi mail (giây):", font=FONT_BODY, text_color=COLOR_TEXT
        ).grid(row=1, column=0, sticky="w", padx=16, pady=(4, 6))
        delay_frame = ctk.CTkFrame(card, fg_color="transparent")
        delay_frame.grid(row=1, column=1, columnspan=3, sticky="w", padx=8, pady=(4, 6))

        ctk.CTkLabel(delay_frame, text="Từ:", font=FONT_SMALL, text_color=COLOR_MUTED).pack(
            side="left", padx=(0, 4)
        )
        self._delay_min_entry = glass_entry(delay_frame, width=70)
        self._delay_min_entry.pack(side="left", padx=(0, 10))
        ctk.CTkLabel(delay_frame, text="Đến:", font=FONT_SMALL, text_color=COLOR_MUTED).pack(
            side="left", padx=(0, 4)
        )
        self._delay_max_entry = glass_entry(delay_frame, width=70)
        self._delay_max_entry.pack(side="left", padx=(0, 12))
        ctk.CTkLabel(
            delay_frame,
            text="(Nên để 2–5 giây để tránh bị chặn spam)",
            font=FONT_SMALL,
            text_color=COLOR_MUTED,
        ).pack(side="left")

        self._auto_bounce_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            card,
            text="Tự động kiểm tra Hộp thư đến (IMAP) phát hiện mail bị trả lại (550 / địa chỉ không tồn tại) sau khi gửi 15 giây",
            variable=self._auto_bounce_var,
            font=FONT_SMALL,
            text_color=COLOR_TEXT,
        ).grid(row=2, column=0, columnspan=4, sticky="w", padx=16, pady=(2, 12))

    def _build_controls_and_progress(self) -> None:
        box = glass_card(self)
        box.grid(row=2, column=0, sticky="ew", padx=22, pady=6)
        box.grid_columnconfigure(0, weight=1)

        self._build_action_buttons(box)
        self._progress_bar = ctk.CTkProgressBar(
            box, height=12, corner_radius=8, progress_color=COLOR_PRIMARY
        )
        self._progress_bar.set(0)
        self._progress_bar.grid(row=1, column=0, sticky="ew", padx=14, pady=(0, 8))

        self._status_label = ctk.CTkLabel(
            box, text="Sẵn sàng gửi.", font=FONT_BODY, text_color=COLOR_MUTED
        )
        self._status_label.grid(row=2, column=0, sticky="w", padx=14, pady=(0, 12))

    def _build_action_buttons(self, box: ctk.CTkBaseClass) -> None:
        btn_bar = ctk.CTkFrame(box, fg_color="transparent")
        btn_bar.grid(row=0, column=0, sticky="ew", padx=14, pady=(12, 10))

        self._start_btn = ctk.CTkButton(
            btn_bar,
            text="Bắt đầu gửi hàng loạt",
            height=38,
            corner_radius=RADIUS_BUTTON,
            fg_color=COLOR_SUCCESS,
            hover_color=COLOR_SUCCESS_HOVER,
            command=lambda: self._start_sending(retry_failed_only=False),
        )
        self._start_btn.pack(side="left", padx=(0, 8))

        self._pause_btn = ctk.CTkButton(
            btn_bar,
            text="Tạm dừng",
            height=38,
            corner_radius=RADIUS_BUTTON,
            state="disabled",
            fg_color=COLOR_WARNING,
            hover_color=COLOR_WARNING_HOVER,
            command=self._toggle_pause,
        )
        self._pause_btn.pack(side="left", padx=(0, 8))

        self._cancel_btn = ctk.CTkButton(
            btn_bar,
            text="Hủy gửi",
            height=38,
            corner_radius=RADIUS_BUTTON,
            state="disabled",
            fg_color=COLOR_DANGER,
            hover_color=COLOR_DANGER_HOVER,
            command=self._cancel_sending,
        )
        self._cancel_btn.pack(side="left", padx=(0, 8))

        self._bounce_btn = ctk.CTkButton(
            btn_bar,
            text="Kiểm tra mail trả lại (Bounce)",
            height=38,
            corner_radius=RADIUS_BUTTON,
            state="disabled",
            fg_color=COLOR_PRIMARY,
            hover_color=COLOR_PRIMARY_HOVER,
            command=self._trigger_bounce_check,
        )
        self._bounce_btn.pack(side="left", padx=(0, 8))

        self._retry_btn = ctk.CTkButton(
            btn_bar,
            text="Gửi lại mail lỗi",
            height=38,
            corner_radius=RADIUS_BUTTON,
            state="disabled",
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=lambda: self._start_sending(retry_failed_only=True),
        )
        self._retry_btn.pack(side="left", padx=(0, 8))

        self._export_btn = ctk.CTkButton(
            btn_bar,
            text="Xuất báo cáo Excel/CSV",
            height=38,
            corner_radius=RADIUS_BUTTON,
            state="disabled",
            fg_color=COLOR_NEUTRAL_BTN,
            hover_color=COLOR_NEUTRAL_BTN_HOVER,
            text_color=COLOR_NEUTRAL_BTN_TEXT,
            command=self._export_report,
        )
        self._export_btn.pack(side="right")

    def _build_log_table(self) -> None:
        wrapper = glass_card(self)
        wrapper.grid(row=3, column=0, sticky="nsew", padx=22, pady=(6, 22))
        wrapper.grid_columnconfigure(0, weight=1)
        wrapper.grid_rowconfigure(0, weight=1)

        cols = ("stt", "email", "name", "contract", "sender", "status", "detail")
        self._tree = ttk.Treeview(wrapper, columns=cols, show="headings", style="Glass.Treeview")
        headings = [
            ("stt", "#", 44, "center", False),
            ("email", "Email nhận", 190, "w", True),
            ("name", "Họ và tên", 150, "w", True),
            ("contract", "Số CMND/CCCD", 125, "w", True),
            ("sender", "Tài khoản gửi", 180, "w", True),
            ("status", "Trạng thái", 150, "center", True),
            ("detail", "Chi tiết / Lý do lỗi", 260, "w", True),
        ]
        for col_id, label, width, anchor, stretch in headings:
            self._tree.heading(col_id, text=label)
            self._tree.column(col_id, width=width, anchor=anchor, stretch=stretch)

        y_scroll = ttk.Scrollbar(wrapper, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=y_scroll.set)
        self._tree.grid(row=0, column=0, sticky="nsew", padx=(12, 0), pady=12)
        y_scroll.grid(row=0, column=1, sticky="ns", padx=(0, 12), pady=12)

    def _load_config(self) -> None:
        cfg = self._app.app_state.send_config
        self._mode_var.set(cfg.mode)
        set_entry_text(self._delay_min_entry, str(cfg.delay_min_seconds))
        set_entry_text(self._delay_max_entry, str(cfg.delay_max_seconds))

    def _on_mode_change(self) -> None:
        is_single = self._mode_var.get() == "single"
        self._single_acc_menu.configure(state="normal" if is_single else "disabled")

    def _parse_send_config(self) -> tuple[SendConfig | None, str]:
        try:
            d_min = float(self._delay_min_entry.get().strip() or "0")
            d_max = float(self._delay_max_entry.get().strip() or "0")
        except ValueError:
            return None, "Thời gian delay phải là số (vd: 2 và 5)."

        mode = _parse_send_mode(self._mode_var.get())
        selected_id = ""
        if mode == "single":
            selected_id = self._label_to_account_id.get(self._single_acc_var.get(), "")
            if not selected_id:
                return None, "Vui lòng chọn 1 tài khoản đang bật để gửi."

        cfg = replace(
            self._app.app_state.send_config,
            mode=mode,
            selected_account_id=selected_id,
            delay_min_seconds=d_min,
            delay_max_seconds=d_max,
        )
        errors = validate_send_config(cfg)
        if errors:
            return None, "\n".join(errors)
        return cfg, ""

    def _cancel_auto_bounce_timer(self) -> None:
        if self._auto_bounce_job is not None:
            self.after_cancel(self._auto_bounce_job)
            self._auto_bounce_job = None

    def _prepare_run_ui(self, total: int, accounts: list[MailAccount]) -> None:
        self._cancel_auto_bounce_timer()
        self._is_sending = True
        self._pause_event.clear()
        self._cancel_event.clear()
        self._results = []
        self._row_iids = []
        self._run_accounts = list(accounts)
        self._run_date = dt.date.today()
        self._total_in_run = total
        self._processed_in_run = 0
        self._sent_in_run = 0
        self._failed_in_run = 0
        self._progress_bar.set(0)
        for item in self._tree.get_children():
            self._tree.delete(item)

        self._start_btn.configure(state="disabled")
        self._retry_btn.configure(state="disabled")
        self._bounce_btn.configure(state="disabled")
        self._export_btn.configure(state="disabled")
        self._pause_btn.configure(state="normal", text="Tạm dừng")
        self._cancel_btn.configure(state="normal")
        self._status_label.configure(text=f"Đang gửi 0/{total} email...")

    def _reset_run_buttons(self) -> None:
        self._is_sending = False
        self._start_btn.configure(state="normal")
        self._pause_btn.configure(state="disabled", text="Tạm dừng")
        self._cancel_btn.configure(state="disabled")
        self._export_btn.configure(state="normal" if self._results else "disabled")
        has_sent = any(r.status in ("sent", "bounced") for r in self._results)
        self._bounce_btn.configure(
            state="normal" if (has_sent and not self._is_checking_bounces) else "disabled"
        )
        has_retryable = any(r.status in ("failed", "cancelled", "bounced") for r in self._results)
        self._retry_btn.configure(state="normal" if has_retryable else "disabled")

    def _start_sending(self, *, retry_failed_only: bool) -> None:
        if self._is_sending:
            return

        enabled_accounts = [a for a in self._app.app_state.accounts if a.enabled]
        if not enabled_accounts:
            messagebox.showerror("Chưa có tài khoản gửi", "Hãy thêm và bật ít nhất 1 tài khoản email ở Bước 1.")
            return

        targets = self._resolve_targets(retry_failed_only)
        if not targets:
            messagebox.showerror("Chưa có người nhận", "Danh sách cần gửi đang trống.")
            return

        send_config, err = self._parse_send_config()
        if err or send_config is None:
            messagebox.showerror("Cấu hình chưa hợp lệ", err)
            return

        self._app.update_send_config(send_config)
        mode_desc = (
            f"Xoay vòng {len(enabled_accounts)} tài khoản"
            if send_config.mode == "round_robin"
            else f"1 tài khoản ({self._single_acc_var.get()})"
        )
        if not messagebox.askyesno(
            "Xác nhận gửi hàng loạt",
            f"Bạn sắp gửi {len(targets)} email.\n"
            f"Chế độ: {mode_desc}\n"
            f"Delay: {send_config.delay_min_seconds}s – {send_config.delay_max_seconds}s\n\n"
            "Bắt đầu gửi ngay?",
        ):
            return

        used_accounts = (
            [a for a in enabled_accounts if a.id == send_config.selected_account_id]
            if send_config.mode == "single"
            else enabled_accounts
        )
        self._prepare_run_ui(len(targets), used_accounts)
        state_snapshot = self._app.app_state

        def worker() -> None:
            try:
                summary = self._app.mailer_service.send_batch(
                    accounts=state_snapshot.accounts,
                    recipients=targets,
                    template=state_snapshot.template,
                    placeholder_config=state_snapshot.placeholder_config,
                    send_config=send_config,
                    on_progress=lambda res: self._event_queue.put(("progress", res)),
                    pause_event=self._pause_event,
                    cancel_event=self._cancel_event,
                )
                self._event_queue.put(("done", summary))
            except Exception as exc:
                self._event_queue.put(("error", str(exc)))

        threading.Thread(target=worker, daemon=True).start()
        self._ensure_polling()

    def _resolve_targets(self, retry_failed_only: bool) -> list[Recipient]:
        if not retry_failed_only:
            return list(self._app.recipients)
        retry_ids = {
            r.recipient_id for r in self._results if r.status in ("failed", "cancelled", "bounced")
        }
        return [r for r in self._app.recipients if r.id in retry_ids]

    def _ensure_polling(self) -> None:
        if self._poll_job is None and not self._closing:
            self._poll_job = self.after(100, self._poll_events)

    def _poll_events(self) -> None:
        self._poll_job = None
        if self._closing or not self.winfo_exists():
            return

        while True:
            try:
                kind, payload = self._event_queue.get_nowait()
            except queue.Empty:
                break

            if kind == "progress" and isinstance(payload, SendResult):
                self._handle_progress(payload)
            elif kind == "done" and isinstance(payload, SendSummary):
                self._handle_done(payload)
            elif kind == "error":
                self._handle_error(str(payload))
            elif kind == "bounce_done" and isinstance(payload, tuple):
                notices, warnings, manual = payload
                self._handle_bounce_results(notices, warnings, manual=bool(manual))

        if self._is_sending or self._is_checking_bounces:
            self._poll_job = self.after(100, self._poll_events)

    @staticmethod
    def _status_display(status: str) -> str:
        return {
            "sent": "✓ Đã gửi đi",
            "bounced": "✗ Bị trả lại (Bounce)",
            "failed": "✗ Thất bại",
            "cancelled": "Đã hủy",
        }.get(status, status)

    def _handle_progress(self, result: SendResult) -> None:
        self._results.append(result)
        self._processed_in_run += 1
        if result.status == "sent":
            self._sent_in_run += 1
        elif result.status == "failed":
            self._failed_in_run += 1

        self._progress_bar.set(self._processed_in_run / max(1, self._total_in_run))
        iid = self._tree.insert(
            "",
            "end",
            values=(
                self._processed_in_run,
                result.recipient_email,
                result.recipient_name,
                result.contract_number,
                result.sender_email,
                self._status_display(result.status),
                result.error_message,
            ),
        )
        self._row_iids.append(iid)
        self._tree.yview_moveto(1.0)
        self._status_label.configure(
            text=(
                f"Đang gửi {self._processed_in_run}/{self._total_in_run}  •  "
                f"Đã gửi đi: {self._sent_in_run}  •  Thất bại: {self._failed_in_run}"
            )
        )

    def _handle_done(self, summary: SendSummary) -> None:
        self._reset_run_buttons()
        if summary.sent > 0 and self._auto_bounce_var.get():
            self._status_label.configure(
                text=(
                    f"Đã gửi {summary.sent}/{summary.total} email lên máy chủ SMTP. "
                    "Đang đợi 15 giây để tự động quét Hộp thư đến tìm mail bị trả lại (Bounce)..."
                )
            )
            self._auto_bounce_job = self.after(
                AUTO_BOUNCE_DELAY_MS, lambda: self._run_bounce_check(manual=False)
            )
        else:
            self._refresh_summary_status()
            messagebox.showinfo(
                "Hoàn tất đợt gửi",
                f"Đã gửi đi: {summary.sent}/{summary.total}\n"
                f"Thất bại: {summary.failed}\n"
                f"Đã hủy: {summary.cancelled}",
            )

    def _trigger_bounce_check(self) -> None:
        self._cancel_auto_bounce_timer()
        self._run_bounce_check(manual=True)

    def _run_bounce_check(self, *, manual: bool) -> None:
        self._auto_bounce_job = None
        if self._closing or self._is_checking_bounces or self._is_sending:
            return

        sent_emails = [r.recipient_email for r in self._results if r.status in ("sent", "bounced")]
        if not sent_emails:
            return

        accounts = self._run_accounts or [a for a in self._app.app_state.accounts if a.enabled]
        if not accounts:
            return

        self._is_checking_bounces = True
        self._bounce_btn.configure(state="disabled", text="Đang quét hộp thư...")
        self._status_label.configure(
            text="Đang kiểm tra Hộp thư đến (IMAP) để phát hiện các email bị trả lại (550 / Bounce)..."
        )
        run_date = self._run_date

        def worker() -> None:
            try:
                notices, warnings = self._app.bounce_checker.check_bounces(
                    accounts=accounts,
                    target_emails=sent_emails,
                    since_date=run_date,
                )
            except Exception as exc:
                notices, warnings = {}, [f"Lỗi kiểm tra Bounce: {exc}"]
            self._event_queue.put(("bounce_done", (notices, warnings, manual)))

        threading.Thread(target=worker, daemon=True).start()
        self._ensure_polling()

    def _handle_bounce_results(
        self,
        notices: dict[str, BounceNotice],
        warnings: list[str],
        *,
        manual: bool,
    ) -> None:
        self._is_checking_bounces = False
        self._bounce_btn.configure(text="Kiểm tra mail trả lại (Bounce)")

        updated_count = 0
        for idx, res in enumerate(self._results):
            notice = notices.get(res.recipient_email.strip().lower())
            if notice and res.status in ("sent", "bounced"):
                updated = replace(res, status="bounced", error_message=notice.reason)
                self._results[idx] = updated
                if idx < len(self._row_iids):
                    self._tree.item(
                        self._row_iids[idx],
                        values=(
                            idx + 1,
                            updated.recipient_email,
                            updated.recipient_name,
                            updated.contract_number,
                            updated.sender_email,
                            self._status_display(updated.status),
                            updated.error_message,
                        ),
                    )
                updated_count += 1

        self._reset_run_buttons()
        self._refresh_summary_status(warnings=warnings)

        bounced_total = sum(1 for r in self._results if r.status == "bounced")
        sent_ok = sum(1 for r in self._results if r.status == "sent")
        failed = sum(1 for r in self._results if r.status == "failed")

        if manual or bounced_total > 0 or warnings:
            warn_text = ("\n\nCảnh báo IMAP:\n" + "\n".join(warnings)) if warnings else ""
            messagebox.showinfo(
                "Kết quả kiểm tra mail trả lại (Bounce)",
                f"Đã gửi thành công (không bị trả lại): {sent_ok}/{len(self._results)}\n"
                f"Bị trả lại (Bounce / email không tồn tại): {bounced_total}\n"
                f"Lỗi SMTP trực tiếp: {failed}{warn_text}",
            )

    def _refresh_summary_status(self, warnings: list[str] | None = None) -> None:
        total = len(self._results)
        sent_ok = sum(1 for r in self._results if r.status == "sent")
        bounced = sum(1 for r in self._results if r.status == "bounced")
        failed = sum(1 for r in self._results if r.status == "failed")
        cancelled = sum(1 for r in self._results if r.status == "cancelled")
        suffix = f"  •  ⚠ {warnings[0]}" if warnings else ""
        self._status_label.configure(
            text=(
                f"Tổng: {total}  •  Thành công: {sent_ok}  •  "
                f"Bị trả lại (Bounce): {bounced}  •  Thất bại: {failed}  •  Hủy: {cancelled}{suffix}"
            )
        )

    def _handle_error(self, message: str) -> None:
        self._reset_run_buttons()
        self._status_label.configure(text=f"Lỗi: {message}")
        messagebox.showerror("Lỗi gửi mail", message)

    def _toggle_pause(self) -> None:
        if not self._is_sending:
            return
        if self._pause_event.is_set():
            self._pause_event.clear()
            self._pause_btn.configure(text="Tạm dừng")
            self._status_label.configure(text="Đã tiếp tục gửi...")
        else:
            self._pause_event.set()
            self._pause_btn.configure(text="Tiếp tục")
            self._status_label.configure(text="Đang tạm dừng...")

    def _cancel_sending(self) -> None:
        if not self._is_sending:
            return
        if messagebox.askyesno("Hủy đợt gửi", "Dừng gửi các email còn lại?") and self._is_sending:
            self._cancel_event.set()
            self._pause_event.clear()

    def _export_report(self) -> None:
        if not self._results:
            return
        file_path = filedialog.asksaveasfilename(
            title="Xuất báo cáo gửi mail",
            defaultextension=".xlsx",
            initialfile="bao_cao_gui_mail.xlsx",
            filetypes=[("Excel Workbook", "*.xlsx"), ("CSV (UTF-8)", "*.csv")],
        )
        if not file_path:
            return
        target = Path(file_path)
        try:
            if target.suffix.lower() == ".csv":
                export_report_csv(target, self._results)
            else:
                export_report_xlsx(target, self._results)
            messagebox.showinfo("Đã xuất báo cáo", f"Báo cáo đã được lưu tại:\n{file_path}")
        except OSError as exc:
            messagebox.showerror("Lỗi xuất báo cáo", str(exc))

    def shutdown(self) -> None:
        self._closing = True
        self._cancel_auto_bounce_timer()
        self._cancel_event.set()
        self._pause_event.clear()
        if self._poll_job is not None:
            self.after_cancel(self._poll_job)
            self._poll_job = None

    @staticmethod
    def _build_account_labels(accounts: list[MailAccount]) -> tuple[list[str], dict[str, str]]:
        email_counts: dict[str, int] = {}
        for acc in accounts:
            email_counts[acc.email] = email_counts.get(acc.email, 0) + 1

        labels: list[str] = []
        mapping: dict[str, str] = {}
        for acc in accounts:
            label = (
                f"{acc.email} ({acc.smtp_host})"
                if email_counts[acc.email] > 1
                else acc.email
            )
            labels.append(label)
            mapping[label] = acc.id
        return labels, mapping

    def refresh(self) -> None:
        enabled = [a for a in self._app.app_state.accounts if a.enabled]
        capacity = sum(a.max_per_run for a in enabled)
        self._overview_label.configure(
            text=(
                f"Tài khoản đang bật: {len(enabled)} (giới hạn {capacity} mail/đợt)  •  "
                f"Người nhận: {len(self._app.recipients)}"
            )
        )
        labels, mapping = self._build_account_labels(enabled)
        self._label_to_account_id = mapping
        display_values = labels or ["(Chưa có tài khoản)"]
        self._single_acc_menu.configure(values=display_values)

        saved_id = self._app.app_state.send_config.selected_account_id
        matched_label = next((lbl for lbl, aid in mapping.items() if aid == saved_id), None)
        if matched_label:
            self._single_acc_var.set(matched_label)
        elif self._single_acc_var.get() not in display_values:
            self._single_acc_var.set(display_values[0])
        self._on_mode_change()
