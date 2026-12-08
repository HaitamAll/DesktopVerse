"""The community catalog format.

A catalog is data only.  It never points at executable code: every entry is a
ZIP character pack with a SHA-256 checksum.  Relative download and preview URLs
are resolved against the catalog URL, so the same catalog works from a local
folder, a web server or a CDN.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import urljoin

CATALOG_SCHEMA = 1
MAX_CATALOG_ENTRIES = 5_000
MAX_ARCHIVE_SIZE = 250 * 1024 * 1024
MAX_ID_LENGTH = 120
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,119}$")


class CatalogError(Exception):
    """A catalog file is invalid or unsafe."""


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    id: str
    name: str
    universe: str
    description: str
    author: str
    version: str
    license: str
    download_url: str
    sha256: str
    size: int
    preview_url: str | None = None
    tags: tuple[str, ...] = ()

    @property
    def size_mb(self) -> float:
        return self.size / (1024 * 1024)


@dataclass(frozen=True, slots=True)
class Catalog:
    name: str
    entries: tuple[CatalogEntry, ...]
    updated: str = ""
    source_url: str = ""

    def find(self, character_id: str) -> CatalogEntry | None:
        for entry in self.entries:
            if entry.id == character_id:
                return entry
        return None


def load_catalog_file(path: Path) -> Catalog:
    path = Path(path).resolve()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CatalogError(f"Could not read the catalog: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise CatalogError(
            f"Invalid catalog JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc
    return parse_catalog(payload, base_url=path.as_uri(), source_url=str(path))


def parse_catalog(
    payload: Any,
    *,
    base_url: str | None = None,
    source_url: str = "",
) -> Catalog:
    if not isinstance(payload, Mapping):
        raise CatalogError("The catalog must be a JSON object.")
    if payload.get("schema") != CATALOG_SCHEMA:
        raise CatalogError(f"Catalog 'schema' must be {CATALOG_SCHEMA}.")

    raw_packs = payload.get("packs")
    if not isinstance(raw_packs, list) or not raw_packs:
        raise CatalogError("The catalog needs a non-empty 'packs' list.")
    if len(raw_packs) > MAX_CATALOG_ENTRIES:
        raise CatalogError("The catalog has too many entries.")

    entries: list[CatalogEntry] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_packs, start=1):
        if not isinstance(raw, Mapping):
            raise CatalogError(f"Catalog pack {index} must be an object.")
        entry = _parse_entry(raw, base_url, index)
        if entry.id in seen:
            raise CatalogError(f"Duplicate catalog character id: {entry.id}")
        seen.add(entry.id)
        entries.append(entry)

    return Catalog(
        name=_optional_text(payload, "name", "DesktopVerse Community"),
        entries=tuple(entries),
        updated=_optional_text(payload, "updated", ""),
        source_url=source_url,
    )


def _parse_entry(raw: Mapping[str, Any], base_url: str | None, index: int) -> CatalogEntry:
    character_id = _required_text(raw, "id", index)
    if not _SAFE_ID.fullmatch(character_id) or len(character_id) > MAX_ID_LENGTH:
        raise CatalogError(f"Catalog pack {index} has an unsafe 'id'.")

    download = _required_text(raw, "download", index)
    sha256 = _required_text(raw, "sha256", index)
    if not _SHA256.fullmatch(sha256):
        raise CatalogError(f"Catalog pack '{character_id}' has an invalid SHA-256.")
    size = raw.get("size")
    if isinstance(size, bool) or not isinstance(size, int) or not 1 <= size <= MAX_ARCHIVE_SIZE:
        raise CatalogError(f"Catalog pack '{character_id}' has an invalid size.")

    preview = raw.get("preview")
    if preview is not None and (not isinstance(preview, str) or not preview.strip()):
        raise CatalogError(f"Catalog pack '{character_id}' has an invalid preview.")
    raw_tags = raw.get("tags", [])
    if not isinstance(raw_tags, list) or not all(
        isinstance(tag, str) and tag.strip() for tag in raw_tags
    ):
        raise CatalogError(f"Catalog pack '{character_id}' has invalid tags.")

    return CatalogEntry(
        id=character_id,
        name=_required_text(raw, "name", index),
        universe=_optional_text(raw, "universe", "Community"),
        description=_optional_text(raw, "description", ""),
        author=_optional_text(raw, "author", "Unknown"),
        version=_optional_text(raw, "version", "1.0.0"),
        license=_optional_text(raw, "license", "See pack credits"),
        download_url=_resolve(download, base_url),
        sha256=sha256.lower(),
        size=size,
        preview_url=_resolve(preview.strip(), base_url) if preview else None,
        tags=tuple(tag.strip() for tag in raw_tags),
    )


def _required_text(raw: Mapping[str, Any], key: str, index: int) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise CatalogError(f"Catalog pack {index} needs a non-empty '{key}'.")
    return value.strip()


def _optional_text(raw: Mapping[str, Any], key: str, default: str) -> str:
    value = raw.get(key)
    return value.strip() if isinstance(value, str) and value.strip() else default


def _resolve(url: str, base_url: str | None) -> str:
    return urljoin(base_url, url) if base_url else url
