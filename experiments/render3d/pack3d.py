"""Validated 3D character pack format (experimental).

The format deliberately mirrors the 2D pack philosophy: a folder of data, a
manifest, and no code.  A pack maps DesktopVerse's abstract animation names
(idle, walk, ...) onto whatever clips a particular GLB actually ships, so a
model is never required to use a specific rig or clip naming convention.

Example::

    characters/fantasy/shadow_ninja/
        character.json
        model.glb
        preview.png
        LICENSE.txt

This module has no Panda3D or Qt imports; the format can be validated by the
library, a pack installer or a test without a GPU.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping

FORMAT_NAME = "desktopverse-3d"
FORMAT_VERSION = 1
MAX_ID_LENGTH = 120
MIN_SCALE = 0.05
MAX_SCALE = 20.0


class Pack3DError(Exception):
    """A pack-level problem that prevents a 3D character from loading."""


@dataclass(frozen=True, slots=True)
class Camera3DConfig:
    fov: float = 38.0
    distance: float = 2.0
    height: float = 0.18
    yaw: float = 35.0

    def to_dict(self) -> dict[str, float]:
        return {
            "fov": self.fov,
            "distance": self.distance,
            "height": self.height,
            "yaw": self.yaw,
        }


@dataclass(frozen=True, slots=True)
class Animation3D:
    """Maps one abstract animation name to a concrete GLB clip."""

    name: str
    clip: str
    fps: float | None = None
    loop: bool = True

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"clip": self.clip, "loop": self.loop}
        if self.fps is not None:
            payload["fps"] = self.fps
        return payload


@dataclass(frozen=True, slots=True)
class License3D:
    type: str
    source: str
    attribution: str
    file: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "type": self.type,
            "source": self.source,
            "attribution": self.attribution,
        }
        if self.file is not None:
            payload["file"] = str(self.file.name)
        return payload


@dataclass(frozen=True, slots=True)
class Character3DPack:
    id: str
    name: str
    universe: str
    description: str
    author: str
    version: str
    directory: Path
    model: Path
    preview: Path | None
    default_animation: str
    animations: Mapping[str, Animation3D]
    scale: float
    camera: Camera3DConfig
    effects: tuple[str, ...]
    license: License3D

    @property
    def default_clip(self) -> Animation3D:
        return self.animations[self.default_animation]

    @property
    def clip_names(self) -> tuple[str, ...]:
        return tuple(self.animations)


def load_pack3d(pack_dir: Path) -> Character3DPack:
    pack_dir = Path(pack_dir).resolve()
    manifest_path = pack_dir / "character.json"
    if not manifest_path.is_file():
        raise Pack3DError(f"No character.json was found in {pack_dir}.")

    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise Pack3DError(f"Cannot read character.json: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise Pack3DError(
            f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(data, Mapping):
        raise Pack3DError("character.json must contain a JSON object.")
    if data.get("format") != FORMAT_NAME:
        raise Pack3DError(f"'format' must be '{FORMAT_NAME}'.")
    if data.get("version") != FORMAT_VERSION:
        raise Pack3DError(f"'version' must be {FORMAT_VERSION}.")

    character_id = _required_text(data, "id")
    if len(character_id) > MAX_ID_LENGTH:
        raise Pack3DError(f"'id' must be {MAX_ID_LENGTH} characters or fewer.")
    name = _required_text(data, "name")

    model = _inside_pack(pack_dir, _required_text(data, "model"), "model")
    if not model.is_file():
        raise Pack3DError(f"Model not found: {model.name}")
    if model.suffix.lower() not in (".glb", ".gltf"):
        raise Pack3DError("'model' must be a .glb or .gltf file.")

    preview = _optional_inside_pack(pack_dir, data.get("preview"), "preview")
    if preview is not None and not preview.is_file():
        raise Pack3DError(f"Preview not found: {preview.name}")

    animations = _load_animations(data.get("animations"))
    default_animation = data.get("default_animation", "idle")
    if not isinstance(default_animation, str) or default_animation not in animations:
        raise Pack3DError(
            f"'default_animation' must be one of: {', '.join(animations)}."
        )

    scale = _number(data.get("scale"), 1.0, MIN_SCALE, MAX_SCALE)
    camera = _load_camera(data.get("camera"))
    effects = _load_effects(data.get("effects"))
    license_info = _load_license(pack_dir, data.get("license"))

    return Character3DPack(
        id=character_id,
        name=name,
        universe=_optional_text(data, "universe", "Original"),
        description=_optional_text(data, "description", ""),
        author=_optional_text(data, "author", "Unknown"),
        version=_optional_text(data, "character_version", "1.0.0"),
        directory=pack_dir,
        model=model,
        preview=preview,
        default_animation=default_animation,
        animations=animations,
        scale=scale,
        camera=camera,
        effects=effects,
        license=license_info,
    )


def _load_animations(raw: Any) -> Mapping[str, Animation3D]:
    if not isinstance(raw, Mapping) or not raw:
        raise Pack3DError("'animations' must be a non-empty object.")

    animations: dict[str, Animation3D] = {}
    for animation_name, entry in raw.items():
        if not isinstance(animation_name, str) or not animation_name.strip():
            raise Pack3DError("Animation names must be non-empty strings.")
        if len(animation_name) > 60:
            raise Pack3DError(f"Animation name '{animation_name[:20]}...' is too long.")
        if isinstance(entry, str):
            clip = entry
            fps = None
            loop = True
        elif isinstance(entry, Mapping):
            clip = entry.get("clip")
            fps = entry.get("fps")
            loop = entry.get("loop", True)
        else:
            raise Pack3DError(f"Animation '{animation_name}' must be a clip name or object.")

        if not isinstance(clip, str) or not clip.strip():
            raise Pack3DError(f"Animation '{animation_name}' needs a 'clip' name.")
        if not isinstance(loop, bool):
            raise Pack3DError(f"Animation '{animation_name}': 'loop' must be true or false.")
        parsed_fps = None if fps is None else _number(fps, 24.0, 1.0, 120.0)
        animations[animation_name.strip()] = Animation3D(
            name=animation_name.strip(),
            clip=clip.strip(),
            fps=parsed_fps,
            loop=loop,
        )
    return MappingProxyType(animations)


def _load_camera(raw: Any) -> Camera3DConfig:
    if raw is None:
        return Camera3DConfig()
    if not isinstance(raw, Mapping):
        raise Pack3DError("'camera' must be an object.")
    return Camera3DConfig(
        fov=_number(raw.get("fov"), 38.0, 10.0, 90.0),
        distance=_number(raw.get("distance"), 2.0, 0.5, 10.0),
        height=_number(raw.get("height"), 0.18, -2.0, 2.0),
        yaw=_number(raw.get("yaw"), 35.0, -360.0, 360.0),
    )


def _load_effects(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, str) and item.strip() for item in raw):
        raise Pack3DError("'effects' must be a list of effect names.")
    return tuple(item.strip() for item in raw)


def _load_license(pack_dir: Path, raw: Any) -> License3D:
    if not isinstance(raw, Mapping):
        raise Pack3DError("'license' is required for a 3D asset.")
    license_type = _required_text(raw, "type")
    source = _required_text(raw, "source")
    attribution = _required_text(raw, "attribution")
    license_file = _optional_inside_pack(pack_dir, raw.get("file"), "license file")
    if license_file is not None and not license_file.is_file():
        raise Pack3DError(f"License file not found: {license_file.name}")
    return License3D(
        type=license_type,
        source=source,
        attribution=attribution,
        file=license_file,
    )


def _required_text(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise Pack3DError(f"'{key}' is required and must be a non-empty string.")
    return value.strip()


def _optional_text(data: Mapping[str, Any], key: str, default: str) -> str:
    value = data.get(key)
    if isinstance(value, str) and value.strip():
        return value.strip()
    return default


def _number(value: Any, default: float, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    number = float(value)
    if not math.isfinite(number):
        return default
    return min(max(number, minimum), maximum)


def _inside_pack(pack_dir: Path, relative: str, label: str) -> Path:
    candidate = (pack_dir / relative).resolve()
    try:
        candidate.relative_to(pack_dir)
    except ValueError as exc:
        raise Pack3DError(f"'{label}' must point inside the character folder.") from exc
    return candidate


def _optional_inside_pack(pack_dir: Path, relative: Any, label: str) -> Path | None:
    if relative is None:
        return None
    if not isinstance(relative, str) or not relative.strip():
        raise Pack3DError(f"'{label}' must be a non-empty path.")
    return _inside_pack(pack_dir, relative.strip(), label)
