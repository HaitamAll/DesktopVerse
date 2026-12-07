from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from core.character_loader import CharacterLoader
from tools.import_sprite_sheet import import_sheet_pack


class SpriteSheetImporterTests(unittest.TestCase):
    def test_slices_a_strip_into_aligned_frames_and_a_valid_pack(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            sheet = Image.new("RGBA", (20, 10), (0, 0, 0, 0))
            draw = ImageDraw.Draw(sheet)
            draw.rectangle((2, 2, 8, 8), fill=(220, 120, 40, 255))
            draw.rectangle((12, 2, 18, 8), fill=(220, 120, 40, 255))
            sheet.save(root / "idle.png")

            spec = root / "animations.json"
            spec.write_text(
                json.dumps(
                    {
                        "animations": {
                            "idle": {
                                "sheet": "idle.png",
                                "fps": 8,
                                "loop": True,
                                "frame_durations_ms": [120, 240],
                            },
                        }
                    }
                ),
                encoding="utf-8",
            )

            out = root / "pack"
            import_sheet_pack(
                animations_spec=spec,
                out_dir=out,
                character_id="imported_pet",
                name="Imported Pet",
                universe="Test",
                description="",
                author="Tester",
                version="1.0.0",
                frame_width=10,
                frame_height=10,
                scale=2,
                margin=1,
                base_scale=0.5,
                pixel_art=True,
            )

            frames = sorted((out / "idle").glob("*.png"))
            self.assertEqual(len(frames), 2)
            with Image.open(frames[0]) as frame:
                self.assertEqual(frame.size, (18, 18))
            self.assertTrue((out / "preview.png").is_file())

            character, issues = CharacterLoader([]).load_pack(out)
            self.assertEqual(issues, ())
            self.assertEqual(character.id, "imported_pet")
            self.assertTrue(character.pixel_art)
            idle = character.animations["idle"]
            self.assertEqual(idle.frame_count, 2)
            self.assertAlmostEqual(idle.frame_duration_at(0), 0.12)
            self.assertAlmostEqual(idle.frame_duration_at(1), 0.24)
            self.assertEqual(character.frame_size, (18, 18))


if __name__ == "__main__":
    unittest.main()
