"""Tests for safe ZIP extraction and archive installation."""

from __future__ import annotations

import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from core.character_loader import CharacterLoader
from core.pack_archive import ArchiveError, safe_extract_zip
from core.pack_installer import PackInstaller
from tests.helpers import create_pack


class PackArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)
        self.pack = create_pack(self.root, character_id="zip_pet", universe="Zip Universe")

    def tearDown(self) -> None:
        self._temp.cleanup()

    def _zip(self, name: str = "pack.zip", *, prefix: str = "zip_pet") -> Path:
        archive = self.root / name
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
            for source in self.pack.rglob("*"):
                if source.is_file():
                    bundle.write(source, arcname=f"{prefix}/{source.relative_to(self.pack)}")
        return archive

    def test_extracts_single_nested_pack(self) -> None:
        archive = self._zip()
        target = self.root / "extracted"
        root = safe_extract_zip(archive, target)
        self.assertTrue((root / "character.json").is_file())
        self.assertEqual(root.name, "zip_pet")

    def test_rejects_path_traversal(self) -> None:
        archive = self.root / "evil.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("../escaped.txt", "no")
        with self.assertRaisesRegex(ArchiveError, "Unsafe path"):
            safe_extract_zip(archive, self.root / "target")
        self.assertFalse((self.root / "escaped.txt").exists())

    def test_rejects_absolute_paths(self) -> None:
        archive = self.root / "absolute.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("/escaped.txt", "no")
        with self.assertRaisesRegex(ArchiveError, "Unsafe path"):
            safe_extract_zip(archive, self.root / "target")

    def test_rejects_symlinks(self) -> None:
        archive = self.root / "link.zip"
        info = zipfile.ZipInfo("zip_pet/link")
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr(info, "target")
        with self.assertRaisesRegex(ArchiveError, "Symbolic links"):
            safe_extract_zip(archive, self.root / "target")

    def test_rejects_archive_without_manifest(self) -> None:
        archive = self.root / "empty.zip"
        with zipfile.ZipFile(archive, "w") as bundle:
            bundle.writestr("readme.txt", "nothing")
        with self.assertRaisesRegex(ArchiveError, "no character.json"):
            safe_extract_zip(archive, self.root / "target")

    def test_installer_installs_archive_and_rejects_duplicate(self) -> None:
        archive = self._zip()
        install_root = self.root / "installed"
        installer = PackInstaller(CharacterLoader([install_root]), install_root)
        result = installer.install_archive(archive, set())
        self.assertTrue(result.success)
        assert result.destination is not None
        self.assertTrue((result.destination / "character.json").is_file())
        duplicate = installer.install_archive(archive, {"zip_pet"})
        self.assertFalse(duplicate.success)
        self.assertIn("already in your library", duplicate.message)


if __name__ == "__main__":
    unittest.main()
