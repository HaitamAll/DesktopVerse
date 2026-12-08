# -*- mode: python ; coding: utf-8 -*-
"""Single-file PyInstaller build for DesktopVerse on Windows.

The executable extracts read-only content to a temporary folder. Settings,
logs, the database and user-installed packs are written next to the exe, which
is what core/paths.py already does for frozen builds.

Build:
    .venv/Scripts/python.exe -m PyInstaller --noconfirm --clean DesktopVerse-onefile.spec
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
    excludes=["experiments", "tests", "tools", "panda3d", "direct"],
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
    name="DesktopVerse",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "icons" / "app.ico"),
)
