"""Renderer abstraction shared by 2D sprite packs and experimental 3D packs.

Pet behaviour currently reaches the window through ``PetEngine.frame_changed``;
the engine also calls ``AssetManager`` directly.  The protocol below is the
smaller seam proposed for Milestone 4: the behaviour side asks a renderer for
"the image at time t", and never learns whether that image came from a PNG or a
GLB.

Both adapters are intentionally deterministic.  ``set_time`` and ``advance``
replace a hidden renderer timer, so the same frame can be reproduced by a test,
a Qt preview, a bake job or the production engine.

This module is not wired into PetEngine yet.  That is deliberate: the existing
2D path is proven by the production test suite, and the 3D path must pass its
own tests before integration.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPixmap

from core.asset_manager import AssetManager
from models.character import Character

if TYPE_CHECKING:
    from experiments.render3d.pack3d import Character3DPack


@runtime_checkable
class CharacterRenderer(Protocol):
    """The only surface PetEngine should need from a rendering technology."""

    kind: str

    def load(self, character: Character | Character3DPack) -> None: ...

    def play(self, animation: str, *, restart: bool = True) -> None: ...

    def set_time(self, seconds: float) -> None: ...

    def advance(self, seconds: float) -> None: ...

    def render(self, size: QSize, *, facing_left: bool = False) -> QPixmap: ...

    def set_scale(self, scale: float) -> None: ...

    def set_facing(self, facing_left: bool) -> None: ...

    def release(self) -> None: ...


class SpriteRenderer:
    """2D adapter.  Uses the existing AssetManager cache unchanged."""

    kind = "sprite"

    def __init__(self, assets: AssetManager | None = None) -> None:
        self._assets = assets or AssetManager()
        self._character: Character | None = None
        self._animation: str | None = None
        self._time = 0.0
        self._scale = 1.0
        self._facing_left = False

    @property
    def character(self) -> Character | None:
        return self._character

    @property
    def current_animation(self) -> str | None:
        return self._animation

    @property
    def current_frame_index(self) -> int | None:
        clip = self._clip
        if clip is None or clip.frame_count == 0:
            return None
        if clip.duration <= 0:
            return 0
        if clip.loop:
            elapsed = self._time % clip.duration
        else:
            elapsed = min(self._time, max(0.0, clip.duration - 0.001))
        return self._frame_at(clip, elapsed)

    @property
    def _clip(self):
        if self._character is None or self._animation is None:
            return None
        return self._character.animation(self._animation)

    def load(self, character: Character) -> None:
        if not isinstance(character, Character):
            raise TypeError("SpriteRenderer expects a 2D Character.")
        self._character = character
        self._animation = character.default_animation
        self._time = 0.0

    def play(self, animation: str, *, restart: bool = True) -> None:
        if self._character is None:
            raise RuntimeError("Load a character before playing an animation.")
        if self._character.animation(animation) is None:
            animation = self._character.default_animation
        if restart or animation != self._animation:
            self._animation = animation
            self._time = 0.0

    def set_time(self, seconds: float) -> None:
        self._time = max(0.0, float(seconds))

    def advance(self, seconds: float) -> None:
        self._time += max(0.0, float(seconds))

    def set_scale(self, scale: float) -> None:
        self._scale = min(max(float(scale), 0.05), 20.0)

    def set_facing(self, facing_left: bool) -> None:
        self._facing_left = bool(facing_left)

    def render(self, size: QSize, *, facing_left: bool = False) -> QPixmap:
        if self._character is None or self._animation is None:
            raise RuntimeError("Load a character before rendering.")
        clip = self._character.animation(self._animation)
        if clip is None or clip.frame_count == 0:
            raise RuntimeError(f"Animation '{self._animation}' has no frames.")

        index = self.current_frame_index or 0
        canvas = QSize(
            max(1, round(size.width() * self._scale)),
            max(1, round(size.height() * self._scale)),
        )
        mirrored = bool((facing_left or self._facing_left) and clip.mirror)
        return self._assets.frame_pixmap(
            clip.frames[index],
            canvas,
            mirrored=mirrored,
            pixel_art=self._character.pixel_art,
            crop=clip.frame_rect_at(index),
            palette=self._character.palette,
        )

    def release(self) -> None:
        self._character = None
        self._animation = None
        self._time = 0.0

    @staticmethod
    def _frame_at(clip, elapsed: float) -> int:
        remaining = elapsed
        for index in range(clip.frame_count):
            duration = clip.frame_duration_at(index)
            if remaining < duration:
                return index
            remaining -= duration
        return max(0, clip.frame_count - 1)


class Panda3DRenderer:
    """3D adapter.  Imports Panda3D lazily so 2D-only installs are unaffected."""

    kind = "panda3d"

    def __init__(self, *, buffer_size: int = 512) -> None:
        self._buffer_size = buffer_size
        self._scene = None
        self._pack: Character3DPack | None = None
        self._scale = 1.0
        self._facing_left = False

    @property
    def scene(self):
        return self._scene

    @property
    def pack(self) -> Character3DPack | None:
        return self._pack

    @property
    def current_animation(self) -> str | None:
        return self._scene.current_animation if self._scene is not None else None

    def load(self, pack: Character3DPack) -> None:
        if not hasattr(pack, "model") or not hasattr(pack, "animations"):
            raise TypeError("Panda3DRenderer expects a Character3DPack.")
        from experiments.render3d.panda_scene import PandaScene  # noqa: PLC0415

        self.release()
        self._pack = pack
        self._scene = PandaScene(pack, buffer_size=self._buffer_size)
        self._scene.set_scale(self._scale)
        self._scene.set_facing_left(self._facing_left)

    def play(self, animation: str, *, restart: bool = True) -> None:
        self._require_scene().play(animation, restart=restart)

    def set_time(self, seconds: float) -> None:
        self._require_scene().set_time(seconds)

    def advance(self, seconds: float) -> None:
        self._require_scene().advance(seconds)

    def set_scale(self, scale: float) -> None:
        self._scale = min(max(float(scale), 0.05), 20.0)
        if self._scene is not None:
            self._scene.set_scale(self._scale)

    def set_facing(self, facing_left: bool) -> None:
        self._facing_left = bool(facing_left)
        if self._scene is not None:
            self._scene.set_facing_left(self._facing_left)

    def render(self, size: QSize, *, facing_left: bool = False) -> QPixmap:
        scene = self._require_scene()
        if facing_left:
            scene.set_facing_left(True)
        image = scene.render_image()
        if size.isValid() and size != image.size():
            image = image.scaled(
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return QPixmap.fromImage(image)

    def release(self) -> None:
        if self._scene is not None:
            self._scene.release()
            self._scene = None
        self._pack = None

    def _require_scene(self):
        if self._scene is None:
            raise RuntimeError("Load a 3D pack before rendering.")
        return self._scene


def asset_path_for(renderer: CharacterRenderer) -> Path | None:
    """Small helper for diagnostics: where the loaded asset lives."""
    if isinstance(renderer, SpriteRenderer):
        return renderer.character.directory if renderer.character else None
    if isinstance(renderer, Panda3DRenderer):
        return renderer.pack.directory if renderer.pack else None
    return None
