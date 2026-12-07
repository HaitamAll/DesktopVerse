"""Import sprite sheets into a DesktopVerse character pack.

The runtime deliberately reads one PNG per frame (or sheet cells), which keeps
community packs simple.  This tool is the bridge for artists and asset packs:
it slices horizontal/vertical sheets, aligns every frame to one shared canvas,
optionally upscales with nearest-neighbor sampling, and writes a ready-to-use
``character.json``.

Example
-------
Create ``animations.json``::

    {
      "animations": {
        "idle": {"sheet": "idle.png", "fps": 8, "loop": true},
        "walk": {"sheet": "walk.png", "fps": 10, "loop": true}
      }
    }

Then run::

    python tools/import_sprite_sheet.py \
        --animations animations.json \
        --out characters/animals/my_pet \
        --id animals_my_pet \
        --name "My Pet" \
        --universe Animals \
        --columns 6 --rows 1 \
        --scale 8 --pixel-art

Cell size is detected from ``columns``/``rows`` when ``--frame-width`` and
``--frame-height`` are omitted.  Each animation may override cell size and grid
with ``frame_width``, ``frame_height``, ``columns``, ``rows`` and
``frame_count``.  Frames are read left-to-right, top-to-bottom.  The union of
all visible pixels is used as one crop box for every frame, so feet and body
position stay aligned across animations.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from PIL import Image, ImageDraw

MIN_SCALE = 1
MAX_SCALE = 16
MIN_FPS = 1.0
MAX_FPS = 60.0
MIN_FRAME_DURATION_MS = 16.0
MAX_FRAME_DURATION_MS = 60_000.0
DEFAULT_PRIORITIES = {"idle": 0, "walk": 10, "sleep": 5, "react": 40, "special": 60}
SAFE_ANIMATION_NAME = re.compile(r"^[A-Za-z0-9_-]{1,60}$")
PASSTHROUGH_PACK_KEYS = ("behavior", "variants", "layers", "shadow", "offset_x", "offset_y")


class ImportError_(RuntimeError):
    """A user-facing importer problem."""


def _number(value: Any, default: float, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        return default
    return min(max(number, minimum), maximum)


def _integer(value: Any, default: int, minimum: int, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return default
    return min(max(value, minimum), maximum)


def _frame_durations_ms(value: Any, frame_count: int, animation_name: str) -> list[float] | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)):
        raise ImportError_(
            f"Animation '{animation_name}': 'frame_durations_ms' must be a list."
        )
    if len(value) != frame_count:
        raise ImportError_(
            f"Animation '{animation_name}': 'frame_durations_ms' needs one value per "
            f"frame ({frame_count})."
        )

    durations: list[float] = []
    for raw in value:
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ImportError_(
                f"Animation '{animation_name}': every 'frame_durations_ms' value must "
                "be a positive number."
            )
        number = float(raw)
        if number != number or number in (float("inf"), float("-inf")) or number <= 0:
            raise ImportError_(
                f"Animation '{animation_name}': every 'frame_durations_ms' value must "
                "be a positive number."
            )
        durations.append(min(max(number, MIN_FRAME_DURATION_MS), MAX_FRAME_DURATION_MS))
    return durations


def _load_spec(path: Path) -> tuple[Mapping[str, Any], Mapping[str, str], Mapping[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ImportError_(f"Cannot read animations JSON: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ImportError_(
            f"Invalid animations JSON at line {exc.lineno}, column {exc.colno}: {exc.msg}"
        ) from exc

    if not isinstance(data, dict):
        raise ImportError_("The animations JSON must contain an object.")

    raw_animations = data.get("animations")
    if not isinstance(raw_animations, Mapping) or not raw_animations:
        raise ImportError_("The animations JSON needs a non-empty 'animations' object.")

    raw_interactions = data.get("interactions", {})
    if not isinstance(raw_interactions, Mapping):
        raise ImportError_("'interactions' must be an object when present.")

    interactions: dict[str, str] = {}
    for event, target in raw_interactions.items():
        if isinstance(event, str) and isinstance(target, str):
            interactions[event] = target
    return raw_animations, interactions, data


def _resolve_cells(
    sheet: Image.Image,
    name: str,
    raw_clip: Mapping[str, Any],
    default_width: int,
    default_height: int,
    default_columns: int = 0,
    default_rows: int = 0,
) -> tuple[int, int, int, int]:
    """Return (frame_width, frame_height, columns, rows), inferring what is missing."""
    frame_width = _integer(raw_clip.get("frame_width"), 0, 0, 10_000) or default_width
    frame_height = _integer(raw_clip.get("frame_height"), 0, 0, 10_000) or default_height
    columns = _integer(raw_clip.get("columns"), default_columns, 0, 10_000)
    rows = _integer(raw_clip.get("rows"), default_rows, 0, 10_000)

    if frame_width and frame_height:
        columns = columns or sheet.width // frame_width
        rows = rows or sheet.height // frame_height
    elif columns and rows:
        frame_width = sheet.width // columns
        frame_height = sheet.height // rows
    elif frame_width and rows:
        frame_height = sheet.height // rows
        columns = columns or sheet.width // frame_width
    elif frame_height and columns:
        frame_width = sheet.width // columns
        rows = rows or sheet.height // frame_height
    else:
        raise ImportError_(
            f"Animation '{name}': provide --frame-width/--frame-height, or "
            "'columns' and 'rows' so the cell size can be inferred."
        )

    if frame_width < 1 or frame_height < 1:
        raise ImportError_(f"Animation '{name}': the inferred cell size is empty.")
    if columns < 1 or rows < 1:
        raise ImportError_(f"Animation '{name}': the inferred grid is empty.")
    if columns * frame_width > sheet.width or rows * frame_height > sheet.height:
        raise ImportError_(
            f"Animation '{name}' grid ({columns}x{rows} of {frame_width}x{frame_height}) "
            f"does not fit the {sheet.width}x{sheet.height} sheet."
        )
    return frame_width, frame_height, columns, rows


def _slice_sheet(
    image: Image.Image,
    *,
    name: str,
    frame_width: int,
    frame_height: int,
    columns: int,
    rows: int,
    frame_count: int,
    row: int = 0,
) -> list[Image.Image]:
    if columns < 1 or rows < 1:
        raise ImportError_(f"Animation '{name}' has no complete sheet cells.")
    if frame_count < 1:
        raise ImportError_(f"Animation '{name}' must contain at least one frame.")
    if frame_count > columns * rows:
        raise ImportError_(
            f"Animation '{name}' asks for {frame_count} frames, "
            f"but its grid only holds {columns * rows}."
        )
    if columns * frame_width > image.width or rows * frame_height > image.height:
        raise ImportError_(
            f"Animation '{name}' grid ({columns}x{rows} of {frame_width}x{frame_height}) "
            f"does not fit the {image.width}x{image.height} sheet."
        )
    if row < 0 or row >= rows:
        raise ImportError_(f"Animation '{name}': 'row' must be between 0 and {rows - 1}.")

    frames: list[Image.Image] = []
    for index in range(frame_count):
        row_index = row + index // columns
        column = index % columns
        if row_index >= rows:
            raise ImportError_(
                f"Animation '{name}': frame {index + 1} falls outside the sheet grid."
            )
        left = column * frame_width
        top = row_index * frame_height
        frames.append(
            image.crop((left, top, left + frame_width, top + frame_height)).convert("RGBA")
        )
    return frames


def _visible_bounds(frames: Sequence[Image.Image]) -> tuple[int, int, int, int]:
    union: tuple[int, int, int, int] | None = None
    for frame in frames:
        bounds = frame.getchannel("A").getbbox()
        if bounds is None:
            continue
        if union is None:
            union = bounds
        else:
            union = (
                min(union[0], bounds[0]),
                min(union[1], bounds[1]),
                max(union[2], bounds[2]),
                max(union[3], bounds[3]),
            )
    if union is None:
        raise ImportError_("Every frame on the supplied sheets is fully transparent.")
    return union


def _default_interactions(animations: Mapping[str, Any]) -> dict[str, str]:
    interactions: dict[str, str] = {}
    click = "special" if "special" in animations else ("react" if "react" in animations else "")
    hover = "react" if "react" in animations else click
    if click:
        interactions["on_click"] = click
        interactions["on_double_click"] = click
    if hover:
        interactions["on_hover"] = hover
    return interactions


def _duplicate_frames(sliced: Mapping[str, list[Image.Image]]) -> list[str]:
    seen: dict[str, list[str]] = {}
    for animation_name, frames in sliced.items():
        for index, frame in enumerate(frames, start=1):
            digest = hashlib.md5(frame.tobytes()).hexdigest()
            seen.setdefault(digest, []).append(f"{animation_name}[{index}]")
    return [" = ".join(labels) for labels in seen.values() if len(labels) > 1]


def _write_contact_sheet(
    path: Path,
    sliced: Mapping[str, list[Image.Image]],
    crop_box: tuple[int, int, int, int],
    scale: int,
) -> None:
    """Write an indexed contact sheet so an author can inspect every sliced frame."""
    thumb_scale = min(max(1, scale), 3)
    crop_width = crop_box[2] - crop_box[0]
    crop_height = crop_box[3] - crop_box[1]
    cell_width = max(1, crop_width * thumb_scale)
    cell_height = max(1, crop_height * thumb_scale)
    padding = 8
    label_height = 14
    columns = min(8, max(1, sum(len(frames) for frames in sliced.values())))
    entries = [
        (name, index, frame)
        for name, frames in sliced.items()
        for index, frame in enumerate(frames, start=1)
    ]
    rows = (len(entries) + columns - 1) // columns
    sheet = Image.new(
        "RGBA",
        (
            columns * (cell_width + padding) + padding,
            rows * (cell_height + label_height + padding) + padding,
        ),
        (26, 26, 32, 255),
    )
    draw = ImageDraw.Draw(sheet)
    for position, (name, index, frame) in enumerate(entries):
        column = position % columns
        row = position // columns
        x = padding + column * (cell_width + padding)
        y = padding + row * (cell_height + label_height + padding)
        cropped = frame.crop(crop_box)
        if thumb_scale != 1:
            cropped = cropped.resize(
                (cell_width, cell_height), Image.Resampling.NEAREST
            )
        sheet.alpha_composite(cropped, (x, y))
        draw.text((x, y + cell_height + 1), f"{name} {index}", fill=(200, 200, 210, 255))
    path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(path, optimize=True)


def import_sheet_pack(
    *,
    animations_spec: Path,
    out_dir: Path,
    character_id: str,
    name: str,
    universe: str,
    description: str,
    author: str,
    version: str,
    frame_width: int = 0,
    frame_height: int = 0,
    columns: int = 0,
    rows: int = 0,
    scale: int,
    margin: int,
    base_scale: float,
    pixel_art: bool,
    source_dir: Path | None = None,
    preview_animation: str = "idle",
    default_animation: str | None = None,
    force: bool = False,
    dry_run: bool = False,
    contact_sheet: Path | None = None,
) -> dict[str, Any]:
    if not character_id.strip():
        raise ImportError_("--id cannot be empty.")
    if not name.strip():
        raise ImportError_("--name cannot be empty.")
    if frame_width < 0 or frame_height < 0:
        raise ImportError_("Frame width and height cannot be negative.")
    if not MIN_SCALE <= scale <= MAX_SCALE:
        raise ImportError_(f"--scale must be between {MIN_SCALE} and {MAX_SCALE}.")
    if margin < 0:
        raise ImportError_("--margin cannot be negative.")

    animations_spec = animations_spec.resolve()
    raw_animations, raw_interactions, raw_spec = _load_spec(animations_spec)
    sheet_root = (source_dir or animations_spec.parent).resolve()

    sliced: dict[str, list[Image.Image]] = {}
    clip_settings: dict[str, dict[str, Any]] = {}
    clip_geometry: dict[str, tuple[int, int, int, int]] = {}
    all_frames: list[Image.Image] = []

    for raw_name, raw_clip in raw_animations.items():
        if not isinstance(raw_name, str) or not SAFE_ANIMATION_NAME.fullmatch(raw_name.strip()):
            raise ImportError_(
                f"Animation name {raw_name!r} is invalid; use letters, numbers, '_' or '-'."
            )
        animation_name = raw_name.strip()
        if not isinstance(raw_clip, Mapping):
            raise ImportError_(f"Animation '{animation_name}' must be an object.")

        raw_sheet = raw_clip.get("sheet")
        if not isinstance(raw_sheet, str) or not raw_sheet.strip():
            raise ImportError_(f"Animation '{animation_name}' needs a 'sheet' path.")
        sheet_path = (sheet_root / raw_sheet.strip()).resolve()
        if not sheet_path.is_file():
            raise ImportError_(f"Sheet not found for '{animation_name}': {sheet_path}")

        try:
            with Image.open(sheet_path) as source:
                sheet = source.convert("RGBA")
        except Exception as exc:
            raise ImportError_(f"Cannot open sheet for '{animation_name}': {exc}") from exc

        cells = _resolve_cells(
            sheet, animation_name, raw_clip, frame_width, frame_height, columns, rows
        )
        cell_width, cell_height, columns, rows = cells
        frame_count = _integer(raw_clip.get("frame_count"), columns * rows, 1, columns * rows)
        row = _integer(raw_clip.get("row"), 0, 0, max(0, rows - 1))

        frames = _slice_sheet(
            sheet,
            name=animation_name,
            frame_width=cell_width,
            frame_height=cell_height,
            columns=columns,
            rows=rows,
            frame_count=frame_count,
            row=row,
        )
        sliced[animation_name] = frames
        all_frames.extend(frames)
        clip_geometry[animation_name] = (cell_width, cell_height, columns, rows)
        clip_settings[animation_name] = {
            "fps": _number(raw_clip.get("fps"), 8.0, MIN_FPS, MAX_FPS),
            "frame_durations_ms": _frame_durations_ms(
                raw_clip.get("frame_durations_ms"), frame_count, animation_name
            ),
            "loop": raw_clip.get("loop", True) is not False,
            "priority": _integer(
                raw_clip.get("priority"),
                DEFAULT_PRIORITIES.get(animation_name, 0),
                -100,
                100,
            ),
            "frame_events": raw_clip.get("frame_events") if isinstance(raw_clip.get("frame_events"), Mapping) else None,
            "offset_x": _integer(raw_clip.get("offset_x"), 0, -2_000, 2_000),
            "offset_y": _integer(raw_clip.get("offset_y"), 0, -2_000, 2_000),
            "mirror": raw_clip.get("mirror") if isinstance(raw_clip.get("mirror"), bool) else None,
        }

    left, top, right, bottom = _visible_bounds(all_frames)
    crop_box = (max(0, left - margin), max(0, top - margin), right + margin, bottom + margin)
    crop_width = crop_box[2] - crop_box[0]
    crop_height = crop_box[3] - crop_box[1]
    if crop_width < 1 or crop_height < 1:
        raise ImportError_("The computed crop box is empty.")

    duplicates = _duplicate_frames(sliced)
    frame_total = sum(len(frames) for frames in sliced.values())
    output_size = (crop_width * scale, crop_height * scale)

    if contact_sheet is not None:
        _write_contact_sheet(Path(contact_sheet), sliced, crop_box, scale)

    report: dict[str, Any] = {
        "animations": {
            name: {
                "frames": len(frames),
                "cell": clip_geometry[name][:2],
                "grid": clip_geometry[name][2:],
            }
            for name, frames in sliced.items()
        },
        "frame_total": frame_total,
        "crop": crop_box,
        "output_size": output_size,
        "duplicates": duplicates,
        "contact_sheet": str(contact_sheet) if contact_sheet is not None else None,
    }
    if dry_run:
        report["dry_run"] = True
        return report

    out_dir = out_dir.resolve()
    if out_dir.exists():
        if not force:
            raise ImportError_(f"Output folder already exists: {out_dir} (use --force to replace it).")
        if out_dir == Path(out_dir.anchor):
            raise ImportError_("Refusing to replace a filesystem root.")
        shutil.rmtree(out_dir)

    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_animations: dict[str, dict[str, Any]] = {}
    preview_frame: Image.Image | None = None

    for animation_name, frames in sliced.items():
        frames_dir = out_dir / animation_name
        frames_dir.mkdir(parents=True, exist_ok=True)
        for index, frame in enumerate(frames, start=1):
            cropped = frame.crop(crop_box)
            scaled = cropped.resize(
                (crop_width * scale, crop_height * scale),
                Image.Resampling.NEAREST,
            )
            scaled.save(frames_dir / f"frame_{index:03d}.png", optimize=True)
            if preview_frame is None and animation_name == preview_animation:
                preview_frame = scaled.copy()

        settings = clip_settings[animation_name]
        clip_manifest: dict[str, Any] = {
            "frames": animation_name,
            "fps": settings["fps"],
            "loop": settings["loop"],
            "priority": settings["priority"],
        }
        if settings["frame_durations_ms"] is not None:
            clip_manifest["frame_durations_ms"] = settings["frame_durations_ms"]
        if settings["frame_events"] is not None:
            clip_manifest["frame_events"] = dict(settings["frame_events"])
        if settings["offset_x"] or settings["offset_y"]:
            clip_manifest["offset_x"] = settings["offset_x"]
            clip_manifest["offset_y"] = settings["offset_y"]
        if settings["mirror"] is not None:
            clip_manifest["mirror"] = settings["mirror"]
        manifest_animations[animation_name] = clip_manifest

    if preview_frame is None:
        first_animation = next(iter(manifest_animations))
        with Image.open(out_dir / first_animation / "frame_001.png") as source:
            preview_frame = source.convert("RGBA")

    side = max(preview_frame.width, preview_frame.height)
    preview = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    preview.alpha_composite(
        preview_frame,
        ((side - preview_frame.width) // 2, (side - preview_frame.height) // 2),
    )
    preview.save(out_dir / "preview.png", optimize=True)

    if default_animation is None:
        default_animation = "idle" if "idle" in manifest_animations else next(iter(manifest_animations))
    if default_animation not in manifest_animations:
        raise ImportError_(f"default animation '{default_animation}' was not imported.")

    interactions = {
        event: target for event, target in raw_interactions.items() if target in manifest_animations
    }
    if not interactions:
        interactions = _default_interactions(manifest_animations)

    payload: dict[str, Any] = {
        "id": character_id.strip(),
        "name": name.strip(),
        "universe": universe.strip() or "Original",
        "description": description.strip(),
        "author": author.strip() or "Unknown",
        "version": version.strip() or "1.0.0",
        "default_animation": default_animation,
        "base_scale": base_scale,
        "pixel_art": bool(pixel_art),
        "preview": "preview.png",
        "animations": manifest_animations,
        "interactions": interactions,
    }
    for key in PASSTHROUGH_PACK_KEYS:
        if key in raw_spec:
            payload[key] = raw_spec[key]
    (out_dir / "character.json").write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    report["payload"] = payload
    report["out_dir"] = str(out_dir)
    report["frame_total"] = frame_total
    return report


def _extract_zip(zip_path: Path, animations_spec: Path) -> tuple[tempfile.TemporaryDirectory, Path, Path]:
    temp = tempfile.TemporaryDirectory()
    root = Path(temp.name)
    try:
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(root)
    except (OSError, zipfile.BadZipFile) as exc:
        temp.cleanup()
        raise ImportError_(f"Cannot read zip '{zip_path}': {exc}") from exc

    spec = animations_spec if animations_spec.is_absolute() else root / animations_spec
    if not spec.is_file():
        candidates = list(root.rglob("animations.json"))
        if len(candidates) == 1:
            spec = candidates[0]
        elif not candidates:
            temp.cleanup()
            raise ImportError_(f"No animations JSON was found inside '{zip_path}'.")
        else:
            temp.cleanup()
            raise ImportError_(
                f"Several animations JSON files were found inside '{zip_path}'; "
                "pass --animations with the relative path to choose one."
            )
    return temp, spec, root


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Slice sprite sheets into a DesktopVerse character pack.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--animations", required=True, type=Path, help="JSON file describing sheets.")
    parser.add_argument("--out", required=True, type=Path, help="Destination pack folder.")
    parser.add_argument("--id", dest="character_id", required=True, help="Unique character id.")
    parser.add_argument("--name", required=True, help="Display name.")
    parser.add_argument("--universe", default="Original", help="Library universe.")
    parser.add_argument("--description", default="", help="Short library description.")
    parser.add_argument("--author", default="Unknown", help="Pack author or artist credit.")
    parser.add_argument("--version", default="1.0.0", help="Pack version.")
    parser.add_argument(
        "--frame-width",
        type=int,
        default=0,
        help="Width of one sheet cell (0 = infer from columns).",
    )
    parser.add_argument(
        "--frame-height",
        type=int,
        default=0,
        help="Height of one sheet cell (0 = infer from rows).",
    )
    parser.add_argument(
        "--columns",
        type=int,
        default=0,
        help="Default sheet columns when an animation does not set its own.",
    )
    parser.add_argument(
        "--rows",
        type=int,
        default=0,
        help="Default sheet rows when an animation does not set its own.",
    )
    parser.add_argument("--scale", type=int, default=1, help="Integer nearest-neighbor upscale.")
    parser.add_argument("--margin", type=int, default=1, help="Transparent pixels around the crop.")
    parser.add_argument("--base-scale", type=float, default=1.0, help="Per-character display scale.")
    parser.add_argument("--pixel-art", action="store_true", help="Use nearest-neighbor scaling at runtime.")
    parser.add_argument("--source-dir", type=Path, default=None, help="Base folder for sheet paths.")
    parser.add_argument("--preview-animation", default="idle", help="Clip used for preview.png.")
    parser.add_argument("--default-animation", default=None, help="Defaults to idle or the first clip.")
    parser.add_argument("--force", action="store_true", help="Replace an existing output folder.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report frames, crop, duplicates and output size without writing a pack.",
    )
    parser.add_argument(
        "--contact-sheet",
        type=Path,
        default=None,
        help="Write a labelled contact sheet of every sliced frame.",
    )
    parser.add_argument(
        "--from-zip",
        type=Path,
        default=None,
        help="Read sheets and the animations JSON from a zip file.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    temp: tempfile.TemporaryDirectory | None = None
    animations_spec = args.animations
    source_dir = args.source_dir
    try:
        if args.from_zip is not None:
            temp, animations_spec, source_dir = _extract_zip(args.from_zip, animations_spec)

        report = import_sheet_pack(
            animations_spec=animations_spec,
            out_dir=args.out,
            character_id=args.character_id,
            name=args.name,
            universe=args.universe,
            description=args.description,
            author=args.author,
            version=args.version,
            frame_width=args.frame_width,
            frame_height=args.frame_height,
            columns=args.columns,
            rows=args.rows,
            scale=args.scale,
            margin=args.margin,
            base_scale=args.base_scale,
            pixel_art=args.pixel_art,
            source_dir=source_dir,
            preview_animation=args.preview_animation,
            default_animation=args.default_animation,
            force=args.force,
            dry_run=args.dry_run,
            contact_sheet=args.contact_sheet,
        )
    except ImportError_ as exc:
        print(f"Import failed: {exc}")
        return 1
    finally:
        if temp is not None:
            temp.cleanup()

    crop = report["crop"]
    print(
        f"{'Dry run: ' if report.get('dry_run') else ''}"
        f"{report['frame_total']} frames across {len(report['animations'])} animations, "
        f"crop {crop}, output {report['output_size'][0]}x{report['output_size'][1]}"
    )
    for animation_name, details in report["animations"].items():
        print(
            f"  {animation_name}: {details['frames']} frames "
            f"cell {details['cell'][0]}x{details['cell'][1]} grid {details['grid'][0]}x{details['grid'][1]}"
        )
    if report["duplicates"]:
        print("  duplicate frames: " + "; ".join(report["duplicates"][:5]))
    if report.get("contact_sheet"):
        print(f"  contact sheet: {report['contact_sheet']}")
    if not report.get("dry_run"):
        print(f"Imported {report['payload']['name']} ({report['payload']['id']}) -> {report['out_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
