"""Shared visual theme constants and widget helpers for Windows Bulk Mailer UI."""

from __future__ import annotations

import platform

import customtkinter as ctk

IS_WINDOWS = platform.system() == "Windows"
FONT_FAMILY = "Segoe UI" if IS_WINDOWS else "Helvetica Neue"

FONT_TITLE = (FONT_FAMILY, 20, "bold")
FONT_SECTION = (FONT_FAMILY, 15, "bold")
FONT_SUBTITLE = (FONT_FAMILY, 13, "bold")
FONT_BODY = (FONT_FAMILY, 12)
FONT_SMALL = (FONT_FAMILY, 11)
FONT_MONO = ("Consolas" if IS_WINDOWS else "Menlo", 11)

COLOR_PRIMARY = "#2563EB"
COLOR_PRIMARY_HOVER = "#1D4ED8"
COLOR_SUCCESS = "#16A34A"
COLOR_SUCCESS_HOVER = "#15803D"
COLOR_WARNING = "#D97706"
COLOR_WARNING_HOVER = "#B45309"
COLOR_DANGER = "#DC2626"
COLOR_DANGER_HOVER = "#B91C1C"
COLOR_MUTED = ("#64748B", "#94A3B8")
COLOR_CARD = ("#F8FAFC", "#1E293B")
COLOR_SIDEBAR = ("#EEF2FF", "#0F172A")


def set_entry_text(entry: ctk.CTkEntry, value: str) -> None:
    """Replace the entire text inside a CTkEntry cleanly."""
    entry.delete(0, "end")
    if value:
        entry.insert(0, value)
