"""Renderer tests for the isolated 3D experiment.

Run with:
    PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe \
        -m unittest discover -s experiments/render3d/tests -t . -v

Panda3D is not a production dependency, so this module is skipped by any test
environment that does not provide it.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
from PIL import Image  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PACK_DIR = PROJECT_ROOT / "experiments" / "render3d" / "packs" / "fox"
BAKED_DIR = PROJECT_ROOT / "experiments" / "render3d" / "baked" / "fox"

if importlib.util.find_spec("panda3d") is None:
    raise unittest.SkipTest("Panda3D is not installed; 3D tests are optional.")

from core.asset_manager import AssetManager  # noqa: E402
from core.character_loader import CharacterLoader  # noqa: E402
from experiments.render3d.pack3d import load_pack3d  # noqa: E402
from experiments.render3d.panda_scene import (  # noqa: E402
    PandaScene,
    Render3DError,
    shutdown_engine,
)
from experiments.render3d.renderer_interface import Panda3DRenderer, SpriteRenderer  # noqa: E402


def to_pil(image: QImage) -> Image.Image:
    rgba = image.convertToFormat(QImage.Format.Format_RGBA8888)
    return Image.frombytes("RGBA", (rgba.width(), rgba.height()), bytes(rgba.constBits()))


def alpha_bbox(image: QImage):
    return to_pil(image).getchannel("A").getbbox()


def opaque_pixels(image: QImage) -> int:
    alpha = to_pil(image).getchannel("A")
    return sum(1 for value in alpha.get_flattened_data() if value > 0)


class PandaSceneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.pack = load_pack3d(PACK_DIR)
        cls.scene = PandaScene(cls.pack)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.scene.release()
        shutdown_engine()

    def test_pack_maps_abstract_animations_to_actual_clips(self) -> None:
        self.assertIn("Survey", self.scene.available_clips)
        self.assertEqual(self.pack.animations["idle"].clip, "Survey")
        self.assertEqual(self.pack.animations["walk"].clip, "Walk")
        self.scene.play("walk")
        self.assertEqual(self.scene.current_animation, "walk")
        self.assertEqual(self.scene.current_clip, "Walk")
        self.assertGreater(self.scene.clip_duration(), 0)

    def test_render_is_transparent_and_not_empty(self) -> None:
        self.scene.play("idle")
        self.scene.set_time(0.4)
        image = self.scene.render_image()
        self.assertEqual(image.size(), QSize(512, 512))
        self.assertEqual(image.pixelColor(0, 0).alpha(), 0)
        self.assertGreater(opaque_pixels(image), 1000)

    def test_switching_animation_changes_pixels(self) -> None:
        self.scene.play("idle", restart=True)
        self.scene.set_time(0.4)
        idle = self.scene.render_image()
        self.scene.play("walk", restart=True)
        self.scene.set_time(0.4)
        walk = self.scene.render_image()
        self.assertNotEqual(bytes(idle.constBits()), bytes(walk.constBits()))
        self.assertEqual(self.scene.current_animation, "walk")

    def test_scale_changes_silhouette_and_facing_mirrors(self) -> None:
        self.scene.play("idle", restart=True)
        self.scene.set_time(0.4)
        self.scene.set_scale(0.8)
        small = self.scene.render_image()
        self.scene.set_scale(1.2)
        large = self.scene.render_image()
        small_box = alpha_bbox(small)
        large_box = alpha_bbox(large)
        self.assertIsNotNone(small_box)
        self.assertIsNotNone(large_box)
        small_area = (small_box[2] - small_box[0]) * (small_box[3] - small_box[1])
        large_area = (large_box[2] - large_box[0]) * (large_box[3] - large_box[1])
        self.assertGreater(large_area, small_area)

        self.scene.set_facing_left(True)
        mirrored = self.scene.render_image()
        expected = large.flipped(Qt.Orientation.Horizontal)
        self.assertEqual(bytes(mirrored.constBits()), bytes(expected.constBits()))
        self.scene.set_facing_left(False)
        self.scene.set_scale(1.0)

    def test_release_rejects_further_rendering(self) -> None:
        scene = PandaScene(self.pack)
        scene.release()
        with self.assertRaises(Render3DError):
            scene.render_image()

    def test_missing_glb_clip_fails_with_available_clip_list(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            pack_dir = Path(temp) / "broken"
            pack_dir.mkdir()
            shutil.copyfile(PACK_DIR / "model.glb", pack_dir / "model.glb")
            shutil.copyfile(PACK_DIR / "preview.png", pack_dir / "preview.png")
            shutil.copyfile(PACK_DIR / "LICENSE.txt", pack_dir / "LICENSE.txt")
            data = json.loads((PACK_DIR / "character.json").read_text(encoding="utf-8"))
            data["animations"]["idle"]["clip"] = "NoSuchClip"
            (pack_dir / "character.json").write_text(json.dumps(data), encoding="utf-8")
            broken = load_pack3d(pack_dir)
            with self.assertRaisesRegex(Render3DError, "missing clip"):
                PandaScene(broken)


class RendererAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        cls.pack = load_pack3d(PACK_DIR)

    def test_sprite_renderer_wraps_existing_2d_engine(self) -> None:
        result = CharacterLoader([PROJECT_ROOT / "characters"]).discover()
        self.assertTrue(result.characters)
        character = result.characters[0]
        renderer = SpriteRenderer(AssetManager())
        renderer.load(character)
        renderer.play(character.default_animation)
        renderer.set_time(0.2)
        pixmap = renderer.render(QSize(128, 128))
        self.assertFalse(pixmap.isNull())
        self.assertGreater(pixmap.width(), 0)
        renderer.release()
        self.assertIsNone(renderer.character)

    def test_panda_adapter_loads_plays_renders_and_releases(self) -> None:
        renderer = Panda3DRenderer()
        renderer.load(self.pack)
        renderer.play("walk")
        renderer.set_time(0.2)
        renderer.set_scale(1.1)
        renderer.set_facing(True)
        pixmap = renderer.render(QSize(96, 96))
        self.assertFalse(pixmap.isNull())
        self.assertLessEqual(pixmap.width(), 96)
        renderer.release()
        self.assertIsNone(renderer.scene)

    def test_baked_pack_is_accepted_by_2d_loader_without_issues(self) -> None:
        character, issues = CharacterLoader([]).load_pack(BAKED_DIR)
        self.assertEqual(issues, ())
        self.assertEqual(character.frame_size, (256, 256))
        self.assertEqual(tuple(character.animations), ("idle", "walk", "run"))
        renderer = SpriteRenderer(AssetManager())
        renderer.load(character)
        renderer.play("idle")
        renderer.set_time(0.5)
        pixmap = renderer.render(QSize(256, 256))
        self.assertFalse(pixmap.isNull())


if __name__ == "__main__":
    unittest.main()
