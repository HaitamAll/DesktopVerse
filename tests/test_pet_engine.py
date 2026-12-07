from __future__ import annotations

import os
import random
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QRect, QSize  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.asset_manager import AssetManager  # noqa: E402
from core.character_loader import CharacterLoader  # noqa: E402
from core.pet_engine import PetEngine  # noqa: E402
from core.settings import AppSettings  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeViewport:
    def __init__(self) -> None:
        self.position = QPoint(100, 200)
        self.size = QSize(180, 180)
        self.screen = QRect(0, 0, 800, 600)
        self.moves: list[QPoint] = []

    def viewport_position(self) -> QPoint:
        return self.position

    def viewport_size(self) -> QSize:
        return self.size

    def available_screen(self) -> QRect:
        return self.screen

    def place_pet(self, position: QPoint) -> None:
        self.position = position
        self.moves.append(position)

    def device_pixel_ratio(self) -> float:
        return 1.0


class PetEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        result = CharacterLoader([PROJECT_ROOT / "characters"]).discover()
        cls.character = result.find("original_mochi")
        assert cls.character is not None, "bundled Mochi pack should load"

    def setUp(self) -> None:
        self.assets = AssetManager()
        self.settings = AppSettings(pet_scale=0.72, walk_speed=50.0, animation_speed=1.0)
        self.viewport = FakeViewport()
        self.engine = PetEngine(
            self.character,
            self.assets,
            self.settings,
            self.viewport,
            rng=random.Random(7),
        )
        self.frames = []
        self.engine.frame_changed.connect(self.frames.append)
        self.engine.start()

    def tearDown(self) -> None:
        self.engine.stop()
        self.engine.deleteLater()

    def test_start_renders_idle_frame(self) -> None:
        self.assertEqual(self.engine.state, "idle")
        self.assertTrue(self.frames)
        self.assertFalse(self.frames[-1].isNull())

    def test_click_plays_the_special_animation(self) -> None:
        self.engine.on_click()
        self.assertEqual(self.engine.state, "special")

    def test_hover_plays_the_reaction_animation(self) -> None:
        self.engine.on_hover()
        self.assertEqual(self.engine.state, "react")

    def test_second_hover_is_suppressed_by_cooldown(self) -> None:
        states = []
        self.engine.state_changed.connect(states.append)

        self.engine.on_hover()
        self.engine.player.play("idle", force=True)
        self.engine.on_hover()

        self.assertEqual(states.count("react"), 1)

    def test_walking_moves_the_pet_and_returns_to_idle(self) -> None:
        self.assertTrue(self.engine.start_walk(duration=0.5, force=True))
        self.assertEqual(self.engine.state, "walk")
        start_x = self.viewport.position.x()

        self.engine.advance_walk(0.1)
        self.assertNotEqual(self.viewport.position.x(), start_x)
        self.assertTrue(self.viewport.moves)

        self.engine.advance_walk(0.6)
        self.assertEqual(self.engine.state, "idle")

    def test_dragging_suspends_behavior_and_returns_to_idle(self) -> None:
        self.engine.on_drag_started()
        self.assertEqual(self.engine.state, "idle")
        self.engine.on_drag_finished()
        self.assertEqual(self.engine.state, "idle")

    def test_settings_change_scale_and_speed(self) -> None:
        original_size = self.engine.canvas_size
        updated = replace(self.settings, pet_scale=1.0, walk_speed=90.0, animation_speed=1.5)

        self.engine.apply_settings(updated)

        self.assertEqual(self.engine.canvas_size, QSize(256, 256))
        self.assertGreater(self.engine.canvas_size.width(), original_size.width())

    def test_stop_cleans_up_timers(self) -> None:
        self.engine.stop()
        self.assertFalse(self.engine.is_running)


if __name__ == "__main__":
    unittest.main()
