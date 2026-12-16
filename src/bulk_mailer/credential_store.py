"""Secure SMTP password storage backed by OS keyring (Windows Credential Manager / macOS Keychain)."""

from __future__ import annotations

import logging
from typing import Protocol

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

logger = logging.getLogger(__name__)
SERVICE_NAME = "WindowsBulkMailerSMTP"


class CredentialStore(Protocol):
    def set_password(self, account_id: str, password: str) -> None: ...
    def get_password(self, account_id: str) -> str | None: ...
    def delete_password(self, account_id: str) -> None: ...
    def has_password(self, account_id: str) -> bool: ...


class KeyringCredentialStore:
    """Stores SMTP App Passwords in the native OS credential vault."""

    def __init__(self, service_name: str = SERVICE_NAME) -> None:
        self._service_name = service_name

    def set_password(self, account_id: str, password: str) -> None:
        try:
            keyring.set_password(self._service_name, account_id, password)
        except KeyringError:
            logger.exception("Failed to store password in OS keyring for account %s", account_id)
            raise

    def get_password(self, account_id: str) -> str | None:
        try:
            return keyring.get_password(self._service_name, account_id)
        except KeyringError:
            logger.exception("Failed to read password from OS keyring for account %s", account_id)
            raise

    def delete_password(self, account_id: str) -> None:
        try:
            keyring.delete_password(self._service_name, account_id)
        except PasswordDeleteError:
            return
        except KeyringError:
            logger.exception("Failed to delete password from OS keyring for account %s", account_id)
            raise

    def has_password(self, account_id: str) -> bool:
        try:
            return bool(self.get_password(account_id))
        except KeyringError:
            return False


class InMemoryCredentialStore:
    """Ephemeral in-memory credential store for automated tests."""

    def __init__(self) -> None:
        self._secrets: dict[str, str] = {}

    def set_password(self, account_id: str, password: str) -> None:
        self._secrets[account_id] = password

    def get_password(self, account_id: str) -> str | None:
        return self._secrets.get(account_id)

    def delete_password(self, account_id: str) -> None:
        self._secrets.pop(account_id, None)

    def has_password(self, account_id: str) -> bool:
        return bool(self._secrets.get(account_id))
