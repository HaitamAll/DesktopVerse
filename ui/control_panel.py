"""The DesktopVerse control panel.

This is the product shell: a fixed dark sidebar, a stacked page area, and five
pages that all render the controller's current state.  Pages rebuild their
dynamic sections on controller signals, which keeps the UI consistent whether a
change came from the panel, the tray, a pet's context menu or a pack install.

The panel owns no application state.  It calls controller methods and renders
what the controller reports, which is why the same behavior is testable without
driving widgets.
"""

from __future__ import annotations

import sys

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QStatusBar,
    QVBoxLayout,
    QWidget,
)

from core.controller import DesktopVerseController
from core.paths import APP_ICON, CONFIG_DIR, DATA_DIR, USER_CHARACTERS_DIR
from core.version import APP_VERSION
from models.character import Character
from ui.catalog_page import DiscoverPage
from ui.character_library import CharacterLibraryPage
from ui.settings_form import SettingsForm
from ui.widgets import clear_layout, empty_state, make_button, preview_label, section_heading, status_pill

NAV_ITEMS = (
    ("home", "Home"),
    ("companions", "My Companions"),
    ("library", "Character Library"),
    ("discover", "Discover"),
    ("settings", "Settings"),
    ("about", "About"),
)


class ControlPanel(QMainWindow):
    closed = Signal()

    def __init__(self, controller: DesktopVerseController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._nav_buttons: dict[str, QPushButton] = {}
        self._page_indexes: dict[str, int] = {}
        self._settings_saved: QLabel | None = None

        self.setWindowTitle("DesktopVerse")
        self.setMinimumSize(940, 620)
        self.resize(1120, 760)
        icon = QApplication.instance().windowIcon() if QApplication.instance() is not None else None
        if icon is not None and not icon.isNull():
            self.setWindowIcon(icon)

        self._saved_timer = QTimer(self)
        self._saved_timer.setSingleShot(True)
        self._saved_timer.timeout.connect(self._clear_saved_note)

        central = QWidget()
        central.setObjectName("AppRoot")
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self._build_sidebar())

        self._stack = QStackedWidget()
        root.addWidget(self._stack, 1)
        self.setCentralWidget(central)

        status_bar = QStatusBar()
        status_bar.setSizeGripEnabled(False)
        self.setStatusBar(status_bar)

        self._build_pages()
        self._controller.characters_changed.connect(self.refresh)
        self._controller.companions_changed.connect(self.refresh)
        self._controller.settings_changed.connect(self._on_settings_changed)

        self.show_page("home")
        self.refresh()

    # -- shell ---------------------------------------------------------

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(236)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(18, 22, 18, 18)
        layout.setSpacing(6)

        logo_row = QHBoxLayout()
        logo_row.setSpacing(10)
        logo = QLabel()
        logo.setObjectName("Logo")
        logo.setFixedSize(38, 38)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if APP_ICON.is_file():
            pixmap = QPixmap(str(APP_ICON))
            if not pixmap.isNull():
                logo.setPixmap(
                    pixmap.scaled(
                        32,
                        32,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        if logo.pixmap().isNull():
            logo.setText("DV")
        logo_row.addWidget(logo)

        wordmark_column = QVBoxLayout()
        wordmark_column.setSpacing(0)
        wordmark = QLabel("DesktopVerse")
        wordmark.setObjectName("Wordmark")
        caption = QLabel("COMPANION STUDIO")
        caption.setObjectName("SidebarCaption")
        wordmark_column.addWidget(wordmark)
        wordmark_column.addWidget(caption)
        logo_row.addLayout(wordmark_column, 1)
        layout.addLayout(logo_row)
        layout.addSpacing(24)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        for key, label in NAV_ITEMS:
            button = QPushButton(label)
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, page=key: self.show_page(page))
            self._nav_group.addButton(button)
            self._nav_buttons[key] = button
            layout.addWidget(button)

        layout.addStretch(1)

        version = QLabel(f"Version {APP_VERSION}")
        version.setObjectName("SidebarCaption")
        layout.addWidget(version)
        layout.addSpacing(8)

        exit_button = QPushButton("Exit DesktopVerse")
        exit_button.setObjectName("GhostButton")
        exit_button.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_button.clicked.connect(self._quit)
        layout.addWidget(exit_button)
        return sidebar

    def _build_pages(self) -> None:
        self._home_page, self._home_layout = self._new_scroll_page()
        self._companions_page, self._companions_layout = self._new_scroll_page()
        self._library_page = CharacterLibraryPage(self._controller)
        self._discover_page = DiscoverPage(self._controller)
        self._settings_page = self._build_settings_page()
        self._about_page = self._build_about_page()

        pages = (
            ("home", self._home_page),
            ("companions", self._companions_page),
            ("library", self._library_page),
            ("discover", self._discover_page),
            ("settings", self._settings_page),
            ("about", self._about_page),
        )
        for index, (key, page) in enumerate(pages):
            self._page_indexes[key] = index
            self._stack.addWidget(page)

    def _new_scroll_page(self) -> tuple[QScrollArea, QVBoxLayout]:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        content = QWidget()
        content.setObjectName("PageContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 32)
        layout.setSpacing(18)
        scroll.setWidget(content)
        return scroll, layout

    def show_page(self, page: str) -> None:
        index = self._page_indexes.get(page)
        if index is None:
            return
        self._stack.setCurrentIndex(index)
        self._nav_buttons[page].setChecked(True)

    def show_panel(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event) -> None:  # noqa: N802
        self.closed.emit()
        super().closeEvent(event)

    def _quit(self) -> None:
        self._controller.request_quit()

    # -- refresh -------------------------------------------------------

    def refresh(self) -> None:
        self._render_home()
        self._render_companions()
        self._library_page.refresh()
        active = len(self._controller.active_characters)
        total = len(self._controller.characters)
        self.statusBar().showMessage(f"{total} installed · {active} on desktop")

    def _render_home(self) -> None:
        clear_layout(self._home_layout)

        header = QHBoxLayout()
        header.setSpacing(10)
        header.addLayout(
            self._title_block("Home", "Your companion ecosystem at a glance."),
            1,
        )

        if self._controller.active_characters:
            visible = self._controller.manager.companions_visible
            visibility = make_button("Hide companions" if visible else "Show companions", "GhostButton")
            visibility.clicked.connect(self._toggle_companions_visibility)
            header.addWidget(visibility)

        library = make_button("Open library", "SmallPrimary")
        library.clicked.connect(lambda: self.show_page("library"))
        header.addWidget(library)
        self._home_layout.addLayout(header)

        stats = QHBoxLayout()
        stats.setSpacing(14)
        stats.addWidget(self._stat_card(len(self._controller.characters), "INSTALLED"), 1)
        stats.addWidget(self._stat_card(len(self._controller.active_characters), "ON DESKTOP"), 1)
        stats.addWidget(self._stat_card(len(self._controller.universes), "UNIVERSES"), 1)
        self._home_layout.addLayout(stats)

        if self._controller.issues:
            self._home_layout.addWidget(self._issue_card())

        self._home_layout.addWidget(section_heading("On your desktop"))
        active_characters = self._controller.active_characters
        if active_characters:
            rows = QVBoxLayout()
            rows.setSpacing(10)
            for character in active_characters:
                rows.addWidget(self._character_row(character, active=True, show_walk=True))
            self._home_layout.addLayout(rows)
        else:
            browse = make_button("Browse character library", "SmallPrimary")
            browse.clicked.connect(lambda: self.show_page("library"))
            self._home_layout.addWidget(
                empty_state(
                    "No companions are on the desktop",
                    "Add a character from your library and it will start living on your desktop.",
                    browse,
                )
            )

        recent = self._controller.recent_characters()
        if recent:
            self._home_layout.addWidget(section_heading("Recently used"))
            rows = QVBoxLayout()
            rows.setSpacing(10)
            for character in recent:
                rows.addWidget(self._character_row(character, active=False))
            self._home_layout.addLayout(rows)

        self._home_layout.addStretch(1)

    def _render_companions(self) -> None:
        clear_layout(self._companions_layout)

        header = QHBoxLayout()
        header.setSpacing(10)
        header.addLayout(
            self._title_block(
                "My Companions",
                "Everything in your collection. Put as many on the desktop as you like.",
            ),
            1,
        )
        library = make_button("Find more characters", "SmallPrimary")
        library.clicked.connect(lambda: self.show_page("library"))
        header.addWidget(library)
        self._companions_layout.addLayout(header)

        characters = self._controller.characters
        if not characters:
            browse = make_button("Open character library", "SmallPrimary")
            browse.clicked.connect(lambda: self.show_page("library"))
            self._companions_layout.addWidget(
                empty_state(
                    "Your collection is empty",
                    "Install a local character pack from the library to get started.",
                    browse,
                )
            )
        else:
            rows = QVBoxLayout()
            rows.setSpacing(10)
            for character in characters:
                active = self._controller.is_on_desktop(character.id)
                rows.addWidget(self._character_row(character, active=active, show_walk=active))
            self._companions_layout.addLayout(rows)

        self._companions_layout.addStretch(1)

    # -- settings ------------------------------------------------------

    def _build_settings_page(self) -> QScrollArea:
        scroll, layout = self._new_scroll_page()
        layout.addLayout(
            self._title_block(
                "Settings",
                "Preferences apply to every companion as soon as you save.",
            )
        )

        self._settings_form = SettingsForm(self._controller.settings)
        layout.addWidget(self._settings_form)

        footer = QHBoxLayout()
        self._settings_saved = QLabel("")
        self._settings_saved.setObjectName("Hint")
        footer.addWidget(self._settings_saved)
        footer.addStretch(1)

        save = QPushButton("Save changes")
        save.setObjectName("PrimaryButton")
        save.setCursor(Qt.CursorShape.PointingHandCursor)
        save.clicked.connect(self._save_settings)
        footer.addWidget(save)
        layout.addLayout(footer)
        layout.addStretch(1)
        return scroll

    def _save_settings(self) -> None:
        if self._settings_form is None:
            return
        self._controller.apply_settings(self._settings_form.current_settings())
        self._on_settings_changed(self._controller.settings)
        if self._settings_saved is not None:
            self._settings_saved.setText("Saved. Changes are already live on the desktop.")
            self._saved_timer.start(3000)

    def _clear_saved_note(self) -> None:
        if self._settings_saved is not None:
            self._settings_saved.setText("")

    def _on_settings_changed(self, settings) -> None:
        if self._settings_form is not None:
            self._settings_form.set_settings(settings)

    # -- about ---------------------------------------------------------

    def _build_about_page(self) -> QScrollArea:
        scroll, layout = self._new_scroll_page()

        header = QHBoxLayout()
        header.setSpacing(16)
        icon = QLabel()
        icon.setObjectName("Logo")
        icon.setFixedSize(76, 76)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if APP_ICON.is_file():
            pixmap = QPixmap(str(APP_ICON))
            if not pixmap.isNull():
                icon.setPixmap(
                    pixmap.scaled(
                        64,
                        64,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        header.addWidget(icon)
        header.addLayout(
            self._title_block("DesktopVerse", f"Version {APP_VERSION} · expandable desktop companions"),
            1,
        )
        layout.addLayout(header)

        intro = QFrame()
        intro.setObjectName("Card")
        intro_layout = QVBoxLayout(intro)
        intro_layout.setContentsMargins(22, 18, 22, 18)
        intro_layout.setSpacing(8)
        intro_text = QLabel(
            "DesktopVerse lets small animated characters live directly on your Windows desktop. "
            "The engine stays separate from character content, so new universes can be added "
            "without changing Python code."
        )
        intro_text.setObjectName("Description")
        intro_text.setWordWrap(True)
        intro_layout.addWidget(intro_text)
        layout.addWidget(intro)

        layout.addWidget(
            self._about_card(
                "WHAT'S INSIDE",
                "Transparent always-on-top companions\n"
                "Data-driven character packs with idle, walk, sleep, react and special animations\n"
                "Character library, universe filters and local pack installation\n"
                "Multiple simultaneous companions with independent positions\n"
                "SQLite-backed collection, usage history and active state",
            )
        )
        layout.addWidget(
            self._about_card(
                "BUILT WITH",
                f"Python {sys.version.split()[0]}\n"
                "PySide6 · Qt 6\n"
                "SQLite · JSON · Pillow\n\n"
                "Mochi's placeholder artwork is generated by tools/generate_placeholder_character.py.",
            )
        )
        layout.addWidget(
            self._about_card(
                "YOUR DATA",
                f"Preferences: {CONFIG_DIR / 'settings.json'}\n"
                f"Collection: {DATA_DIR / 'desktopverse.db'}\n"
                f"User character packs: {USER_CHARACTERS_DIR}\n\n"
                "Character packs are data, never executable code.",
            )
        )
        layout.addStretch(1)
        return scroll

    def _about_card(self, title: str, body: str) -> QFrame:
        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(22, 18, 22, 18)
        card_layout.setSpacing(8)

        title_label = QLabel(title)
        title_label.setObjectName("SectionTitle")
        body_label = QLabel(body)
        body_label.setObjectName("Description")
        body_label.setWordWrap(True)
        body_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        card_layout.addWidget(title_label)
        card_layout.addWidget(body_label)
        return card

    # -- shared widgets ------------------------------------------------

    def _title_block(self, title: str, subtitle: str) -> QVBoxLayout:
        block = QVBoxLayout()
        block.setSpacing(4)
        title_label = QLabel(title)
        title_label.setObjectName("PageTitle")
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("PageSubtitle")
        subtitle_label.setWordWrap(True)
        block.addWidget(title_label)
        block.addWidget(subtitle_label)
        return block

    def _stat_card(self, value: int, label: str) -> QFrame:
        card = QFrame()
        card.setObjectName("StatCard")
        card.setMinimumHeight(88)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(2)

        value_label = QLabel(str(value))
        value_label.setObjectName("StatValue")
        caption = QLabel(label)
        caption.setObjectName("StatLabel")
        layout.addWidget(value_label)
        layout.addWidget(caption)
        return card

    def _issue_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("WarningCard")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(14, 11, 14, 11)
        label = QLabel(
            f"{len(self._controller.issues)} character pack issue(s) were found. "
            "The affected packs were skipped; see data/desktopverse.log or the Character Library."
        )
        label.setObjectName("WarningText")
        label.setWordWrap(True)
        layout.addWidget(label)
        return card

    def _character_row(self, character: Character, *, active: bool, show_walk: bool = False) -> QFrame:
        row = QFrame()
        row.setObjectName("CharacterCard")
        layout = QHBoxLayout(row)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(14)

        layout.addWidget(preview_label(character, 60))

        text = QVBoxLayout()
        text.setSpacing(2)
        name = QLabel(character.name)
        name.setObjectName("CardTitle")
        meta = QLabel(
            f"{character.universe} · by {character.author}"
            if character.author and character.author != "Unknown"
            else character.universe
        )
        meta.setObjectName("UniverseTag")
        text.addWidget(name)
        text.addWidget(meta)
        layout.addLayout(text, 1)

        layout.addWidget(status_pill(active), 0, Qt.AlignmentFlag.AlignVCenter)

        if active:
            if show_walk:
                walk = make_button("Walk", "SmallButton")
                walk.clicked.connect(lambda _=False, cid=character.id: self._controller.walk(cid))
                layout.addWidget(walk)

            remove = make_button("Remove", "DangerButton")
            remove.setToolTip("Remove this companion from the desktop; the pack stays installed.")
            remove.clicked.connect(
                lambda _=False, cid=character.id: self._controller.remove_from_desktop(cid)
            )
            layout.addWidget(remove)
        else:
            add = make_button("Add to desktop", "SmallPrimary")
            add.clicked.connect(lambda _=False, cid=character.id: self._add_character(cid))
            layout.addWidget(add)

        return row

    def _add_character(self, character_id: str) -> None:
        if not self._controller.add_to_desktop(character_id):
            QMessageBox.warning(
                self,
                "Could not add companion",
                "DesktopVerse could not create the companion window. Check the log for details.",
            )

    def _toggle_companions_visibility(self) -> None:
        if self._controller.manager.companions_visible:
            self._controller.hide_all_companions()
        else:
            self._controller.show_all_companions()
        self._render_home()
