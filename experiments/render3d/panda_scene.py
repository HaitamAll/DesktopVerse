"""Isolated Panda3D offscreen scene (experimental).

Design notes
------------
* One process-wide ``ShowBase`` and one offscreen buffer are shared by every
  character.  Each character owns a scene root; before a character renders,
  the other roots are hidden.  This keeps multiple companions in one GL
  context instead of creating one context per pet.
* Qt is imported before Panda3D on purpose.  On Windows, importing Qt after a
  Panda3D module segfaults at import time in this environment.
* The framebuffer is read back as BGRA and vertically flipped.  That path is
  pixel-identical to Panda's PNM/PNG capture and costs ~1.2 ms at 256x256.
* Animation is sampled deterministically with ``Actor.pose``.  No Panda task
  loop or window is required, so the renderer is driven by the caller (Qt
  timer, bake job or benchmark).
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QPixmap

from panda3d.core import (
    AmbientLight,
    DirectionalLight,
    Filename,
    loadPrcFileData,
)

if TYPE_CHECKING:
    from experiments.render3d.pack3d import Character3DPack

BUFFER_SIZE = 512

_ENGINE = None
_SCENES: list[PandaScene] = []
_STARTUP_SECONDS: float | None = None


class Render3DError(Exception):
    """A 3D model could not be loaded, posed or rendered."""


def _ensure_engine(width: int = BUFFER_SIZE, height: int = BUFFER_SIZE):
    global _ENGINE, _STARTUP_SECONDS
    if _ENGINE is not None:
        return _ENGINE

    loadPrcFileData(
        "desktopverse-3d",
        "\n".join(
            [
                "window-type offscreen",
                f"win-size {width} {height}",
                "framebuffer-alpha #t",
                "framebuffer-srgb #t",
                "depth-bits 24",
                "color-bits 8 8 8",
                "audio-library-name null",
                "sync-video #f",
                "textures-power-2 none",
                "notify-level-display error",
            ]
        ),
    )

    started = time.perf_counter()
    from direct.showbase.ShowBase import ShowBase  # noqa: PLC0415

    _ENGINE = ShowBase()
    _ENGINE.setBackgroundColor(0, 0, 0, 0)
    _ENGINE.win.setClearColorActive(True)
    _ENGINE.win.setClearColor((0, 0, 0, 0))
    _ENGINE.disable_mouse()
    _STARTUP_SECONDS = time.perf_counter() - started
    return _ENGINE


def startup_seconds() -> float | None:
    return _STARTUP_SECONDS


def renderer_info() -> dict[str, str]:
    """The graphics adapter and driver that Panda3D actually selected."""
    base = _ensure_engine()
    gsg = base.win.getGsg()
    return {
        "vendor": gsg.getDriverVendor(),
        "renderer": gsg.getDriverRenderer(),
        "version": gsg.getDriverVersion(),
    }


def shutdown_engine() -> None:
    """Destroy the shared engine after all scenes have been released."""
    global _ENGINE
    for scene in list(_SCENES):
        scene.release()
    if _ENGINE is not None:
        _ENGINE.destroy()
        _ENGINE = None


class PandaScene:
    """One animated GLB character in the shared offscreen Panda3D engine."""

    def __init__(self, pack: Character3DPack, *, buffer_size: int = BUFFER_SIZE) -> None:
        self.pack = pack
        self._base = _ensure_engine(buffer_size, buffer_size)
        self._released = False
        self._facing_left = False
        self._user_scale = 1.0
        self._yaw_offset = 0.0
        self._distance_factor = 1.0
        self._clip_name = pack.default_animation
        self._clip_time = 0.0
        self._last_render_ms = 0.0

        from direct.actor.Actor import Actor  # noqa: PLC0415

        self._root = self._base.render.attach_new_node(f"DesktopVerse3D-{pack.id}")
        self._pivot = self._root.attach_new_node("pivot")

        try:
            self._actor = Actor(Filename.from_os_specific(str(pack.model)))
        except Exception as exc:  # Panda raises several unrelated exception types.
            self._root.remove_node()
            raise Render3DError(f"Could not load {pack.model.name}: {exc}") from exc

        self._actor.reparent_to(self._pivot)
        self._actor.set_shader_auto()

        self._lights = self._create_lights()
        self._available_clips = tuple(self._actor.getAnimNames())
        missing = [
            animation.clip
            for animation in pack.animations.values()
            if animation.clip not in self._available_clips
        ]
        if missing:
            self.release()
            available = ", ".join(self._available_clips) or "none"
            raise Render3DError(
                f"{pack.name} is missing clip(s): {', '.join(missing)}. "
                f"Available clips: {available}. Update the pack's animation map."
            )

        self._clip_fps: dict[str, float] = {}
        self._clip_frames: dict[str, int] = {}
        for animation in pack.animations.values():
            fps = float(self._actor.getFrameRate(animation.clip) or animation.fps or 24.0)
            frames = int(self._actor.getNumFrames(animation.clip) or 1)
            self._clip_fps[animation.clip] = max(1.0, fps)
            self._clip_frames[animation.clip] = max(1, frames)

        _SCENES.append(self)
        self.play(pack.default_animation, restart=True)

    # ------------------------------------------------------------------ clips

    @property
    def available_animations(self) -> tuple[str, ...]:
        return tuple(self.pack.animations)

    @property
    def available_clips(self) -> tuple[str, ...]:
        return self._available_clips

    @property
    def current_animation(self) -> str:
        return self._clip_name

    @property
    def current_clip(self) -> str:
        return self.pack.animations[self._clip_name].clip

    @property
    def clip_time(self) -> float:
        return self._clip_time

    @property
    def last_render_ms(self) -> float:
        return self._last_render_ms

    def clip_duration(self, animation_name: str | None = None) -> float:
        animation = self.pack.animations[animation_name or self._clip_name]
        frames = self._clip_frames[animation.clip]
        return frames / self._clip_fps[animation.clip]

    def play(self, animation_name: str, *, restart: bool = True) -> None:
        if animation_name not in self.pack.animations:
            raise Render3DError(
                f"{self.pack.name} has no animation '{animation_name}'. "
                f"Available: {', '.join(self.available_animations)}."
            )
        if restart or animation_name != self._clip_name:
            self._clip_name = animation_name
            self._clip_time = 0.0
        self._pose()

    def set_time(self, seconds: float) -> None:
        duration = self.clip_duration()
        if self.pack.animations[self._clip_name].loop:
            self._clip_time = max(0.0, seconds) % duration
        else:
            self._clip_time = min(max(0.0, seconds), max(0.0, duration - 0.001))
        self._pose()

    def advance(self, seconds: float) -> None:
        self.set_time(self._clip_time + max(0.0, seconds))

    def _pose(self) -> None:
        animation = self.pack.animations[self._clip_name]
        fps = self._clip_fps[animation.clip]
        frames = self._clip_frames[animation.clip]
        if animation.loop:
            frame = (self._clip_time * fps) % frames
        else:
            frame = min(self._clip_time * fps, max(0.0, frames - 1))
        self._actor.pose(animation.clip, frame)

    # ------------------------------------------------------- presentation

    def set_scale(self, scale: float) -> None:
        self._user_scale = min(max(float(scale), 0.05), 20.0)

    def set_facing_left(self, facing_left: bool) -> None:
        self._facing_left = bool(facing_left)

    def set_yaw_offset(self, degrees: float) -> None:
        self._yaw_offset = float(degrees)

    def set_camera_distance(self, factor: float) -> None:
        """Multiplier on the pack's camera distance (1.0 = pack default)."""
        self._distance_factor = min(max(float(factor), 0.4), 4.0)

    def _create_lights(self):
        ambient = AmbientLight("ambient")
        ambient.set_color((0.72, 0.72, 0.82, 1.0))
        ambient_np = self._root.attach_new_node(ambient)
        self._root.set_light(ambient_np)

        key = DirectionalLight("key")
        key.set_color((1.0, 0.95, 0.88, 1.0))
        key_np = self._root.attach_new_node(key)
        key_np.set_hpr(-28, -42, 0)
        self._root.set_light(key_np)
        return (ambient_np, key_np)

    def _frame_camera(self) -> None:
        self._pivot.set_h(self.pack.camera.yaw + self._yaw_offset)

        # Distance comes from the authoring scale only.  If the user scale were
        # included, the camera would pull back by the same amount and the
        # character would never appear larger or smaller.
        self._actor.set_scale(self.pack.scale)
        low, high = self._actor.get_tight_bounds(self._pivot)
        base_height = max(1e-5, float(high.z - low.z))
        spread = max(float(high.x - low.x), float(high.y - low.y), base_height * 0.25)
        distance = max(base_height, spread) * self.pack.camera.distance * self._distance_factor

        self._actor.set_scale(self.pack.scale * self._user_scale)
        scaled_low, scaled_high = self._actor.get_tight_bounds(self._pivot)
        center = (scaled_low + scaled_high) / 2.0

        self._base.camLens.set_fov(self.pack.camera.fov)
        self._base.camLens.set_near_far(max(0.01, distance * 0.01), distance * 100.0)
        self._base.cam.set_pos(
            center.x,
            center.y - distance,
            center.z + base_height * self.pack.camera.height,
        )
        self._base.cam.look_at(center)

    # -------------------------------------------------------------- output

    def render_image(self) -> QImage:
        """Render the current pose and return a transparent QImage."""
        if self._released:
            raise Render3DError(f"{self.pack.name} has already been released.")
        self._frame_camera()
        for scene in _SCENES:
            if scene is not self:
                scene._root.hide()
        self._root.show()

        started = time.perf_counter()
        self._base.graphicsEngine.renderFrame()
        texture = self._base.win.getScreenshot()
        raw = bytes(texture.getRamImage())
        image = QImage(
            raw,
            texture.getXSize(),
            texture.getYSize(),
            QImage.Format.Format_ARGB32,
        ).copy()
        # Panda's framebuffer rows are bottom-up; ARGB32 matches its BGRA bytes.
        image = image.flipped(Qt.Orientation.Vertical)
        if self._facing_left:
            image = image.flipped(Qt.Orientation.Horizontal)
        self._last_render_ms = (time.perf_counter() - started) * 1000.0
        return image

    def render(self, size: QSize | tuple[int, int] | None = None) -> QPixmap:
        image = self.render_image()
        if size is not None:
            target = size if isinstance(size, QSize) else QSize(*size)
            if target.isValid() and target != image.size():
                image = image.scaled(
                    target,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
        return QPixmap.fromImage(image)

    def release(self) -> None:
        if self._released:
            return
        self._released = True
        try:
            self._root.hide()
            self._actor.cleanup()
            self._pivot.remove_node()
            self._root.remove_node()
        finally:
            if self in _SCENES:
                _SCENES.remove(self)
