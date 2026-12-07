from __future__ import annotations

import json
import os
import random
import tempfile
import unittest
import zipfile
from dataclasses import replace
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageDraw  # noqa: E402
from PySide6.QtCore import QPoint, QRect, QSize  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.animation_engine import AnimationPlayer  # noqa: E402
from core.asset_manager import AssetManager  # noqa: E402
from core.character_loader import CharacterLoader  # noqa: E402
from core.pet_engine import PetEngine  # noqa: E402
from core.settings import AppSettings  # noqa: E402
from models.animation import AnimationLayer  # noqa: E402
from tools.import_sprite_sheet import import_sheet_pack, main as importer_main  # noqa: E402
from ui.pack_inspector import PackInspectorDialog  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BUNDLED = PROJECT_ROOT / "characters"


def write_frame(path: Path, color=(180, 120, 255, 255), size=(48, 64)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", size, color).save(path)


def write_pack(root: Path, directory: str, payload: dict, clips=("idle",)) -> Path:
    pack = root / directory
    for clip in clips:
        write_frame(pack / clip / "frame_001.png")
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


class FixedRandom(random.Random):
    """A deterministic stand-in for the engine RNG."""

    def __init__(self, values):
        super().__init__(0)
        self._values = list(values)

    def random(self) -> float:  # noqa: D102 - test helper
        return self._values.pop(0) if self._values else 0.0

    def choice(self, sequence):
        return sequence[0]

    def uniform(self, low, high):
        return high


class FakeViewport:
    def __init__(self) -> None:
        self.position = QPoint(100, 200)
        self.size = QSize(200, 200)
        self.screen = QRect(0, 0, 800, 600)
        self.moves: list[QPoint] = []
        self.cursor = QPoint(-1000, -1000)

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

    def cursor_position(self) -> QPoint:
        return self.cursor


class LoaderFeatureTests(unittest.TestCase):
    def test_behavior_rules_are_parsed_and_validated(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(
                root,
                "behaving",
                base_payload(
                    animations={
                        "idle": {"frames": "idle", "fps": 8},
                        "sit": {"frames": "sit", "fps": 1},
                        "run": {"frames": "run", "fps": 14},
                        "lay": {"frames": "lay", "fps": 8, "loop": False},
                    },
                    behavior={
                        "idle_activity_chance": 0.5,
                        "idle_activities": [
                            {"animation": "sit", "weight": 2, "duration_ms": 5000, "cooldown_ms": 9000}
                        ],
                        "walk_variant": {"animation": "run", "chance": 0.4, "speed": 1.7},
                        "pre_sleep": "lay",
                        "notice_cursor": True,
                    },
                ),
                clips=("idle", "sit", "run", "lay"),
            )

            character, issues = CharacterLoader([]).load_pack(pack)

            self.assertEqual(issues, ())
            behavior = character.behavior
            self.assertAlmostEqual(behavior.idle_activity_chance, 0.5)
            self.assertEqual(behavior.idle_activities[0].animation, "sit")
            self.assertEqual(behavior.walk_variant.animation, "run")
            self.assertAlmostEqual(behavior.walk_variant.speed, 1.7)
            self.assertEqual(behavior.pre_sleep, "lay")
            self.assertTrue(behavior.notice_cursor)
            self.assertEqual(character.unreachable, ())

    def test_behavior_references_missing_clips_are_dropped(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(
                root,
                "bad_behavior",
                base_payload(
                    behavior={
                        "idle_activities": [{"animation": "dance"}],
                        "walk_variant": "sprint",
                        "pre_sleep": "collapse",
                    }
                ),
            )

            character, issues = CharacterLoader([]).load_pack(pack)

            self.assertEqual(character.behavior.idle_activities, ())
            self.assertIsNone(character.behavior.walk_variant)
            self.assertIsNone(character.behavior.pre_sleep)
            self.assertTrue(any("missing animation" in issue.message for issue in issues))

    def test_unreachable_clips_are_reported_and_behavior_makes_them_reachable(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(
                root,
                "lint",
                base_payload(
                    animations={
                        "idle": {"frames": "idle", "fps": 8},
                        "dance": {"frames": "dance", "fps": 8},
                    }
                ),
                clips=("idle", "dance"),
            )

            character, issues = CharacterLoader([]).load_pack(pack)
            self.assertEqual(character.unreachable, ("dance",))
            self.assertTrue(any("never play" in issue.message for issue in issues))

            payload = json.loads((pack / "character.json").read_text(encoding="utf-8"))
            payload["behavior"] = {"idle_activities": [{"animation": "dance"}], "idle_activity_chance": 1.0}
            (pack / "character.json").write_text(json.dumps(payload), encoding="utf-8")

            character, issues = CharacterLoader([]).load_pack(pack)
            self.assertEqual(character.unreachable, ())
            self.assertFalse(any("never play" in issue.message for issue in issues))

    def test_palette_variants_become_separate_characters(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(
                root,
                "variant",
                base_payload(
                    variants={
                        "ghost": {
                            "name": "Ghost Pet",
                            "palette": {"#b478ff": "#7fd4ff"},
                        }
                    }
                ),
            )

            result = CharacterLoader([root]).discover()

            self.assertEqual(len(result.characters), 2)
            variant = result.find("test_pet_ghost")
            self.assertIsNotNone(variant)
            assert variant is not None
            self.assertEqual(variant.name, "Ghost Pet")
            self.assertEqual(variant.variant_of, "test_pet")
            self.assertEqual(dict(variant.palette or {}), {"#b478ff": "#7fd4ff"})
            self.assertEqual(result.issues, ())

    def test_invalid_variant_palette_is_skipped_with_a_warning(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_pack(
                root,
                "bad_variant",
                base_payload(variants={"ghost": {"palette": {"red": "blue"}}}),
            )

            result = CharacterLoader([root]).discover()

            self.assertEqual(len(result.characters), 1)
            self.assertTrue(any("palette colors" in issue.message for issue in result.issues))

    def test_layers_are_loaded_without_changing_the_base_frame_size(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(root, "layered", base_payload())
            write_frame(pack / "overlays" / "spark" / "frame_001.png", size=(12, 12))
            payload = json.loads((pack / "character.json").read_text(encoding="utf-8"))
            payload["layers"] = [
                {
                    "name": "spark",
                    "frames": "overlays/spark",
                    "states": ["idle", "react"],
                    "offset_x": 4,
                    "offset_y": -30,
                }
            ]
            (pack / "character.json").write_text(json.dumps(payload), encoding="utf-8")

            character, issues = CharacterLoader([]).load_pack(pack)

            self.assertEqual(issues, ())
            self.assertEqual(character.frame_size, (48, 64))
            self.assertEqual(len(character.layers), 1)
            layer = character.layers[0]
            self.assertEqual(layer.name, "spark")
            self.assertEqual(layer.states, ("idle", "react"))
            self.assertEqual(layer.clip.offset, (4, -30))
            self.assertEqual(layer.clip.frame_count, 1)
            self.assertTrue(layer.shows_in("idle"))
            self.assertFalse(layer.shows_in("walk"))

    def test_sheet_clips_expose_frame_rectangles(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = root / "sheet_pack"
            pack.mkdir()
            sheet = Image.new("RGBA", (12, 4), (0, 0, 0, 0))
            draw = ImageDraw.Draw(sheet)
            draw.rectangle((0, 0, 3, 3), fill=(255, 0, 0, 255))
            draw.rectangle((4, 0, 7, 3), fill=(0, 255, 0, 255))
            draw.rectangle((8, 0, 11, 3), fill=(0, 0, 255, 255))
            sheet.save(pack / "idle.png")
            payload = base_payload(
                animations={
                    "idle": {
                        "sheet": {
                            "image": "idle.png",
                            "frame_width": 4,
                            "frame_height": 4,
                            "frame_count": 3,
                        },
                        "fps": 8,
                    }
                }
            )
            (pack / "character.json").write_text(json.dumps(payload), encoding="utf-8")

            character, issues = CharacterLoader([]).load_pack(pack)

            self.assertEqual(issues, ())
            clip = character.animations["idle"]
            self.assertEqual(clip.frame_count, 3)
            self.assertEqual(clip.frames[0], (pack / "idle.png").resolve())
            self.assertEqual(clip.frame_rect_at(0), (0, 0, 4, 4))
            self.assertEqual(clip.frame_rect_at(2), (8, 0, 4, 4))
            self.assertEqual(character.frame_size, (4, 4))

    def test_frame_events_offsets_and_mirror_policy_are_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(
                root,
                "events",
                base_payload(
                    animations={
                        "idle": {"frames": "idle", "fps": 8},
                        "walk_left": {
                            "frames": "walk_left",
                            "fps": 10,
                            "offset_x": 3,
                            "offset_y": -4,
                            "frame_events": {"2": "step"},
                        },
                    }
                ),
                clips=("idle", "walk_left"),
            )
            write_frame(pack / "walk_left" / "frame_002.png")

            character, issues = CharacterLoader([]).load_pack(pack)

            self.assertEqual(issues, ())
            walk = character.animations["walk_left"]
            self.assertEqual(walk.offset, (3, -4))
            self.assertFalse(walk.mirror)
            self.assertEqual(walk.event_at(0), None)
            self.assertEqual(walk.event_at(1), "step")
            self.assertTrue(character.animations["idle"].mirror)
            self.assertTrue(character.supports_walk())

    def test_pack_cache_avoids_reopening_unchanged_frames(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            write_pack(root, "cached", base_payload())
            cache_path = root / "cache.json"

            first = CharacterLoader([root], cache_path=cache_path).discover()
            self.assertEqual(len(first.characters), 1)
            self.assertTrue(cache_path.is_file())

            second_loader = CharacterLoader([root], cache_path=cache_path)
            with mock.patch("core.character_loader.Image.open", side_effect=AssertionError("cache miss")):
                second = second_loader.discover()

            self.assertEqual(len(second.characters), 1)
            self.assertGreater(second_loader.cache_hits, 0)

    def test_character_wide_anchor_offset_is_loaded(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pack = write_pack(root, "anchored", base_payload(offset_x=12, offset_y=-6))

            character, issues = CharacterLoader([]).load_pack(pack)

            self.assertEqual(issues, ())
            self.assertEqual(character.anchor_offset, (12, -6))


class EngineFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        result = CharacterLoader([BUNDLED]).discover()
        cls.noir = result.find("animals_noir")
        cls.mochi = result.find("original_mochi")
        assert cls.noir is not None and cls.mochi is not None

    def build_engine(self, character=None, rng=None, position=None):
        character = character or self.noir
        viewport = FakeViewport()
        if position is not None:
            viewport.position = position
        engine = PetEngine(
            character,
            AssetManager(),
            AppSettings(pet_scale=0.72, walk_speed=50.0, animation_speed=1.0),
            viewport,
            rng=rng or FixedRandom([0.0, 0.0, 0.0]),
        )
        self.addCleanup(engine.deleteLater)
        self.addCleanup(engine.stop)
        engine.start()
        return engine, viewport

    def test_idle_activity_plays_then_returns_to_idle(self) -> None:
        engine, _ = self.build_engine(rng=FixedRandom([0.0, 0.0]))

        self.assertTrue(engine._maybe_start_activity())  # noqa: SLF001 - deterministic behavior check
        self.assertEqual(engine.state, "sit")
        self.assertTrue(engine._activity_timer.isActive())  # noqa: SLF001

        engine._end_activity()  # noqa: SLF001
        self.assertEqual(engine.state, "idle")

    def test_pre_sleep_clip_chains_into_sleep(self) -> None:
        engine, _ = self.build_engine()

        engine._begin_sleep()  # noqa: SLF001
        self.assertEqual(engine.state, "lay")

        lay = self.noir.animations["lay"]
        for _ in range(lay.frame_count):
            engine.player.advance()

        self.assertEqual(engine.state, "sleep")

    def test_walk_variant_uses_run_and_its_speed_multiplier(self) -> None:
        engine, viewport = self.build_engine(rng=FixedRandom([0.0, 0.0]))

        self.assertTrue(engine.start_walk(duration=1.0, force=True))
        self.assertEqual(engine.state, "run")
        self.assertAlmostEqual(engine._walk_speed_multiplier, 1.6)  # noqa: SLF001

        start_x = viewport.position.x()
        engine.advance_walk(0.1)
        self.assertGreater(abs(viewport.position.x() - start_x), 5)

    def test_directional_walk_clip_switches_on_bounce(self) -> None:
        walk = replace(self.mochi.animations["walk"], name="walk_left", mirror=False)
        right = replace(self.mochi.animations["walk"], name="walk_right", mirror=False)
        animations = {
            "idle": self.mochi.animations["idle"],
            "walk_left": walk,
            "walk_right": right,
        }
        character = replace(
            self.mochi,
            id="directional",
            name="Directional",
            animations=animations,
            interactions={},
            behavior=replace(self.mochi.behavior),
        )
        engine, viewport = self.build_engine(character, position=QPoint(0, 200))

        self.assertTrue(engine.start_walk(duration=2.0, force=True))
        self.assertEqual(engine.state, "walk_left")
        self.assertFalse(engine._mirrored())  # noqa: SLF001

        engine.advance_walk(0.1)
        self.assertEqual(engine.state, "walk_right")
        self.assertEqual(viewport.moves[-1].x(), 0)

    def test_overlay_layer_emits_when_its_state_is_active(self) -> None:
        overlay_clip = replace(self.noir.animations["react"], name="spark", loop=True)
        layer = AnimationLayer(name="spark", clip=overlay_clip, states=("idle",))
        character = replace(self.noir, layers=(layer,))
        engine, _ = self.build_engine(character)
        overlays: list[object] = []
        engine.overlay_changed.connect(overlays.append)

        engine.refresh_frame()

        self.assertTrue(overlays)
        self.assertIsNotNone(overlays[-1])

    def test_offsets_combine_clip_and_character_anchor(self) -> None:
        idle = replace(self.noir.animations["idle"], offset=(2, 3))
        animations = {"idle": idle}
        character = replace(
            self.noir,
            animations=animations,
            behavior=replace(self.noir.behavior),
            anchor_offset=(10, -5),
        )
        engine, _ = self.build_engine(character)

        offset = engine.current_offset()
        self.assertEqual(offset, QPoint(round(12 * 0.54), round(-2 * 0.54)))

    def test_frame_events_are_emitted_on_their_frame(self) -> None:
        source = self.noir.animations["idle"]
        idle = replace(
            source,
            frames=(source.frames[0], source.frames[1]),
            frame_events={2: "blink"},
        )
        character = replace(self.noir, animations={"idle": idle})
        player = AnimationPlayer(character)
        self.addCleanup(player.deleteLater)
        self.addCleanup(player.stop)
        events: list[str] = []
        player.frame_event.connect(events.append)

        player.start()
        player.advance()

        self.assertEqual(events, ["blink"])

    def test_cursor_attention_turns_the_companion(self) -> None:
        engine, viewport = self.build_engine()
        viewport.cursor = QPoint(10, 250)

        self.assertTrue(engine._maybe_notice_cursor())  # noqa: SLF001
        self.assertTrue(engine._mirrored())  # noqa: SLF001 - facing left after noticing


class AssetFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_palette_recolors_exact_colors_and_keeps_alpha(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "pixel.png"
            image = Image.new("RGBA", (2, 1), (0, 0, 0, 0))
            image.putpixel((0, 0), (180, 120, 255, 255))
            image.putpixel((1, 0), (10, 10, 10, 255))
            image.save(path)

            assets = AssetManager()
            recolored = assets.frame_pixmap(
                path,
                QSize(2, 1),
                palette={"#b478ff": "#7fd4ff"},
                pixel_art=True,
            )
            plain = assets.frame_pixmap(path, QSize(2, 1), pixel_art=True)

            self.assertEqual(recolored.toImage().pixelColor(0, 0).name(), "#7fd4ff")
            self.assertEqual(plain.toImage().pixelColor(0, 0).name(), "#b478ff")
            self.assertEqual(recolored.toImage().pixelColor(1, 0).name(), "#0a0a0a")

    def test_sheet_crop_selects_one_cell(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sheet.png"
            image = Image.new("RGBA", (2, 1))
            image.putpixel((0, 0), (255, 0, 0, 255))
            image.putpixel((1, 0), (0, 255, 0, 255))
            image.save(path)

            assets = AssetManager()
            cell = assets.frame_pixmap(path, QSize(2, 1), crop=(1, 0, 1, 1), pixel_art=True)

            self.assertEqual(cell.toImage().pixelColor(0, 0).name(), "#00ff00")


class ImporterFeatureTests(unittest.TestCase):
    def make_sheet(self, root: Path, name: str = "idle.png", frames: int = 2) -> Path:
        sheet = Image.new("RGBA", (10 * frames, 10), (0, 0, 0, 0))
        draw = ImageDraw.Draw(sheet)
        for index in range(frames):
            draw.rectangle((index * 10 + 2, 2, index * 10 + 8, 8), fill=(220, 120, 40, 255))
        path = root / name
        sheet.save(path)
        return path

    def test_cell_size_is_inferred_from_columns_and_rows(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.make_sheet(root)
            spec = root / "animations.json"
            spec.write_text(
                json.dumps({"animations": {"idle": {"sheet": "idle.png", "columns": 2, "rows": 1}}}),
                encoding="utf-8",
            )

            report = import_sheet_pack(
                animations_spec=spec,
                out_dir=root / "pack",
                character_id="auto_grid",
                name="Auto Grid",
                universe="Test",
                description="",
                author="Tester",
                version="1.0.0",
                scale=2,
                margin=0,
                base_scale=1.0,
                pixel_art=True,
            )

            self.assertEqual(report["animations"]["idle"]["cell"], (10, 10))
            character, issues = CharacterLoader([]).load_pack(root / "pack")
            self.assertEqual(issues, ())
            self.assertEqual(character.frame_size, (14, 14))

    def test_dry_run_reports_duplicates_and_writes_no_pack(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.make_sheet(root, frames=2)
            spec = root / "animations.json"
            spec.write_text(
                json.dumps({"animations": {"idle": {"sheet": "idle.png", "columns": 2, "rows": 1}}}),
                encoding="utf-8",
            )
            out = root / "out"
            contact = root / "contact.png"

            report = import_sheet_pack(
                animations_spec=spec,
                out_dir=out,
                character_id="dry_pet",
                name="Dry Pet",
                universe="Test",
                description="",
                author="Tester",
                version="1.0.0",
                scale=1,
                margin=0,
                base_scale=1.0,
                pixel_art=True,
                dry_run=True,
                contact_sheet=contact,
            )

            self.assertTrue(report["dry_run"])
            self.assertEqual(report["frame_total"], 2)
            self.assertTrue(report["duplicates"])
            self.assertTrue(contact.is_file())
            self.assertFalse(out.exists())

    def test_zip_input_imports_a_complete_pack(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            staging = root / "staging"
            staging.mkdir()
            self.make_sheet(staging)
            spec = staging / "animations.json"
            spec.write_text(
                json.dumps(
                    {
                        "animations": {"idle": {"sheet": "idle.png", "columns": 2, "rows": 1}},
                        "behavior": {"notice_cursor": True},
                        "shadow": True,
                    }
                ),
                encoding="utf-8",
            )
            archive = root / "pack.zip"
            with zipfile.ZipFile(archive, "w") as bundle:
                bundle.write(spec, "animations.json")
                bundle.write(staging / "idle.png", "idle.png")

            out = root / "zipped_pack"
            code = importer_main(
                [
                    "--animations",
                    "animations.json",
                    "--out",
                    str(out),
                    "--id",
                    "zip_pet",
                    "--name",
                    "Zip Pet",
                    "--from-zip",
                    str(archive),
                    "--columns",
                    "2",
                    "--rows",
                    "1",
                    "--scale",
                    "1",
                    "--margin",
                    "0",
                ]
            )

            self.assertEqual(code, 0)
            self.assertTrue((out / "character.json").is_file())
            character, issues = CharacterLoader([]).load_pack(out)
            self.assertEqual(issues, ())
            self.assertTrue(character.shadow)
            self.assertTrue(character.behavior.notice_cursor)

    def test_pack_level_fields_are_written_through(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.make_sheet(root)
            spec = root / "animations.json"
            spec.write_text(
                json.dumps(
                    {
                        "animations": {"idle": {"sheet": "idle.png", "columns": 2, "rows": 1}},
                        "behavior": {"notice_cursor": True},
                        "variants": {"ghost": {"palette": {"#dc7828": "#7fd4ff"}}},
                        "shadow": True,
                    }
                ),
                encoding="utf-8",
            )

            report = import_sheet_pack(
                animations_spec=spec,
                out_dir=root / "pack",
                character_id="passthrough",
                name="Passthrough",
                universe="Test",
                description="",
                author="Tester",
                version="1.0.0",
                scale=1,
                margin=0,
                base_scale=1.0,
                pixel_art=True,
            )

            payload = report["payload"]
            self.assertTrue(payload["shadow"])
            self.assertIn("variants", payload)
            self.assertIn("behavior", payload)


class InspectorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        result = CharacterLoader([BUNDLED]).discover()
        cls.noir = result.find("animals_noir")
        assert cls.noir is not None

    def test_inspector_lists_every_clip_and_plays_the_default(self) -> None:
        dialog = PackInspectorDialog(self.noir)
        self.addCleanup(dialog.deleteLater)

        self.assertEqual(dialog._clips.count(), len(self.noir.animations))  # noqa: SLF001
        self.assertEqual(dialog._player.state, self.noir.default_animation)  # noqa: SLF001
        self.assertIsNotNone(dialog._player.current_frame)  # noqa: SLF001
        self.assertTrue(dialog._player.current_frame.is_file())  # noqa: SLF001

        dialog.close()


if __name__ == "__main__":
    unittest.main()
