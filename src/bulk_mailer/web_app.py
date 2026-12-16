"""Native desktop window launcher powered by pywebview (Edge WebView2 on Windows)."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import webview

from bulk_mailer import APP_NAME, __version__
from bulk_mailer.web_bridge import MailerWebBridge

logger = logging.getLogger(__name__)


def _web_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "web"
    return Path(__file__).resolve().parent / "web"


def run_web_app() -> None:
    """Launch mailer.togn inside a native Windows/macOS WebView desktop window."""
    bridge = MailerWebBridge()
    index_html = _web_dir() / "index.html"
    if not index_html.exists():
        raise FileNotFoundError(f"Không tìm thấy giao diện ứng dụng tại {index_html}")

    window = webview.create_window(
        title=f"{APP_NAME} — v{__version__}",
        url=index_html.as_uri(),
        js_api=bridge,
        width=1320,
        height=820,
        min_size=(1060, 680),
        background_color="#F0FDFA",
    )
    bridge.attach_window(window)
    window.events.closing += bridge.shutdown
    webview.start(debug=False)
