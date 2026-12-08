"""Central path definitions.

Two roots are kept separate on purpose:

- ``RESOURCE_ROOT`` is read-only content shipped with the app (bundled
  characters, defaults, icons). Under PyInstaller it points inside the
  temporary bundle extraction directory.
- ``USER_ROOT`` is where writable state lives (settings, logs, user-installed
  packs). Under PyInstaller it is the folder containing the executable.

Keeping them apart now means packaging later will not scatter settings into a
temporary folder that disappears when the app closes.
"""

from __future__ import annotations

import sys
from pathlib import Path


def _resource_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parents[1]


def _user_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


RESOURCE_ROOT = _resource_root()
USER_ROOT = _user_root()

CONFIG_DIR = USER_ROOT / "config"
DEFAULTS_FILE = RESOURCE_ROOT / "config" / "defaults.json"
SETTINGS_FILE = CONFIG_DIR / "settings.json"

DATA_DIR = USER_ROOT / "data"
LOG_FILE = DATA_DIR / "desktopverse.log"
PACK_CACHE_FILE = DATA_DIR / "pack_cache.json"

BUNDLED_CHARACTERS_DIR = RESOURCE_ROOT / "characters"
USER_CHARACTERS_DIR = USER_ROOT / "characters"
ASSETS_DIR = RESOURCE_ROOT / "assets"
APP_ICON = ASSETS_DIR / "icons" / "app.png"
CATALOG_FILE = RESOURCE_ROOT / "catalog" / "catalog.json"
