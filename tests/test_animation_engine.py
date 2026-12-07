from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from core.animation_engine import AnimationPlayer  # noqa: E402
from core.character_loader import CharacterLoader  # noqa: E402
from models.animation import AnimationClip  # noqa: E402
from models.character import Character  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class AnimationPlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        result = CharacterLoader([PROJECT_ROOT / "characters"]).discover()
        cls.character = result.find("original_mochi")
        assert cls.character is not None, "bundled Mochi pack should load"

    def setUp(self) -> None:
        self.player = AnimationPlayer(self.character)
        self.states: list[str] = []
        self.frames: list[Path] = []
        self.finished: list[str] = []
        self.player.state_changed.connect(self.states.append)
        self.player.frame_changed.connect(self.frames.append)
        self.player.finished.connect(self.finished.append)

    def tearDown(self) -> None:
        self.player.stop()
        self.player.deleteLater()

    def test_start_plays_idle_and_emits_a_frame(self) -> None:
        self.assertTrue(self.player.start())

        self.assertEqual(self.player.state, "idle")
        self.assertEqual(self.states, ["idle"])
        self.assertEqual(len(self.frames), 1)
        self.assertTrue(self.frames[0].is_file())

    def test_higher_priority_animation_replaces_idle(self) -> None:
        self.player.start()

        self.assertTrue(self.player.play("walk"))

        self.assertEqual(self.player.state, "walk")
        self.assertEqual(self.states, ["idle", "walk"])

    def test_one_shot_returns_to_idle_after_its_last_frame(self) -> None:
        self.player.start()
        self.assertTrue(self.player.play("special"))

        frame_count = self.character.animations["special"].frame_count
        for _ in range(frame_count):
            self.player.advance()

        self.assertEqual(self.finished, ["special"])
        self.assertEqual(self.player.state, "idle")

    def test_playing_one_shot_cannot_be_interrupted_by_lower_priority(self) -> None:
        self.player.start()
        self.assertTrue(self.player.play("react"))

        self.assertFalse(self.player.play("idle"))
        self.assertEqual(self.player.state, "react")

        self.assertTrue(self.player.play("special"))
        self.assertEqual(self.player.state, "special")

    def test_missing_animation_falls_back_to_default(self) -> None:
        idle_frame = self.character.animations["idle"].frames[0]
        idle_clip = AnimationClip("idle", (idle_frame,), 8.0, True, 0)
        character = Character(
            id="fallback_pet",
            name="Fallback",
            universe="Test",
            description="",
            author="",
            version="1.0.0",
            directory=PROJECT_ROOT,
            preview=None,
            default_animation="idle",
            animations={"idle": idle_clip},
            interactions={},
            base_scale=1.0,
            pixel_art=False,
            frame_size=(64, 64),
        )
        player = AnimationPlayer(character)
        self.addCleanup(player.deleteLater)
        self.addCleanup(player.stop)

        self.assertTrue(player.play("walk"))
        self.assertEqual(player.state, "idle")

    def test_per_frame_durations_drive_the_next_timer_interval(self) -> None:
        frame = self.character.animations["idle"].frames[0]
        idle_clip = AnimationClip(
            "idle",
            (frame, frame),
            8.0,
            True,
            0,
            frame_durations=(0.05, 0.2),
        )
        character = Character(
            id="timed_pet",
            name="Timed",
            universe="Test",
            description="",
            author="",
            version="1.0.0",
            directory=PROJECT_ROOT,
            preview=None,
            default_animation="idle",
            animations={"idle": idle_clip},
            interactions={},
            base_scale=1.0,
            pixel_art=False,
            frame_size=(64, 64),
        )
        player = AnimationPlayer(character)
        self.addCleanup(player.deleteLater)
        self.addCleanup(player.stop)

        self.assertTrue(player.start())
        self.assertEqual(player._timer.interval(), 50)  # noqa: SLF001 - verifies frame timing

        player.advance()
        self.assertEqual(player._timer.interval(), 200)  # noqa: SLF001 - verifies frame timing

    def test_animation_speed_scale_is_clamped(self) -> None:
        self.player.set_speed_scale(99.0)
        self.assertAlmostEqual(self.player._speed_scale, 3.0)  # noqa: SLF001 - direct limit check


if __name__ == "__main__":
    unittest.main()
