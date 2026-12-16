"""Main CustomTkinter application shell with Liquid Glass design."""

from __future__ import annotations

import logging
from dataclasses import replace
from tkinter import ttk

import customtkinter as ctk

from bulk_mailer import __version__
from bulk_mailer.bounce_checker import BounceCheckerService
from bulk_mailer.config_store import ConfigStore
from bulk_mailer.credential_store import CredentialStore, KeyringCredentialStore
from bulk_mailer.mailer_service import BulkMailerService
from bulk_mailer.models import (
    DEFAULT_EXCEL_COLUMNS,
    AppState,
    EmailTemplate,
    MailAccount,
    PlaceholderConfig,
    Recipient,
    SendConfig,
)
from bulk_mailer.ui.accounts_view import AccountsView
from bulk_mailer.ui.composer_view import ComposerView
from bulk_mailer.ui.recipients_view import RecipientsView
from bulk_mailer.ui.send_view import SendView
from bulk_mailer.ui.theme import (
    COLOR_CANVAS,
    COLOR_GLASS_BORDER,
    COLOR_MUTED,
    COLOR_NAV_HOVER,
    COLOR_PRIMARY,
    COLOR_PRIMARY_HOVER,
    COLOR_SIDEBAR,
    COLOR_TEXT,
    FONT_BODY,
    FONT_BRAND,
    FONT_SMALL,
    RADIUS_BUTTON,
    RADIUS_CARD,
    RADIUS_PILL,
    apply_windows_glass_effect,
    configure_glass_treeview,
    glass_subcard,
)

logger = logging.getLogger(__name__)


class BulkMailerApp(ctk.CTk):
    """Top-level Liquid Glass desktop window coordinating all 4 workflow views."""

    def __init__(
        self,
        *,
        config_store: ConfigStore | None = None,
        credential_store: CredentialStore | None = None,
    ) -> None:
        super().__init__(fg_color=COLOR_CANVAS)
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.title(f"Bulk Mailer Pro — Liquid Glass (v{__version__})")
        self.geometry("1280x790")
        self.minsize(1080, 700)

        self._ttk_style = ttk.Style(self)
        configure_glass_treeview(self._ttk_style)

        self.config_store = config_store or ConfigStore()
        self.credential_store = credential_store or KeyringCredentialStore()
        self.mailer_service = BulkMailerService(self.credential_store)
        self.bounce_checker = BounceCheckerService(self.credential_store)

        self.app_state: AppState = self.config_store.load()
        self.recipients: list[Recipient] = []
        self.excel_columns: tuple[str, ...] = DEFAULT_EXCEL_COLUMNS

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._nav_buttons: dict[str, ctk.CTkButton] = {}
        self._views: dict[str, ctk.CTkFrame] = {}

        self._build_sidebar()
        self._build_content_area()
        self.select_tab("accounts")
        self._update_sidebar_badges()
        self.after(60, lambda: apply_windows_glass_effect(self))
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_sidebar(self) -> None:
        sidebar = ctk.CTkFrame(
            self,
            width=252,
            corner_radius=RADIUS_CARD,
            fg_color=COLOR_SIDEBAR,
            border_color=COLOR_GLASS_BORDER,
            border_width=1,
        )
        sidebar.grid(row=0, column=0, sticky="nsew", padx=(14, 0), pady=14)
        sidebar.grid_propagate(False)
        sidebar.grid_columnconfigure(0, weight=1)
        sidebar.grid_rowconfigure(6, weight=1)

        ctk.CTkLabel(
            sidebar, text="Bulk Mailer", font=FONT_BRAND, text_color=COLOR_TEXT
        ).grid(row=0, column=0, sticky="w", padx=18, pady=(20, 2))
        ctk.CTkLabel(
            sidebar,
            text=f"Liquid Glass • v{__version__}",
            font=FONT_SMALL,
            text_color=COLOR_MUTED,
        ).grid(row=1, column=0, sticky="w", padx=18, pady=(0, 18))

        nav_items = [
            ("accounts", "1. Tài khoản gửi"),
            ("recipients", "2. Dữ liệu Excel"),
            ("composer", "3. Soạn mẫu & Preview"),
            ("send", "4. Gửi hàng loạt"),
        ]
        for idx, (key, label) in enumerate(nav_items, start=2):
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                anchor="w",
                height=42,
                corner_radius=RADIUS_PILL,
                font=FONT_BODY,
                fg_color="transparent",
                text_color=COLOR_TEXT,
                hover_color=COLOR_NAV_HOVER,
                command=lambda k=key: self.select_tab(k),
            )
            btn.grid(row=idx, column=0, sticky="ew", padx=12, pady=4)
            self._nav_buttons[key] = btn

        # Live frosted status pill
        status_pill = glass_subcard(sidebar)
        status_pill.grid(row=7, column=0, sticky="ew", padx=12, pady=(8, 10))
        self._sidebar_status_label = ctk.CTkLabel(
            status_pill,
            text="",
            font=FONT_SMALL,
            text_color=COLOR_MUTED,
            justify="left",
        )
        self._sidebar_status_label.pack(anchor="w", padx=12, pady=10)

        footer = ctk.CTkFrame(sidebar, fg_color="transparent")
        footer.grid(row=8, column=0, sticky="ew", padx=14, pady=(0, 16))
        ctk.CTkLabel(footer, text="Giao diện Kính:", font=FONT_SMALL, text_color=COLOR_MUTED).pack(
            anchor="w", pady=(0, 4)
        )
        ctk.CTkSegmentedButton(
            footer,
            values=["System", "Light", "Dark"],
            corner_radius=RADIUS_BUTTON,
            selected_color=COLOR_PRIMARY,
            selected_hover_color=COLOR_PRIMARY_HOVER,
            command=self._on_appearance_changed,
        ).pack(fill="x")

    def _on_appearance_changed(self, mode: str) -> None:
        ctk.set_appearance_mode(mode)
        configure_glass_treeview(self._ttk_style, mode=mode)

    def _update_sidebar_badges(self) -> None:
        enabled_acc = sum(1 for a in self.app_state.accounts if a.enabled)
        self._sidebar_status_label.configure(
            text=f"Tài khoản bật: {enabled_acc}\nDòng Excel nạp: {len(self.recipients)}"
        )

    def _build_content_area(self) -> None:
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.grid(row=0, column=1, sticky="nsew")
        container.grid_columnconfigure(0, weight=1)
        container.grid_rowconfigure(0, weight=1)

        self._views = {
            "accounts": AccountsView(container, self),
            "recipients": RecipientsView(container, self),
            "composer": ComposerView(container, self),
            "send": SendView(container, self),
        }
        for view in self._views.values():
            view.grid(row=0, column=0, sticky="nsew")

    def select_tab(self, tab_key: str) -> None:
        for key, btn in self._nav_buttons.items():
            if key == tab_key:
                btn.configure(
                    fg_color=COLOR_PRIMARY,
                    hover_color=COLOR_PRIMARY_HOVER,
                    text_color="#FFFFFF",
                )
            else:
                btn.configure(
                    fg_color="transparent",
                    hover_color=COLOR_NAV_HOVER,
                    text_color=COLOR_TEXT,
                )
        view = self._views[tab_key]
        view.tkraise()
        if hasattr(view, "refresh"):
            view.refresh()
        self._update_sidebar_badges()

    def upsert_account(self, account: MailAccount) -> None:
        existing = list(self.app_state.accounts)
        updated = [account if a.id == account.id else a for a in existing]
        if all(a.id != account.id for a in existing):
            updated.append(account)
        self.app_state = replace(self.app_state, accounts=tuple(updated))
        self.persist_state()
        self._update_sidebar_badges()

    def delete_account(self, account_id: str) -> None:
        remaining = tuple(a for a in self.app_state.accounts if a.id != account_id)
        self.app_state = replace(self.app_state, accounts=remaining)
        self.persist_state()
        self.credential_store.delete_password(account_id)
        self._update_sidebar_badges()

    def set_recipients(
        self,
        recipients: list[Recipient],
        columns: tuple[str, ...] | None = None,
    ) -> None:
        self.recipients = list(recipients)
        if columns is not None:
            self.excel_columns = tuple(columns)
        self._update_sidebar_badges()

    def update_template(
        self,
        template: EmailTemplate,
        placeholder_config: PlaceholderConfig,
        *,
        persist: bool = True,
    ) -> None:
        self.app_state = replace(
            self.app_state,
            template=template,
            placeholder_config=placeholder_config,
        )
        if persist:
            self.persist_state()

    def update_send_config(self, send_config: SendConfig, *, persist: bool = True) -> None:
        self.app_state = replace(self.app_state, send_config=send_config)
        if persist:
            self.persist_state()

    def persist_state(self) -> None:
        try:
            self.config_store.save(self.app_state)
        except OSError:
            logger.exception("Failed to save application config to %s", self.config_store.path)

    def _on_close(self) -> None:
        for view in self._views.values():
            shutdown_fn = getattr(view, "shutdown", None)
            if callable(shutdown_fn):
                shutdown_fn()
        self.persist_state()
        self.destroy()


def run_app() -> None:
    app = BulkMailerApp()
    app.mainloop()
