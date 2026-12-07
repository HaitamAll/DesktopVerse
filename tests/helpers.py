from __future__ import annotations

import json
from pathlib import Path

from PIL import Image

from models.character import Character


def create_pack(
    root: Path,
    *,
    folder: str = "source",
    character_id: str = "test_pet",
    name: str = "Test Pet",
    universe: str = "Test Universe",
    author: str = "Tester",
) -> Path:
    pack = root / folder
    frames = pack / "idle"
    frames.mkdir(parents=True, exist_ok=True)
    for index in range(2):
        Image.new("RGBA", (48, 64), (180, 120, 255, 255)).save(
            frames / f"frame_{index + 1:03d}.png"
        )
    payload = {
        "id": character_id,
        "name": name,
        "universe": universe,
        "description": "Synthetic test pack.",
        "author": author,
        "version": "1.0.0",
        "default_animation": "idle",
        "animations": {
            "idle": {"frames": "idle", "fps": 8, "loop": True},
        },
    }
    (pack / "character.json").write_text(json.dumps(payload), encoding="utf-8")
    return pack


def make_character(
    character_id: str,
    *,
    name: str | None = None,
    universe: str = "Test",
    directory: Path | None = None,
) -> Character:
    return Character(
        id=character_id,
        name=name or character_id.title(),
        universe=universe,
        description="",
        author="Tester",
        version="1.0.0",
        directory=directory or Path("."),
        preview=None,
        default_animation="idle",
        animations={},
        interactions={},
        base_scale=1.0,
        pixel_art=False,
        frame_size=(48, 64),
    )
