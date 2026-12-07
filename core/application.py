"""Application bootstrap.

Responsibilities, in order:
1. Configure logging before anything else can fail.
2. Create the one QApplication instance and the dark theme.
3. Open the SQLite collection and build the controller.
4. Build the control panel and tray, then start the controller.
5. Hand control to the Qt event loop.

The panel is the main window.  Closing it hides it to the tray when a tray is
available; exiting from the panel, tray or a pet's menu stops everything.
"""

from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from core.asset_manager import AssetManager
from core.character_loader import CharacterLoader
from core.collection_store import CollectionStore
from core.controller import DesktopVerseController
from core.paths import (
    APP_ICON,
    BUNDLED_CHARACTERS_DIR,
    DATA_DIR,
    DEFAULTS_FILE,
    LOG_FILE,
    PACK_CACHE_FILE,
    SETTINGS_FILE,
    USER_CHARACTERS_DIR,
)
from core.settings import SettingsStore
from core.version import APP_NAME, APP_VERSION
from ui.control_panel import ControlPanel
from ui.theme import apply_dark_theme
from ui.tray import DesktopTray

logger = logging.getLogger("desktopverse")


def configure_logging() -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=1_000_000,
            backupCount=2,
            encoding="utf-8",
        )
        handlers.append(file_handler)
    except OSError as exc:
        print(f"DesktopVerse could not open its log file: {exc}", file=sys.stderr)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def _install_exception_hook() -> None:
    def hook(exc_type, exc_value, exc_traceback) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
        logger.critical(
            "Unhandled exception",
            exc_info=(exc_type, exc_value, exc_traceback),
        )

    sys.excepthook = hook


def _open_collection() -> CollectionStore:
    database_path = DATA_DIR / "desktopverse.db"
    try:
        return CollectionStore(database_path)
    except Exception:
        logger.exception("Could not open %s; using an in-memory collection", database_path)
        return CollectionStore(":memory:")


def _build_tray(
    app: QApplication,
    controller: DesktopVerseController,
    panel: ControlPanel,
) -> DesktopTray | None:
    if not QSystemTrayIcon.isSystemTrayAvailable():
        logger.info("System tray is not available; closing the panel will exit")
        return None

    tray = DesktopTray(app.windowIcon(), app)
    tray.open_requested.connect(panel.show_panel)
    tray.show_companions_requested.connect(controller.show_all_companions)
    tray.hide_companions_requested.connect(controller.hide_all_companions)
    tray.quit_requested.connect(controller.request_quit)
    tray.show()
    return tray


def _handle_panel_closed(controller: DesktopVerseController, tray: DesktopTray | None) -> None:
    if tray is not None and tray.isVisible():
        logger.info("Control panel hidden; DesktopVerse is still running in the tray")
        return
    controller.request_quit()


def run(argv: list[str]) -> int:
    configure_logging()
    _install_exception_hook()

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("DesktopVerse")
    app.setQuitOnLastWindowClosed(False)

    if APP_ICON.is_file():
        app.setWindowIcon(QIcon(str(APP_ICON)))

    apply_dark_theme(app)

    store = SettingsStore(SETTINGS_FILE, DEFAULTS_FILE)
    collection = _open_collection()
    loader = CharacterLoader([BUNDLED_CHARACTERS_DIR, USER_CHARACTERS_DIR], cache_path=PACK_CACHE_FILE)
    controller = DesktopVerseController(
        store,
        collection,
        loader,
        AssetManager(),
        install_root=USER_CHARACTERS_DIR,
        parent=app,
    )

    panel = ControlPanel(controller)
    tray = _build_tray(app, controller, panel)
    panel.closed.connect(lambda: _handle_panel_closed(controller, tray))

    try:
        controller.start()
    except Exception:
        logger.critical("Could not start DesktopVerse\n%s", traceback.format_exc())
        QMessageBox.critical(
            None,
            "DesktopVerse could not start",
            "DesktopVerse hit an unexpected error while starting. "
            "Check data/desktopverse.log for details.",
        )
        controller.shutdown()
        return 1

    logger.info(
        "DesktopVerse started: %d character(s), %d on desktop, %d pack issue(s)",
        len(controller.characters),
        len(controller.active_characters),
        len(controller.issues),
    )

    panel.show_panel()
    app.aboutToQuit.connect(controller.shutdown)

    try:
        return app.exec()
    except Exception:
        logger.critical("Fatal error in the Qt event loop\n%s", traceback.format_exc())
        controller.shutdown()
        return 1
