"""Small reusable widgets and helpers for the control panel."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QVBoxLayout, QWidget

from core.asset_manager import normalize_palette, recolor_pixmap
from models.character import Character

PREVIEW_CACHE_SIZE = 256


@lru_cache(maxsize=PREVIEW_CACHE_SIZE)
def preview_pixmap(path: str, size: int, palette_key: tuple[tuple[str, str], ...] = ()) -> QPixmap:
    """Load, optionally recolor, and scale one preview image."""
    pixmap = QPixmap(path)
    if pixmap.isNull():
        return QPixmap()
    if palette_key:
        pixmap = recolor_pixmap(pixmap, dict(palette_key))
    return pixmap.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def character_preview_path(character: Character) -> Path | None:
    if character.preview is not None and character.preview.is_file():
        return character.preview
    if character.animations:
        return next(iter(character.animations.values())).frames[0]
    return None


def preview_label(character: Character, size: int, object_name: str = "PreviewBox") -> QLabel:
    label = QLabel()
    label.setObjectName(object_name)
    label.setFixedSize(size, size)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)

    path = character_preview_path(character)
    if path is not None:
        pixmap = preview_pixmap(str(path), size, normalize_palette(character.palette))
        if not pixmap.isNull():
            label.setPixmap(pixmap)
            return label

    label.setText(character.name[:1].upper() if character.name else "?")
    label.setStyleSheet("font-size: 22px; font-weight: 700; color: #C7BFFF;")
    return label


def status_pill(active: bool) -> QLabel:
    label = QLabel("On desktop" if active else "In library")
    label.setObjectName("StatusPill")
    label.setProperty("active", "true" if active else "false")
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return label


def section_heading(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setObjectName("SectionHeading")
    return label


def empty_state(title: str, body: str, action: QWidget | None = None) -> QFrame:
    frame = QFrame()
    frame.setObjectName("EmptyState")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(26, 26, 26, 26)
    layout.setSpacing(8)

    title_label = QLabel(title)
    title_label.setObjectName("EmptyTitle")
    body_label = QLabel(body)
    body_label.setObjectName("EmptyBody")
    body_label.setWordWrap(True)

    layout.addWidget(title_label)
    layout.addWidget(body_label)
    if action is not None:
        row = QHBoxLayout()
        row.addWidget(action)
        row.addStretch(1)
        layout.addSpacing(6)
        layout.addLayout(row)
    return frame


def make_button(text: str, object_name: str = "SmallButton") -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(object_name)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    return button


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
            continue
        child_layout = item.layout()
        if child_layout is not None:
            clear_layout(child_layout)
            child_layout.deleteLater()
