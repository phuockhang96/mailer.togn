"""JSON configuration persistence (stores metadata only; never stores passwords)."""

from __future__ import annotations

import json
import logging
import os
import shutil
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any, TypeVar

from bulk_mailer.models import (
    AppState,
    EmailTemplate,
    MailAccount,
    PlaceholderConfig,
    SendConfig,
)

logger = logging.getLogger(__name__)
T = TypeVar("T")


def default_app_dir() -> Path:
    """Return platform-appropriate application data directory for mailer.togn."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "mailer.togn"
    return Path.home() / ".mailer_togn"


def _legacy_config_path() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "WindowsBulkMailer" / "config.json"
    return Path.home() / ".windows_bulk_mailer" / "config.json"


def default_config_path() -> Path:
    """Return platform-appropriate config file path (migrating legacy config if present)."""
    primary = default_app_dir() / "config.json"
    if not primary.exists():
        legacy = _legacy_config_path()
        if legacy.exists():
            try:
                primary.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(legacy, primary)
            except OSError:
                return legacy
    return primary


def _filter_dataclass_kwargs(cls: type[T], raw_obj: Any) -> dict[str, Any]:
    if not isinstance(raw_obj, dict):
        return {}
    allowed = {f.name for f in fields(cls)}  # type: ignore[arg-type]
    return {k: v for k, v in raw_obj.items() if k in allowed and v is not None}


class ConfigStore:
    """Persists non-sensitive application state cleanly as UTF-8 JSON."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or default_config_path()

    @property
    def path(self) -> Path:
        return self._path

    def save(self, state: AppState) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(self._path.parent, 0o700)
        payload = {
            "accounts": [asdict(acc) for acc in state.accounts],
            "template": asdict(state.template),
            "placeholder_config": asdict(state.placeholder_config),
            "send_config": asdict(state.send_config),
        }
        serialized = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        temp_path = self._path.with_suffix(".tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
        fd = os.open(temp_path, flags, 0o600)
        try:
            os.write(fd, serialized)
        finally:
            os.close(fd)
        temp_path.replace(self._path)

    def load(self) -> AppState:
        if not self._path.exists():
            return AppState()
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict):
                raise ValueError("Root config JSON must be an object.")
            raw_accounts = raw.get("accounts", [])
            if not isinstance(raw_accounts, list):
                raise ValueError("accounts field must be a list.")

            accounts = tuple(
                MailAccount(**_filter_dataclass_kwargs(MailAccount, item))
                for item in raw_accounts
                if isinstance(item, dict)
            )
            template = EmailTemplate(**_filter_dataclass_kwargs(EmailTemplate, raw.get("template")))
            placeholder_config = PlaceholderConfig(
                **_filter_dataclass_kwargs(PlaceholderConfig, raw.get("placeholder_config"))
            )
            send_config = SendConfig(**_filter_dataclass_kwargs(SendConfig, raw.get("send_config")))
            return AppState(
                accounts=accounts,
                template=template,
                placeholder_config=placeholder_config,
                send_config=send_config,
            )
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
            logger.warning("Failed to load config %s (%s); backing up corrupt file.", self._path, exc)
            self._backup_corrupt_file()
            return AppState()

    def _backup_corrupt_file(self) -> None:
        backup_path = self._path.with_suffix(".json.corrupt")
        try:
            if self._path.exists():
                shutil.copy2(self._path, backup_path)
        except OSError:
            logger.exception("Could not back up corrupt config file %s", self._path)
