from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from core.asset_manager import AssetManager  # noqa: E402
from core.character_loader import CharacterLoader  # noqa: E402
from core.collection_store import CollectionStore  # noqa: E402
from core.controller import DesktopVerseController  # noqa: E402
from core.settings import SettingsStore  # noqa: E402
from tests.helpers import create_pack  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BUNDLED_CHARACTERS = PROJECT_ROOT / "characters"


class ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.db_path = self.root / "desktopverse.db"
        self.install_root = self.root / "installed"
        self.settings_path = self.root / "settings.json"
        self.store = SettingsStore(self.settings_path, PROJECT_ROOT / "config" / "defaults.json")
        self.collection = CollectionStore(self.db_path)
        self.loader = CharacterLoader([BUNDLED_CHARACTERS, self.install_root])
        self.manager = DesktopVerseController(
            self.store,
            self.collection,
            self.loader,
            AssetManager(),
            install_root=self.install_root,
        )

    def tearDown(self) -> None:
        for session in self.manager.manager.sessions:
            session.window.deleteLater()
            session.engine.deleteLater()
        self.manager.shutdown()
        self.app.processEvents()
        self._temp.cleanup()

    def test_start_seeds_the_collection_and_spawns_the_first_character(self) -> None:
        self.manager.start()

        character_ids = [character.id for character in self.manager.characters]
        self.assertIn("original_mochi", character_ids)
        self.assertGreaterEqual(len(character_ids), 1)
        self.assertTrue(self.collection.is_initialized())
        self.assertEqual(self.collection.active_ids(), ("original_mochi",))
        self.assertTrue(self.manager.is_on_desktop("original_mochi"))
        record = self.collection.record("original_mochi")
        assert record is not None
        self.assertIsNotNone(record.last_used_at)

    def test_remove_and_add_update_sqlite_and_sessions(self) -> None:
        self.manager.start()
        changes = []
        self.manager.companions_changed.connect(lambda: changes.append(True))

        self.manager.remove_from_desktop("original_mochi")

        self.assertFalse(self.manager.is_on_desktop("original_mochi"))
        self.assertFalse(self.collection.is_active("original_mochi"))
        self.assertTrue(changes)

        self.assertTrue(self.manager.add_to_desktop("original_mochi"))
        self.assertTrue(self.manager.is_on_desktop("original_mochi"))
        self.assertTrue(self.collection.is_active("original_mochi"))

    def test_window_close_outside_quit_still_removes_the_companion(self) -> None:
        self.manager.start()
        session = self.manager.manager.session("original_mochi")
        assert session is not None

        session.window.close()

        self.assertFalse(self.manager.is_on_desktop("original_mochi"))
        self.assertFalse(self.collection.is_active("original_mochi"))

    def test_window_close_during_quit_keeps_active_state(self) -> None:
        self.manager.start()
        session = self.manager.manager.session("original_mochi")
        assert session is not None
        removed = []
        self.manager.manager.companion_removed.connect(removed.append)

        self.manager.manager.begin_quit()
        session.window.close()

        self.assertEqual(removed, [])
        self.assertTrue(self.manager.is_on_desktop("original_mochi"))
        self.assertTrue(self.collection.is_active("original_mochi"))

    def test_installing_a_pack_reloads_the_catalog_without_auto_activation(self) -> None:
        self.manager.start()
        source = create_pack(
            self.root,
            character_id="installed_pet",
            name="Installed Pet",
            universe="Test Universe",
        )

        result = self.manager.install_pack(source)

        self.assertTrue(result.success)
        self.assertIsNotNone(self.manager.character("installed_pet"))
        self.assertFalse(self.manager.is_on_desktop("installed_pet"))
        record = self.collection.record("installed_pet")
        assert record is not None
        self.assertFalse(record.active)

    def test_persisted_active_state_is_restored_after_restart(self) -> None:
        self.manager.start()
        assert self.manager.is_on_desktop("original_mochi")
        self.manager.shutdown()

        restarted_collection = CollectionStore(self.db_path)
        restarted = DesktopVerseController(
            self.store,
            restarted_collection,
            self.loader,
            AssetManager(),
            install_root=self.install_root,
        )
        try:
            restarted.start()
            self.assertTrue(restarted.is_on_desktop("original_mochi"))
        finally:
            for session in restarted.manager.sessions:
                session.window.deleteLater()
                session.engine.deleteLater()
            restarted.shutdown()

    def test_deactivated_character_does_not_return_on_the_next_start(self) -> None:
        self.manager.start()
        self.manager.remove_from_desktop("original_mochi")
        self.manager.shutdown()

        restarted_collection = CollectionStore(self.db_path)
        restarted = DesktopVerseController(
            self.store,
            restarted_collection,
            self.loader,
            AssetManager(),
            install_root=self.install_root,
        )
        try:
            restarted.start()
            self.assertFalse(restarted.is_on_desktop("original_mochi"))
            self.assertEqual(restarted_collection.active_ids(), ())
            self.assertTrue(restarted_collection.is_initialized())
        finally:
            for session in restarted.manager.sessions:
                session.window.deleteLater()
                session.engine.deleteLater()
            restarted.shutdown()

    def test_first_installed_pack_becomes_active_when_the_library_was_empty(self) -> None:
        empty_install_root = self.root / "empty-install"
        empty_collection = CollectionStore(":memory:")
        empty = DesktopVerseController(
            self.store,
            empty_collection,
            CharacterLoader([empty_install_root]),
            AssetManager(),
            install_root=empty_install_root,
        )
        try:
            empty.start()
            self.assertEqual(empty.characters, ())

            source = create_pack(
                self.root,
                folder="first",
                character_id="first_pet",
                name="First Pet",
                universe="Test Universe",
            )
            result = empty.install_pack(source)

            self.assertTrue(result.success)
            self.assertTrue(empty_collection.is_initialized())
            self.assertTrue(empty.is_on_desktop("first_pet"))
            self.assertTrue(empty_collection.is_active("first_pet"))
        finally:
            for session in empty.manager.sessions:
                session.window.deleteLater()
                session.engine.deleteLater()
            empty.shutdown()
            empty_collection.close()


if __name__ == "__main__":
    unittest.main()
