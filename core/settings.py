"""Typed application preferences.

Preferences stay in JSON: a handful of scalar values is easier to inspect and
hand-edit than a database table.  The SQLite collection owns installed
characters, active state, usage history and per-companion positions.

Every value is validated and clamped on load.  A hand-edited or corrupted
settings file must never prevent the app from starting.
"""

from __future__ import annotations

import json
import logging
import math
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping

logger = logging.getLogger(__name__)

SETTINGS_VERSION = 1

MIN_PET_SCALE = 0.3
MAX_PET_SCALE = 2.5
MIN_WALK_SPEED = 5.0
MAX_WALK_SPEED = 200.0
MIN_ANIMATION_SPEED = 0.25
MAX_ANIMATION_SPEED = 3.0

DEFAULT_PET_SCALE = 0.72
DEFAULT_WALK_SPEED = 46.0
DEFAULT_ANIMATION_SPEED = 1.0


@dataclass(slots=True)
class AppSettings:
    pet_scale: float = DEFAULT_PET_SCALE
    walk_speed: float = DEFAULT_WALK_SPEED
    animation_speed: float = DEFAULT_ANIMATION_SPEED
    always_on_top: bool = True
    auto_wander: bool = True
    active_character: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> AppSettings:
        if not isinstance(data, Mapping):
            data = {}

        active = data.get("active_character")
        active_character = active.strip() if isinstance(active, str) and active.strip() else None

        return cls(
            pet_scale=_clamp_number(data.get("pet_scale"), DEFAULT_PET_SCALE, MIN_PET_SCALE, MAX_PET_SCALE),
            walk_speed=_clamp_number(data.get("walk_speed"), DEFAULT_WALK_SPEED, MIN_WALK_SPEED, MAX_WALK_SPEED),
            animation_speed=_clamp_number(
                data.get("animation_speed"),
                DEFAULT_ANIMATION_SPEED,
                MIN_ANIMATION_SPEED,
                MAX_ANIMATION_SPEED,
            ),
            always_on_top=_bool(data.get("always_on_top"), True),
            auto_wander=_bool(data.get("auto_wander"), True),
            active_character=active_character,
        )

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["version"] = SETTINGS_VERSION
        return payload


class SettingsStore:
    """Loads defaults, applies the user's overrides and saves atomically."""

    def __init__(self, settings_path: Path, defaults_path: Path | None = None) -> None:
        self._settings_path = Path(settings_path)
        self._defaults_path = Path(defaults_path) if defaults_path else None

    @property
    def path(self) -> Path:
        return self._settings_path

    def load(self) -> AppSettings:
        defaults = self._read(self._defaults_path) or {}
        user = self._read(self._settings_path) or {}
        return AppSettings.from_dict({**defaults, **user})

    def save(self, settings: AppSettings) -> None:
        temp_path = self._settings_path.with_name(f"{self._settings_path.name}.tmp")
        try:
            self._settings_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path.write_text(
                json.dumps(settings.to_dict(), indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            os.replace(temp_path, self._settings_path)
        except OSError as exc:
            logger.warning("Could not save settings to %s: %s", self._settings_path, exc)

    @staticmethod
    def _read(path: Path | None) -> dict[str, Any] | None:
        if path is None or not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Ignoring unreadable settings file %s: %s", path, exc)
            return None
        if not isinstance(data, dict):
            logger.warning("Ignoring settings file %s: expected a JSON object", path)
            return None
        return data


def _clamp_number(value: Any, default: float, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    number = float(value)
    if math.isnan(number) or math.isinf(number):
        return default
    return min(max(number, minimum), maximum)


def _bool(value: Any, default: bool) -> bool:
    return value if isinstance(value, bool) else default
