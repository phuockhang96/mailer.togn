"""Regression smoke test ensuring BulkMailerApp (Liquid Glass) works cleanly across all tabs."""

from pathlib import Path
from tkinter import TclError

from bulk_mailer.config_store import ConfigStore
from bulk_mailer.credential_store import InMemoryCredentialStore
from bulk_mailer.recipient_io import export_sample_xlsx, import_recipients_with_headers
from bulk_mailer.ui.app import BulkMailerApp


def test_app_preserves_tk_state_method_and_renders_excel_data_cleanly(tmp_path: Path) -> None:
    sample_xlsx = tmp_path / "welcome_vina.xlsx"
    export_sample_xlsx(sample_xlsx)
    headers, recipients = import_recipients_with_headers(sample_xlsx)

    app = BulkMailerApp(
        config_store=ConfigStore(tmp_path / "config.json"),
        credential_store=InMemoryCredentialStore(),
    )
    try:
        assert callable(app.state)
        assert isinstance(app.state(), str)
        app.withdraw()
        app.set_recipients(recipients, columns=headers)
        for tab in ("accounts", "recipients", "composer", "send"):
            app.select_tab(tab)
            app.update_idletasks()
        app.after(50, app._on_close)
        app.mainloop()
    finally:
        try:
            if app.winfo_exists():
                app.destroy()
        except TclError:
            pass
