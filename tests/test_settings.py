from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from core.settings import (
    MAX_PET_SCALE,
    MIN_WALK_SPEED,
    AppSettings,
    SettingsStore,
)


class SettingsTests(unittest.TestCase):
    def test_invalid_values_are_clamped_or_defaulted(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            defaults = root / "defaults.json"
            settings = root / "settings.json"
            defaults.write_text(
                json.dumps(
                    {
                        "pet_scale": 0.72,
                        "walk_speed": 46,
                        "animation_speed": 1.0,
                        "always_on_top": True,
                        "auto_wander": True,
                    }
                ),
                encoding="utf-8",
            )
            settings.write_text(
                json.dumps(
                    {
                        "pet_scale": 99,
                        "walk_speed": -10,
                        "animation_speed": "fast",
                        "always_on_top": "yes",
                        "auto_wander": False,
                        "active_character": "  original_mochi  ",
                        "last_position": {"x": 120, "y": -40},
                    }
                ),
                encoding="utf-8",
            )

            loaded = SettingsStore(settings, defaults).load()

            self.assertEqual(loaded.pet_scale, MAX_PET_SCALE)
            self.assertEqual(loaded.walk_speed, MIN_WALK_SPEED)
            self.assertEqual(loaded.animation_speed, 1.0)
            self.assertTrue(loaded.always_on_top)
            self.assertFalse(loaded.auto_wander)
            self.assertEqual(loaded.active_character, "original_mochi")

    def test_save_and_reload_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = SettingsStore(root / "config" / "settings.json")
            original = AppSettings(
                pet_scale=1.15,
                walk_speed=72.0,
                animation_speed=0.8,
                always_on_top=False,
                auto_wander=False,
                active_character="original_mochi",
            )

            store.save(original)
            self.assertTrue(store.path.is_file())
            reloaded = store.load()

            self.assertEqual(reloaded.pet_scale, 1.15)
            self.assertEqual(reloaded.walk_speed, 72.0)
            self.assertEqual(reloaded.animation_speed, 0.8)
            self.assertFalse(reloaded.always_on_top)
            self.assertFalse(reloaded.auto_wander)
            self.assertEqual(reloaded.active_character, "original_mochi")

    def test_corrupt_settings_file_falls_back_to_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            defaults = root / "defaults.json"
            settings = root / "settings.json"
            defaults.write_text(json.dumps({"pet_scale": 0.72, "walk_speed": 46}), encoding="utf-8")
            settings.write_text('{"pet_scale": 1.2, oops', encoding="utf-8")

            loaded = SettingsStore(settings, defaults).load()

            self.assertAlmostEqual(loaded.pet_scale, 0.72)
            self.assertAlmostEqual(loaded.walk_speed, 46.0)
            self.assertTrue(loaded.always_on_top)

    def test_missing_files_use_dataclass_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            store = SettingsStore(Path(temp) / "missing" / "settings.json")
            loaded = store.load()
            self.assertAlmostEqual(loaded.pet_scale, 0.72)
            self.assertIsNone(loaded.active_character)


if __name__ == "__main__":
    unittest.main()
