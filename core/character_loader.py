"""Discovers and validates character packs.

A character pack is data, not code: a folder with a ``character.json`` and PNG
frames (or sprite-sheet cells).  The loader is intentionally defensive.  A
community pack with a typo must produce a readable warning and leave every other
companion working, never a traceback at startup.

Validation rules:
- ``id``, ``name`` and at least one usable animation are required.
- ``frames``/``sheet`` must point inside the pack (no ``..`` escapes).
- Each frame file is checked once; results can be cached between launches.
- Missing or unreadable animations are skipped individually.
- A missing ``default_animation`` falls back to ``idle``, or to the first valid
  clip if a pack has no idle at all.
- Clips that no state, interaction, behavior rule or transition can reach are
  reported as an authoring warning instead of failing the pack.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from types import MappingProxyType
from typing import Any

from PIL import Image

from models.animation import AnimationClip, AnimationLayer
from models.behavior import BehaviorProfile, IdleActivity, WalkVariant
from models.character import Character

logger = logging.getLogger(__name__)

DEFAULT_PRIORITIES = {"idle": 0, "walk": 10, "sleep": 5, "react": 40, "special": 60}
KNOWN_STATES = ("idle", "walk", "sleep", "react", "special")
MIN_FPS = 1.0
MAX_FPS = 60.0
MIN_FRAME_DURATION_MS = 16.0
MAX_FRAME_DURATION_MS = 60_000.0
MIN_BASE_SCALE = 0.25
MAX_BASE_SCALE = 4.0
MAX_ID_LENGTH = 120
MAX_ANIMATION_NAME_LENGTH = 60
MAX_OFFSET = 2_000
CACHE_VERSION = 1


class PackError(Exception):
    """A pack-level problem that prevents the character from loading."""


@dataclass(frozen=True, slots=True)
class LoadIssue:
    source: Path
    message: str


@dataclass(frozen=True, slots=True)
class LoadResult:
    characters: tuple[Character, ...] = ()
    issues: tuple[LoadIssue, ...] = ()

    def find(self, character_id: str) -> Character | None:
        for character in self.characters:
            if character.id == character_id:
                return character
        return None


class CharacterLoader:
    """Scans one or more roots for character packs."""

    def __init__(self, roots: Iterable[Path], cache_path: Path | None = None) -> None:
        self._roots = tuple(dict.fromkeys(Path(root) for root in roots))
        self._cache_path = Path(cache_path) if cache_path else None
        self._folder_cache: dict[str, dict[str, Any]] = self._read_cache()
        self._cache_dirty = False
        self.cache_hits = 0
        self.cache_misses = 0

    def discover(self) -> LoadResult:
        issues: list[LoadIssue] = []
        characters: list[Character] = []
        seen_ids: dict[str, Path] = {}
        seen_packs: set[Path] = set()

        for pack_file in self._iter_pack_files():
            resolved = pack_file.resolve()
            if resolved in seen_packs:
                continue
            seen_packs.add(resolved)

            try:
                loaded = self._load_pack(pack_file, issues)
            except PackError as exc:
                issues.append(LoadIssue(pack_file.parent, str(exc)))
                continue
            except Exception as exc:  # Never let one pack take down discovery.
                logger.exception("Unexpected failure while loading %s", pack_file)
                issues.append(LoadIssue(pack_file.parent, f"Unexpected loader error: {exc!r}"))
                continue

            for character in loaded:
                if character.id in seen_ids:
                    issues.append(
                        LoadIssue(
                            pack_file.parent,
                            f"Duplicate character id '{character.id}' (already loaded from "
                            f"{seen_ids[character.id]}); this pack was skipped.",
                        )
                    )
                    continue
                seen_ids[character.id] = pack_file
                characters.append(character)

        characters.sort(key=lambda character: (character.universe.casefold(), character.name.casefold()))
        for issue in issues:
            logger.warning("Character pack issue in %s: %s", issue.source, issue.message)

        self._write_cache()
        return LoadResult(tuple(characters), tuple(issues))

    def load_pack(self, pack_dir: Path) -> tuple[Character, tuple[LoadIssue, ...]]:
        """Validate one pack folder directly (used by the installer)."""
        pack_dir = Path(pack_dir)
        manifest = pack_dir / "character.json"
        if not manifest.is_file():
            raise PackError("No character.json was found in that folder.")

        issues: list[LoadIssue] = []
        characters = self._load_pack(manifest.resolve(), issues)
        self._write_cache()
        return characters[0], tuple(issues)

    # -- discovery -----------------------------------------------------

    def _iter_pack_files(self) -> Iterable[Path]:
        for root in self._roots:
            if not root.is_dir():
                continue
            for path in sorted(root.rglob("character.json")):
                relative = path.relative_to(root)
                if any(part.startswith(".") or part == "__pycache__" for part in relative.parts):
                    continue
                yield path

    # -- parsing -------------------------------------------------------

    def _load_pack(self, path: Path, issues: list[LoadIssue]) -> list[Character]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except OSError as exc:
            raise PackError(f"Cannot read character.json: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise PackError(f"Invalid JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc

        if not isinstance(data, dict):
            raise PackError("character.json must contain a JSON object")

        pack_dir = path.parent.resolve()
        character_id = _required_text(data, "id")
        name = _required_text(data, "name")
        if len(character_id) > MAX_ID_LENGTH:
            raise PackError(f"'id' must be {MAX_ID_LENGTH} characters or fewer")

        universe = _optional_text(data, "universe", "Original")
        description = _optional_text(data, "description", "")
        author = _optional_text(data, "author", "Unknown")
        version = _optional_text(data, "version", "1.0.0")
        base_scale = _number(data.get("base_scale"), 1.0, MIN_BASE_SCALE, MAX_BASE_SCALE)
        pixel_art = _bool_field(data.get("pixel_art"), False, "pixel_art", pack_dir, issues)
        shadow = _bool_field(data.get("shadow"), False, "shadow", pack_dir, issues)
        anchor_offset = _offset_pair(data.get("offset_x"), data.get("offset_y"), pack_dir, issues, "character")

        raw_animations = data.get("animations")
        if not isinstance(raw_animations, Mapping) or not raw_animations:
            raise PackError("'animations' must be a non-empty object")

        animations: dict[str, AnimationClip] = {}
        frame_sizes: list[tuple[int, int]] = []
        for raw_name, raw_clip in raw_animations.items():
            if not isinstance(raw_name, str) or not raw_name.strip():
                issues.append(LoadIssue(pack_dir, "Ignored animation with an empty name."))
                continue
            animation_name = raw_name.strip()
            if len(animation_name) > MAX_ANIMATION_NAME_LENGTH:
                issues.append(LoadIssue(pack_dir, f"Ignored animation with a very long name: {animation_name[:30]}..."))
                continue
            if not isinstance(raw_clip, Mapping):
                issues.append(LoadIssue(pack_dir, f"Animation '{animation_name}' must be an object."))
                continue
            try:
                clip, frame_size = self._load_clip(pack_dir, animation_name, raw_clip, issues)
            except PackError as exc:
                issues.append(LoadIssue(pack_dir, f"Animation '{animation_name}' skipped: {exc}"))
                continue
            animations[clip.name] = clip
            frame_sizes.append(frame_size)

        if not animations:
            raise PackError("No usable animations were found; the pack was skipped.")

        if len(set(frame_sizes)) > 1:
            issues.append(
                LoadIssue(
                    pack_dir,
                    "Frames use different sizes. This works, but frames are bottom-centered "
                    "on one canvas; identical frame sizes give the most stable result.",
                )
            )

        default_animation = self._resolve_default(data.get("default_animation"), animations, pack_dir, issues)
        interactions = self._load_interactions(data.get("interactions"), animations, pack_dir, issues)
        behavior = _load_behavior(data.get("behavior"), animations, pack_dir, issues)
        layers = self._load_layers(data.get("layers"), pack_dir, issues)
        preview = self._load_preview(data, pack_dir, issues)
        unreachable = _unreachable_animations(animations, default_animation, interactions, behavior, layers)
        if unreachable:
            issues.append(
                LoadIssue(
                    pack_dir,
                    "Animation(s) never referenced by a state, interaction, behavior rule, "
                    "transition or layer and will never play: " + ", ".join(unreachable),
                )
            )

        character = Character(
            id=character_id,
            name=name,
            universe=universe,
            description=description,
            author=author,
            version=version,
            directory=pack_dir,
            preview=preview,
            default_animation=default_animation,
            animations=MappingProxyType(animations),
            interactions=MappingProxyType(interactions),
            base_scale=base_scale,
            pixel_art=pixel_art,
            frame_size=(max(width for width, _ in frame_sizes), max(height for _, height in frame_sizes)),
            behavior=behavior,
            layers=layers,
            shadow=shadow,
            anchor_offset=anchor_offset,
            unreachable=unreachable,
        )
        return [character, *self._load_variants(character, data, pack_dir, issues)]

    def _load_clip(
        self,
        pack_dir: Path,
        name: str,
        spec: Mapping[str, Any],
        issues: list[LoadIssue],
    ) -> tuple[AnimationClip, tuple[int, int]]:
        frames, rects, frame_size = self._read_frames(pack_dir, name, spec, issues)
        fps = _number(spec.get("fps"), 8.0, MIN_FPS, MAX_FPS)
        frame_durations = _frame_durations(spec.get("frame_durations_ms"), len(frames), name, pack_dir, issues)
        loop = _bool_field(spec.get("loop", True), True, f"Animation '{name}': 'loop'", pack_dir, issues)
        priority = _priority(spec.get("priority"), name)
        offset = _offset_pair(spec.get("offset_x"), spec.get("offset_y"), pack_dir, issues, f"Animation '{name}'")
        default_mirror = not name.endswith(("_left", "_right"))
        mirror = _bool_field(
            spec.get("mirror", default_mirror), default_mirror, f"Animation '{name}': 'mirror'", pack_dir, issues
        )
        events = _frame_events(spec.get("frame_events"), len(frames), name, pack_dir, issues)

        clip = AnimationClip(
            name=name,
            frames=frames,
            fps=fps,
            loop=loop,
            priority=priority,
            frame_durations=frame_durations,
            frame_rects=rects,
            frame_events=events,
            offset=offset,
            mirror=mirror,
        )
        return clip, frame_size

    def _read_frames(
        self,
        pack_dir: Path,
        name: str,
        spec: Mapping[str, Any],
        issues: list[LoadIssue],
    ) -> tuple[tuple[Path, ...], tuple[tuple[int, int, int, int] | None, ...] | None, tuple[int, int]]:
        raw_sheet = spec.get("sheet")
        if raw_sheet is not None:
            return self._read_sheet_frames(pack_dir, name, raw_sheet, issues)

        raw_frames = spec.get("frames")
        if not isinstance(raw_frames, str) or not raw_frames.strip():
            raise PackError("'frames' must be a folder name (or provide a 'sheet').")

        frames_dir = (pack_dir / raw_frames.strip()).resolve()
        if not _is_inside(frames_dir, pack_dir):
            raise PackError("'frames' must point inside the character folder.")
        if not frames_dir.is_dir():
            raise PackError(f"frame folder not found: {raw_frames}")

        frames, sizes = self._folder_frames(frames_dir, issues)
        if not frames:
            raise PackError("every frame in the folder was unreadable")
        return tuple(frames), None, (max(width for width, _ in sizes), max(height for _, height in sizes))

    def _folder_frames(self, frames_dir: Path, issues: list[LoadIssue]) -> tuple[list[Path], list[tuple[int, int]]]:
        candidates = [
            candidate
            for candidate in frames_dir.iterdir()
            if candidate.is_file() and candidate.suffix.lower() == ".png"
        ]
        candidates.sort(key=_natural_key)
        if not candidates:
            raise PackError(f"no PNG frames found in '{frames_dir.name}'")

        signature = _folder_signature(candidates)
        cached = self._folder_cache.get(str(frames_dir))
        if signature is not None and isinstance(cached, Mapping) and cached.get("signature") == signature:
            raw_sizes = cached.get("sizes")
            if isinstance(raw_sizes, list) and len(raw_sizes) == len(candidates):
                sizes = [(int(pair[0]), int(pair[1])) for pair in raw_sizes if isinstance(pair, list) and len(pair) == 2]
                if len(sizes) == len(candidates):
                    self.cache_hits += 1
                    return candidates, sizes

        self.cache_misses += 1
        frames: list[Path] = []
        sizes: list[tuple[int, int]] = []
        for candidate in candidates:
            try:
                with Image.open(candidate) as image:
                    size = image.size
            except Exception as exc:
                issues.append(LoadIssue(candidate, f"Unreadable frame skipped: {exc}"))
                continue
            if size[0] < 1 or size[1] < 1:
                issues.append(LoadIssue(candidate, "Frame has an invalid size and was skipped."))
                continue
            frames.append(candidate)
            sizes.append(size)

        if signature is not None and len(frames) == len(candidates):
            self._folder_cache[str(frames_dir)] = {
                "signature": signature,
                "sizes": [[width, height] for width, height in sizes],
            }
            self._cache_dirty = True
        return frames, sizes

    def _read_sheet_frames(
        self,
        pack_dir: Path,
        name: str,
        raw_sheet: Any,
        issues: list[LoadIssue],
    ) -> tuple[tuple[Path, ...], tuple[tuple[int, int, int, int], ...], tuple[int, int]]:
        if isinstance(raw_sheet, str):
            sheet = {"image": raw_sheet}
        elif isinstance(raw_sheet, Mapping):
            sheet = raw_sheet
        else:
            raise PackError("'sheet' must be an object or an image path.")

        image_name = sheet.get("image")
        if not isinstance(image_name, str) or not image_name.strip():
            raise PackError("'sheet' needs an 'image' path.")

        sheet_path = (pack_dir / image_name.strip()).resolve()
        if not _is_inside(sheet_path, pack_dir):
            raise PackError("'sheet' must point inside the character folder.")
        if not sheet_path.is_file():
            raise PackError(f"sheet not found: {image_name}")

        frame_width = _integer(sheet.get("frame_width"), 0, 0, 10_000)
        frame_height = _integer(sheet.get("frame_height"), 0, 0, 10_000)
        columns = _integer(sheet.get("columns"), 0, 0, 10_000)
        rows = _integer(sheet.get("rows"), 0, 0, 10_000)
        row = _integer(sheet.get("row"), 0, 0, 10_000)
        if frame_width < 1 or frame_height < 1:
            raise PackError("'sheet' needs positive 'frame_width' and 'frame_height' values.")

        try:
            with Image.open(sheet_path) as image:
                sheet_width, sheet_height = image.size
        except Exception as exc:
            raise PackError(f"cannot read sheet '{image_name}': {exc}") from exc

        columns = columns or sheet_width // frame_width
        rows = rows or sheet_height // frame_height
        if columns < 1 or rows < 1:
            raise PackError("the sheet grid has no complete cells for the given frame size.")
        if columns * frame_width > sheet_width or rows * frame_height > sheet_height:
            raise PackError(
                f"grid ({columns}x{rows} of {frame_width}x{frame_height}) does not fit the "
                f"{sheet_width}x{sheet_height} sheet."
            )

        frame_count = _integer(sheet.get("frame_count"), columns * rows, 1, columns * rows)
        needed_rows = math.ceil(frame_count / columns)
        if row + needed_rows > rows:
            raise PackError(
                f"{frame_count} frames from row {row} need {needed_rows} rows, but the sheet defines {rows}."
            )

        rects: list[tuple[int, int, int, int]] = []
        for index in range(frame_count):
            column = index % columns
            row_index = row + index // columns
            rects.append(
                (
                    column * frame_width,
                    row_index * frame_height,
                    frame_width,
                    frame_height,
                )
            )
        return tuple([sheet_path] * frame_count), tuple(rects), (frame_width, frame_height)

    def _load_layers(
        self,
        raw: Any,
        pack_dir: Path,
        issues: list[LoadIssue],
    ) -> tuple[AnimationLayer, ...]:
        if raw is None:
            return ()
        if not isinstance(raw, list):
            issues.append(LoadIssue(pack_dir, "'layers' must be a list; ignored."))
            return ()

        layers: list[AnimationLayer] = []
        seen: set[str] = set()
        for index, entry in enumerate(raw, start=1):
            if not isinstance(entry, Mapping):
                issues.append(LoadIssue(pack_dir, f"Layer {index} must be an object; ignored."))
                continue
            layer_name = _optional_text(entry, "name", f"layer_{index}")
            if layer_name in seen:
                issues.append(LoadIssue(pack_dir, f"Duplicate layer name '{layer_name}'; ignored."))
                continue
            spec: dict[str, Any] = dict(entry)
            spec.setdefault("fps", 1.0)
            spec.setdefault("loop", True)
            spec.setdefault("priority", 0)
            try:
                clip, _ = self._load_clip(pack_dir, layer_name, spec, issues)
            except PackError as exc:
                issues.append(LoadIssue(pack_dir, f"Layer '{layer_name}' skipped: {exc}"))
                continue
            raw_states = entry.get("states")
            states: tuple[str, ...] = ()
            if raw_states is not None:
                if not isinstance(raw_states, list) or not all(
                    isinstance(state, str) and state.strip() for state in raw_states
                ):
                    issues.append(
                        LoadIssue(pack_dir, f"Layer '{layer_name}': 'states' must be a list of names; showing always.")
                    )
                else:
                    states = tuple(state.strip() for state in raw_states)
            seen.add(layer_name)
            layers.append(AnimationLayer(name=layer_name, clip=clip, states=states))
        return tuple(layers)

    def _load_variants(
        self,
        base: Character,
        data: Mapping[str, Any],
        pack_dir: Path,
        issues: list[LoadIssue],
    ) -> list[Character]:
        raw = data.get("variants")
        if raw is None:
            return []
        if not isinstance(raw, Mapping):
            issues.append(LoadIssue(pack_dir, "'variants' must be an object; ignored."))
            return []

        variants: list[Character] = []
        for key, entry in raw.items():
            if not isinstance(key, str) or not _SAFE_SLUG.fullmatch(key.strip()):
                issues.append(LoadIssue(pack_dir, f"Variant name {key!r} is invalid; use letters, numbers, '_' or '-'."))
                continue
            if not isinstance(entry, Mapping):
                issues.append(LoadIssue(pack_dir, f"Variant '{key}' must be an object; ignored."))
                continue
            palette = _palette(entry.get("palette"), pack_dir, f"Variant '{key}'", issues)
            if not palette:
                issues.append(LoadIssue(pack_dir, f"Variant '{key}' needs a non-empty 'palette'; ignored."))
                continue

            variant_id = f"{base.id}_{key.strip().lower()}"
            if len(variant_id) > MAX_ID_LENGTH:
                issues.append(LoadIssue(pack_dir, f"Variant '{key}' produces an id that is too long; ignored."))
                continue
            variants.append(
                replace(
                    base,
                    id=variant_id,
                    name=_optional_text(entry, "name", f"{base.name} ({key.strip()})"),
                    description=_optional_text(entry, "description", base.description),
                    base_scale=_number(entry.get("base_scale"), base.base_scale, MIN_BASE_SCALE, MAX_BASE_SCALE),
                    palette=MappingProxyType(palette),
                    variant_of=base.id,
                )
            )
        return variants

    @staticmethod
    def _resolve_default(
        raw_default: Any,
        animations: Mapping[str, AnimationClip],
        pack_dir: Path,
        issues: list[LoadIssue],
    ) -> str:
        if isinstance(raw_default, str) and raw_default.strip() in animations:
            return raw_default.strip()

        if raw_default is not None:
            issues.append(
                LoadIssue(
                    pack_dir,
                    f"default_animation '{raw_default}' is missing; falling back to a valid animation.",
                )
            )
        if "idle" in animations:
            return "idle"
        return next(iter(animations))

    @staticmethod
    def _load_interactions(
        raw: Any,
        animations: Mapping[str, AnimationClip],
        pack_dir: Path,
        issues: list[LoadIssue],
    ) -> dict[str, str]:
        if raw is None:
            return {}
        if not isinstance(raw, Mapping):
            issues.append(LoadIssue(pack_dir, "'interactions' should be an object; ignored."))
            return {}

        interactions: dict[str, str] = {}
        for event, target in raw.items():
            if not isinstance(event, str) or not isinstance(target, str):
                issues.append(LoadIssue(pack_dir, "Interaction entries must map event names to animation names."))
                continue
            if target not in animations:
                issues.append(
                    LoadIssue(
                        pack_dir,
                        f"Interaction '{event}' references missing animation '{target}'; ignored.",
                    )
                )
                continue
            interactions[event] = target
        return interactions

    @staticmethod
    def _load_preview(data: Mapping[str, Any], pack_dir: Path, issues: list[LoadIssue]) -> Path | None:
        raw_preview = data.get("preview", "preview.png")
        if not isinstance(raw_preview, str) or not raw_preview.strip():
            return None

        candidate = (pack_dir / raw_preview.strip()).resolve()
        if not _is_inside(candidate, pack_dir):
            issues.append(LoadIssue(pack_dir, "'preview' must point inside the character folder; ignored."))
            return None
        if candidate.is_file():
            return candidate
        if "preview" in data:
            issues.append(LoadIssue(pack_dir, f"Preview image not found: {raw_preview}"))
        return None

    # -- cache ---------------------------------------------------------

    def _read_cache(self) -> dict[str, dict[str, Any]]:
        path = self._cache_path
        if path is None or not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Ignoring unreadable pack cache %s: %s", path, exc)
            return {}
        if not isinstance(data, dict) or data.get("version") != CACHE_VERSION:
            return {}
        folders = data.get("folders")
        if not isinstance(folders, dict):
            return {}
        return {str(key): value for key, value in folders.items() if isinstance(value, dict)}

    def _write_cache(self) -> None:
        path = self._cache_path
        if path is None or not self._cache_dirty:
            return
        payload = {"version": CACHE_VERSION, "folders": self._folder_cache}
        temp = path.with_name(f"{path.name}.tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp.write_text(json.dumps(payload, separators=(",", ":")) + "\n", encoding="utf-8")
            os.replace(temp, path)
            self._cache_dirty = False
        except OSError as exc:
            logger.warning("Could not write pack cache %s: %s", path, exc)


_SAFE_SLUG = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
_HEX_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _required_text(data: Mapping[str, Any], key: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise PackError(f"'{key}' is required and must be a non-empty string")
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
    if math.isnan(number) or math.isinf(number):
        return default
    return min(max(number, minimum), maximum)


def _integer(value: Any, default: int, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return min(max(value, minimum), maximum)


def _bool_field(value: Any, default: bool, label: str, pack_dir: Path, issues: list[LoadIssue]) -> bool:
    if isinstance(value, bool):
        return value
    if value is not None:
        issues.append(LoadIssue(pack_dir, f"{label} should be true or false; using {str(default).lower()}."))
    return default


def _priority(value: Any, animation_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return DEFAULT_PRIORITIES.get(animation_name, 0)
    return min(max(int(value), -100), 100)


def _offset_pair(
    raw_x: Any,
    raw_y: Any,
    pack_dir: Path,
    issues: list[LoadIssue],
    label: str,
) -> tuple[int, int]:
    if raw_x is None and raw_y is None:
        return (0, 0)
    if (
        isinstance(raw_x, bool)
        or isinstance(raw_y, bool)
        or not isinstance(raw_x, int)
        or not isinstance(raw_y, int)
    ):
        issues.append(LoadIssue(pack_dir, f"{label}: 'offset_x' and 'offset_y' must be whole numbers; using 0."))
        return (0, 0)
    return (
        min(max(raw_x, -MAX_OFFSET), MAX_OFFSET),
        min(max(raw_y, -MAX_OFFSET), MAX_OFFSET),
    )


def _frame_durations(
    value: Any,
    frame_count: int,
    animation_name: str,
    pack_dir: Path,
    issues: list[LoadIssue],
) -> tuple[float, ...] | None:
    """Parse optional per-frame hold times from milliseconds into seconds."""
    if value is None:
        return None
    if not isinstance(value, (list, tuple)):
        issues.append(
            LoadIssue(
                pack_dir,
                f"Animation '{animation_name}': 'frame_durations_ms' must be a list; using fps.",
            )
        )
        return None
    if len(value) != frame_count:
        issues.append(
            LoadIssue(
                pack_dir,
                f"Animation '{animation_name}': 'frame_durations_ms' needs one value per "
                f"frame ({frame_count}); using fps.",
            )
        )
        return None

    durations: list[float] = []
    for raw in value:
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            issues.append(
                LoadIssue(
                    pack_dir,
                    f"Animation '{animation_name}': every 'frame_durations_ms' value must "
                    "be a positive number; using fps.",
                )
            )
            return None
        number = float(raw)
        if not math.isfinite(number) or number <= 0:
            issues.append(
                LoadIssue(
                    pack_dir,
                    f"Animation '{animation_name}': every 'frame_durations_ms' value must "
                    "be a positive number; using fps.",
                )
            )
            return None
        durations.append(min(max(number, MIN_FRAME_DURATION_MS), MAX_FRAME_DURATION_MS) / 1000.0)
    return tuple(durations)


def _frame_events(
    value: Any,
    frame_count: int,
    animation_name: str,
    pack_dir: Path,
    issues: list[LoadIssue],
) -> Mapping[int, str] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        issues.append(
            LoadIssue(
                pack_dir,
                f"Animation '{animation_name}': 'frame_events' must be an object; ignored.",
            )
        )
        return None

    events: dict[int, str] = {}
    for raw_index, raw_event in value.items():
        try:
            index = int(raw_index)
        except (TypeError, ValueError):
            issues.append(
                LoadIssue(
                    pack_dir,
                    f"Animation '{animation_name}': frame event key {raw_index!r} is not a frame number; ignored.",
                )
            )
            continue
        if not 1 <= index <= frame_count:
            issues.append(
                LoadIssue(
                    pack_dir,
                    f"Animation '{animation_name}': frame event {index} is outside 1-{frame_count}; ignored.",
                )
            )
            continue
        if not isinstance(raw_event, str) or not raw_event.strip():
            issues.append(
                LoadIssue(
                    pack_dir,
                    f"Animation '{animation_name}': frame event {index} needs a non-empty name; ignored.",
                )
            )
            continue
        events[index] = raw_event.strip()
    return MappingProxyType(events) if events else None


def _load_behavior(
    raw: Any,
    animations: Mapping[str, AnimationClip],
    pack_dir: Path,
    issues: list[LoadIssue],
) -> BehaviorProfile:
    if raw is None:
        return BehaviorProfile()
    if not isinstance(raw, Mapping):
        issues.append(LoadIssue(pack_dir, "'behavior' must be an object; ignored."))
        return BehaviorProfile()

    activities: list[IdleActivity] = []
    raw_activities = raw.get("idle_activities")
    if raw_activities is not None:
        if not isinstance(raw_activities, list):
            issues.append(LoadIssue(pack_dir, "'behavior.idle_activities' must be a list; ignored."))
        else:
            for entry in raw_activities:
                if not isinstance(entry, Mapping):
                    issues.append(LoadIssue(pack_dir, "Each idle activity must be an object; ignored."))
                    continue
                animation = entry.get("animation")
                if not isinstance(animation, str) or animation.strip() not in animations:
                    issues.append(
                        LoadIssue(
                            pack_dir,
                            f"Idle activity references missing animation {animation!r}; ignored.",
                        )
                    )
                    continue
                activities.append(
                    IdleActivity(
                        animation=animation.strip(),
                        weight=_number(entry.get("weight"), 1.0, 0.05, 100.0),
                        duration_ms=int(_number(entry.get("duration_ms"), 4_000, 200, 600_000)),
                        cooldown_ms=int(_number(entry.get("cooldown_ms"), 0, 0, 3_600_000)),
                    )
                )

    chance_default = 0.2 if activities else 0.0
    idle_chance = _number(raw.get("idle_activity_chance"), chance_default, 0.0, 1.0)

    walk_variant: WalkVariant | None = None
    raw_variant = raw.get("walk_variant")
    if isinstance(raw_variant, str):
        raw_variant = {"animation": raw_variant}
    if raw_variant is not None:
        if not isinstance(raw_variant, Mapping):
            issues.append(LoadIssue(pack_dir, "'behavior.walk_variant' must be an object; ignored."))
        else:
            animation = raw_variant.get("animation")
            if not isinstance(animation, str) or animation.strip() not in animations:
                issues.append(
                    LoadIssue(
                        pack_dir,
                        f"Walk variant references missing animation {animation!r}; ignored.",
                    )
                )
            else:
                walk_variant = WalkVariant(
                    animation=animation.strip(),
                    chance=_number(raw_variant.get("chance"), 0.3, 0.0, 1.0),
                    speed=_number(raw_variant.get("speed"), 1.5, 0.25, 4.0),
                )

    pre_sleep = raw.get("pre_sleep")
    if isinstance(pre_sleep, str) and pre_sleep.strip() in animations:
        pre_sleep = pre_sleep.strip()
    elif pre_sleep is not None:
        issues.append(LoadIssue(pack_dir, f"Pre-sleep animation {pre_sleep!r} is missing; ignored."))
        pre_sleep = None

    notice_cursor = _bool_field(
        raw.get("notice_cursor"), False, "'behavior.notice_cursor'", pack_dir, issues
    )

    return BehaviorProfile(
        idle_activities=tuple(activities),
        idle_activity_chance=idle_chance if activities else 0.0,
        walk_variant=walk_variant,
        pre_sleep=pre_sleep,
        notice_cursor=notice_cursor,
    )


def _palette(value: Any, pack_dir: Path, label: str, issues: list[LoadIssue]) -> dict[str, str] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping) or not value:
        issues.append(LoadIssue(pack_dir, f"{label}: 'palette' must be a non-empty object."))
        return None

    palette: dict[str, str] = {}
    for source, target in value.items():
        if not isinstance(source, str) or not isinstance(target, str):
            issues.append(LoadIssue(pack_dir, f"{label}: palette entries must map color strings to color strings."))
            return None
        if not _HEX_COLOR.fullmatch(source) or not _HEX_COLOR.fullmatch(target):
            issues.append(LoadIssue(pack_dir, f"{label}: palette colors must look like '#rrggbb'."))
            return None
        palette[source.lower()] = target.lower()
    return palette


def _unreachable_animations(
    animations: Mapping[str, AnimationClip],
    default_animation: str,
    interactions: Mapping[str, str],
    behavior: BehaviorProfile,
    layers: tuple[AnimationLayer, ...],
) -> tuple[str, ...]:
    referenced: set[str] = {default_animation}
    for state in KNOWN_STATES:
        if state in animations:
            referenced.add(state)
            referenced.add(f"{state}_in")
    if any(name in animations for name in ("walk", "walk_left", "walk_right")):
        referenced.update({"walk_in", "walk_left", "walk_right"})
    referenced.add("wake")
    referenced.update(target for target in interactions.values())
    for activity in behavior.idle_activities:
        referenced.add(activity.animation)
        referenced.add(f"{activity.animation}_in")
    if behavior.walk_variant is not None:
        referenced.add(behavior.walk_variant.animation)
    if behavior.pre_sleep is not None:
        referenced.add(behavior.pre_sleep)
    for layer in layers:
        referenced.add(layer.name)

    return tuple(name for name in animations if name not in referenced)


_NUMBER_PART = re.compile(r"(\d+)")


def _natural_key(path: Path) -> tuple[tuple[int, object], ...]:
    """Sort frame_2 before frame_10 while staying type-safe."""
    return tuple(
        (0, int(part)) if part.isdigit() else (1, part.casefold())
        for part in _NUMBER_PART.split(path.name)
    )


def _folder_signature(candidates: Iterable[Path]) -> list[list[object]] | None:
    signature: list[list[object]] = []
    try:
        for candidate in candidates:
            stat = candidate.stat()
            signature.append([candidate.name, stat.st_mtime_ns, stat.st_size])
    except OSError:
        return None
    return signature


def _is_inside(candidate: Path, parent: Path) -> bool:
    try:
        candidate.relative_to(parent)
    except ValueError:
        return False
    return True
