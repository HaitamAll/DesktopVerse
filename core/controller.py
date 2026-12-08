"""Application controller: the place where catalog, collection and sessions meet.

Why a controller instead of putting this in the control panel?  The panel should
render state, not own it.  Keeping orchestration here means the tray, the pet
context menu and the panel all act on the same catalog and SQLite collection,
and it stays testable without a visible window.

Ownership:
- ``CharacterLoader`` discovers data.
- ``CollectionStore`` remembers the collection and active flags.
- ``PetManager`` owns desktop sessions.
- This controller decides what should be running and tells the others.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from core.asset_manager import AssetManager
from core.character_loader import CharacterLoader, LoadIssue, LoadResult
from core.collection_store import CollectionStore
from core.pack_installer import InstallResult, PackInstaller
from core.pet_manager import PetManager
from core.settings import AppSettings, SettingsStore
from models.character import Character

logger = logging.getLogger(__name__)


class DesktopVerseController(QObject):
    characters_changed = Signal()
    companions_changed = Signal()
    settings_changed = Signal(object)

    def __init__(
        self,
        settings_store: SettingsStore,
        collection: CollectionStore,
        loader: CharacterLoader,
        assets: AssetManager,
        install_root: Path,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._store = settings_store
        self._collection = collection
        self._loader = loader
        self._installer = PackInstaller(loader, Path(install_root))
        self._manager = PetManager(settings_store, collection, assets, parent=self)
        self._catalog: dict[str, Character] = {}
        self._issues: tuple[LoadIssue, ...] = ()
        self._started = False
        self._shutting_down = False

        self._manager.sessions_changed.connect(self.companions_changed.emit)
        self._manager.companion_removed.connect(self._on_companion_removed)
        self._manager.settings_changed.connect(self._on_settings_changed)
        self._manager.quit_requested.connect(self.request_quit)

    # -- state ---------------------------------------------------------

    @property
    def manager(self) -> PetManager:
        return self._manager

    @property
    def settings(self) -> AppSettings:
        return self._manager.settings

    @property
    def characters(self) -> tuple[Character, ...]:
        return tuple(sorted(self._catalog.values(), key=lambda c: (c.universe.casefold(), c.name.casefold())))

    @property
    def issues(self) -> tuple[LoadIssue, ...]:
        return self._issues

    @property
    def install_root(self) -> Path:
        return self._installer.install_root

    @property
    def universes(self) -> tuple[str, ...]:
        return tuple(sorted({character.universe for character in self._catalog.values()}, key=str.casefold))

    @property
    def active_characters(self) -> tuple[Character, ...]:
        return tuple(session.character for session in self._manager.sessions)

    def character(self, character_id: str) -> Character | None:
        return self._catalog.get(character_id)

    def is_on_desktop(self, character_id: str) -> bool:
        return self._manager.has_session(character_id)

    def session_state(self, character_id: str) -> str | None:
        session = self._manager.session(character_id)
        return session.engine.state if session is not None else None

    def recent_characters(self, limit: int = 4) -> tuple[Character, ...]:
        active = set(self._collection.active_ids())
        recent: list[Character] = []
        for record in self._collection.recent_records(20):
            if record.id in active:
                continue
            character = self._catalog.get(record.id)
            if character is None:
                continue
            recent.append(character)
            if len(recent) >= limit:
                break
        return tuple(recent)

    # -- startup -------------------------------------------------------

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self.reload_catalog(notify=False)
        self._ensure_initial_activation()
        self._spawn_active_companions()
        self.characters_changed.emit()
        self.companions_changed.emit()

    def request_quit(self) -> None:
        """Quit without treating window teardown as companion removal."""
        self._manager.begin_quit()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def shutdown(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        self._manager.begin_quit()
        self._manager.shutdown()
        self._store.save(self._manager.settings)
        try:
            self._collection.close()
        except Exception:
            logger.exception("Could not close the collection database cleanly")

    # -- catalog -------------------------------------------------------

    def reload_catalog(self, *, notify: bool = True) -> LoadResult:
        result = self._loader.discover()
        self._catalog = {character.id: character for character in result.characters}
        self._issues = result.issues
        try:
            self._collection.sync(result.characters)
        except Exception:
            logger.exception("Could not synchronize the character collection with SQLite")

        if notify:
            self.characters_changed.emit()
        return result

    def install_pack(self, source_dir: Path) -> InstallResult:
        initialized_before = self._collection.is_initialized()
        result = self._installer.install(source_dir, set(self._catalog))
        return self._apply_install(result, initialized_before)

    def install_pack_archive(self, archive_path: Path) -> InstallResult:
        """Install a downloaded ZIP through the same validation path."""
        initialized_before = self._collection.is_initialized()
        result = self._installer.install_archive(archive_path, set(self._catalog))
        return self._apply_install(result, initialized_before)

    def _apply_install(self, result: InstallResult, initialized_before: bool) -> InstallResult:
        if not result.success:
            return result

        self.reload_catalog()
        if not initialized_before:
            self._ensure_initial_activation()
            self._spawn_active_companions()
            self.companions_changed.emit()
        return result

    def _ensure_initial_activation(self) -> None:
        if not self._catalog or self._collection.is_initialized():
            return

        preferred = self.settings.active_character
        character = self._catalog.get(preferred) if preferred else None
        if character is None:
            character = self.characters[0]

        if self._collection.activate(character.id):
            self._collection.mark_initialized()
            self.settings.active_character = character.id
            self._store.save(self.settings)

    def _spawn_active_companions(self) -> None:
        spawned = False
        for character_id in self._collection.active_ids():
            character = self._catalog.get(character_id)
            if character is None or self._manager.has_session(character_id):
                continue
            if self._manager.spawn(character) is not None:
                self._collection.mark_used(character_id)
                self.settings.active_character = character.id
                spawned = True

        if spawned:
            self._store.save(self.settings)

    # -- desktop actions -----------------------------------------------

    def add_to_desktop(self, character_id: str) -> bool:
        character = self._catalog.get(character_id)
        if character is None:
            return False
        if self._manager.has_session(character_id):
            return True
        if not self._collection.activate(character_id):
            logger.warning("Could not activate unknown character '%s'", character_id)
            return False

        if self._manager.spawn(character) is None:
            self._collection.deactivate(character_id)
            return False

        self.settings.active_character = character.id
        self._store.save(self.settings)
        return True

    def remove_from_desktop(self, character_id: str) -> None:
        if self._manager.has_session(character_id):
            # PetManager emits companion_removed, which deactivates the record.
            self._manager.despawn(character_id)
        else:
            self._collection.deactivate(character_id)
            self.companions_changed.emit()

    def walk(self, character_id: str) -> None:
        session = self._manager.session(character_id)
        if session is not None:
            session.engine.start_walk()

    def toggle_sleep(self, character_id: str) -> None:
        session = self._manager.session(character_id)
        if session is not None:
            session.engine.toggle_sleep()

    def show_all_companions(self) -> None:
        self._manager.show_all()

    def hide_all_companions(self) -> None:
        self._manager.hide_all()

    def apply_settings(self, settings: AppSettings) -> None:
        self._manager.apply_settings(settings)

    # -- signals -------------------------------------------------------

    def _on_companion_removed(self, character_id: str) -> None:
        self._collection.deactivate(character_id)
        self.companions_changed.emit()

    def _on_settings_changed(self, settings: AppSettings) -> None:
        self.settings_changed.emit(settings)
