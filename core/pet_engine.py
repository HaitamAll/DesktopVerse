"""Behavior controller for one companion.

Layering note: this class knows *what* a companion should do (idle, walk, nap,
react) and owns the timers that drive it.  It never paints and never handles
mouse events.  Instead it talks to a small ``PetViewport`` protocol implemented
by the pet window.  That separation lets the behavior and screen-boundary logic
run in tests with a fake viewport, without creating real windows.

Behavior is data-driven where it can be: optional pack rules add idle
activities, run variants, pre-sleep clips, directional walk clips, cursor
attention and overlay layers.  Packs without those rules keep the original
five-state behavior exactly.

There is no thread here on purpose.  All companions run on the Qt event loop;
animation and movement use lightweight QTimers that only tick while something
is actually happening.
"""

from __future__ import annotations

import logging
import random
import time
from pathlib import Path
from typing import Protocol

from PySide6.QtCore import QElapsedTimer, QObject, QPoint, QRect, QSize, QTimer, Signal
from PySide6.QtGui import QPixmap

from core.animation_engine import AnimationPlayer
from core.asset_manager import AssetError, AssetManager
from core.settings import AppSettings
from models.animation import AnimationLayer
from models.behavior import IdleActivity
from models.character import Character
from models.pet_state import PetState, WalkMovement

logger = logging.getLogger(__name__)

MOTION_INTERVAL_MS = 33  # ~30 updates per second, only while walking
BEHAVIOR_INTERVAL_MS = 4_000
MAX_FRAME_DELTA_SECONDS = 0.1
HOVER_COOLDOWN_SECONDS = 6.0
NOTICE_COOLDOWN_SECONDS = 12.0
NOTICE_RADIUS_X = 280
NOTICE_RADIUS_Y = 200


class PetViewport(Protocol):
    """What the engine needs from the surface a companion lives on."""

    def viewport_position(self) -> QPoint: ...

    def viewport_size(self) -> QSize: ...

    def available_screen(self) -> QRect: ...

    def place_pet(self, position: QPoint) -> None: ...

    def device_pixel_ratio(self) -> float: ...


class PetEngine(QObject):
    frame_changed = Signal(QPixmap)
    state_changed = Signal(str)
    frame_event = Signal(str)
    offset_changed = Signal(QPoint)
    overlay_changed = Signal(object)  # QPixmap or None
    overlay_offset_changed = Signal(QPoint)

    def __init__(
        self,
        character: Character,
        assets: AssetManager,
        settings: AppSettings,
        viewport: PetViewport,
        *,
        rng: random.Random | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._character = character
        self._assets = assets
        self._settings = settings
        self._viewport = viewport
        self._rng = rng or random.Random()

        self.player = AnimationPlayer(character, self)
        self.player.frame_changed.connect(self._on_frame)
        self.player.state_changed.connect(self._on_state)
        self.player.frame_event.connect(self.frame_event.emit)
        self.player.finished.connect(self._on_clip_finished)

        self._movement: WalkMovement | None = None
        self._walk_remaining = 0.0
        self._walk_speed_multiplier = 1.0
        self._facing_left = False
        self._suspended = False
        self._running = False
        self._last_hover_at = float("-inf")
        self._last_notice_at = float("-inf")

        self._activity: IdleActivity | None = None
        self._activity_cooldowns: dict[str, float] = {}
        self._activity_timer = QTimer(self)
        self._activity_timer.setSingleShot(True)
        self._activity_timer.timeout.connect(self._end_activity)

        # One-shot entry clip -> state that should follow it (walk_in, lay, wake).
        self._pending_state: str | None = None

        self._motion_elapsed = QElapsedTimer()
        self._motion_timer = QTimer(self)
        self._motion_timer.setInterval(MOTION_INTERVAL_MS)
        self._motion_timer.timeout.connect(self._on_motion_tick)

        self._behavior_timer = QTimer(self)
        self._behavior_timer.setInterval(BEHAVIOR_INTERVAL_MS)
        self._behavior_timer.timeout.connect(self._behavior_tick)

    # -- lifecycle -----------------------------------------------------

    @property
    def character(self) -> Character:
        return self._character

    @property
    def state(self) -> str | None:
        return self.player.state

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def can_walk(self) -> bool:
        return self._character.supports_walk()

    @property
    def can_sleep(self) -> bool:
        return self._character.animation(PetState.SLEEPING) is not None

    @property
    def canvas_size(self) -> QSize:
        scale = max(0.1, self._settings.pet_scale * self._character.base_scale)
        width, height = self._character.frame_size
        return QSize(max(1, round(width * scale)), max(1, round(height * scale)))

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._suspended = False
        self.player.set_speed_scale(self._settings.animation_speed)
        self.player.start()
        self._behavior_timer.start()

    def stop(self) -> None:
        self._running = False
        self._suspended = True
        self._motion_timer.stop()
        self._behavior_timer.stop()
        self._activity_timer.stop()
        self._movement = None
        self._activity = None
        self._pending_state = None
        self.player.stop()

    def apply_settings(self, settings: AppSettings) -> None:
        self._settings = settings
        self.player.set_speed_scale(settings.animation_speed)
        if not settings.auto_wander and self._movement is not None:
            self.stop_walk()
        elif self._movement is not None:
            self._movement.speed = settings.walk_speed * self._walk_speed_multiplier
        self.refresh_frame()

    def refresh_frame(self) -> None:
        frame = self.player.current_frame
        if frame is not None:
            self._on_frame(frame)

    # -- rendering -----------------------------------------------------

    def current_offset(self) -> QPoint:
        clip = self.player.clip
        offset_x, offset_y = clip.offset if clip is not None else (0, 0)
        anchor_x, anchor_y = self._character.anchor_offset
        scale = self._settings.pet_scale * self._character.base_scale
        return QPoint(round((offset_x + anchor_x) * scale), round((offset_y + anchor_y) * scale))

    def _mirrored(self) -> bool:
        clip = self.player.clip
        return bool(self._facing_left and clip is not None and clip.mirror)

    def current_overlay(self) -> AnimationLayer | None:
        state = self.player.state
        for layer in self._character.layers:
            if layer.shows_in(state):
                return layer
        return None

    def _on_frame(self, frame_path: object) -> None:
        if not isinstance(frame_path, Path):
            return
        mirrored = self._mirrored()
        try:
            pixmap = self._assets.frame_pixmap(
                frame_path,
                self.canvas_size,
                mirrored=mirrored,
                dpr=self._viewport.device_pixel_ratio(),
                pixel_art=self._character.pixel_art,
                crop=self.player.current_frame_rect,
                palette=self._character.palette,
            )
        except AssetError as exc:
            logger.warning("%s", exc)
            return
        self.frame_changed.emit(pixmap)
        self.offset_changed.emit(self.current_offset())

        layer = self.current_overlay()
        if layer is None or layer.clip.frame_count == 0:
            self.overlay_changed.emit(None)
            return
        index = self.player.frame_index % layer.clip.frame_count
        try:
            overlay = self._assets.frame_pixmap(
                layer.clip.frames[index],
                self.canvas_size,
                mirrored=mirrored,
                dpr=self._viewport.device_pixel_ratio(),
                pixel_art=self._character.pixel_art,
                crop=layer.clip.frame_rect_at(index),
                palette=self._character.palette,
            )
        except AssetError as exc:
            logger.warning("%s", exc)
            self.overlay_changed.emit(None)
            return
        offset_x, offset_y = layer.clip.offset
        anchor_x, anchor_y = self._character.anchor_offset
        scale = self._settings.pet_scale * self._character.base_scale
        self.overlay_changed.emit(overlay)
        self.overlay_offset_changed.emit(
            QPoint(round((offset_x + anchor_x) * scale), round((offset_y + anchor_y) * scale))
        )

    def _on_state(self, state: str) -> None:
        self.state_changed.emit(state)
        if self._activity is not None and state != self._activity.animation:
            self._activity_timer.stop()
            self._activity = None
        if state in (PetState.IDLE, PetState.SLEEPING, PetState.REACTING, PetState.SPECIAL) and self._motion_timer.isActive():
            self._motion_timer.stop()
            self._movement = None

    # -- interactions --------------------------------------------------

    def on_click(self) -> None:
        if not self._running or self._suspended:
            return
        self.stop_walk()
        target = self._interaction_target("on_click", (PetState.SPECIAL, PetState.REACTING))
        if target:
            self.player.play(target)

    def on_double_click(self) -> None:
        if not self._running or self._suspended:
            return
        self.stop_walk()
        target = self._interaction_target("on_double_click", (PetState.SPECIAL, PetState.REACTING))
        if target:
            self.player.play(target)

    def on_hover(self) -> None:
        if not self._running or self._suspended:
            return
        now = time.monotonic()
        if now - self._last_hover_at < HOVER_COOLDOWN_SECONDS:
            return
        if self.player.state in (PetState.WALKING, PetState.SLEEPING):
            return
        target = self._interaction_target("on_hover", (PetState.REACTING,))
        if target:
            self._last_hover_at = now
            self.player.play(target)

    def on_drag_started(self) -> None:
        self._suspended = True
        self._walk_remaining = 0.0
        self._motion_timer.stop()
        self._movement = None
        self._activity_timer.stop()
        self._activity = None
        self._pending_state = None
        self.player.play(PetState.IDLE, force=True)

    def on_drag_finished(self) -> None:
        self._suspended = False
        self.player.play(PetState.IDLE, force=True)
        self._behavior_timer.start(BEHAVIOR_INTERVAL_MS)

    def toggle_sleep(self) -> None:
        if not self._running:
            return
        if self.player.state == PetState.SLEEPING:
            self.wake_up()
            return
        self.stop_walk()
        self._begin_sleep()

    def wake_up(self) -> None:
        if not self._running:
            return
        if self.player.state == PetState.SLEEPING and self._character.animation("wake"):
            self._transition_to(PetState.IDLE, "wake", force=True)
            return
        self.player.play(PetState.IDLE, force=True)

    # -- walking -------------------------------------------------------

    def _directional_clip(self, direction: int) -> str | None:
        name = "walk_left" if direction < 0 else "walk_right"
        return name if self._character.animation(name) is not None else None

    def start_walk(self, duration: float | None = None, *, force: bool = False) -> bool:
        if not self._running or self._suspended or not self.can_walk:
            return False
        if self.player.is_playing_one_shot:
            return False

        screen = self._viewport.available_screen()
        size = self._viewport.viewport_size()
        position = self._viewport.viewport_position()
        direction = self._rng.choice((-1, 1))
        min_x = screen.left()
        max_x = max(min_x, screen.right() - size.width() + 1)

        walk_clip = self._directional_clip(direction) or PetState.WALKING
        speed_multiplier = 1.0
        variant = self._character.behavior.walk_variant
        if (
            variant is not None
            and walk_clip == PetState.WALKING
            and self._rng.random() < variant.chance
            and self._character.animation(variant.animation) is not None
        ):
            walk_clip = variant.animation
            speed_multiplier = variant.speed

        self._facing_left = direction < 0
        self._walk_speed_multiplier = speed_multiplier
        self._movement = WalkMovement(
            x=float(position.x()),
            y=position.y(),
            direction=direction,
            speed=self._settings.walk_speed * speed_multiplier,
            min_x=min_x,
            max_x=max_x,
        )
        if not self._transition_to(walk_clip, "walk_in", force=force):
            self._movement = None
            self._walk_speed_multiplier = 1.0
            return False

        self._walk_remaining = duration if duration is not None else self._rng.uniform(2.5, 6.0)
        self._motion_elapsed.restart()
        self._motion_timer.start()
        return True

    def stop_walk(self) -> None:
        had_movement = self._movement is not None
        self._motion_timer.stop()
        self._movement = None
        self._walk_speed_multiplier = 1.0
        # A walk interrupted while its walk_in entry clip is still playing must
        # not chain into the walk later.  Pending transitions here are always
        # walk targets, so clearing is safe.
        self._pending_state = None
        if had_movement and self._running:
            self.player.play(PetState.IDLE, force=True)

    def advance_walk(self, dt: float) -> None:
        """Advance the walk by ``dt`` seconds. Public so tests can drive it."""
        movement = self._movement
        if movement is None:
            return

        previous_direction = movement.direction
        movement.advance(dt)
        self._walk_remaining -= dt

        if movement.direction != previous_direction:
            self._facing_left = movement.direction < 0
            directional = self._directional_clip(movement.direction)
            if directional is not None and self.player.state != directional:
                self.player.play(directional, force=True)
            else:
                self.refresh_frame()

        self._viewport.place_pet(QPoint(*movement.position))

        if self._walk_remaining <= 0:
            self.stop_walk()

    def _on_motion_tick(self) -> None:
        dt = self._motion_elapsed.restart() / 1000.0
        self.advance_walk(min(max(dt, 0.0), MAX_FRAME_DELTA_SECONDS))

    # -- data-driven behavior -----------------------------------------

    def _begin_sleep(self) -> None:
        if not self.can_sleep:
            return
        pre_sleep = self._character.behavior.pre_sleep
        self._transition_to(PetState.SLEEPING, pre_sleep, force=True)

    def _transition_to(self, target: str, entry: str | None, *, force: bool = False) -> bool:
        """Play an optional one-shot entry clip, then ``target`` when it ends."""
        if entry:
            clip = self._character.animation(entry)
            if clip is not None and not clip.loop:
                if self.player.play(entry, force=True):
                    self._pending_state = target
                    return True
        return self.player.play(target, force=force)

    def _on_clip_finished(self, name: str) -> None:
        if self._pending_state is not None:
            target = self._pending_state
            self._pending_state = None
            self.player.play(target, force=True)
            return

        activity = self._activity
        if activity is not None and name == activity.animation:
            self._activity_timer.stop()
            self._activity = None
            self.player.play(self._character.default_animation, force=True)

    def _maybe_start_activity(self) -> bool:
        profile = self._character.behavior
        if not profile.idle_activities or self._rng.random() >= profile.idle_activity_chance:
            return False

        now = time.monotonic()
        eligible = [
            activity
            for activity in profile.idle_activities
            if self._activity_cooldowns.get(activity.animation, 0.0) <= now
            and self._character.animation(activity.animation) is not None
        ]
        if not eligible:
            return False

        total = sum(activity.weight for activity in eligible)
        roll = self._rng.random() * total
        chosen = eligible[-1]
        for activity in eligible:
            roll -= activity.weight
            if roll <= 0:
                chosen = activity
                break

        if not self.player.play(chosen.animation):
            return False

        self._activity = chosen
        self._activity_cooldowns[chosen.animation] = now + chosen.cooldown_ms / 1000.0
        self._activity_timer.start(chosen.duration_ms)
        return True

    def _end_activity(self) -> None:
        activity = self._activity
        self._activity = None
        if activity is not None and self._running and self.player.state == activity.animation:
            self.player.play(self._character.default_animation, force=True)

    def _maybe_notice_cursor(self) -> bool:
        if not self._character.behavior.notice_cursor:
            return False
        getter = getattr(self._viewport, "cursor_position", None)
        if not callable(getter):
            return False
        cursor = getter()
        if cursor is None:
            return False

        now = time.monotonic()
        if now - self._last_notice_at < NOTICE_COOLDOWN_SECONDS:
            return False

        position = self._viewport.viewport_position()
        size = self._viewport.viewport_size()
        center_x = position.x() + size.width() // 2
        center_y = position.y() + size.height() // 2
        dx = cursor.x() - center_x
        dy = cursor.y() - center_y
        if abs(dx) > NOTICE_RADIUS_X or abs(dy) > NOTICE_RADIUS_Y:
            return False

        self._last_notice_at = now
        if abs(dx) > 4:
            self._facing_left = dx < 0
            self.refresh_frame()

        if abs(dx) < 140 and self._rng.random() < 0.35:
            target = self._interaction_target("on_hover", (PetState.REACTING,))
            if target:
                self.player.play(target)
        return True

    def _behavior_tick(self) -> None:
        if not self._running or self._suspended:
            return
        state = self.player.state
        roll = self._rng.random()

        if state == PetState.SLEEPING:
            if roll < 0.3:
                self.wake_up()
            return

        if state != PetState.IDLE or not self._settings.auto_wander:
            return

        if self._maybe_notice_cursor():
            return
        if self._maybe_start_activity():
            return

        if self.can_walk and roll < 0.45:
            self.start_walk()
        elif self.can_sleep and roll > 0.9:
            self._begin_sleep()

    def _interaction_target(self, event: str, fallbacks: tuple[PetState, ...]) -> str | None:
        candidates: list[str] = []
        configured = self._character.interaction_animation(event)
        if configured:
            candidates.append(configured)
        candidates.extend(str(state) for state in fallbacks)
        for candidate in candidates:
            if self._character.animation(candidate):
                return candidate
        return None
