"""Installs a local character folder into the user's collection.

Installation is deliberately a copy, never a move: the user's original pack is
left untouched.  The pack is validated with the same loader the runtime uses,
so a broken folder cannot enter the library.  Destination folders are built
from safe slugs rather than raw user strings, so a character id or universe can
never escape the install root.
"""

from __future__ import annotations

import logging
import re
import shutil
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from core.character_loader import CharacterLoader, LoadIssue, PackError
from core.pack_archive import ArchiveError, safe_extract_zip
from models.character import Character

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class InstallResult:
    success: bool
    message: str
    character: Character | None = None
    destination: Path | None = None
    warnings: tuple[LoadIssue, ...] = ()


class PackInstaller:
    def __init__(self, loader: CharacterLoader, install_root: Path) -> None:
        self._loader = loader
        self._install_root = Path(install_root)

    @property
    def install_root(self) -> Path:
        return self._install_root

    def install_archive(self, archive_path: Path, existing_ids: set[str]) -> InstallResult:
        """Validate and install one downloaded ZIP pack."""
        try:
            with tempfile.TemporaryDirectory(prefix="desktopverse-pack-") as temp:
                root = safe_extract_zip(Path(archive_path), Path(temp))
                return self.install(root, existing_ids)
        except ArchiveError as exc:
            return InstallResult(False, f"This archive is not a valid character pack: {exc}")

    def install(self, source_dir: Path, existing_ids: set[str]) -> InstallResult:
        source = Path(source_dir).expanduser().resolve()
        if not source.is_dir():
            return InstallResult(False, "Choose a folder that contains a character pack.")

        manifest = source / "character.json"
        if not manifest.is_file():
            return InstallResult(
                False,
                "That folder has no character.json. Select the pack folder itself, "
                "not its parent folder.",
            )

        try:
            character, warnings = self._loader.load_pack(source)
        except PackError as exc:
            return InstallResult(False, f"This folder is not a valid character pack: {exc}")

        if character.id in existing_ids:
            return InstallResult(
                False,
                f"A character with id '{character.id}' is already in your library. "
                "Remove or rename the existing pack first.",
            )

        destination = (
            self._install_root
            / _slugify(character.universe, fallback="community")
            / _slugify(character.id, fallback="character")
        )
        if destination.exists():
            return InstallResult(
                False,
                f"A pack folder already exists at {destination}.",
            )

        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(
                source,
                destination,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git", ".DS_Store", "Thumbs.db"),
            )
        except OSError as exc:
            shutil.rmtree(destination, ignore_errors=True)
            logger.exception("Could not install character pack from %s", source)
            return InstallResult(False, f"Could not copy the character pack: {exc}")

        logger.info("Installed character '%s' at %s", character.id, destination)
        return InstallResult(
            success=True,
            message=f"{character.name} was added to your character library.",
            character=character,
            destination=destination,
            warnings=warnings,
        )


def _slugify(value: str, *, fallback: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_text).strip("-").lower()
    return slug or fallback
