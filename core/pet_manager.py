"""Creates and owns every desktop companion session.

One session is one character + one window + one engine.  The manager deliberately
knows nothing about the library catalog or the database active flag: the
controller decides what should be on the desktop, while the manager handles
windows, positions and signals.

Active state is persisted in SQLite, not in the settings file.  Each companion
remembers its own position, which is what makes multiple pets practical.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from PySide6.QtCore import QObject, QPoint, QRect, QSize, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QDialog

from core.asset_manager import AssetManager
from core.collection_store import CollectionStore
from core.pet_engine import PetEngine
from core.settings import AppSettings, SettingsStore
from models.character import Character
from ui.context_menu import PetContextMenu
from ui.pet_window import PetWindow
from ui.settings_window import SettingsDialog

logger = logging.getLogger(__name__)

SCREEN_MARGIN_X = 48
SCREEN_MARGIN_Y = 64
STAGGER_X = 76
STAGGER_Y = 54


@dataclass(slots=True)
class CompanionSession:
    character: Character
    window: PetWindow
    engine: PetEngine


class PetManager(QObject):
    sessions_changed = Signal()
    companion_removed = Signal(str)
    settings_changed = Signal(object)
    quit_requested = Signal()

    def __init__(
        self,
        settings_store: SettingsStore,
        collection: CollectionStore,
        assets: AssetManager,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._store = settings_store
        self._collection = collection
        self._assets = assets
        self._settings = settings_store.load()
        self._sessions: dict[str, CompanionSession] = {}
        self._shutting_down = False
        self._quitting = False

    @property
    def settings(self) -> AppSettings:
        return self._settings

    @property
    def sessions(self) -> tuple[CompanionSession, ...]:
        return tuple(self._sessions.values())

    def has_session(self, character_id: str) -> bool:
        return character_id in self._sessions

    def session(self, character_id: str) -> CompanionSession | None:
        return self._sessions.get(character_id)

    @property
    def companions_visible(self) -> bool:
        return any(session.window.isVisible() for session in self._sessions.values())

    # -- lifecycle -----------------------------------------------------

    def spawn(self, character: Character, position: QPoint | None = None) -> CompanionSession | None:
        if character.id in self._sessions:
            return self._sessions[character.id]

        window = PetWindow()
        window.setWindowTitle(f"DesktopVerse - {character.name}")
        window.set_canvas_size(self._canvas_size(character))

        engine = PetEngine(character, self._assets, self._settings, window, parent=self)
        session = CompanionSession(character=character, window=window, engine=engine)
        self._sessions[character.id] = session

        engine.frame_changed.connect(window.set_frame)
        engine.offset_changed.connect(window.set_frame_offset)
        engine.overlay_changed.connect(window.set_overlay)
        engine.overlay_offset_changed.connect(window.set_overlay_offset)
        window.set_shadow_enabled(character.shadow)
        window.clicked.connect(engine.on_click)
        window.double_clicked.connect(engine.on_double_click)
        window.hovered.connect(engine.on_hover)
        window.drag_started.connect(engine.on_drag_started)
        window.drag_finished.connect(lambda cid=character.id: self._on_drag_finished(cid))
        window.context_requested.connect(lambda pos, cid=character.id: self._open_context_menu(cid, pos))
        window.closed.connect(lambda cid=character.id: self._on_window_closed(cid))

        window.set_always_on_top(self._settings.always_on_top)
        initial_position = self._initial_position(character, window.size(), position)
        window.move(initial_position)
        window.show()
        engine.start()
        self._save_position(character.id, initial_position)

        logger.info("Spawned companion '%s' (%s)", character.name, character.id)
        self.sessions_changed.emit()
        return session

    def despawn(self, character_id: str) -> bool:
        session = self._remove_session(character_id)
        if session is None:
            return False
        self.companion_removed.emit(character_id)
        return True

    def hide_all(self) -> None:
        for session in self._sessions.values():
            session.engine.stop()
            session.window.hide()

    def show_all(self) -> None:
        for session in self._sessions.values():
            session.window.show()
            session.engine.start()

    def begin_quit(self) -> None:
        """Mark that the application is exiting, not removing companions.

        Qt closes top-level windows as the application quits.  Without this
        flag that close would look identical to a user removing a companion,
        and the active state stored in SQLite would be cleared on every exit.
        """
        self._quitting = True

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True

        for character_id, session in self._sessions.items():
            self._save_position(character_id, session.window.pos())
            session.engine.stop()
            session.engine.deleteLater()
            session.window.hide()
            session.window.deleteLater()
        self._sessions.clear()
        self._store.save(self._settings)
        logger.info("Companion sessions shut down cleanly")

    # -- menus and settings -------------------------------------------

    def _open_context_menu(self, character_id: str, global_position: QPoint) -> None:
        session = self._sessions.get(character_id)
        if session is None:
            return

        app = QApplication.instance()
        icon = app.windowIcon() if app is not None else None
        menu = PetContextMenu(
            state=session.engine.state,
            always_on_top=self._settings.always_on_top,
            can_walk=session.engine.can_walk,
            can_sleep=session.engine.can_sleep,
            icon=icon,
            parent=session.window,
        )
        menu.walk_requested.connect(session.engine.start_walk)
        menu.sleep_toggled.connect(session.engine.toggle_sleep)
        menu.always_on_top_toggled.connect(self.apply_always_on_top)
        menu.reset_position_requested.connect(lambda cid=character_id: self._reset_position(cid))
        menu.settings_requested.connect(lambda s=session: self.open_settings(s))
        menu.quit_requested.connect(self._quit)
        menu.exec(global_position)
        menu.deleteLater()

    def open_settings(self, session: CompanionSession) -> None:
        dialog = SettingsDialog(self._settings, character=session.character, parent=session.window)
        dialog.raise_()
        dialog.activateWindow()
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.apply_settings(dialog.updated_settings)

    def apply_settings(self, settings: AppSettings) -> None:
        previous = self._settings
        self._settings = settings
        scale_changed = abs(previous.pet_scale - settings.pet_scale) > 1e-9

        if scale_changed:
            self._assets.clear()

        for session in self._sessions.values():
            session.engine.apply_settings(settings)
            if scale_changed:
                session.window.set_canvas_size(session.engine.canvas_size)
                session.window.move(self._clamp_position(session.window.pos(), session.window.size()))
            session.window.set_always_on_top(settings.always_on_top)

        self._store.save(settings)
        logger.info("Applied settings: %s", settings.to_dict())
        self.settings_changed.emit(settings)

    def apply_always_on_top(self, enabled: bool) -> None:
        self._settings.always_on_top = enabled
        for session in self._sessions.values():
            session.window.set_always_on_top(enabled)
        self._store.save(self._settings)
        self.settings_changed.emit(self._settings)

    # -- window callbacks ---------------------------------------------

    def _on_drag_finished(self, character_id: str) -> None:
        session = self._sessions.get(character_id)
        if session is None:
            return
        session.engine.on_drag_finished()
        self._save_position(character_id, session.window.pos())

    def _on_window_closed(self, character_id: str) -> None:
        if self._quitting or self._shutting_down:
            return

        app = QApplication.instance()
        if app is not None and app.closingDown():
            # Defensive: Qt can close top-level windows during teardown even
            # when a quit did not pass through the controller.
            return

        if self._remove_session(character_id) is not None:
            self.companion_removed.emit(character_id)

    def _remove_session(self, character_id: str) -> CompanionSession | None:
        session = self._sessions.pop(character_id, None)
        if session is None:
            return None

        self._save_position(character_id, session.window.pos())
        session.engine.stop()
        session.engine.deleteLater()
        session.window.hide()
        session.window.deleteLater()
        self.sessions_changed.emit()
        return session

    def _reset_position(self, character_id: str) -> None:
        session = self._sessions.get(character_id)
        if session is None:
            return
        position = self._default_position(session.window.size(), 0)
        session.window.move(position)
        self._save_position(character_id, position)

    def _quit(self) -> None:
        self.quit_requested.emit()

    # -- geometry ------------------------------------------------------

    def _canvas_size(self, character: Character) -> QSize:
        scale = self._settings.pet_scale * character.base_scale
        width, height = character.frame_size
        return QSize(max(1, round(width * scale)), max(1, round(height * scale)))

    def _initial_position(self, character: Character, size: QSize, requested: QPoint | None) -> QPoint:
        if requested is not None and self._position_is_visible(requested, size):
            return self._clamp_position(requested, size)

        stored = self._read_position(character.id)
        if stored is not None and self._position_is_visible(stored, size):
            return self._clamp_position(stored, size)

        return self._default_position(size, len(self._sessions))

    def _default_position(self, size: QSize, index: int) -> QPoint:
        screen = QGuiApplication.primaryScreen()
        geometry = screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1080)
        position = QPoint(
            geometry.right() - size.width() - SCREEN_MARGIN_X - index * STAGGER_X,
            geometry.bottom() - size.height() - SCREEN_MARGIN_Y - (index % 3) * STAGGER_Y,
        )
        return self._clamp_position(position, size)

    @staticmethod
    def _position_is_visible(position: QPoint, size: QSize) -> bool:
        center = QPoint(position.x() + size.width() // 2, position.y() + size.height() // 2)
        return any(screen.availableGeometry().contains(center) for screen in QGuiApplication.screens())

    @staticmethod
    def _clamp_position(position: QPoint, size: QSize) -> QPoint:
        center = QPoint(position.x() + size.width() // 2, position.y() + size.height() // 2)
        screen = QGuiApplication.screenAt(center) or QGuiApplication.primaryScreen()
        geometry = screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1080)

        max_x = max(geometry.left(), geometry.right() - size.width() + 1)
        max_y = max(geometry.top(), geometry.bottom() - size.height() + 1)
        return QPoint(
            min(max(position.x(), geometry.left()), max_x),
            min(max(position.y(), geometry.top()), max_y),
        )

    def _save_position(self, character_id: str, position: QPoint) -> None:
        try:
            self._collection.set_position(character_id, position.x(), position.y())
        except Exception:
            logger.exception("Could not save the position for '%s'", character_id)

    def _read_position(self, character_id: str) -> QPoint | None:
        try:
            position = self._collection.position(character_id)
        except Exception:
            logger.exception("Could not read the position for '%s'", character_id)
            return None
        return QPoint(*position) if position is not None else None
