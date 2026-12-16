"""Entry point for mailer.togn desktop application."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _bootstrap_path() -> None:
    if getattr(sys, "frozen", False):
        return
    src_dir = Path(__file__).resolve().parent / "src"
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))


def _configure_logging() -> None:
    from bulk_mailer.config_store import default_app_dir

    log_dir = default_app_dir()
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            log_dir / "app.log",
            maxBytes=1_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            handlers=[handler],
        )
    except OSError:
        logging.basicConfig(level=logging.WARNING)


def main() -> None:
    _bootstrap_path()
    _configure_logging()
    from bulk_mailer.web_app import run_web_app

    run_web_app()


if __name__ == "__main__":
    main()
