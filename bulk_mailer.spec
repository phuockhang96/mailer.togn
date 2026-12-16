# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for building standalone BulkMailer.exe on Windows."""

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ctk_datas = collect_data_files("customtkinter")
certifi_datas = collect_data_files("certifi")
keyring_hidden = collect_submodules("keyring.backends")

a = Analysis(
    ["main.py"],
    pathex=["src"],
    binaries=[],
    datas=[*ctk_datas, *certifi_datas],
    hiddenimports=[
        *keyring_hidden,
        "openpyxl",
        "xlrd",
        "win32timezone",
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
    name="BulkMailer",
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
