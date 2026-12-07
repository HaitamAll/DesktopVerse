from __future__ import annotations

import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, QSize, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from core.asset_manager import AssetManager  # noqa: E402
from core.character_loader import CharacterLoader  # noqa: E402
from core.collection_store import CollectionStore  # noqa: E402
from core.pet_manager import PetManager  # noqa: E402
from core.settings import SettingsStore  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class PetManagerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])
        result = CharacterLoader([PROJECT_ROOT / "characters"]).discover()
        cls.character = result.find("original_mochi")
        assert cls.character is not None, "bundled Mochi pack should load"

    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        root = Path(self._temp.name)
        self.store = SettingsStore(root / "settings.json", PROJECT_ROOT / "config" / "defaults.json")
        self.collection = CollectionStore(root / "desktopverse.db")
        self.collection.sync([self.character])
        self.manager = PetManager(self.store, self.collection, AssetManager())
        self.sessions = []

    def tearDown(self) -> None:
        self.manager.shutdown()
        for session in self.sessions:
            session.window.deleteLater()
            session.engine.deleteLater()
        self.app.processEvents()
        self.collection.close()
        self._temp.cleanup()

    def test_spawn_creates_a_visible_running_companion(self) -> None:
        session = self.manager.spawn(self.character)
        assert session is not None
        self.sessions.append(session)

        self.assertTrue(session.window.isVisible())
        self.assertTrue(session.engine.is_running)
        self.assertEqual(session.window.size(), QSize(184, 184))
        self.assertEqual(self.manager.sessions, (session,))

    def test_shutdown_persists_each_companion_position_in_sqlite(self) -> None:
        session = self.manager.spawn(self.character)
        assert session is not None
        self.sessions.append(session)
        session.window.move(QPoint(140, 220))

        self.manager.shutdown()

        self.assertEqual(self.collection.position(self.character.id), (140, 220))

    def test_saved_position_is_reused_on_the_next_spawn(self) -> None:
        self.collection.set_position(self.character.id, 30, 40)

        session = self.manager.spawn(self.character)
        assert session is not None
        self.sessions.append(session)

        self.assertEqual(session.window.pos(), QPoint(30, 40))

    def test_multiple_companions_get_separate_sessions_and_positions(self) -> None:
        second_character = replace(
            self.character,
            id="original_mochi_alt",
            name="Mochi Alt",
        )
        self.collection.sync([self.character, second_character])

        first = self.manager.spawn(self.character)
        second = self.manager.spawn(second_character)
        assert first is not None and second is not None
        self.sessions.extend([first, second])

        self.assertEqual(len(self.manager.sessions), 2)
        self.assertNotEqual(first.window.pos(), second.window.pos())

        removed = []
        self.manager.companion_removed.connect(removed.append)
        self.assertTrue(self.manager.despawn(self.character.id))

        self.assertEqual(removed, [self.character.id])
        self.assertFalse(self.manager.has_session(self.character.id))
        self.assertTrue(self.manager.has_session(second_character.id))
        self.assertEqual(self.manager.sessions, (second,))

    def test_hide_and_show_suspend_and_resume_every_engine(self) -> None:
        session = self.manager.spawn(self.character)
        assert session is not None
        self.sessions.append(session)

        self.manager.hide_all()
        self.assertFalse(session.engine.is_running)
        self.assertFalse(session.window.isVisible())

        self.manager.show_all()
        self.assertTrue(session.engine.is_running)
        self.assertTrue(session.window.isVisible())
        self.assertTrue(self.manager.companions_visible)

    def test_applying_settings_resizes_the_window_and_persists(self) -> None:
        session = self.manager.spawn(self.character)
        assert session is not None
        self.sessions.append(session)
        updated = replace(self.manager.settings, pet_scale=1.0, walk_speed=80.0, always_on_top=False)

        self.manager.apply_settings(updated)

        self.assertEqual(session.window.size(), QSize(256, 256))
        self.assertFalse(session.window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)

        reloaded = self.store.load()
        self.assertAlmostEqual(reloaded.pet_scale, 1.0)
        self.assertAlmostEqual(reloaded.walk_speed, 80.0)
        self.assertFalse(reloaded.always_on_top)


if __name__ == "__main__":
    unittest.main()
