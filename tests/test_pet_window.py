from __future__ import annotations

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, QSize, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.asset_manager import AssetManager  # noqa: E402
from core.character_loader import CharacterLoader  # noqa: E402
from ui.pet_window import PetWindow  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class PetWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        result = CharacterLoader([PROJECT_ROOT / "characters"]).discover()
        cls.character = result.find("original_mochi")
        assert cls.character is not None, "bundled Mochi pack should load"
        cls.assets = AssetManager()

    def setUp(self) -> None:
        self.window = PetWindow()
        self.window.set_canvas_size(QSize(160, 160))
        pixmap = self.assets.frame_pixmap(
            self.character.animations["idle"].frames[0],
            QSize(160, 160),
            dpr=1.0,
        )
        self.window.set_frame(pixmap)
        self.window.show()
        self.app.processEvents()

    def tearDown(self) -> None:
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def test_window_is_frameless_transparent_tool_window(self) -> None:
        self.assertEqual(self.window.size(), QSize(160, 160))
        self.assertTrue(self.window.windowFlags() & Qt.WindowType.FramelessWindowHint)
        self.assertTrue(self.window.windowFlags() & Qt.WindowType.Tool)
        self.assertTrue(self.window.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground))

    def test_rendered_background_is_transparent(self) -> None:
        canvas = QPixmap(160, 160)
        canvas.fill(Qt.GlobalColor.transparent)
        self.window.render(canvas)

        image = canvas.toImage()
        self.assertTrue(image.hasAlphaChannel())
        self.assertEqual(image.pixelColor(1, 1).alpha(), 0)

        visible_samples = sum(
            1
            for y in range(0, 160, 4)
            for x in range(0, 160, 4)
            if image.pixelColor(x, y).alpha() > 0
        )
        self.assertGreater(visible_samples, 20)

    def test_always_on_top_can_be_toggled(self) -> None:
        self.window.set_always_on_top(False)
        self.assertFalse(self.window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)

        self.window.set_always_on_top(True)
        self.assertTrue(self.window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)

    def test_single_click_without_drag_emits_clicked(self) -> None:
        clicks: list[int] = []
        self.window.clicked.connect(lambda: clicks.append(1))

        self._send_mouse(QEvent.Type.MouseButtonPress, QPoint(80, 80), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        self._send_mouse(QEvent.Type.MouseButtonRelease, QPoint(80, 80), Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)

        self.assertEqual(len(clicks), 1)

    def test_dragging_moves_the_window_without_clicking(self) -> None:
        self.window.move(200, 200)
        self.app.processEvents()
        start = self.window.pos()

        clicks: list[int] = []
        started: list[int] = []
        finished: list[int] = []
        self.window.clicked.connect(lambda: clicks.append(1))
        self.window.drag_started.connect(lambda: started.append(1))
        self.window.drag_finished.connect(lambda: finished.append(1))

        self._send_mouse(QEvent.Type.MouseButtonPress, QPoint(50, 50), Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        self._send_mouse(QEvent.Type.MouseMove, QPoint(90, 50), Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
        self._send_mouse(QEvent.Type.MouseButtonRelease, QPoint(90, 50), Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)

        self.assertEqual(self.window.pos(), start + QPoint(40, 0))
        self.assertEqual(len(started), 1)
        self.assertEqual(len(finished), 1)
        self.assertEqual(clicks, [])

    def _send_mouse(self, event_type, local: QPoint, button, buttons) -> None:
        global_position = self.window.mapToGlobal(local)
        event = QMouseEvent(
            event_type,
            QPointF(local),
            QPointF(global_position),
            button,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(self.window, event)


if __name__ == "__main__":
    unittest.main()
