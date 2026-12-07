"""Generate the bundled placeholder companion, "Mochi".

DesktopVerse needs a character that is genuinely ours before any licensed
artwork arrives.  This script draws a small chibi cat with Pillow on a
transparent canvas and writes every animation frame as a PNG.  It is a
development tool, not part of the runtime application: the generated PNGs are
the character pack's real assets.

Run from the project root:

    .venv/Scripts/python.exe tools/generate_placeholder_character.py

Design notes:
- Everything is drawn at 3x resolution and downscaled once with LANCZOS.
  That supersampling is what keeps the rounded shapes smooth and free of
  jagged pixel edges.
- Every pose is built from the same geometry so the character does not
  "jump" between frames.  Only a few parameters (bob, paw offsets, eyes,
  effects) change from frame to frame.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[1]
CHARACTER_DIR = ROOT / "characters" / "original" / "mochi"
ICON_DIR = ROOT / "assets" / "icons"

CANVAS = 256
SUPERSAMPLE = 3
SIZE = CANVAS * SUPERSAMPLE

# Palette ---------------------------------------------------------------
FUR_TOP = (181, 162, 255)
FUR_BOTTOM = (116, 99, 226)
FUR_SHADE = (91, 74, 184)
CREAM = (255, 245, 228)
PINK = (255, 183, 206)
DARK = (43, 33, 64)
MOUTH = (74, 49, 92)
SCARF = (255, 177, 104)
SCARF_DARK = (232, 143, 74)
ACCENT = (255, 214, 102)
WHISKER = (112, 96, 176)


def s(value: float) -> float:
    """Convert a logical (256px canvas) coordinate to supersampled space."""
    return value * SUPERSAMPLE


def box(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
    return (s(x1), s(y1), s(x2), s(y2))


def point(x: float, y: float) -> tuple[float, float]:
    return (s(x), s(y))


@lru_cache(maxsize=1)
def _fur_gradient() -> Image.Image:
    """A vertical fur gradient, cached because every frame reuses it."""
    column = Image.new("RGB", (1, SIZE))
    pixels = column.load()
    for y in range(SIZE):
        t = y / max(1, SIZE - 1)
        pixels[0, y] = tuple(round(a + (b - a) * t) for a, b in zip(FUR_TOP, FUR_BOTTOM))
    return column.resize((SIZE, SIZE), Image.Resampling.NEAREST)


@dataclass(slots=True)
class Pose:
    """Per-frame drawing parameters. Defaults describe a neutral idle pose."""

    bob: float = 0.0
    head_dy: float = 0.0
    eye_open: float = 1.0
    wink: bool = False
    ear_dy: float = 0.0
    tail_sway: float = 0.0
    left_paw_dy: float = 0.0
    right_paw_dy: float = 0.0
    arms_up: bool = False
    exclaim: bool = False
    sparkle_phase: int = -1
    zzz_phase: int = -1
    blush: float = 1.0
    mouth_open: bool = False


def _tail(draw: ImageDraw.ImageDraw, pose: Pose) -> None:
    """A thick, softly curved tail behind the body."""
    start_x, start_y = 164.0, 196.0 + pose.bob
    control_x, control_y = 214.0 + pose.tail_sway * 12.0, 188.0 + pose.bob
    end_x, end_y = 198.0 + pose.tail_sway * 15.0, 138.0 + pose.bob + abs(pose.tail_sway) * 3

    points = []
    for step in range(24):
        t = step / 23
        one_minus_t = 1 - t
        x = (
            one_minus_t * one_minus_t * start_x
            + 2 * one_minus_t * t * control_x
            + t * t * end_x
        )
        y = (
            one_minus_t * one_minus_t * start_y
            + 2 * one_minus_t * t * control_y
            + t * t * end_y
        )
        points.append((s(x), s(y)))

    draw.line(points, fill=FUR_SHADE, width=round(s(19)), joint="curve")
    draw.ellipse(box(end_x - 10, end_y - 10, end_x + 10, end_y + 10), fill=FUR_SHADE)
    draw.ellipse(box(end_x - 4, end_y - 6, end_x + 2, end_y), fill=(143, 123, 232))


def _body_mask(pose: Pose) -> Image.Image:
    """Mask covering ears, head and body; the fur gradient is clipped to it."""
    mask = Image.new("L", (SIZE, SIZE), 0)
    draw = ImageDraw.Draw(mask)
    bob = pose.bob
    draw.ellipse(box(86, 136 + bob, 170, 228 + bob), fill=255)  # body
    draw.ellipse(box(72, 54 + bob + pose.head_dy, 184, 166 + bob + pose.head_dy), fill=255)  # head
    ear_dy = pose.ear_dy
    draw.polygon(
        [point(80, 96 + bob + ear_dy), point(88, 28 + bob + ear_dy), point(124, 70 + bob)],
        fill=255,
    )
    draw.polygon(
        [point(176, 96 + bob + ear_dy), point(168, 28 + bob + ear_dy), point(132, 70 + bob)],
        fill=255,
    )
    return mask


def _sparkles(overlay: ImageDraw.ImageDraw, phase: int) -> None:
    """Little four-point stars orbiting the character for the special move."""
    star_sets = [
        [(36, 96, 11), (222, 138, 8), (206, 64, 6), (60, 50, 5)],
        [(48, 70, 8), (212, 110, 12), (188, 40, 6), (34, 150, 6)],
        [(30, 118, 10), (224, 88, 9), (170, 28, 5), (70, 34, 7)],
        [(42, 84, 7), (216, 152, 10), (226, 46, 7), (54, 26, 5)],
        [(34, 106, 12), (206, 124, 8), (196, 34, 6), (76, 42, 5)],
        [(52, 62, 9), (220, 100, 12), (184, 26, 5), (30, 140, 7)],
        [(38, 132, 8), (228, 78, 7), (160, 24, 6), (64, 32, 6)],
        [(46, 92, 11), (214, 144, 9), (204, 52, 6), (40, 40, 5)],
    ]
    for cx, cy, radius in star_sets[phase % len(star_sets)]:
        points = []
        for index in range(8):
            angle = math.radians(index * 45 - 90)
            length = radius if index % 2 == 0 else radius * 0.34
            points.append(point(cx + math.cos(angle) * length, cy + math.sin(angle) * length))
        overlay.polygon(points, fill=(*ACCENT, 235))


def _zzz(overlay: ImageDraw.ImageDraw, phase: int) -> None:
    try:
        font = ImageFont.load_default(size=round(s(26)))
    except TypeError:  # Pillow without the scalable default font
        font = ImageFont.load_default()
    specs = [(198, 66, 16), (208, 42, 25), (222, 18, 34)]
    for index, (x, y, font_size) in enumerate(specs):
        if (phase + index) % 3 == 0:
            continue
        overlay.text(point(x, y), "z", font=font, fill=(214, 205, 255, 220))


def render_frame(pose: Pose) -> Image.Image:
    """Draw one complete frame at supersampled resolution, then downscale."""
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))

    # Soft ground shadow, separate so the blur never touches the character.
    shadow = Image.new("L", (SIZE, SIZE), 0)
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.ellipse(
        box(76 - abs(pose.bob) * 0.4, 210, 180 + abs(pose.bob) * 0.4, 234),
        fill=90,
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(round(s(5))))
    shadow_layer = Image.new("RGBA", (SIZE, SIZE), (20, 12, 44, 0))
    shadow_layer.putalpha(shadow)
    image.alpha_composite(shadow_layer)

    _tail(ImageDraw.Draw(image), pose)

    # Fur: draw the silhouette as a mask, then paste the gradient through it.
    fur = _fur_gradient().convert("RGBA")
    fur.putalpha(_body_mask(pose))
    image.alpha_composite(fur)

    draw = ImageDraw.Draw(image)
    bob = pose.bob
    head_y = bob + pose.head_dy

    # Inner ears.
    ear_dy = pose.ear_dy
    draw.polygon(
        [point(88, 88 + bob + ear_dy), point(93, 44 + bob + ear_dy), point(114, 70 + bob)],
        fill=PINK,
    )
    draw.polygon(
        [point(168, 88 + bob + ear_dy), point(163, 44 + bob + ear_dy), point(142, 70 + bob)],
        fill=PINK,
    )

    # Belly and paws.
    draw.ellipse(box(102, 158 + bob, 154, 214 + bob), fill=CREAM)
    draw.ellipse(
        box(86 + (0 if not pose.arms_up else -6), 204 + bob + pose.left_paw_dy, 122, 226 + bob + pose.left_paw_dy),
        fill=CREAM,
    )
    draw.ellipse(
        box(134, 204 + bob + pose.right_paw_dy, 170 + (0 if not pose.arms_up else 6), 226 + bob + pose.right_paw_dy),
        fill=CREAM,
    )

    # Scarf sits under the chin and overlaps the body.
    draw.rounded_rectangle(box(96, 148 + bob, 160, 168 + bob), radius=round(s(9)), fill=SCARF)
    draw.rounded_rectangle(box(146, 160 + bob, 168, 200 + bob), radius=round(s(8)), fill=SCARF_DARK)
    draw.rounded_rectangle(box(150, 160 + bob, 164, 180 + bob), radius=round(s(5)), fill=SCARF)
    draw.line([point(100, 158 + bob), point(156, 158 + bob)], fill=(255, 206, 156), width=round(s(2)))

    draw = ImageDraw.Draw(image)

    # Face -------------------------------------------------------------
    eye_y = 116 + head_y
    for side, eye_x in (("left", 104), ("right", 152)):
        closed = pose.wink and side == "right"
        height = 22 * pose.eye_open
        if closed or pose.eye_open < 0.12:
            draw.arc(
                box(eye_x - 10, eye_y - 2, eye_x + 10, eye_y + 12),
                start=200,
                end=340,
                fill=DARK,
                width=round(s(4)),
            )
        else:
            draw.ellipse(
                box(eye_x - 9, eye_y - height / 2, eye_x + 9, eye_y + height / 2),
                fill=DARK,
            )
            draw.ellipse(
                box(eye_x - 5, eye_y - height / 2 + 4, eye_x + 2, eye_y - height / 2 + 11),
                fill=(255, 255, 255, 235),
            )
            draw.ellipse(
                box(eye_x + 3, eye_y + height / 2 - 9, eye_x + 7, eye_y + height / 2 - 5),
                fill=(255, 255, 255, 170),
            )

    if pose.blush > 0:
        blush_alpha = round(80 * pose.blush)
        blush = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        blush_draw = ImageDraw.Draw(blush)
        blush_draw.ellipse(box(86, 136 + head_y, 104, 146 + head_y), fill=(255, 158, 196, blush_alpha))
        blush_draw.ellipse(box(152, 136 + head_y, 170, 146 + head_y), fill=(255, 158, 196, blush_alpha))
        image.alpha_composite(blush)
        draw = ImageDraw.Draw(image)

    # Nose and mouth.
    draw.rounded_rectangle(box(124, 138 + head_y, 132, 143 + head_y), radius=round(s(2)), fill=(255, 156, 180))
    if pose.mouth_open:
        draw.ellipse(box(121, 145 + head_y, 135, 156 + head_y), fill=MOUTH)
        draw.ellipse(box(124, 150 + head_y, 132, 156 + head_y), fill=(255, 140, 168))
    else:
        draw.arc(box(120, 142 + head_y, 128, 150 + head_y), start=10, end=120, fill=MOUTH, width=round(s(2.4)))
        draw.arc(box(128, 142 + head_y, 136, 150 + head_y), start=60, end=170, fill=MOUTH, width=round(s(2.4)))

    # Whiskers.
    for direction in (-1, 1):
        for offset, tilt in ((-3, -4), (3, 3), (9, 10)):
            start = point(128 + direction * 30, 132 + head_y + offset)
            end = point(128 + direction * 58, 132 + head_y + offset + tilt)
            draw.line([start, end], fill=WHISKER, width=round(s(1.7)))

    # Cheek arms for the reaction pose.
    if pose.arms_up:
        draw.ellipse(box(56, 146 + bob, 82, 170 + bob), fill=CREAM)
        draw.ellipse(box(174, 146 + bob, 200, 170 + bob), fill=CREAM)

    # Effects ----------------------------------------------------------
    overlay = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)

    if pose.exclaim:
        overlay_draw.rounded_rectangle(
            box(199, 46, 209, 86), radius=round(s(4)), fill=(*ACCENT, 255)
        )
        overlay_draw.ellipse(box(199, 92, 209, 102), fill=(*ACCENT, 255))

    if pose.sparkle_phase >= 0:
        _sparkles(overlay_draw, pose.sparkle_phase)

    if pose.zzz_phase >= 0:
        _zzz(overlay_draw, pose.zzz_phase)

    image.alpha_composite(overlay)

    return image.resize((CANVAS, CANVAS), Image.Resampling.LANCZOS)


def _idle_frames() -> list[Image.Image]:
    bobs = [0.0, -2.0, -3.0, -2.0, -1.0, 0.0]
    frames = []
    for index, bob in enumerate(bobs):
        blink = index == 4
        frames.append(
            Pose(
                bob=bob,
                eye_open=0.0 if blink else 1.0,
                tail_sway=math.sin(index / len(bobs) * math.tau) * 0.7,
                left_paw_dy=-bob * 0.3,
                right_paw_dy=-bob * 0.3,
            )
        )
    return [render_frame(pose) for pose in frames]


def _walk_frames() -> list[Image.Image]:
    specs = [
        (0.0, 0.0, 0.0, 0.35, 0.0),
        (-3.0, -5.0, 1.0, 0.0, 0.2),
        (-1.0, -8.0, 3.0, -0.4, 0.5),
        (0.0, -3.0, 0.0, -0.3, 0.0),
        (-3.0, 1.0, -5.0, 0.3, -0.3),
        (-1.0, 3.0, -8.0, 0.5, -0.5),
    ]
    frames = []
    for bob, left_dy, right_dy, sway, ear_dy in specs:
        frames.append(
            Pose(
                bob=bob,
                left_paw_dy=left_dy,
                right_paw_dy=right_dy,
                tail_sway=sway,
                ear_dy=ear_dy,
                eye_open=0.95,
                blush=0.7,
            )
        )
    return [render_frame(pose) for pose in frames]


def _sleep_frames() -> list[Image.Image]:
    return [
        render_frame(
            Pose(
                bob=10,
                head_dy=12,
                eye_open=0.0,
                ear_dy=8,
                tail_sway=0.9,
                left_paw_dy=4,
                right_paw_dy=4,
                zzz_phase=phase,
                blush=0.5,
            )
        )
        for phase in (0, 1)
    ]


def _react_frames() -> list[Image.Image]:
    specs = [
        (0.0, 0.0, 1.0, True, False),
        (-8.0, -4.0, 1.15, True, True),
        (-4.0, 0.0, 1.1, True, True),
        (0.0, 0.0, 1.05, True, True),
        (0.0, 0.0, 1.0, False, False),
    ]
    frames = []
    for bob, head_dy, eye_open, arms, exclaim in specs:
        frames.append(
            Pose(
                bob=bob,
                head_dy=head_dy,
                eye_open=eye_open,
                arms_up=arms,
                exclaim=exclaim,
                ear_dy=-3 if arms else 0,
                tail_sway=0.8,
                mouth_open=exclaim,
            )
        )
    return [render_frame(pose) for pose in frames]


def _special_frames() -> list[Image.Image]:
    specs = [
        (0.0, -1, False),
        (-6.0, 0, False),
        (-9.0, 1, True),
        (-6.0, 2, True),
        (-2.0, 3, True),
        (-5.0, 4, True),
        (-8.0, 5, False),
        (-3.0, 6, False),
    ]
    frames = []
    for index, (bob, phase, wink) in enumerate(specs):
        frames.append(
            Pose(
                bob=bob,
                eye_open=1.1 if not wink else 1.0,
                wink=wink,
                arms_up=index % 2 == 1,
                sparkle_phase=phase,
                tail_sway=math.sin(index / 8 * math.tau) * 1.2,
                ear_dy=-2,
                mouth_open=wink,
                blush=1.2,
            )
        )
    return [render_frame(pose) for pose in frames]


def _save_frames(directory: Path, frames: list[Image.Image]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for stale in directory.glob("frame_*.png"):
        stale.unlink()
    for index, frame in enumerate(frames, start=1):
        frame.save(directory / f"frame_{index:03d}.png", optimize=True)


def _preview_frame() -> Image.Image:
    """A square card used by the (future) character library."""
    size = 512
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pixels = image.load()
    for y in range(size):
        for x in range(size):
            dx = (x - size / 2) / (size / 2)
            dy = (y - size / 2) / (size / 2)
            distance = min(1.0, math.sqrt(dx * dx + dy * dy))
            red = round(34 + (18 - 34) * distance)
            green = round(26 + (14 - 26) * distance)
            blue = round(64 + (30 - 64) * distance)
            pixels[x, y] = (red, green, blue, 255)

    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=44, fill=255)
    image.putalpha(mask)

    art = render_frame(Pose(tail_sway=0.6))
    art = art.resize((384, 384), Image.Resampling.LANCZOS)
    image.alpha_composite(art, (64, 58))

    draw = ImageDraw.Draw(image)
    try:
        title_font = ImageFont.load_default(size=44)
        label_font = ImageFont.load_default(size=20)
    except TypeError:
        title_font = label_font = ImageFont.load_default()
    draw.text((40, 420), "MOCHI", font=title_font, fill=(255, 255, 255, 255))
    draw.text((40, 466), "ORIGINAL  /  DESKTOPVERSE", font=label_font, fill=(196, 185, 255, 230))
    return image


def _app_icon() -> Image.Image:
    size = 256
    icon = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(icon)
    draw.rounded_rectangle((8, 8, size - 8, size - 8), radius=56, fill=(31, 24, 60, 255))
    draw.rounded_rectangle((8, 8, size - 8, size - 8), radius=56, outline=(124, 92, 255, 255), width=4)
    art = render_frame(Pose(tail_sway=0.4)).resize((188, 188), Image.Resampling.LANCZOS)
    icon.alpha_composite(art, (34, 34))
    return icon


def main() -> None:
    frames = {
        "idle": _idle_frames(),
        "walk": _walk_frames(),
        "sleep": _sleep_frames(),
        "react": _react_frames(),
        "special": _special_frames(),
    }

    for animation, animation_frames in frames.items():
        _save_frames(CHARACTER_DIR / animation, animation_frames)
        print(f"{animation:8s} {len(animation_frames)} frames")

    preview = _preview_frame()
    preview.save(CHARACTER_DIR / "preview.png", optimize=True)
    print(f"preview  {preview.size[0]}x{preview.size[1]}")

    ICON_DIR.mkdir(parents=True, exist_ok=True)
    icon = _app_icon()
    icon.save(ICON_DIR / "app.png", optimize=True)
    icon.save(
        ICON_DIR / "app.ico",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"icon     {ICON_DIR / 'app.png'}")


if __name__ == "__main__":
    main()
