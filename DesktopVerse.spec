# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build for DesktopVerse on Windows.

The application keeps read-only content (bundled packs, defaults, icons) in
the bundle and writes settings, logs and user-installed packs next to the
executable; core/paths.py already implements that split.

Build:
    .venv/Scripts/python.exe -m PyInstaller --noconfirm --clean DesktopVerse.spec
"""

from pathlib import Path

ROOT = Path(SPECPATH)

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "characters"), "characters"),
        (str(ROOT / "catalog"), "catalog"),
        (str(ROOT / "assets"), "assets"),
        (str(ROOT / "config" / "defaults.json"), "config"),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # These are development-only trees; excluding them keeps the bundle small.
    excludes=["experiments", "tests", "tools", "panda3d", "direct"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="DesktopVerse",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icons" / "app.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="DesktopVerse",
)
