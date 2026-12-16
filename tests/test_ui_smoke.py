"""Regression smoke test ensuring BulkMailerApp does not shadow Tk/CTk methods."""

from pathlib import Path
from tkinter import TclError

from bulk_mailer.config_store import ConfigStore
from bulk_mailer.credential_store import InMemoryCredentialStore
from bulk_mailer.ui.app import BulkMailerApp


def test_app_preserves_tk_state_method_and_runs_mainloop_cleanly(tmp_path: Path) -> None:
    app = BulkMailerApp(
        config_store=ConfigStore(tmp_path / "config.json"),
        credential_store=InMemoryCredentialStore(),
    )
    try:
        assert callable(app.state)
        assert isinstance(app.state(), str)
        app.withdraw()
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
