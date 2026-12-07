"""Lazily loads, recolors and caches sprite pixmaps.

Each pet window paints at 6-12 FPS, but the same frame is requested over and
over.  Decoding a PNG every paint would be wasteful, so decoded pixmaps are
kept in an LRU cache keyed by file, crop, canvas size, DPI, mirroring state,
pixel-art mode and palette.

Sprite sheets and palette variants share this cache: a sheet cell is cropped
before scaling, and a variant recolors the source image before scaling, so
neither needs a separate runtime path.
"""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Mapping
from pathlib import Path

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPixmap, QTransform

logger = logging.getLogger(__name__)


class AssetError(RuntimeError):
    """Raised when a sprite cannot be decoded."""


def normalize_palette(palette: Mapping[str, str] | None) -> tuple[tuple[str, str], ...]:
    """A hashable, case-insensitive form of a palette mapping."""
    if not palette:
        return ()
    return tuple(sorted((str(source).lower(), str(target).lower()) for source, target in palette.items()))


def recolor_pixmap(pixmap: QPixmap, palette: Mapping[str, str] | None) -> QPixmap:
    """Replace exact colors in a pixmap, preserving alpha and everything else."""
    if not palette or pixmap.isNull():
        return pixmap

    mapping = {source.lower(): target for source, target in palette.items()}
    image = pixmap.toImage().convertToFormat(QImage.Format.Format_ARGB32)
    for y in range(image.height()):
        for x in range(image.width()):
            color = image.pixelColor(x, y)
            if color.alpha() == 0:
                continue
            key = f"#{color.red():02x}{color.green():02x}{color.blue():02x}"
            target = mapping.get(key)
            if target is not None:
                image.setPixelColor(x, y, QColor(target))
    return QPixmap.fromImage(image)


class AssetManager:
    def __init__(self, cache_limit: int = 512) -> None:
        self._cache: OrderedDict[tuple[object, ...], QPixmap] = OrderedDict()
        self._cache_limit = max(16, cache_limit)

    def clear(self) -> None:
        self._cache.clear()

    def cached_pixmap_count(self) -> int:
        return len(self._cache)

    def frame_pixmap(
        self,
        path: Path,
        canvas_size: QSize,
        *,
        mirrored: bool = False,
        dpr: float = 1.0,
        pixel_art: bool = False,
        crop: tuple[int, int, int, int] | None = None,
        palette: Mapping[str, str] | None = None,
    ) -> QPixmap:
        width = max(1, canvas_size.width())
        height = max(1, canvas_size.height())
        ratio = dpr if dpr > 0 else 1.0
        palette_key = normalize_palette(palette)
        key = (str(path), width, height, round(ratio, 3), mirrored, pixel_art, crop, palette_key)

        cached = self._cache.get(key)
        if cached is not None:
            self._cache.move_to_end(key)
            return cached

        source = QPixmap(str(path))
        if source.isNull():
            raise AssetError(f"Could not decode sprite '{path.name}' from {path.parent}")

        if crop is not None:
            left, top, crop_width, crop_height = crop
            source = source.copy(QRect(left, top, crop_width, crop_height))
            if source.isNull():
                raise AssetError(f"Sprite '{path.name}' does not contain the requested sheet cell")

        if palette_key:
            source = recolor_pixmap(source, dict(palette_key))

        physical_width = max(1, round(width * ratio))
        physical_height = max(1, round(height * ratio))
        transformation = (
            Qt.TransformationMode.FastTransformation
            if pixel_art
            else Qt.TransformationMode.SmoothTransformation
        )
        pixmap = source.scaled(
            physical_width,
            physical_height,
            Qt.AspectRatioMode.KeepAspectRatio,
            transformation,
        )
        if mirrored:
            pixmap = pixmap.transformed(QTransform().scale(-1, 1))
        pixmap.setDevicePixelRatio(ratio)

        self._cache[key] = pixmap
        while len(self._cache) > self._cache_limit:
            self._cache.popitem(last=False)
        return pixmap
