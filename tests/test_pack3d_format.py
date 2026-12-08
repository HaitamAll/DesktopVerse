"""Tests for the experimental desktopverse-3d character format.

These tests are part of the production suite because the format parser has no
Panda3D, Qt or GPU dependency.  A broken pack must fail with a readable error
before a renderer is created.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from experiments.render3d.pack3d import Pack3DError, load_pack3d

PROJECT_ROOT = Path(__file__).resolve().parents[1]
FOX_PACK = PROJECT_ROOT / "experiments" / "render3d" / "packs" / "fox"


class Pack3DFormatTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.pack_dir = Path(self._temp.name) / "pack"
        self.pack_dir.mkdir()
        (self.pack_dir / "model.glb").write_bytes(b"glTF-test")
        (self.pack_dir / "preview.png").write_bytes(b"png")
        (self.pack_dir / "LICENSE.txt").write_text("CC0", encoding="utf-8")

    def tearDown(self) -> None:
        self._temp.cleanup()

    def _write(self, **overrides) -> None:
        data = {
            "format": "desktopverse-3d",
            "version": 1,
            "id": "test_pack",
            "name": "Test Pack",
            "model": "model.glb",
            "preview": "preview.png",
            "default_animation": "idle",
            "scale": 1.0,
            "camera": {"fov": 40, "distance": 2.0, "height": 0.1, "yaw": 30},
            "animations": {
                "idle": {"clip": "Survey", "loop": True, "fps": 12},
                "walk": {"clip": "WalkAnotherName", "loop": True},
            },
            "effects": [],
            "license": {
                "type": "CC0",
                "file": "LICENSE.txt",
                "source": "https://example.invalid/model",
                "attribution": "Example Artist",
            },
        }
        data.update(overrides)
        (self.pack_dir / "character.json").write_text(json.dumps(data), encoding="utf-8")

    def test_valid_pack_maps_abstract_names_to_arbitrary_clips(self) -> None:
        self._write()
        pack = load_pack3d(self.pack_dir)
        self.assertEqual(pack.id, "test_pack")
        self.assertEqual(pack.default_animation, "idle")
        self.assertEqual(pack.animations["walk"].clip, "WalkAnotherName")
        self.assertEqual(pack.camera.fov, 40.0)
        self.assertEqual(pack.license.file, self.pack_dir / "LICENSE.txt")

    def test_real_fox_pack_is_valid(self) -> None:
        pack = load_pack3d(FOX_PACK)
        self.assertEqual(pack.clip_names, ("idle", "walk", "run"))
        self.assertEqual(pack.default_clip.clip, "Survey")
        self.assertTrue(pack.model.is_file())
        self.assertTrue(pack.preview and pack.preview.is_file())

    def test_wrong_format_and_version_are_rejected(self) -> None:
        self._write(format="something-else")
        with self.assertRaisesRegex(Pack3DError, "format"):
            load_pack3d(self.pack_dir)
        self._write(version=99)
        with self.assertRaisesRegex(Pack3DError, "version"):
            load_pack3d(self.pack_dir)

    def test_model_must_exist_and_stay_inside_pack(self) -> None:
        self._write(model="missing.glb")
        with self.assertRaisesRegex(Pack3DError, "Model not found"):
            load_pack3d(self.pack_dir)
        self._write(model="../outside.glb")
        with self.assertRaisesRegex(Pack3DError, "inside the character folder"):
            load_pack3d(self.pack_dir)

    def test_default_animation_must_exist(self) -> None:
        self._write(default_animation="dance")
        with self.assertRaisesRegex(Pack3DError, "default_animation"):
            load_pack3d(self.pack_dir)

    def test_empty_animations_and_bad_animation_entries_are_rejected(self) -> None:
        self._write(animations={})
        with self.assertRaisesRegex(Pack3DError, "non-empty"):
            load_pack3d(self.pack_dir)
        self._write(animations={"idle": {"clip": ""}})
        with self.assertRaisesRegex(Pack3DError, "needs a 'clip'"):
            load_pack3d(self.pack_dir)

    def test_license_is_required_and_cannot_escape(self) -> None:
        self._write(license={"type": "CC0"})
        with self.assertRaisesRegex(Pack3DError, "'source' is required"):
            load_pack3d(self.pack_dir)
        self._write(
            license={
                "type": "CC0",
                "source": "https://example.invalid",
                "attribution": "Artist",
                "file": "../LICENSE.txt",
            }
        )
        with self.assertRaisesRegex(Pack3DError, "inside the character folder"):
            load_pack3d(self.pack_dir)

    def test_preview_must_stay_inside_pack(self) -> None:
        self._write(preview="../preview.png")
        with self.assertRaisesRegex(Pack3DError, "inside the character folder"):
            load_pack3d(self.pack_dir)


if __name__ == "__main__":
    unittest.main()
