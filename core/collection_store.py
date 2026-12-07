"""SQLite-backed character collection.

The JSON settings file owns scalar preferences.  This database owns the things
that are genuinely relational and grow with the library:

- which character packs have been seen (the collection)
- whether each one is enabled on the desktop
- when it was last used and how often it has been launched
- where each companion was left on screen

Keeping this separate means the library UI can be rebuilt, exports can be added
and usage history can grow without touching the settings schema.
"""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from models.character import Character

logger = logging.getLogger(__name__)

SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class CharacterRecord:
    id: str
    name: str
    universe: str
    source_path: str
    active: bool
    last_used_at: str | None
    launch_count: int
    last_x: int | None
    last_y: int | None

    @property
    def position(self) -> tuple[int, int] | None:
        if self.last_x is None or self.last_y is None:
            return None
        return (self.last_x, self.last_y)


class CollectionStore:
    """A small, synchronous SQLite wrapper used only on the GUI thread."""

    def __init__(self, path: str | Path = ":memory:") -> None:
        self._path = str(path)
        if self._path != ":memory:":
            Path(self._path).parent.mkdir(parents=True, exist_ok=True)

        self._connection = sqlite3.connect(self._path, timeout=10)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._create_schema()
        self._closed = False

    @property
    def path(self) -> str:
        return self._path

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._connection.close()

    # -- collection ----------------------------------------------------

    def sync(self, characters: Iterable[Character]) -> None:
        """Upsert discovered packs and remove records whose pack disappeared."""
        rows = list(characters)
        ids = [character.id for character in rows]

        with self._connection:
            for character in rows:
                self._connection.execute(
                    """
                    INSERT INTO characters (id, name, universe, source_path)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name = excluded.name,
                        universe = excluded.universe,
                        source_path = excluded.source_path
                    """,
                    (
                        character.id,
                        character.name,
                        character.universe,
                        str(character.directory),
                    ),
                )

            if ids:
                placeholders = ",".join("?" for _ in ids)
                self._connection.execute(
                    f"DELETE FROM characters WHERE id NOT IN ({placeholders})",  # noqa: S608 - placeholders only
                    ids,
                )
            else:
                self._connection.execute("DELETE FROM characters")

    def records(self) -> dict[str, CharacterRecord]:
        cursor = self._connection.execute(
            "SELECT * FROM characters ORDER BY name COLLATE NOCASE, id"
        )
        return {row["id"]: _record_from_row(row) for row in cursor.fetchall()}

    def record(self, character_id: str) -> CharacterRecord | None:
        row = self._connection.execute(
            "SELECT * FROM characters WHERE id = ?", (character_id,)
        ).fetchone()
        return _record_from_row(row) if row is not None else None

    def active_ids(self) -> tuple[str, ...]:
        rows = self._connection.execute(
            """
            SELECT id FROM characters
            WHERE active = 1
            ORDER BY COALESCE(last_used_at, '') DESC, name COLLATE NOCASE
            """
        ).fetchall()
        return tuple(row["id"] for row in rows)

    def is_active(self, character_id: str) -> bool:
        row = self._connection.execute(
            "SELECT active FROM characters WHERE id = ?", (character_id,)
        ).fetchone()
        return bool(row["active"]) if row is not None else False

    def activate(self, character_id: str) -> bool:
        """Enable a character, record the use and increment its launch count."""
        with self._connection:
            cursor = self._connection.execute(
                """
                UPDATE characters
                SET active = 1, last_used_at = ?, launch_count = launch_count + 1
                WHERE id = ?
                """,
                (_utc_now(), character_id),
            )
        return cursor.rowcount > 0

    def mark_used(self, character_id: str) -> bool:
        """Update the recent-use timestamp without counting a new launch."""
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE characters SET last_used_at = ? WHERE id = ?",
                (_utc_now(), character_id),
            )
        return cursor.rowcount > 0

    def deactivate(self, character_id: str) -> None:
        with self._connection:
            self._connection.execute(
                "UPDATE characters SET active = 0 WHERE id = ?", (character_id,)
            )

    def recent_records(self, limit: int = 5) -> tuple[CharacterRecord, ...]:
        cursor = self._connection.execute(
            """
            SELECT * FROM characters
            WHERE last_used_at IS NOT NULL
            ORDER BY last_used_at DESC, name COLLATE NOCASE
            LIMIT ?
            """,
            (max(1, int(limit)),),
        )
        return tuple(_record_from_row(row) for row in cursor.fetchall())

    # -- positions -----------------------------------------------------

    def set_position(self, character_id: str, x: int, y: int) -> None:
        with self._connection:
            self._connection.execute(
                "UPDATE characters SET last_x = ?, last_y = ? WHERE id = ?",
                (int(x), int(y), character_id),
            )

    def position(self, character_id: str) -> tuple[int, int] | None:
        row = self._connection.execute(
            "SELECT last_x, last_y FROM characters WHERE id = ?", (character_id,)
        ).fetchone()
        if row is None or row["last_x"] is None or row["last_y"] is None:
            return None
        return (int(row["last_x"]), int(row["last_y"]))

    # -- metadata ------------------------------------------------------

    def is_initialized(self) -> bool:
        row = self._connection.execute(
            "SELECT value FROM app_meta WHERE key = 'initialized'"
        ).fetchone()
        return row is not None and row["value"] == "1"

    def mark_initialized(self) -> None:
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO app_meta (key, value) VALUES ('initialized', '1')
                ON CONFLICT(key) DO UPDATE SET value = '1'
                """
            )

    # -- schema --------------------------------------------------------

    def _create_schema(self) -> None:
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS characters (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                universe TEXT NOT NULL,
                source_path TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 0 CHECK (active IN (0, 1)),
                last_used_at TEXT,
                launch_count INTEGER NOT NULL DEFAULT 0,
                last_x INTEGER,
                last_y INTEGER
            );

            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            PRAGMA user_version = 1;
            """
        )


def _record_from_row(row: sqlite3.Row) -> CharacterRecord:
    return CharacterRecord(
        id=row["id"],
        name=row["name"],
        universe=row["universe"],
        source_path=row["source_path"],
        active=bool(row["active"]),
        last_used_at=row["last_used_at"],
        launch_count=int(row["launch_count"]),
        last_x=row["last_x"],
        last_y=row["last_y"],
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
