"""Safe extraction of downloaded character-pack ZIP archives.

Downloaded packs are untrusted input.  This module never calls
``ZipFile.extractall``: every entry is checked for traversal, absolute paths,
symlinks, size limits and a bounded file count before it is written inside the
destination folder.  The result is either one validated pack root or an error.
"""

from __future__ import annotations

import stat
import zipfile
from pathlib import Path, PurePosixPath

MAX_ARCHIVE_BYTES = 250 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 500 * 1024 * 1024
MAX_FILES = 20_000


class ArchiveError(Exception):
    """An archive is unreadable, unsafe or has no single pack root."""


def safe_extract_zip(archive: Path, destination: Path) -> Path:
    """Extract one pack archive and return the folder containing character.json."""
    archive = Path(archive)
    destination = Path(destination).resolve()
    if not archive.is_file():
        raise ArchiveError("The download is missing.")
    if archive.stat().st_size > MAX_ARCHIVE_BYTES:
        raise ArchiveError("The download is larger than the 250 MB limit.")
    if not zipfile.is_zipfile(archive):
        raise ArchiveError("The download is not a ZIP archive.")

    destination.mkdir(parents=True, exist_ok=True)
    total_size = 0
    files = 0
    try:
        with zipfile.ZipFile(archive) as bundle:
            for info in bundle.infolist():
                name = info.filename.replace("\\", "/")
                if not name or name.endswith("/"):
                    continue
                if name.startswith("__MACOSX/") or name.endswith(".DS_Store"):
                    continue

                parts = PurePosixPath(name).parts
                if (
                    PurePosixPath(name).is_absolute()
                    or ".." in parts
                    or (parts and ":" in parts[0])
                ):
                    raise ArchiveError(f"Unsafe path in archive: {info.filename}")

                mode = info.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ArchiveError(f"Symbolic links are not allowed: {info.filename}")

                files += 1
                if files > MAX_FILES:
                    raise ArchiveError("The archive contains too many files.")
                total_size += info.file_size
                if total_size > MAX_UNCOMPRESSED_BYTES:
                    raise ArchiveError("The archive expands beyond the 500 MB limit.")

                target = (destination / Path(*parts)).resolve()
                try:
                    target.relative_to(destination)
                except ValueError as exc:
                    raise ArchiveError(f"Unsafe path in archive: {info.filename}") from exc

                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(info) as source, target.open("wb") as output:
                    while chunk := source.read(1024 * 1024):
                        output.write(chunk)
    except zipfile.BadZipFile as exc:
        raise ArchiveError("The ZIP archive is damaged.") from exc
    except OSError as exc:
        raise ArchiveError(f"Could not extract the archive: {exc}") from exc
    except RuntimeError as exc:
        raise ArchiveError("The ZIP archive is encrypted or unsupported.") from exc

    return find_pack_root(destination)


def find_pack_root(extracted: Path) -> Path:
    """Find the only folder (or root) that contains character.json."""
    extracted = Path(extracted)
    if (extracted / "character.json").is_file():
        return extracted

    candidates = [
        path.parent
        for path in extracted.glob("*/character.json")
        if path.is_file()
    ]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise ArchiveError("The archive contains no character.json.")
    raise ArchiveError("The archive contains more than one character pack.")
