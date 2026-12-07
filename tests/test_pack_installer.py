from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.character_loader import CharacterLoader
from core.pack_installer import PackInstaller
from tests.helpers import create_pack


class PackInstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.install_root = self.root / "installed"
        self.loader = CharacterLoader([self.install_root])
        self.installer = PackInstaller(self.loader, self.install_root)
        self.source = create_pack(
            self.root,
            character_id="installed_pet",
            name="Installed Pet",
            universe="Test Universe",
        )

    def tearDown(self) -> None:
        self._temp.cleanup()

    def test_installs_a_valid_pack_into_a_slugged_folder(self) -> None:
        result = self.installer.install(self.source, set())

        self.assertTrue(result.success)
        assert result.destination is not None
        self.assertTrue((result.destination / "character.json").is_file())
        self.assertEqual(result.destination.parent.name, "test-universe")
        self.assertEqual(result.destination.name, "installed-pet")

        discovered = self.loader.discover()
        self.assertIsNotNone(discovered.find("installed_pet"))

    def test_duplicate_character_id_is_rejected(self) -> None:
        result = self.installer.install(self.source, {"installed_pet"})

        self.assertFalse(result.success)
        self.assertIn("already in your library", result.message)

    def test_folder_without_manifest_is_rejected(self) -> None:
        empty = self.root / "empty"
        empty.mkdir()

        result = self.installer.install(empty, set())

        self.assertFalse(result.success)
        self.assertIn("no character.json", result.message)

    def test_existing_destination_is_rejected(self) -> None:
        destination = self.install_root / "test-universe" / "installed-pet"
        destination.mkdir(parents=True)

        result = self.installer.install(self.source, set())

        self.assertFalse(result.success)
        self.assertIn("already exists", result.message)

    def test_slugging_removes_unsafe_path_characters(self) -> None:
        source = create_pack(
            self.root,
            folder="unsafe",
            character_id="../../Escape",
            name="Unsafe",
            universe="Some/Universe",
        )

        result = self.installer.install(source, set())

        self.assertTrue(result.success)
        assert result.destination is not None
        self.assertTrue(
            str(result.destination.resolve()).startswith(str(self.install_root.resolve()))
        )
        self.assertNotIn("..", result.destination.name)


if __name__ == "__main__":
    unittest.main()
