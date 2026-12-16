"""Liquid Glass visual design system and shared widget helpers for Windows Bulk Mailer."""

from __future__ import annotations

import ctypes
import platform
from tkinter import ttk

import customtkinter as ctk

IS_WINDOWS = platform.system() == "Windows"
FONT_FAMILY = "Segoe UI" if IS_WINDOWS else "SF Pro Display"

FONT_BRAND = (FONT_FAMILY, 20, "bold")
FONT_TITLE = (FONT_FAMILY, 21, "bold")
FONT_SECTION = (FONT_FAMILY, 15, "bold")
FONT_SUBTITLE = (FONT_FAMILY, 13, "bold")
FONT_BODY = (FONT_FAMILY, 12)
FONT_SMALL = (FONT_FAMILY, 11)
FONT_CHIP = (FONT_FAMILY, 11, "bold")
FONT_MONO = ("Consolas" if IS_WINDOWS else "Menlo", 11)

# Liquid Glass layered surfaces (Light frosted glacier / Dark sapphire glass)
COLOR_CANVAS = ("#E6EFFC", "#070D1A")
COLOR_SIDEBAR = ("#EEF4FE", "#0D172A")
COLOR_GLASS_CARD = ("#F8FBFF", "#101C31")
COLOR_GLASS_SUBCARD = ("#FFFFFF", "#15243D")
COLOR_GLASS_BORDER = ("#C5D9F8", "#223656")
COLOR_GLASS_BORDER_SOFT = ("#D8E6FB", "#1C2E4A")
COLOR_INPUT_BG = ("#FFFFFF", "#0C1526")
COLOR_INPUT_BORDER = ("#BCD3F6", "#2A4169")

# Translucent pill / accent palette
COLOR_PRIMARY = "#0A84FF"
COLOR_PRIMARY_HOVER = "#0066D6"
COLOR_SUCCESS = "#10B981"
COLOR_SUCCESS_HOVER = "#059669"
COLOR_WARNING = "#F59E0B"
COLOR_WARNING_HOVER = "#D97706"
COLOR_DANGER = "#EF4444"
COLOR_DANGER_HOVER = "#DC2626"
COLOR_NEUTRAL_BTN = ("#DCE7F9", "#1E2F4D")
COLOR_NEUTRAL_BTN_HOVER = ("#C7DAFA", "#294066")
COLOR_NEUTRAL_BTN_TEXT = ("#1E3A5F", "#E2ECFF")

COLOR_CHIP_BG = ("#DBEAFE", "#172E54")
COLOR_CHIP_HOVER = ("#BFDBFE", "#1F3F73")
COLOR_CHIP_BORDER = ("#93C5FD", "#2B5AA8")
COLOR_CHIP_TEXT = ("#1D4ED8", "#93C5FD")

COLOR_TEXT = ("#0F172A", "#F1F5F9")
COLOR_MUTED = ("#526581", "#94A7C6")
COLOR_NAV_HOVER = ("#DCE8FC", "#182742")

RADIUS_CARD = 18
RADIUS_SUBCARD = 14
RADIUS_INPUT = 12
RADIUS_BUTTON = 12
RADIUS_PILL = 16


def set_entry_text(entry: ctk.CTkEntry, value: str) -> None:
    """Replace the entire text inside a CTkEntry cleanly."""
    entry.delete(0, "end")
    if value:
        entry.insert(0, value)


def glass_card(master: ctk.CTkBaseClass, *, scrollable: bool = False) -> ctk.CTkFrame:
    """Create a frosted Liquid Glass panel with subtle specular border."""
    cls = ctk.CTkScrollableFrame if scrollable else ctk.CTkFrame
    return cls(
        master,
        fg_color=COLOR_GLASS_CARD,
        border_color=COLOR_GLASS_BORDER,
        border_width=1,
        corner_radius=RADIUS_CARD,
    )


def glass_subcard(master: ctk.CTkBaseClass) -> ctk.CTkFrame:
    """Create an inner elevated glass container."""
    return ctk.CTkFrame(
        master,
        fg_color=COLOR_GLASS_SUBCARD,
        border_color=COLOR_GLASS_BORDER_SOFT,
        border_width=1,
        corner_radius=RADIUS_SUBCARD,
    )


def glass_entry(master: ctk.CTkBaseClass, **kwargs) -> ctk.CTkEntry:
    """Create a rounded frosted glass input field."""
    defaults = {
        "fg_color": COLOR_INPUT_BG,
        "border_color": COLOR_INPUT_BORDER,
        "border_width": 1,
        "corner_radius": RADIUS_INPUT,
        "height": 34,
        "font": FONT_BODY,
    }
    defaults.update(kwargs)
    return ctk.CTkEntry(master, **defaults)


def configure_glass_treeview(style: ttk.Style, mode: str | None = None) -> None:
    """Apply clean frosted Liquid Glass styling to ttk.Treeview widgets."""
    current = (mode or ctk.get_appearance_mode()).lower()
    is_dark = current == "dark"

    bg = "#101C31" if is_dark else "#FFFFFF"
    fg = "#E2ECFF" if is_dark else "#0F172A"
    head_bg = "#172845" if is_dark else "#E6F0FD"
    head_fg = "#93C5FD" if is_dark else "#1E3A5F"
    sel_bg = "#0A84FF"

    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure(
        "Glass.Treeview",
        background=bg,
        fieldbackground=bg,
        foreground=fg,
        rowheight=32,
        borderwidth=0,
        relief="flat",
        font=FONT_BODY,
    )
    style.map(
        "Glass.Treeview",
        background=[("selected", sel_bg)],
        foreground=[("selected", "#FFFFFF")],
    )
    style.configure(
        "Glass.Treeview.Heading",
        background=head_bg,
        foreground=head_fg,
        relief="flat",
        borderwidth=0,
        padding=(8, 8),
        font=FONT_SUBTITLE,
    )
    style.map("Glass.Treeview.Heading", background=[("active", head_bg)])


def apply_windows_glass_effect(window: ctk.CTk) -> None:
    """Apply subtle Windows 11 Mica/rounded-window polish when running on Windows."""
    if not IS_WINDOWS:
        return
    try:
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            return
        # DWMWA_SYSTEMBACKDROP_TYPE (38) = DWMSBT_TRANSIENTWINDOW (3) / DWMSBT_MAINWINDOW (2)
        backdrop_type = ctypes.c_int(2)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            hwnd, 38, ctypes.byref(backdrop_type), ctypes.sizeof(backdrop_type)
        )
    except Exception:
        pass
