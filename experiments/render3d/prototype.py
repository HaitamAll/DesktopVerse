"""DesktopVerse 3D prototype window (experimental, not production).

Run from the project folder:

    PYTHONPATH=.venv3d/Lib/site-packages ./.venv/Scripts/python.exe \
        experiments/render3d/prototype.py

The left side shows the real offscreen Panda3D frame on a checkerboard so
transparency is visible.  The right side controls clip, playback, speed, scale,
camera distance and facing.  Nothing in the production application imports this
module.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from PySide6.QtCore import QElapsedTimer, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from experiments.render3d.pack3d import Pack3DError, load_pack3d  # noqa: E402
from experiments.render3d.panda_scene import (
    PandaScene,
    Render3DError,
    shutdown_engine,
    startup_seconds,
)

DEFAULT_PACK = Path("experiments/render3d/packs/fox")
DEFAULT_SMOKE_OUTPUT = Path("data/smoke/prototype.png")


class CheckerCanvas(QWidget):
    """Draws a transparent QImage over a checkerboard."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._image: QImage | None = None
        self.setMinimumSize(520, 520)
        self.setSizePolicy(self.sizePolicy().horizontalPolicy(), self.sizePolicy().verticalPolicy())

    def set_image(self, image: QImage) -> None:
        self._image = image
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#14161c"))
        square = 18
        for y in range(0, self.height(), square):
            for x in range(0, self.width(), square):
                if (x // square + y // square) % 2 == 0:
                    painter.fillRect(x, y, square, square, QColor("#20232c"))
                else:
                    painter.fillRect(x, y, square, square, QColor("#191b22"))

        if self._image is not None and not self._image.isNull():
            target = self.rect().adjusted(18, 18, -18, -18)
            scaled = self._image.scaled(
                target.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            x = target.left() + (target.width() - scaled.width()) // 2
            y = target.top() + (target.height() - scaled.height()) // 2
            painter.drawImage(x, y, scaled)
            painter.setPen(QPen(QColor("#3a3f4d"), 1))
            painter.drawRect(x, y, scaled.width() - 1, scaled.height() - 1)
        painter.end()


class PrototypeWindow(QWidget):
    def __init__(self, pack) -> None:
        super().__init__()
        self.pack = pack
        self.scene = PandaScene(pack)
        self._playing = True
        self._speed = 1.0
        self._fps = 0.0
        self._fps_frames = 0
        self._fps_since = time.perf_counter()
        self._last_image: QImage | None = None

        self.setWindowTitle("DesktopVerse - 3D prototype")
        self.resize(1120, 760)
        self._build_ui()

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._elapsed = QElapsedTimer()
        self._elapsed.start()

        # Pay the shader-compile cost before the window opens.
        self._render_once()
        if self._last_image is not None:
            self.canvas.set_image(self._last_image)
        self._timer.start()

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(18)

        self.canvas = CheckerCanvas(self)
        root.addWidget(self.canvas, 1)

        panel = QWidget(self)
        panel.setFixedWidth(370)
        panel_layout = QVBoxLayout(panel)
        panel_layout.setContentsMargins(0, 0, 0, 0)
        panel_layout.setSpacing(12)

        title = QLabel("3D CHARACTER PROTOTYPE")
        title.setObjectName("Title")
        subtitle = QLabel(
            f"{self.pack.name} - real Panda3D offscreen rendering, transparent "
            "background, skeletal animation."
        )
        subtitle.setWordWrap(True)
        subtitle.setObjectName("Muted")
        panel_layout.addWidget(title)
        panel_layout.addWidget(subtitle)

        animation_box = QGroupBox("Animation")
        animation_layout = QVBoxLayout(animation_box)
        self.animation_combo = QComboBox()
        self.animation_combo.addItems(list(self.pack.animations))
        self.animation_combo.setCurrentText(self.pack.default_animation)
        self.animation_combo.currentTextChanged.connect(self._select_animation)
        animation_layout.addWidget(self.animation_combo)

        buttons = QHBoxLayout()
        self.play_button = QPushButton("Pause")
        self.play_button.clicked.connect(self._toggle_play)
        reset_button = QPushButton("Reset view")
        reset_button.clicked.connect(self._reset_view)
        buttons.addWidget(self.play_button)
        buttons.addWidget(reset_button)
        animation_layout.addLayout(buttons)
        panel_layout.addWidget(animation_box)

        view_box = QGroupBox("View")
        view_layout = QFormLayout(view_box)
        view_layout.setVerticalSpacing(8)

        self.speed_slider, self.speed_value = self._slider(25, 200, 100)
        self.speed_slider.valueChanged.connect(self._view_changed)
        view_layout.addRow("Speed", self._row(self.speed_slider, self.speed_value))

        self.scale_slider, self.scale_value = self._slider(50, 200, 100)
        self.scale_slider.valueChanged.connect(self._view_changed)
        view_layout.addRow("Scale", self._row(self.scale_slider, self.scale_value))

        self.yaw_slider, self.yaw_value = self._slider(-180, 180, 0)
        self.yaw_slider.valueChanged.connect(self._view_changed)
        view_layout.addRow("Camera yaw", self._row(self.yaw_slider, self.yaw_value))

        self.camera_slider, self.camera_value = self._slider(60, 250, 100)
        self.camera_slider.valueChanged.connect(self._view_changed)
        view_layout.addRow("Distance", self._row(self.camera_slider, self.camera_value))

        self.facing_check = QCheckBox("Face left")
        self.facing_check.toggled.connect(self._facing_changed)
        view_layout.addRow("", self.facing_check)
        panel_layout.addWidget(view_box)

        stats_box = QGroupBox("Measured now")
        stats_layout = QVBoxLayout(stats_box)
        self.stats = QLabel("starting...")
        self.stats.setObjectName("Stats")
        self.stats.setWordWrap(True)
        stats_layout.addWidget(self.stats)
        panel_layout.addWidget(stats_box)

        license_label = QLabel(
            f"License: {self.pack.license.type}\n{self.pack.license.attribution}"
        )
        license_label.setWordWrap(True)
        license_label.setObjectName("License")
        panel_layout.addWidget(license_label)
        panel_layout.addStretch(1)

        root.addWidget(panel, 0)
        self.setStyleSheet(
            """
            QWidget { background: #101218; color: #e8eaf0; font-size: 13px; }
            QLabel#Title { font-size: 20px; font-weight: 700; letter-spacing: 1px; }
            QLabel#Muted { color: #a4a9b8; }
            QLabel#Stats { color: #bfe3c2; font-family: Consolas, monospace; }
            QLabel#License { color: #858b9c; font-size: 11px; }
            QGroupBox { border: 1px solid #2a2e3a; border-radius: 8px; margin-top: 10px;
                        padding: 12px 10px 10px 10px; font-weight: 600; }
            QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px;
                               color: #aab0c2; }
            QComboBox, QPushButton { background: #1b1f29; border: 1px solid #303645;
                                      border-radius: 5px; padding: 6px 8px; }
            QPushButton:hover, QComboBox:hover { border-color: #5d7bd8; }
            QSlider::groove:horizontal { height: 4px; background: #2a2f3b; border-radius: 2px; }
            QSlider::handle:horizontal { width: 14px; margin: -6px 0; border-radius: 7px;
                                         background: #7c9aff; }
            QCheckBox { spacing: 8px; }
            """
        )

    @staticmethod
    def _slider(minimum: int, maximum: int, value: int) -> tuple[QSlider, QLabel]:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        value_label = QLabel()
        value_label.setMinimumWidth(52)
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        return slider, value_label

    @staticmethod
    def _row(slider: QSlider, value_label: QLabel) -> QWidget:
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(slider, 1)
        layout.addWidget(value_label, 0)
        return widget

    def _select_animation(self, name: str) -> None:
        self.scene.play(name, restart=True)
        self._elapsed.restart()
        self._render_once()
        if self._last_image is not None:
            self.canvas.set_image(self._last_image)

    def _toggle_play(self) -> None:
        self._playing = not self._playing
        self.play_button.setText("Pause" if self._playing else "Play")
        if self._playing:
            self._elapsed.restart()

    def _reset_view(self) -> None:
        self.animation_combo.setCurrentText(self.pack.default_animation)
        self.scene.play(self.pack.default_animation, restart=True)
        self.speed_slider.setValue(100)
        self.scale_slider.setValue(100)
        self.yaw_slider.setValue(0)
        self.camera_slider.setValue(100)
        self.facing_check.setChecked(False)
        self._view_changed()

    def _view_changed(self) -> None:
        self._speed = self.speed_slider.value() / 100.0
        self.scene.set_scale(self.scale_slider.value() / 100.0)
        self.scene.set_yaw_offset(float(self.yaw_slider.value()))
        self.scene.set_camera_distance(self.camera_slider.value() / 100.0)
        self.speed_value.setText(f"{self._speed:.2f}x")
        self.scale_value.setText(f"{self.scale_slider.value()}%")
        self.yaw_value.setText(f"{self.yaw_slider.value()} deg")
        self.camera_value.setText(f"{self.camera_slider.value()}%")
        self._render_once()
        if self._last_image is not None:
            self.canvas.set_image(self._last_image)

    def _facing_changed(self, checked: bool) -> None:
        self.scene.set_facing_left(checked)
        self._render_once()
        if self._last_image is not None:
            self.canvas.set_image(self._last_image)

    def _tick(self) -> None:
        dt = min(max(self._elapsed.restart() / 1000.0, 0.0), 0.1)
        if self._playing:
            self.scene.advance(dt * self._speed)
        self._render_once()
        if self._last_image is not None:
            self.canvas.set_image(self._last_image)

        self._fps_frames += 1
        now = time.perf_counter()
        if now - self._fps_since >= 0.5:
            self._fps = self._fps_frames / (now - self._fps_since)
            self._fps_frames = 0
            self._fps_since = now
            self._update_stats()

    def _render_once(self) -> None:
        try:
            self._last_image = self.scene.render_image()
        except Render3DError as exc:
            self._last_image = None
            self.stats.setText(f"Render error: {exc}")
            return
        self._update_stats()

    def _update_stats(self) -> None:
        duration = self.scene.clip_duration()
        self.stats.setText(
            f"FPS: {self._fps:5.1f}   frame: {self.scene.last_render_ms:5.1f} ms\n"
            f"Clip: {self.scene.current_clip}   time: {self.scene.clip_time:4.2f} / {duration:4.2f} s\n"
            f"Canvas: {self._last_image.width() if self._last_image else 0} x "
            f"{self._last_image.height() if self._last_image else 0}\n"
            f"Panda startup: {(startup_seconds() or 0.0) * 1000:.0f} ms\n"
            f"Animation map: {', '.join(self.pack.animations)}"
        )

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        self._timer.stop()
        self.scene.release()
        shutdown_engine()
        super().closeEvent(event)


def run_smoke_test(app: QApplication, window: PrototypeWindow, output: Path) -> int:
    output.parent.mkdir(parents=True, exist_ok=True)
    window.show()
    app.processEvents()
    for _ in range(24):
        window._tick()
        app.processEvents()
        time.sleep(0.033)
    saved = window.grab().save(str(output))
    image = window._last_image
    print(f"smoke_test={bool(saved)} output={output}")
    print(f"fps={window._fps:.1f} frame_ms={window.scene.last_render_ms:.2f}")
    print(
        f"image={image.width() if image else 0}x{image.height() if image else 0} "
        f"corner_alpha={image.pixelColor(0, 0).alpha() if image else -1}"
    )
    window.close()
    app.processEvents()
    return 0 if saved and image is not None and image.pixelColor(0, 0).alpha() == 0 else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DesktopVerse 3D prototype")
    parser.add_argument("--pack", type=Path, default=DEFAULT_PACK)
    parser.add_argument("--smoke-test", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_SMOKE_OUTPUT)
    args = parser.parse_args(argv)

    try:
        pack = load_pack3d(args.pack)
    except Pack3DError as exc:
        print(f"Pack error: {exc}", file=sys.stderr)
        return 1

    app = QApplication([sys.argv[0]])
    app.setApplicationName("DesktopVerse 3D Prototype")
    try:
        window = PrototypeWindow(pack)
    except Render3DError as exc:
        print(f"Render error: {exc}", file=sys.stderr)
        return 1

    if args.smoke_test:
        return run_smoke_test(app, window, args.output)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
