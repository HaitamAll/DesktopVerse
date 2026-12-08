"""Discover page: browse a community catalog and install downloaded packs.

The page is a view.  CatalogService handles network I/O and checksums; the
controller and PackInstaller handle validation and installation.  A failed
download never reaches the library.
"""

from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.catalog import Catalog, CatalogEntry
from core.catalog_service import CatalogService
from core.controller import DesktopVerseController
from core.paths import CATALOG_FILE
from ui.widgets import clear_layout, empty_state, make_button, preview_pixmap

MAX_GRID_COLUMNS = 3
MIN_CARD_WIDTH = 290
GRID_SPACING = 16


class DiscoverPage(QWidget):
    def __init__(
        self,
        controller: DesktopVerseController,
        parent: QWidget | None = None,
        *,
        service: CatalogService | None = None,
        source: str | Path | None = None,
    ) -> None:
        super().__init__(parent)
        self._controller = controller
        self._service = service or CatalogService(self)
        self._source = source or os.environ.get("DESKTOPVERSE_CATALOG_URL") or str(CATALOG_FILE)
        self._catalog: Catalog | None = None
        self._downloading_id: str | None = None
        self._last_error = ""
        self._cards_timer = QTimer(self)
        self._cards_timer.setSingleShot(True)
        self._cards_timer.timeout.connect(self._render_cards)
        self._build_ui()
        self._service.catalog_loaded.connect(self._on_catalog_loaded)
        self._service.catalog_failed.connect(self._on_catalog_failed)
        self._service.download_started.connect(self._on_download_started)
        self._service.download_progress.connect(self._on_download_progress)
        self._service.download_finished.connect(self._on_download_finished)
        self._service.download_failed.connect(self._on_download_failed)
        self._controller.characters_changed.connect(self._on_library_changed)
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
        title = QLabel("Discover")
        title.setObjectName("PageTitle")
        subtitle = QLabel("Browse community character packs and add them to your collection.")
        subtitle.setObjectName("PageSubtitle")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)

        refresh = QPushButton("Refresh catalog")
        refresh.setObjectName("PrimaryButton")
        refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh.clicked.connect(self.refresh)
        header.addWidget(refresh, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addLayout(header)

        source_row = QHBoxLayout()
        source_row.setSpacing(8)
        source_label = QLabel(f"Source: {self._source}")
        source_label.setObjectName("Hint")
        source_label.setWordWrap(True)
        source_row.addWidget(source_label, 1)
        layout.addLayout(source_row)

        self._status = QLabel("Loading catalog...")
        self._status.setObjectName("Hint")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        filters = QHBoxLayout()
        filters.setSpacing(10)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search community packs...")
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

    # -- catalog lifecycle --------------------------------------------

    def refresh(self) -> None:
        self._last_error = ""
        self._status.setText("Loading catalog...")
        self._service.load(self._source)

    def _on_catalog_loaded(self, catalog: Catalog) -> None:
        self._catalog = catalog
        self._last_error = ""
        self._status.setText(
            f"{len(catalog.entries)} pack(s) from {catalog.name}"
            + (f" · updated {catalog.updated}" if catalog.updated else "")
        )
        self._refresh_universes()
        self._render_cards()

    def _on_catalog_failed(self, message: str) -> None:
        self._catalog = None
        self._last_error = message
        self._status.setText(f"Catalog unavailable: {message}")
        self._render_cards()

    def _refresh_universes(self) -> None:
        current = self._universe.currentText()
        self._universe.blockSignals(True)
        self._universe.clear()
        self._universe.addItem("All universes")
        if self._catalog is not None:
            universes = sorted({entry.universe for entry in self._catalog.entries}, key=str.casefold)
            self._universe.addItems(universes)
            if current in ("", "All universes", *universes):
                self._universe.setCurrentText(current or "All universes")
            else:
                self._universe.setCurrentIndex(0)
        self._universe.blockSignals(False)

    def _on_library_changed(self) -> None:
        if self._catalog is not None:
            self._render_cards()

    # -- cards --------------------------------------------------------

    def _filtered_entries(self) -> list[CatalogEntry]:
        if self._catalog is None:
            return []
        query = self._search.text().strip().casefold()
        universe = self._universe.currentText()
        entries = self._catalog.entries
        if universe and universe != "All universes":
            entries = tuple(entry for entry in entries if entry.universe == universe)
        if query:
            entries = tuple(
                entry
                for entry in entries
                if query in entry.name.casefold()
                or query in entry.universe.casefold()
                or query in entry.author.casefold()
                or query in entry.description.casefold()
                or any(query in tag.casefold() for tag in entry.tags)
            )
        return list(entries)

    def _column_count(self) -> int:
        available = self._grid_container.width()
        if available < MIN_CARD_WIDTH * 2:
            # The grid has not received its final width yet; use the page width.
            available = max(0, self.width() - 64)
        if available <= 1:
            return MAX_GRID_COLUMNS
        columns = (available + GRID_SPACING) // (MIN_CARD_WIDTH + GRID_SPACING)
        return max(1, min(MAX_GRID_COLUMNS, columns))

    def _render_cards(self) -> None:
        clear_layout(self._grid)
        entries = self._filtered_entries()
        total = len(self._catalog.entries) if self._catalog is not None else 0
        self._count.setText(f"{len(entries)} of {total} packs")
        columns = self._column_count()
        for column in range(MAX_GRID_COLUMNS):
            self._grid.setColumnStretch(column, 1 if column < columns else 0)

        if not entries:
            if self._catalog is None:
                action = make_button("Try again", "SmallPrimary")
                action.clicked.connect(self.refresh)
                state = empty_state(
                    "Catalog unavailable",
                    self._last_error or "The catalog could not be loaded.",
                    action,
                )
            else:
                action = make_button("Clear filters", "SmallButton")
                action.clicked.connect(self._clear_filters)
                state = empty_state(
                    "No packs match",
                    "Try another search or choose a different universe.",
                    action,
                )
            self._grid.addWidget(state, 0, 0, 1, columns)
            return

        for index, entry in enumerate(entries):
            self._grid.addWidget(self._build_card(entry), index // columns, index % columns)

    def _build_card(self, entry: CatalogEntry) -> QFrame:
        installed = self._controller.character(entry.id) is not None
        active = self._controller.is_on_desktop(entry.id)

        card = QFrame()
        card.setObjectName("LibraryCard")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(9)

        preview = QLabel()
        preview.setObjectName("PreviewBoxLarge")
        preview.setFixedSize(168, 168)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_path = _local_preview_path(entry)
        if preview_path is not None:
            pixmap = preview_pixmap(str(preview_path), 168)
            if not pixmap.isNull():
                preview.setPixmap(pixmap)
        if preview.pixmap().isNull():
            preview.setText(entry.name[:1].upper() if entry.name else "?")
            preview.setStyleSheet("font-size: 22px; font-weight: 700; color: #C7BFFF;")
        layout.addWidget(preview, 0, Qt.AlignmentFlag.AlignHCenter)

        name = QLabel(entry.name)
        name.setObjectName("CardTitle")
        name.setWordWrap(True)
        layout.addWidget(name)

        universe = QLabel(entry.universe)
        universe.setObjectName("UniverseTag")
        layout.addWidget(universe)

        description = QLabel(entry.description or "No description provided.")
        description.setObjectName("Description")
        description.setWordWrap(True)
        description.setMinimumHeight(34)
        description.setMaximumHeight(52)
        layout.addWidget(description)

        meta = QLabel(f"v{entry.version} · by {entry.author} · {entry.size / 1024:.0f} KB")
        meta.setObjectName("Hint")
        layout.addWidget(meta)
        license_label = QLabel(entry.license)
        license_label.setObjectName("Hint")
        license_label.setWordWrap(True)
        layout.addWidget(license_label)

        layout.addStretch(1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        if installed:
            status = QLabel("On desktop" if active else "Installed")
            status.setObjectName("StatusPill")
            status.setProperty("active", "true" if active else "false")
            status.setAlignment(Qt.AlignmentFlag.AlignCenter)
            footer.addWidget(status)
            footer.addStretch(1)
            if not active:
                add = make_button("Add to desktop", "SmallPrimary")
                add.clicked.connect(lambda _=False, cid=entry.id: self._add_to_desktop(cid))
                footer.addWidget(add)
        else:
            footer.addStretch(1)
            button = make_button("Download & install", "SmallPrimary")
            if self._downloading_id == entry.id:
                button.setText("Downloading...")
                button.setEnabled(False)
            elif self._downloading_id is not None:
                button.setEnabled(False)
            button.clicked.connect(lambda _=False, item=entry: self._download(item))
            footer.addWidget(button)

        layout.addLayout(footer)
        return card

    def _clear_filters(self) -> None:
        self._search.clear()
        self._universe.setCurrentIndex(0)

    def _add_to_desktop(self, character_id: str) -> None:
        if not self._controller.add_to_desktop(character_id):
            self._status.setText("Could not add this companion to the desktop. Check the log.")

    # -- download/install ---------------------------------------------

    def _download(self, entry: CatalogEntry) -> None:
        if self._downloading_id is not None:
            return
        self._downloading_id = entry.id
        self._status.setText(f"Downloading {entry.name}...")
        self._render_cards()
        self._service.download(entry)

    def _on_download_started(self, entry_id: str) -> None:
        self._downloading_id = entry_id
        self._render_cards()

    def _on_download_progress(self, entry_id: str, received: int, total: int) -> None:
        if entry_id != self._downloading_id:
            return
        if total > 0:
            self._status.setText(f"Downloading {entry_id}: {received * 100 // total}%")
        else:
            self._status.setText(f"Downloading {entry_id}: {received / 1024:.0f} KB")

    def _on_download_finished(self, entry_id: str, path: str) -> None:
        self._downloading_id = None
        self._status.setText(f"Installing {entry_id}...")
        result = self._controller.install_pack_archive(Path(path))
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass
        if not result.success:
            self._status.setText(f"Install failed: {result.message}")
        else:
            self._status.setText(result.message)
        self._render_cards()

    def _on_download_failed(self, entry_id: str, message: str) -> None:
        self._downloading_id = None
        self._status.setText(f"Download failed: {message}")
        self._render_cards()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_cards_timer"):
            self._cards_timer.start(0)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if hasattr(self, "_cards_timer"):
            self._cards_timer.start(50)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._service.cancel()
        super().closeEvent(event)


def _local_preview_path(entry: CatalogEntry) -> Path | None:
    if not entry.preview_url:
        return None
    url = QUrl(entry.preview_url)
    if not url.isLocalFile():
        return None
    path = Path(url.toLocalFile())
    return path if path.is_file() else None
