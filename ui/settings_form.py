"""Reusable settings controls.

The same form is embedded in the Settings page of the control panel and in the
compact dialog opened from a pet's context menu.  Keeping one implementation
means both paths validate and apply exactly the same values.
"""

from __future__ import annotations

from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.settings import AppSettings


class SettingsForm(QWidget):
    def __init__(self, settings: AppSettings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._build_ui()

    def current_settings(self) -> AppSettings:
        return replace(
            self._settings,
            pet_scale=self._scale_slider.value() / 100.0,
            walk_speed=float(self._speed_slider.value()),
            animation_speed=self._animation_slider.value() / 100.0,
            always_on_top=self._on_top_check.isChecked(),
            auto_wander=self._wander_check.isChecked(),
        )

    def set_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self._set_slider(self._scale_slider, self._scale_value, round(settings.pet_scale * 100), "%")
        self._set_slider(self._speed_slider, self._speed_value, round(settings.walk_speed), " px/s")
        self._set_slider(
            self._animation_slider,
            self._animation_value,
            round(settings.animation_speed * 100),
            "%",
        )
        self._on_top_check.setChecked(settings.always_on_top)
        self._wander_check.setChecked(settings.auto_wander)

    # -- UI ------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(14)

        companion_card = self._card("COMPANION")
        self._scale_slider, self._scale_value = self._add_slider(
            companion_card,
            "Companion size",
            "Scales the sprite without changing the character pack.",
            30,
            250,
            round(self._settings.pet_scale * 100),
            "%",
        )
        self._speed_slider, self._speed_value = self._add_slider(
            companion_card,
            "Walking speed",
            "Pixels per second while wandering across the desktop.",
            5,
            200,
            round(self._settings.walk_speed),
            " px/s",
        )
        self._animation_slider, self._animation_value = self._add_slider(
            companion_card,
            "Animation speed",
            "A multiplier on every animation's FPS from its character pack.",
            25,
            300,
            round(self._settings.animation_speed * 100),
            "%",
        )
        root.addWidget(companion_card)

        behavior_card = self._card("BEHAVIOR")
        self._on_top_check = QCheckBox("Always on top of other windows")
        self._on_top_check.setChecked(self._settings.always_on_top)
        behavior_card.layout().addWidget(self._on_top_check)

        self._wander_check = QCheckBox("Let companions wander and nap on their own")
        self._wander_check.setChecked(self._settings.auto_wander)
        behavior_card.layout().addWidget(self._wander_check)

        behavior_hint = QLabel("Click a pet for its special move, hover for a reaction.")
        behavior_hint.setObjectName("Hint")
        behavior_card.layout().addWidget(behavior_hint)
        root.addWidget(behavior_card)

    def _card(self, section_title: str) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 18)
        layout.setSpacing(14)

        label = QLabel(section_title)
        label.setObjectName("SectionTitle")
        layout.addWidget(label)
        return card

    def _add_slider(
        self,
        card: QFrame,
        title: str,
        hint: str,
        minimum: int,
        maximum: int,
        value: int,
        suffix: str,
    ) -> tuple[QSlider, QLabel]:
        row = QHBoxLayout()
        row.setSpacing(8)
        title_label = QLabel(title)
        value_label = QLabel(f"{value}{suffix}")
        value_label.setObjectName("Value")
        value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(title_label)
        row.addStretch(1)
        row.addWidget(value_label)
        card.layout().addLayout(row)

        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(value)
        card.layout().addWidget(slider)

        hint_label = QLabel(hint)
        hint_label.setObjectName("Hint")
        hint_label.setWordWrap(True)
        card.layout().addWidget(hint_label)

        slider.valueChanged.connect(lambda new_value: value_label.setText(f"{new_value}{suffix}"))
        return slider, value_label

    @staticmethod
    def _set_slider(slider: QSlider, label: QLabel, value: int, suffix: str) -> None:
        slider.blockSignals(True)
        slider.setValue(value)
        slider.blockSignals(False)
        label.setText(f"{value}{suffix}")
