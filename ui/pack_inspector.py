"""Animated pack inspector.

The library card shows one static frame.  This dialog plays every clip at its
real speed, reports frame timing and events, and marks clips the runtime can
never reach.  It is the fastest way for a pack author to check alignment,
timing and the effect of ``frame_durations_ms`` without adding the companion to
the desktop.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.animation_engine import AnimationPlayer
from core.asset_manager import AssetManager
from models.character import Character
from ui.widgets import make_button

PREVIEW_SIZE = 360


class PackInspectorDialog(QDialog):
    def __init__(self, character: Character, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._character = character
        self._assets = AssetManager()
        self._player = AnimationPlayer(character, self)
        self._selected: str | None = None
        self._repeat_enabled = True

        self.setWindowTitle(f"Preview - {character.name}")
        self.resize(760, 540)
        self._build_ui()

        self._player.frame_changed.connect(self._on_frame)
        self._player.state_changed.connect(self._on_state)
        self._player.frame_event.connect(self._on_event)
        self._player.finished.connect(self._on_finished)

        names = list(character.animations)
        default_index = names.index(character.default_animation) if character.default_animation in names else 0
        if self._clips.count():
            self._clips.setCurrentRow(default_index)

    # -- UI ------------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(8)
        heading = QLabel("Animations")
        heading.setObjectName("SectionHeading")
        left.addWidget(heading)

        self._clips = QListWidget()
        self._clips.setMinimumWidth(220)
        unreachable = set(self._character.unreachable)
        for name, clip in self._character.animations.items():
            suffix = ""
            if name in unreachable:
                suffix = "  (never plays)"
            elif not clip.loop:
                suffix = "  (one-shot)"
            item = QListWidgetItem(f"{name}{suffix}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            self._clips.addItem(item)
        self._clips.currentItemChanged.connect(self._on_clip_selected)
        left.addWidget(self._clips, 1)

        self._details = QLabel()
        self._details.setObjectName("Hint")
        self._details.setWordWrap(True)
        left.addWidget(self._details)

        if self._character.unreachable:
            warning = QLabel(
                "Unreferenced clips: " + ", ".join(self._character.unreachable)
            )
            warning.setObjectName("WarningText")
            warning.setWordWrap(True)
            left.addWidget(warning)

        right = QVBoxLayout()
        right.setSpacing(10)
        self._preview = QLabel()
        self._preview.setObjectName("PreviewBoxLarge")
        self._preview.setFixedSize(PREVIEW_SIZE, PREVIEW_SIZE)
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(self._preview, 0, Qt.AlignmentFlag.AlignHCenter)

        self._frame_info = QLabel("Select an animation to preview it.")
        self._frame_info.setObjectName("Hint")
        self._frame_info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(self._frame_info)

        self._events = QLabel("")
        self._events.setObjectName("UniverseTag")
        self._events.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right.addWidget(self._events)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self._play_button = make_button("Pause", "SmallButton")
        self._play_button.clicked.connect(self._toggle_pause)
        controls.addWidget(self._play_button)

        replay = make_button("Replay", "SmallButton")
        replay.clicked.connect(self._replay)
        controls.addWidget(replay)

        speed_label = QLabel("Speed")
        speed_label.setObjectName("Hint")
        controls.addWidget(speed_label)
        self._speed = QComboBox()
        self._speed.addItems(["0.5x", "1x", "1.5x", "2x"])
        self._speed.setCurrentText("1x")
        self._speed.currentTextChanged.connect(self._on_speed_changed)
        controls.addWidget(self._speed)

        self._repeat = QCheckBox("Repeat one-shots")
        self._repeat.setChecked(True)
        self._repeat.toggled.connect(self._on_repeat_toggled)
        controls.addWidget(self._repeat)
        controls.addStretch(1)

        close = make_button("Close", "SmallButton")
        close.clicked.connect(self.accept)
        controls.addWidget(close)

        right.addLayout(controls)
        layout.addLayout(left, 0)
        layout.addLayout(right, 1)

    # -- playback ------------------------------------------------------

    def _on_clip_selected(self, current: QListWidgetItem | None, _previous=None) -> None:
        if current is None:
            return
        name = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(name, str):
            return
        self._selected = name
        self._player.play(name, force=True, restart=True)
        self._play_button.setText("Pause")
        self._update_details(name)

    def _update_details(self, name: str) -> None:
        clip = self._character.animations[name]
        mode = "loop" if clip.loop else "one-shot"
        self._details.setText(
            f"{clip.frame_count} frames · {clip.fps:g} fps · {mode} · priority {clip.priority}\n"
            f"Cycle length {clip.duration * 1000:.0f} ms"
        )

    def _on_state(self, state: str) -> None:
        clip = self._character.animation(state)
        if clip is not None:
            self._update_details(state)

    def _on_frame(self, path: object) -> None:
        if not isinstance(path, Path):
            return
        clip = self._player.clip
        if clip is None:
            return
        index = self._player.frame_index
        try:
            pixmap = self._assets.frame_pixmap(
                path,
                QSize(PREVIEW_SIZE, PREVIEW_SIZE),
                pixel_art=self._character.pixel_art,
                crop=clip.frame_rect_at(index),
                palette=self._character.palette,
            )
        except Exception:
            self._preview.setText("This frame could not be decoded.")
            return
        self._preview.setPixmap(pixmap)
        event = clip.event_at(index)
        self._frame_info.setText(
            f"{clip.name} · frame {index + 1}/{clip.frame_count} · "
            f"{clip.frame_duration_at(index) * 1000:.0f} ms"
        )
        self._events.setText(f"event: {event}" if event else "")

    def _on_event(self, event: str) -> None:
        self._events.setText(f"event: {event}")

    def _on_finished(self, name: str) -> None:
        if not self._repeat_enabled or not self._selected:
            return
        # Replaying inside the signal keeps the player from flashing idle first.
        self._replay()

    def _replay(self) -> None:
        if self._selected is None:
            return
        self._player.play(self._selected, force=True, restart=True)

    def _toggle_pause(self) -> None:
        if self._player.is_paused:
            self._player.resume()
            self._play_button.setText("Pause")
        else:
            self._player.pause()
            self._play_button.setText("Play")

    def _on_speed_changed(self, text: str) -> None:
        try:
            scale = float(text.rstrip("x"))
        except ValueError:
            return
        self._player.set_speed_scale(scale)

    def _on_repeat_toggled(self, checked: bool) -> None:
        self._repeat_enabled = checked

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt naming
        self._player.stop()
        super().closeEvent(event)

    def done(self, result: int) -> None:
        self._player.stop()
        super().done(result)
