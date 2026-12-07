"""Compact settings dialog opened from a companion's context menu.

The controls live in ``SettingsForm`` so this dialog and the control panel's
Settings page cannot drift apart.  The dialog only adds a character-aware
header, a scroll region for smaller screens, and the Save/Cancel footer.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor, QGuiApplication, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.settings import AppSettings
from models.character import Character
from ui.settings_form import SettingsForm

PREVIEW_SIZE = 64


class SettingsDialog(QDialog):
    def __init__(
        self,
        settings: AppSettings,
        *,
        character: Character | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._updated = settings
        self._character = character

        self.setWindowTitle("DesktopVerse Settings")
        self.setModal(True)
        self.setFixedWidth(500)
        self.setMinimumHeight(460)
        self.setMaximumHeight(self._maximum_height())
        self._build_ui()
        self.layout().activate()
        self._fit_to_content()

    @property
    def updated_settings(self) -> AppSettings:
        return self._updated

    def accept(self) -> None:  # noqa: D401 - Qt API
        self._updated = self._form.current_settings()
        super().accept()

    # -- UI ------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header_widget = QWidget()
        header_layout = QHBoxLayout(header_widget)
        header_layout.setContentsMargins(26, 22, 26, 12)
        header_layout.addLayout(self._build_header())
        root.addWidget(header_widget)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
        )
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(26, 6, 26, 10)
        content_layout.setSpacing(14)
        self._form = SettingsForm(self._updated)
        content_layout.addWidget(self._form)
        content_layout.addStretch(1)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        footer_widget = QWidget()
        footer_layout = QHBoxLayout(footer_widget)
        footer_layout.setContentsMargins(26, 12, 26, 20)
        footer_layout.addLayout(self._build_footer())
        root.addWidget(footer_widget)

        self._header_widget = header_widget
        self._content_widget = content
        self._footer_widget = footer_widget

    def _fit_to_content(self) -> None:
        content_height = self._content_widget.sizeHint().height()
        chrome_height = self._header_widget.sizeHint().height() + self._footer_widget.sizeHint().height()
        target = max(460, chrome_height + content_height + 10)
        self.resize(500, min(target, self._maximum_height()))

    @staticmethod
    def _maximum_height() -> int:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        if screen is None:
            return 760
        return max(460, min(760, int(screen.availableGeometry().height() * 0.92)))

    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(16)

        preview = QLabel()
        preview.setFixedSize(PREVIEW_SIZE, PREVIEW_SIZE)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setStyleSheet(
            "background-color: #171A23; border: 1px solid #272D3D; border-radius: 14px;"
        )
        if self._character and self._character.preview and self._character.preview.is_file():
            pixmap = QPixmap(str(self._character.preview))
            if not pixmap.isNull():
                preview.setPixmap(
                    pixmap.scaled(
                        PREVIEW_SIZE,
                        PREVIEW_SIZE,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        header.addWidget(preview)

        text_column = QVBoxLayout()
        text_column.setSpacing(2)
        title = QLabel("Settings")
        title.setObjectName("Title")
        subtitle = QLabel("Tune how your companions live on your desktop.")
        subtitle.setObjectName("Subtitle")
        if self._character:
            subtitle.setText(f"Tuning for {self._character.name} · {self._character.universe}")
        text_column.addWidget(title)
        text_column.addWidget(subtitle)
        header.addLayout(text_column, 1)
        return header

    def _build_footer(self) -> QHBoxLayout:
        footer = QHBoxLayout()
        footer.setSpacing(10)

        saved_note = QLabel("Changes apply to every companion when saved.")
        saved_note.setObjectName("Hint")
        footer.addWidget(saved_note)
        footer.addStretch(1)

        cancel = QPushButton("Cancel")
        cancel.setObjectName("GhostButton")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)

        save = QPushButton("Save changes")
        save.setObjectName("PrimaryButton")
        save.setDefault(True)
        save.clicked.connect(self.accept)
        footer.addWidget(save)
        return footer
