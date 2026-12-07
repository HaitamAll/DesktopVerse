"""Character Library page: browse, filter and install character packs.

The page is a view over the controller's catalog.  It never edits the catalog
directly: adding a companion asks the controller, installing a pack asks the
controller, and the resulting signals trigger a refresh.
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.controller import DesktopVerseController
from models.character import Character
from ui.pack_inspector import PackInspectorDialog
from ui.widgets import (
    clear_layout,
    empty_state,
    make_button,
    preview_label,
    status_pill,
)

ALL_UNIVERSES = "All universes"
MAX_GRID_COLUMNS = 3
MIN_CARD_WIDTH = 290
GRID_SPACING = 16


class CharacterLibraryPage(QWidget):
    def __init__(self, controller: DesktopVerseController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._cards_timer = QTimer(self)
        self._cards_timer.setSingleShot(True)
        self._cards_timer.timeout.connect(self._render_cards)
        self._build_ui()
        self.refresh()

    # -- UI ------------------------------------------------------------

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        content.setObjectName("PageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(18)

        header = QHBoxLayout()
        header.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(4)
        title = QLabel("Character Library")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Browse your installed companions and add them to the desktop.")
        subtitle.setObjectName("PageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)

        install = QPushButton("Install local pack...")
        install.setObjectName("PrimaryButton")
        install.setCursor(Qt.CursorShape.PointingHandCursor)
        install.clicked.connect(self._install_pack)
        header.addWidget(install, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(header)

        self._warning = QLabel()
        self._warning.setObjectName("WarningText")
        self._warning.setWordWrap(True)
        self._warning.hide()
        layout.addWidget(self._warning)

        filters = QHBoxLayout()
        filters.setSpacing(10)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search by name, universe or author...")
        self._search.setClearButtonEnabled(True)
        self._search.setMinimumWidth(280)
        self._search.textChanged.connect(self._render_cards)
        filters.addWidget(self._search, 1)

        self._universe = QComboBox()
        self._universe.setMinimumWidth(180)
        self._universe.currentTextChanged.connect(self._render_cards)
        filters.addWidget(self._universe)

        self._count = QLabel()
        self._count.setObjectName("Hint")
        self._count.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        filters.addWidget(self._count)
        layout.addLayout(filters)

        self._grid_container = QWidget()
        self._grid = QGridLayout(self._grid_container)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(GRID_SPACING)
        self._grid.setVerticalSpacing(16)
        for column in range(MAX_GRID_COLUMNS):
            self._grid.setColumnStretch(column, 1)
        layout.addWidget(self._grid_container)
        layout.addStretch(1)

        scroll.setWidget(content)
        root.addWidget(scroll)

    def refresh(self) -> None:
        universes = self._controller.universes
        current = self._universe.currentText() or ALL_UNIVERSES

        self._universe.blockSignals(True)
        self._universe.clear()
        self._universe.addItem(ALL_UNIVERSES)
        self._universe.addItems(universes)
        if current in (ALL_UNIVERSES, *universes):
            self._universe.setCurrentText(current)
        else:
            self._universe.setCurrentIndex(0)
        self._universe.blockSignals(False)

        issues = self._controller.issues
        if issues:
            first = issues[0]
            self._warning.setText(
                f"{len(issues)} character pack issue(s) were found while loading. "
                f"First: {first.source.name}: {first.message}"
            )
            self._warning.setToolTip(
                "\n".join(f"{issue.source}: {issue.message}" for issue in issues)
            )
            self._warning.show()
        else:
            self._warning.hide()

        self._render_cards()
        self._cards_timer.start(0)

    # -- cards ---------------------------------------------------------

    def _filtered_characters(self) -> list[Character]:
        query = self._search.text().strip().casefold()
        universe = self._universe.currentText()
        characters = self._controller.characters
        if universe and universe != ALL_UNIVERSES:
            characters = tuple(c for c in characters if c.universe == universe)
        if query:
            characters = tuple(
                c
                for c in characters
                if query in c.name.casefold()
                or query in c.universe.casefold()
                or query in c.author.casefold()
                or query in c.description.casefold()
            )
        return list(characters)

    def _column_count(self) -> int:
        available = self._grid_container.width()
        if available <= 1:
            return MAX_GRID_COLUMNS
        columns = (available + GRID_SPACING) // (MIN_CARD_WIDTH + GRID_SPACING)
        return max(1, min(MAX_GRID_COLUMNS, columns))

    def _render_cards(self) -> None:
        clear_layout(self._grid)
        characters = self._filtered_characters()
        total = len(self._controller.characters)
        self._count.setText(f"{len(characters)} of {total} characters")
        columns = self._column_count()
        for column in range(MAX_GRID_COLUMNS):
            self._grid.setColumnStretch(column, 1 if column < columns else 0)

        if not characters:
            if total == 0:
                action = make_button("Install a character pack", "SmallPrimary")
                action.clicked.connect(self._install_pack)
                state = empty_state(
                    "Your library is empty",
                    "Install a local character pack to bring your first companion to the desktop. "
                    "Packs are folders containing character.json and PNG animation frames.",
                    action,
                )
            else:
                action = make_button("Clear filters", "SmallButton")
                action.clicked.connect(self._clear_filters)
                state = empty_state(
                    "No characters match",
                    "Try another search or choose a different universe.",
                    action,
                )
            self._grid.addWidget(state, 0, 0, 1, columns)
            return

        for index, character in enumerate(characters):
            self._grid.addWidget(
                self._build_card(character),
                index // columns,
                index % columns,
            )

    def _build_card(self, character: Character) -> QFrame:
        active = self._controller.is_on_desktop(character.id)

        card = QFrame()
        card.setObjectName("LibraryCard")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(9)

        layout.addWidget(preview_label(character, 168, "PreviewBoxLarge"), 0, Qt.AlignmentFlag.AlignHCenter)

        name = QLabel(character.name)
        name.setObjectName("CardTitle")
        name.setWordWrap(True)
        layout.addWidget(name)

        universe = QLabel(character.universe)
        universe.setObjectName("UniverseTag")
        layout.addWidget(universe)

        description = QLabel(character.description or "No description provided.")
        description.setObjectName("Description")
        description.setWordWrap(True)
        description.setMinimumHeight(34)
        description.setMaximumHeight(52)
        layout.addWidget(description)

        author = QLabel(
            f"v{character.version} · by {character.author}" if character.author else f"v{character.version}"
        )
        author.setObjectName("Hint")
        layout.addWidget(author)

        layout.addStretch(1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        footer.addWidget(status_pill(active))
        footer.addStretch(1)

        preview = make_button("Preview", "SmallButton")
        preview.setToolTip("Play every animation in this pack and check its timing.")
        preview.clicked.connect(lambda _=False, c=character: self._preview_character(c))
        footer.addWidget(preview)

        if active:
            action = make_button("Remove", "DangerButton")
            action.setToolTip("Remove this companion from the desktop (the pack stays installed).")
            action.clicked.connect(lambda _=False, cid=character.id: self._controller.remove_from_desktop(cid))
        else:
            action = make_button("Add to desktop", "SmallPrimary")
            action.clicked.connect(lambda _=False, cid=character.id: self._add_character(cid))
        footer.addWidget(action)

        layout.addLayout(footer)
        return card

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_cards_timer"):
            self._cards_timer.start(0)

    def _preview_character(self, character: Character) -> None:
        dialog = PackInspectorDialog(character, self)
        dialog.exec()

    def _add_character(self, character_id: str) -> None:
        if not self._controller.add_to_desktop(character_id):
            QMessageBox.warning(
                self,
                "Could not add companion",
                "DesktopVerse could not create the companion window. Check the log for details.",
            )

    def _clear_filters(self) -> None:
        self._search.clear()
        self._universe.setCurrentIndex(0)

    # -- installation --------------------------------------------------

    def _install_pack(self) -> None:
        start_directory = self._controller.install_root
        while not start_directory.exists() and start_directory.parent != start_directory:
            start_directory = start_directory.parent

        folder = QFileDialog.getExistingDirectory(
            self,
            "Select a character pack folder",
            str(start_directory),
        )
        if not folder:
            return

        result = self._controller.install_pack(Path(folder))
        if not result.success:
            QMessageBox.warning(self, "Install failed", result.message)
            return

        message = result.message
        if result.warnings:
            details = "\n".join(f"- {warning.message}" for warning in result.warnings[:5])
            message += f"\n\nThe pack was installed with {len(result.warnings)} warning(s):\n{details}"
        QMessageBox.information(self, "Character installed", message)

