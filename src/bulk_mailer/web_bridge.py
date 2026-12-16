"""Thread-safe JS <-> Python API bridge for the mailer.togn WebView2 desktop UI."""

from __future__ import annotations

import datetime as dt
import logging
import threading
import uuid
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from keyring.errors import KeyringError

from bulk_mailer import APP_NAME, __version__
from bulk_mailer.bounce_checker import BounceCheckerService, BounceNotice
from bulk_mailer.config_store import ConfigStore
from bulk_mailer.credential_store import CredentialStore, KeyringCredentialStore
from bulk_mailer.mailer_service import BulkMailerService
from bulk_mailer.models import (
    DEFAULT_EXCEL_COLUMNS,
    SMTP_PRESETS,
    WELCOME_VINA_BODY,
    WELCOME_VINA_SUBJECT,
    AppState,
    EmailTemplate,
    MailAccount,
    PlaceholderConfig,
    Recipient,
    SecurityMode,
    SendConfig,
    SendMode,
    SendResult,
)
from bulk_mailer.recipient_io import (
    export_report_csv,
    export_report_xlsx,
    export_sample_xlsx,
    import_recipients_with_headers,
)
from bulk_mailer.template_engine import (
    detect_placeholders,
    render_email_for_recipient,
    sanitize_html_for_preview,
)
from bulk_mailer.validators import validate_account, validate_email, validate_send_config

logger = logging.getLogger(__name__)

SAMPLE_HTML_TEMPLATE = """<div style="font-family: 'Plus Jakarta Sans', 'Segoe UI', Arial, sans-serif; color: #0f172a; line-height: 1.65; max-width: 640px; margin: 0 auto; border: 1px solid #ccfbf1; border-radius: 14px; padding: 28px; background: #ffffff;">
  <h2 style="color: #0d9488; margin-top: 0; font-size: 19px;">Đề nghị phối hợp xác minh nhân sự</h2>
  <p><strong>Kính gửi: [Tên công ty]</strong></p>
  <p>Lời đầu tiên, Phòng Giải Pháp – Công ty TNHH Mua Bán Nợ Welcome Vina (WELCOME VINA DTC) xin gửi tới Quý Công ty lời chúc sức khỏe và lời chào trân trọng.</p>
  <p>Hiện nay, WELCOME VINA DTC là đơn vị nhận chuyển nhượng hợp pháp khoản vay của <strong>ÔNG/BÀ [Họ và tên]</strong> (Số CMND/CCCD: <strong>[Số CMND/CCCD]</strong>, sinh ngày: <strong>[Ngày tháng năm sinh]</strong>).</p>
  <p>Kính nhờ Quý Công ty xác minh tình trạng công tác hiện tại và chuyển thông báo này tới <strong>ÔNG/BÀ [Họ và tên]</strong>.</p>
  <hr style="border: none; border-top: 1px solid #e2e8f0; margin: 22px 0;">
  <p style="font-size: 13px; color: #475569; margin-bottom: 0;"><strong>CÔNG TY TNHH MUA BÁN NỢ WELCOME VINA</strong><br>Người liên hệ: Ông Huy – Trưởng nhóm Giải pháp (SĐT: 0395.235.532)</p>
</div>"""


def _parse_security(value: str) -> SecurityMode:
    if value == "STARTTLS":
        return "STARTTLS"
    if value == "NONE":
        return "NONE"
    return "SSL"


def _parse_send_mode(value: str) -> SendMode:
    return "single" if value == "single" else "round_robin"


class MailerWebBridge:
    """Exposes clean, validated JSON methods to the pywebview frontend."""

    def __init__(
        self,
        *,
        config_store: ConfigStore | None = None,
        credential_store: CredentialStore | None = None,
        mailer_service: BulkMailerService | None = None,
        bounce_checker: BounceCheckerService | None = None,
    ) -> None:
        self._config_store = config_store or ConfigStore()
        self._creds = credential_store or KeyringCredentialStore()
        self._mailer = mailer_service or BulkMailerService(self._creds)
        self._bounce_checker = bounce_checker or BounceCheckerService(self._creds)

        self._window: Any = None
        self._lock = threading.Lock()
        self._state: AppState = self._config_store.load()
        self._recipients: list[Recipient] = []
        self._excel_columns: tuple[str, ...] = DEFAULT_EXCEL_COLUMNS

        # Live sending & bounce check state (polled smoothly by frontend)
        self._is_sending = False
        self._is_checking_bounces = False
        self._pause_event = threading.Event()
        self._cancel_event = threading.Event()
        self._results: list[SendResult] = []
        self._run_accounts: list[MailAccount] = []
        self._run_date: dt.date = dt.date.today()
        self._total_in_run = 0
        self._last_error = ""
        self._bounce_warnings: list[str] = []
        self._auto_bounce_pending = False

    def attach_window(self, window: Any) -> None:
        self._window = window

    def _persist(self) -> None:
        try:
            self._config_store.save(self._state)
        except OSError:
            logger.exception("Failed to save config to %s", self._config_store.path)

    # ------------------------------------------------------------------
    # Bootstrap & State
    # ------------------------------------------------------------------
    def get_initial_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "appName": APP_NAME,
                "version": __version__,
                "presets": [asdict(p) for p in SMTP_PRESETS],
                "accounts": self._serialize_accounts(),
                "excelColumns": list(self._excel_columns),
                "recipients": self._serialize_recipients(),
                "template": asdict(self._state.template),
                "placeholderConfig": asdict(self._state.placeholder_config),
                "sendConfig": asdict(self._state.send_config),
                "welcomeVinaTemplate": {
                    "subject": WELCOME_VINA_SUBJECT,
                    "body": WELCOME_VINA_BODY,
                    "is_html": False,
                },
                "sampleHtmlTemplate": {
                    "subject": WELCOME_VINA_SUBJECT,
                    "body": SAMPLE_HTML_TEMPLATE,
                    "is_html": True,
                },
            }

    def _serialize_accounts(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for acc in self._state.accounts:
            data = asdict(acc)
            data["has_password"] = self._creds.has_password(acc.id)
            items.append(data)
        return items

    def _serialize_recipients(self) -> list[dict[str, Any]]:
        tpl = self._state.template
        cfg = self._state.placeholder_config
        items: list[dict[str, Any]] = []
        for rec in self._recipients:
            col_map = rec.column_dict()
            valid = True
            issue = ""
            if not validate_email(rec.email):
                valid = False
                issue = "Email không hợp lệ"
            else:
                try:
                    render_email_for_recipient(tpl, rec, cfg)
                except ValueError as exc:
                    valid = False
                    issue = str(exc)
            items.append(
                {
                    "id": rec.id,
                    "email": rec.email,
                    "full_name": rec.full_name,
                    "contract_number": rec.contract_number,
                    "columns": col_map,
                    "valid": valid,
                    "issue": issue,
                }
            )
        return items

    # ------------------------------------------------------------------
    # Accounts API
    # ------------------------------------------------------------------
    def _account_from_payload(self, payload: dict[str, Any]) -> tuple[MailAccount | None, str]:
        try:
            port = int(str(payload.get("smtp_port", 465)).strip() or "0")
        except ValueError:
            return None, "Cổng SMTP phải là số nguyên (vd: 465 hoặc 587)."
        try:
            max_per_run = int(str(payload.get("max_per_run", 100)).strip() or "100")
        except ValueError:
            return None, "Giới hạn số mail mỗi đợt phải là số nguyên."

        acc_id = str(payload.get("id") or "").strip() or f"acc-{uuid.uuid4().hex}"
        account = MailAccount(
            id=acc_id,
            email=str(payload.get("email") or "").strip(),
            display_name=str(payload.get("display_name") or "").strip(),
            smtp_host=str(payload.get("smtp_host") or "").strip(),
            smtp_port=port,
            security=_parse_security(str(payload.get("security") or "SSL")),
            username=str(payload.get("username") or "").strip(),
            enabled=bool(payload.get("enabled", True)),
            max_per_run=max_per_run,
        )
        errors = validate_account(account)
        if errors:
            return None, " ".join(errors)
        return account, ""

    def save_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        account, error = self._account_from_payload(payload)
        if error or account is None:
            return {"ok": False, "error": error}

        raw_password = str(payload.get("password") or "")
        is_edit = bool(str(payload.get("id") or "").strip())
        has_existing_pw = is_edit and self._creds.has_password(account.id)
        if not raw_password and not has_existing_pw:
            return {"ok": False, "error": "Vui lòng nhập App Password / mật khẩu SMTP."}

        if raw_password:
            try:
                self._creds.set_password(account.id, raw_password)
            except KeyringError as exc:
                return {"ok": False, "error": f"Không lưu được mật khẩu vào hệ điều hành: {exc}"}

        with self._lock:
            existing = list(self._state.accounts)
            updated = [account if a.id == account.id else a for a in existing]
            if all(a.id != account.id for a in existing):
                updated.append(account)
            self._state = replace(self._state, accounts=tuple(updated))
            self._persist()
            accounts_out = self._serialize_accounts()

        return {"ok": True, "accounts": accounts_out, "savedId": account.id}

    def toggle_account(self, account_id: str, enabled: bool) -> dict[str, Any]:
        with self._lock:
            updated = tuple(
                replace(a, enabled=bool(enabled)) if a.id == account_id else a
                for a in self._state.accounts
            )
            self._state = replace(self._state, accounts=updated)
            self._persist()
            return {"ok": True, "accounts": self._serialize_accounts()}

    def delete_account(self, account_id: str) -> dict[str, Any]:
        with self._lock:
            remaining = tuple(a for a in self._state.accounts if a.id != account_id)
            self._state = replace(self._state, accounts=remaining)
            self._persist()
            accounts_out = self._serialize_accounts()

        warning = ""
        try:
            self._creds.delete_password(account_id)
        except KeyringError as exc:
            warning = f"Đã xóa tài khoản nhưng không xóa được mật khẩu khỏi kho hệ điều hành: {exc}"
        return {"ok": True, "accounts": accounts_out, "warning": warning}

    def test_account_connection(self, payload: dict[str, Any]) -> dict[str, Any]:
        account, error = self._account_from_payload(payload)
        if error or account is None:
            return {"ok": False, "message": error}

        raw_pw = str(payload.get("password") or "")
        password_override: str | None = raw_pw if raw_pw else None
        ok, message = self._mailer.test_connection(account, password_override=password_override)
        return {"ok": ok, "message": message}

    # ------------------------------------------------------------------
    # Recipients & Excel API
    # ------------------------------------------------------------------
    def pick_and_import_excel(self, replace_existing: bool = True) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "Cửa sổ ứng dụng chưa sẵn sàng."}
        import webview

        result = self._window.create_file_dialog(
            webview.OPEN_DIALOG,
            allow_multiple=False,
            file_types=(
                "Excel & CSV (*.xlsx;*.xls;*.xlsm;*.csv)",
                "All files (*.*)",
            ),
        )
        if not result:
            return {"ok": False, "cancelled": True}
        return self.import_excel_from_path(str(result[0]), replace_existing=replace_existing)

    def import_excel_from_path(self, file_path: str, replace_existing: bool = True) -> dict[str, Any]:
        try:
            headers, imported = import_recipients_with_headers(Path(file_path))
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

        if not imported:
            return {"ok": False, "error": "Không tìm thấy dòng dữ liệu nào trong file."}

        with self._lock:
            if replace_existing or not self._recipients:
                self._recipients = list(imported)
                self._excel_columns = headers or DEFAULT_EXCEL_COLUMNS
            else:
                self._recipients = [*self._recipients, *imported]
                if headers and self._excel_columns == DEFAULT_EXCEL_COLUMNS:
                    self._excel_columns = headers
            return {
                "ok": True,
                "importedCount": len(imported),
                "excelColumns": list(self._excel_columns),
                "recipients": self._serialize_recipients(),
            }

    def export_sample_excel(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "Cửa sổ ứng dụng chưa sẵn sàng."}
        import webview

        dest = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename="mau_danh_sach_mailer_togn.xlsx",
            file_types=("Excel Workbook (*.xlsx)",),
        )
        if not dest:
            return {"ok": False, "cancelled": True}
        target = Path(dest if isinstance(dest, str) else dest[0])
        if target.suffix.lower() != ".xlsx":
            target = target.with_suffix(".xlsx")
        try:
            export_sample_xlsx(target)
            return {"ok": True, "path": str(target)}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def upsert_recipient(self, payload: dict[str, Any]) -> dict[str, Any]:
        email = str(payload.get("email") or "").strip()
        if not validate_email(email):
            return {"ok": False, "error": "Vui lòng nhập địa chỉ Email nhận hợp lệ."}

        full_name = str(payload.get("full_name") or "").strip()
        contract_number = str(payload.get("contract_number") or "").strip()
        raw_cols = payload.get("columns") or {}
        if not isinstance(raw_cols, dict):
            raw_cols = {}

        # Merge canonical 5 columns cleanly
        merged_cols: dict[str, str] = {str(k): str(v).strip() for k, v in raw_cols.items() if str(k).strip()}
        if "Họ và tên" in self._excel_columns or full_name:
            merged_cols.setdefault("Họ và tên", full_name)
            if full_name:
                merged_cols["Họ và tên"] = full_name
        if "Số CMND/CCCD" in self._excel_columns or contract_number:
            merged_cols.setdefault("Số CMND/CCCD", contract_number)
            if contract_number:
                merged_cols["Số CMND/CCCD"] = contract_number
        if "Email cty" in self._excel_columns:
            merged_cols["Email cty"] = email

        rec_id = str(payload.get("id") or "").strip()
        with self._lock:
            if rec_id:
                updated_list = [
                    Recipient(
                        id=r.id,
                        email=email,
                        full_name=full_name or merged_cols.get("Họ và tên", ""),
                        contract_number=contract_number or merged_cols.get("Số CMND/CCCD", ""),
                        extra_fields=r.extra_fields,
                        columns=tuple(merged_cols.items()),
                    )
                    if r.id == rec_id
                    else r
                    for r in self._recipients
                ]
                self._recipients = updated_list
            else:
                new_rec = Recipient(
                    id=uuid.uuid4().hex,
                    email=email,
                    full_name=full_name or merged_cols.get("Họ và tên", ""),
                    contract_number=contract_number or merged_cols.get("Số CMND/CCCD", ""),
                    columns=tuple(merged_cols.items()),
                )
                self._recipients.append(new_rec)
            return {
                "ok": True,
                "excelColumns": list(self._excel_columns),
                "recipients": self._serialize_recipients(),
            }

    def delete_recipients(self, ids: list[str]) -> dict[str, Any]:
        id_set = set(ids)
        with self._lock:
            self._recipients = [r for r in self._recipients if r.id not in id_set]
            return {"ok": True, "recipients": self._serialize_recipients()}

    def clear_recipients(self) -> dict[str, Any]:
        with self._lock:
            self._recipients = []
            self._excel_columns = DEFAULT_EXCEL_COLUMNS
            return {
                "ok": True,
                "excelColumns": list(self._excel_columns),
                "recipients": [],
            }

    # ------------------------------------------------------------------
    # Composer & Preview API
    # ------------------------------------------------------------------
    def save_template(self, payload: dict[str, Any]) -> dict[str, Any]:
        template = EmailTemplate(
            subject=str(payload.get("subject") or ""),
            body=str(payload.get("body") or ""),
            is_html=bool(payload.get("is_html", False)),
        )
        allow_fallback = bool(payload.get("allow_empty_fallback", False))
        with self._lock:
            cfg = replace(self._state.placeholder_config, allow_empty_fallback=allow_fallback)
            self._state = replace(self._state, template=template, placeholder_config=cfg)
            self._persist()
            recipients = self._serialize_recipients()
        return {"ok": True, "recipients": recipients}

    def preview_email(self, payload: dict[str, Any]) -> dict[str, Any]:
        template = EmailTemplate(
            subject=str(payload.get("subject") or ""),
            body=str(payload.get("body") or ""),
            is_html=bool(payload.get("is_html", False)),
        )
        allow_fallback = bool(payload.get("allow_empty_fallback", False))
        index = int(payload.get("index", 0) or 0)

        with self._lock:
            cfg = replace(self._state.placeholder_config, allow_empty_fallback=allow_fallback)
            enabled_accounts = [a for a in self._state.accounts if a.enabled]
            total = len(self._recipients)
            if total == 0:
                recipient = Recipient(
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
                is_sample = True
                safe_index = 0
            else:
                safe_index = max(0, min(index, total - 1))
                recipient = self._recipients[safe_index]
                is_sample = False

        sender_preview = (
            enabled_accounts[safe_index % len(enabled_accounts)].email
            if enabled_accounts
            else "(Chưa bật tài khoản gửi)"
        )
        used_tokens = list(detect_placeholders(template, cfg))

        try:
            rendered = render_email_for_recipient(template, recipient, cfg)
            safe_html = sanitize_html_for_preview(rendered.body) if rendered.is_html else ""
            return {
                "ok": True,
                "isSample": is_sample,
                "index": safe_index,
                "total": total,
                "senderEmail": sender_preview,
                "recipientEmail": recipient.email,
                "subject": rendered.subject,
                "body": rendered.body,
                "safeHtml": safe_html,
                "isHtml": rendered.is_html,
                "usedTokens": used_tokens,
            }
        except ValueError as exc:
            return {
                "ok": False,
                "isSample": is_sample,
                "index": safe_index,
                "total": total,
                "senderEmail": sender_preview,
                "recipientEmail": recipient.email,
                "error": str(exc),
                "usedTokens": used_tokens,
            }

    # ------------------------------------------------------------------
    # Bulk Sending & IMAP Bounce Check API
    # ------------------------------------------------------------------
    def start_sending(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if self._is_sending:
                return {"ok": False, "error": "Đang trong quá trình gửi."}

            enabled_accounts = [a for a in self._state.accounts if a.enabled]
            if not enabled_accounts:
                return {"ok": False, "error": "Hãy thêm và bật ít nhất 1 tài khoản gửi ở Tab 1."}

            retry_only = bool(payload.get("retry_failed_only", False))
            if retry_only:
                retry_ids = {
                    r.recipient_id
                    for r in self._results
                    if r.status in ("failed", "cancelled", "bounced")
                }
                targets = [r for r in self._recipients if r.id in retry_ids]
            else:
                targets = list(self._recipients)

            if not targets:
                return {"ok": False, "error": "Danh sách người nhận đang trống."}

            try:
                d_min = float(str(payload.get("delay_min_seconds", 2.0)).strip() or "0")
                d_max = float(str(payload.get("delay_max_seconds", 5.0)).strip() or "0")
            except ValueError:
                return {"ok": False, "error": "Thời gian delay phải là số hợp lệ."}

            mode = _parse_send_mode(str(payload.get("mode") or "round_robin"))
            selected_id = str(payload.get("selected_account_id") or "").strip()
            if mode == "single" and not any(a.id == selected_id for a in enabled_accounts):
                return {"ok": False, "error": "Vui lòng chọn 1 tài khoản đang bật để gửi."}

            send_cfg = replace(
                self._state.send_config,
                mode=mode,
                selected_account_id=selected_id,
                delay_min_seconds=d_min,
                delay_max_seconds=d_max,
            )
            cfg_errors = validate_send_config(send_cfg)
            if cfg_errors:
                return {"ok": False, "error": " ".join(cfg_errors)}

            # Sync latest template edits before sending
            if "template" in payload and isinstance(payload["template"], dict):
                tpl_in = payload["template"]
                self._state = replace(
                    self._state,
                    template=EmailTemplate(
                        subject=str(tpl_in.get("subject") or ""),
                        body=str(tpl_in.get("body") or ""),
                        is_html=bool(tpl_in.get("is_html", False)),
                    ),
                    placeholder_config=replace(
                        self._state.placeholder_config,
                        allow_empty_fallback=bool(tpl_in.get("allow_empty_fallback", False)),
                    ),
                )

            self._state = replace(self._state, send_config=send_cfg)
            self._persist()

            used_accounts = (
                [a for a in enabled_accounts if a.id == selected_id]
                if mode == "single"
                else enabled_accounts
            )

            self._is_sending = True
            self._pause_event.clear()
            self._cancel_event.clear()
            self._results = []
            self._run_accounts = list(used_accounts)
            self._run_date = dt.date.today()
            self._total_in_run = len(targets)
            self._last_error = ""
            self._bounce_warnings = []
            self._auto_bounce_pending = bool(payload.get("auto_check_bounce", True))

            state_snapshot = self._state

        def _worker() -> None:
            try:
                self._mailer.send_batch(
                    accounts=state_snapshot.accounts,
                    recipients=targets,
                    template=state_snapshot.template,
                    placeholder_config=state_snapshot.placeholder_config,
                    send_config=send_cfg,
                    on_progress=self._on_progress,
                    pause_event=self._pause_event,
                    cancel_event=self._cancel_event,
                )
            except Exception as exc:
                logger.exception("Bulk send worker error")
                with self._lock:
                    self._last_error = str(exc)
            finally:
                with self._lock:
                    self._is_sending = False

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True, "total": len(targets)}

    def _on_progress(self, result: SendResult) -> None:
        with self._lock:
            self._results.append(result)

    def toggle_pause(self) -> dict[str, Any]:
        if not self._is_sending:
            return {"ok": False, "paused": False}
        if self._pause_event.is_set():
            self._pause_event.clear()
            return {"ok": True, "paused": False}
        self._pause_event.set()
        return {"ok": True, "paused": True}

    def cancel_sending(self) -> dict[str, Any]:
        self._cancel_event.set()
        self._pause_event.clear()
        return {"ok": True}

    def check_bounces_now(self) -> dict[str, Any]:
        with self._lock:
            if self._is_sending or self._is_checking_bounces:
                return {"ok": False, "error": "Đang bận xử lý."}
            sent_emails = [
                r.recipient_email for r in self._results if r.status in ("sent", "bounced")
            ]
            if not sent_emails:
                return {"ok": False, "error": "Chưa có email nào đã gửi để kiểm tra Bounce."}
            accounts = list(self._run_accounts) or [
                a for a in self._state.accounts if a.enabled
            ]
            run_date = self._run_date
            self._is_checking_bounces = True
            self._auto_bounce_pending = False
            self._bounce_warnings = []

        def _worker() -> None:
            try:
                notices, warnings = self._bounce_checker.check_bounces(
                    accounts=accounts,
                    target_emails=sent_emails,
                    since_date=run_date,
                )
            except Exception as exc:
                notices, warnings = {}, [f"Lỗi kiểm tra Bounce: {exc}"]

            with self._lock:
                self._apply_bounces_locked(notices)
                self._bounce_warnings = warnings
                self._is_checking_bounces = False

        threading.Thread(target=_worker, daemon=True).start()
        return {"ok": True}

    def _apply_bounces_locked(self, notices: dict[str, BounceNotice]) -> None:
        for idx, res in enumerate(self._results):
            notice = notices.get(res.recipient_email.strip().lower())
            if notice and res.status in ("sent", "bounced"):
                self._results[idx] = replace(res, status="bounced", error_message=notice.reason)

    def get_send_status(self) -> dict[str, Any]:
        with self._lock:
            sent_ok = sum(1 for r in self._results if r.status == "sent")
            bounced = sum(1 for r in self._results if r.status == "bounced")
            failed = sum(1 for r in self._results if r.status == "failed")
            cancelled = sum(1 for r in self._results if r.status == "cancelled")
            return {
                "isSending": self._is_sending,
                "isPaused": self._pause_event.is_set(),
                "isCheckingBounces": self._is_checking_bounces,
                "autoBouncePending": self._auto_bounce_pending,
                "total": self._total_in_run,
                "processed": len(self._results),
                "sent": sent_ok,
                "bounced": bounced,
                "failed": failed,
                "cancelled": cancelled,
                "lastError": self._last_error,
                "bounceWarnings": list(self._bounce_warnings),
                "results": [asdict(r) for r in self._results],
            }

    def export_report(self) -> dict[str, Any]:
        if self._window is None:
            return {"ok": False, "error": "Cửa sổ ứng dụng chưa sẵn sàng."}
        with self._lock:
            snapshot = list(self._results)
        if not snapshot:
            return {"ok": False, "error": "Chưa có kết quả gửi để xuất báo cáo."}

        import webview

        dest = self._window.create_file_dialog(
            webview.SAVE_DIALOG,
            save_filename="bao_cao_mailer_togn.xlsx",
            file_types=("Excel Workbook (*.xlsx)", "CSV UTF-8 (*.csv)"),
        )
        if not dest:
            return {"ok": False, "cancelled": True}
        target = Path(dest if isinstance(dest, str) else dest[0])
        try:
            if target.suffix.lower() == ".csv":
                export_report_csv(target, snapshot)
            else:
                if target.suffix.lower() != ".xlsx":
                    target = target.with_suffix(".xlsx")
                export_report_xlsx(target, snapshot)
            return {"ok": True, "path": str(target)}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def shutdown(self) -> None:
        self._cancel_event.set()
        self._pause_event.clear()
        self._persist()
