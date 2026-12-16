# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building standalone mailer.togn.exe on Windows."""

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules


def _safe_collect(pkg: str):
    try:
        return collect_all(pkg)
    except Exception:
        return [], [], []


webview_datas, webview_bins, webview_hidden = _safe_collect("webview")
pythonnet_datas, pythonnet_bins, pythonnet_hidden = _safe_collect("pythonnet")
clr_datas, clr_bins, clr_hidden = _safe_collect("clr_loader")
certifi_datas = collect_data_files("certifi")
keyring_hidden = collect_submodules("keyring.backends")

a = Analysis(
    ["main.py"],
    pathex=["src"],
    binaries=[*webview_bins, *pythonnet_bins, *clr_bins],
    datas=[
        ("src/bulk_mailer/web", "web"),
        *webview_datas,
        *pythonnet_datas,
        *clr_datas,
        *certifi_datas,
    ],
    hiddenimports=[
        *webview_hidden,
        *pythonnet_hidden,
        *clr_hidden,
        *keyring_hidden,
        "openpyxl",
        "xlrd",
        "win32timezone",
        "bottle",
        "proxy_tools",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="mailer.togn",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
