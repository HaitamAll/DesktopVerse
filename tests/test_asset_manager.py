from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image  # noqa: E402
from PySide6.QtCore import QSize  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.asset_manager import AssetManager  # noqa: E402


class AssetManagerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_pixel_art_uses_nearest_neighbor_and_a_separate_cache_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "sprite.png"
            image = Image.new("RGBA", (2, 2))
            image.putpixel((0, 0), (255, 0, 0, 255))
            image.putpixel((1, 0), (0, 255, 0, 255))
            image.putpixel((0, 1), (0, 0, 255, 255))
            image.putpixel((1, 1), (255, 255, 255, 255))
            image.save(path)

            assets = AssetManager()
            nearest = assets.frame_pixmap(path, QSize(4, 4), pixel_art=True)
            smooth = assets.frame_pixmap(path, QSize(4, 4), pixel_art=False)

            self.assertEqual(assets.cached_pixmap_count(), 2)
            self.assertEqual(
                {nearest.toImage().pixelColor(x, y).name() for x in range(4) for y in range(4)},
                {"#ff0000", "#00ff00", "#0000ff", "#ffffff"},
            )
            self.assertGreater(
                len(
                    {
                        smooth.toImage().pixelColor(x, y).name()
                        for x in range(4)
                        for y in range(4)
                    }
                ),
                4,
            )


if __name__ == "__main__":
    unittest.main()
