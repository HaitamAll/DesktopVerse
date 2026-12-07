from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from core.character_loader import CharacterLoader, PackError

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BUNDLED_CHARACTERS = PROJECT_ROOT / "characters"


def write_frame(path: Path, color: tuple[int, int, int, int] = (180, 120, 255, 255)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (48, 64), color).save(path)


def write_pack(
    root: Path,
    *,
    directory: str,
    payload: dict,
    frame_animation: str = "idle",
) -> Path:
    pack = root / directory
    write_frame(pack / frame_animation / "frame_001.png")
    (pack / "character.json").write_text(json.dumps(payload), encoding="utf-8")
    return pack


def base_payload(**overrides) -> dict:
    payload = {
        "id": "test_pet",
        "name": "Test Pet",
        "universe": "Test",
        "default_animation": "idle",
        "animations": {"idle": {"frames": "idle", "fps": 8, "loop": True}},
    }
    payload.update(overrides)
    return payload


class CharacterLoaderTests(unittest.TestCase):
    def test_discovers_the_bundled_mochi_pack(self) -> None:
        result = CharacterLoader([BUNDLED_CHARACTERS]).discover()

        mochi = result.find("original_mochi")
        self.assertIsNotNone(mochi)
        assert mochi is not None
        self.assertEqual(mochi.name, "Mochi")
        self.assertEqual(mochi.default_animation, "idle")
        self.assertEqual(mochi.animations["idle"].frame_count, 6)
        self.assertFalse(mochi.animations["special"].loop)
        self.assertEqual(mochi.frame_size, (256, 256))
        self.assertEqual(mochi.interaction_animation("on_click"), "special")
        self.assertIsNotNone(mochi.preview)
        self.assertFalse(result.issues)

    def test_load_pack_validates_a_single_folder_directly(self) -> None:
        loader = CharacterLoader([])

        character, issues = loader.load_pack(BUNDLED_CHARACTERS / "original" / "mochi")

        self.assertEqual(character.id, "original_mochi")
        self.assertEqual(issues, ())

    def test_load_pack_rejects_a_folder_without_a_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaises(PackError):
                CharacterLoader([]).load_pack(Path(temp))

    def test_invalid_json_is_reported_without_raising(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = root / "broken"
            pack.mkdir()
            (pack / "character.json").write_text("{ this is not json", encoding="utf-8")

            result = CharacterLoader([root]).discover()

            self.assertEqual(result.characters, ())
            self.assertEqual(len(result.issues), 1)
            self.assertIn("Invalid JSON", result.issues[0].message)

    def test_missing_frame_folder_skips_the_animation_and_pack(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = root / "missing_frames"
            pack.mkdir()
            payload = base_payload(
                animations={"idle": {"frames": "does_not_exist", "fps": 8, "loop": True}}
            )
            (pack / "character.json").write_text(json.dumps(payload), encoding="utf-8")

            result = CharacterLoader([root]).discover()

            self.assertEqual(result.characters, ())
            self.assertTrue(any("frame folder not found" in issue.message for issue in result.issues))

    def test_frames_cannot_escape_the_pack_folder(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            outside = root / "outside"
            write_frame(outside / "frame_001.png")
            pack = root / "escape"
            pack.mkdir()
            payload = base_payload(
                animations={"idle": {"frames": "../outside", "fps": 8, "loop": True}}
            )
            (pack / "character.json").write_text(json.dumps(payload), encoding="utf-8")

            result = CharacterLoader([root]).discover()

            self.assertEqual(result.characters, ())
            self.assertTrue(
                any("must point inside the character folder" in issue.message for issue in result.issues)
            )

    def test_pack_without_idle_uses_first_valid_clip_as_default(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_pack(
                root,
                directory="walk_only",
                payload=base_payload(
                    id="walk_only_pet",
                    default_animation="idle",
                    animations={"walk": {"frames": "walk", "fps": 10, "loop": True}},
                ),
                frame_animation="walk",
            )

            result = CharacterLoader([root]).discover()

            character = result.find("walk_only_pet")
            self.assertIsNotNone(character)
            assert character is not None
            self.assertEqual(character.default_animation, "walk")
            self.assertEqual(character.available_animations, ("walk",))
            self.assertTrue(any("falling back" in issue.message for issue in result.issues))

    def test_duplicate_ids_keep_the_first_pack_and_report_the_second(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_pack(root, directory="one", payload=base_payload(name="First"))
            write_pack(root, directory="two", payload=base_payload(name="Second"))

            result = CharacterLoader([root]).discover()

            self.assertEqual(len(result.characters), 1)
            self.assertEqual(result.characters[0].name, "First")
            self.assertTrue(any("Duplicate character id" in issue.message for issue in result.issues))

    def test_pixel_art_flag_is_read_and_defaults_to_false(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pixel_pack = write_pack(
                root,
                directory="pixel",
                payload=base_payload(id="pixel_pet", pixel_art=True),
            )
            smooth_pack = write_pack(
                root,
                directory="smooth",
                payload=base_payload(id="smooth_pet"),
            )
            loader = CharacterLoader([])

            pixel_character, _ = loader.load_pack(pixel_pack)
            smooth_character, _ = loader.load_pack(smooth_pack)

            self.assertTrue(pixel_character.pixel_art)
            self.assertFalse(smooth_character.pixel_art)

    def test_per_frame_durations_are_loaded_from_milliseconds(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(
                root,
                directory="timed",
                payload=base_payload(
                    animations={
                        "idle": {
                            "frames": "idle",
                            "fps": 8,
                            "loop": True,
                            "frame_durations_ms": [125, 250],
                        }
                    }
                ),
            )
            write_frame(pack / "idle" / "frame_002.png")

            character, issues = CharacterLoader([]).load_pack(pack)

            self.assertEqual(issues, ())
            idle = character.animations["idle"]
            self.assertEqual(idle.frame_count, 2)
            self.assertAlmostEqual(idle.frame_duration_at(0), 0.125)
            self.assertAlmostEqual(idle.frame_duration_at(1), 0.25)
            self.assertAlmostEqual(idle.duration, 0.375)

    def test_invalid_frame_duration_count_warns_and_falls_back_to_fps(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(
                root,
                directory="bad_timing",
                payload=base_payload(
                    animations={
                        "idle": {
                            "frames": "idle",
                            "fps": 8,
                            "loop": True,
                            "frame_durations_ms": [125],
                        }
                    }
                ),
            )
            write_frame(pack / "idle" / "frame_002.png")

            character, issues = CharacterLoader([]).load_pack(pack)

            idle = character.animations["idle"]
            self.assertIsNone(idle.frame_durations)
            self.assertAlmostEqual(idle.frame_duration_at(1), 0.125)
            self.assertTrue(any("frame_durations_ms" in issue.message for issue in issues))

    def test_invalid_pixel_art_value_warns_and_defaults_to_false(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(
                root,
                directory="invalid_pixel_flag",
                payload=base_payload(pixel_art="yes"),
            )

            character, issues = CharacterLoader([]).load_pack(pack)

            self.assertFalse(character.pixel_art)
            self.assertTrue(any("pixel_art" in issue.message for issue in issues))

    def test_preview_outside_pack_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_frame(root / "preview.png")
            write_pack(root, directory="pack", payload=base_payload(preview="../preview.png"))

            result = CharacterLoader([root]).discover()

            character = result.find("test_pet")
            self.assertIsNotNone(character)
            assert character is not None
            self.assertIsNone(character.preview)
            self.assertTrue(any("'preview' must point inside" in issue.message for issue in result.issues))


if __name__ == "__main__":
    unittest.main()
