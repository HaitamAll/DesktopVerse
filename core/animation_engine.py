"""Frame timing and the animation state machine.

The player answers one question: "which frame should be visible right now?".
It does not know about windows, screens or mouse input, which keeps it easy to
test and reuse (a character creator preview can drive the same player).

Rules:
- A clip plays at its own FPS, optionally scaled by the user's animation speed.
- A clip can also provide per-frame hold times; the timer is then rescheduled
  for each frame instead of repeating one interval.
- Looping clips wrap to frame zero.
- One-shot clips emit ``finished`` and automatically return to the character's
  default animation, so the pet always settles back into idle.
- A playing one-shot cannot be interrupted by an equal or lower priority clip.
- Requesting a missing animation falls back to the default clip.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Qt, Signal

from models.animation import AnimationClip
from models.character import Character

logger = logging.getLogger(__name__)

MIN_FRAME_INTERVAL_MS = 16


class AnimationPlayer(QObject):
    frame_changed = Signal(object)  # Path
    state_changed = Signal(str)
    finished = Signal(str)
    frame_event = Signal(str)  # Named event attached to the frame just shown

    def __init__(self, character: Character, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._character = character
        self._clip: AnimationClip | None = None
        self._frame_index = 0
        self._speed_scale = 1.0
        self._paused = False
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.CoarseTimer)
        self._timer.timeout.connect(self.advance)

    @property
    def character(self) -> Character:
        return self._character

    @property
    def clip(self) -> AnimationClip | None:
        return self._clip

    @property
    def state(self) -> str | None:
        return self._clip.name if self._clip else None

    @property
    def current_frame(self) -> Path | None:
        if self._clip is None:
            return None
        return self._clip.frames[self._frame_index]

    @property
    def frame_index(self) -> int:
        return self._frame_index

    @property
    def current_frame_rect(self) -> tuple[int, int, int, int] | None:
        if self._clip is None:
            return None
        return self._clip.frame_rect_at(self._frame_index)

    @property
    def is_playing_one_shot(self) -> bool:
        return self._clip is not None and not self._clip.loop

    def start(self) -> bool:
        return self.play(self._character.default_animation, force=True)

    def play(self, state: str, *, force: bool = False, restart: bool = False) -> bool:
        clip = self._character.animation(state)
        if clip is None:
            clip = self._character.animation(self._character.default_animation)
        if clip is None:
            logger.warning("Character '%s' has no playable animations.", self._character.id)
            return False

        current = self._clip
        if current is not None and not force:
            if current.name == clip.name and not restart:
                return False
            if current.name != clip.name:
                if not current.loop and clip.priority <= current.priority:
                    return False
                if current.loop and clip.priority < current.priority:
                    return False

        if self._clip is not None and self._clip.name != clip.name:
            logger.debug("Animation %s -> %s", self._clip.name, clip.name)

        self._clip = clip
        self._frame_index = 0
        self._paused = False
        self.state_changed.emit(clip.name)
        self._emit_frame()
        self._restart_timer()
        return True

    def stop(self) -> None:
        self._timer.stop()
        self._clip = None
        self._paused = False

    @property
    def is_paused(self) -> bool:
        return self._paused

    def pause(self) -> None:
        self._paused = True
        self._timer.stop()

    def resume(self) -> None:
        if not self._paused:
            return
        self._paused = False
        self._restart_timer()

    def set_speed_scale(self, scale: float) -> None:
        scale = min(max(float(scale), 0.25), 3.0)
        if abs(scale - self._speed_scale) < 1e-6:
            return
        self._speed_scale = scale
        self._restart_timer()

    def advance(self) -> None:
        """Show the next frame; called by the timer (and directly in tests)."""
        clip = self._clip
        if clip is None:
            self._timer.stop()
            return

        self._frame_index += 1
        if self._frame_index >= clip.frame_count:
            if clip.loop:
                self._frame_index = 0
            else:
                self._frame_index = clip.frame_count - 1
                clip_name = clip.name
                self.finished.emit(clip_name)
                # A listener (a transition, an activity or the inspector) may
                # already have chosen the next clip.  Only fall back to idle when
                # nobody reacted, otherwise the fallback would overwrite it.
                if self._clip is clip:
                    self.play(self._character.default_animation, force=True)
                return

        self._emit_frame()
        self._restart_timer()

    def _emit_frame(self) -> None:
        if self._clip is None:
            return
        self.frame_changed.emit(self._clip.frames[self._frame_index])
        event = self._clip.event_at(self._frame_index)
        if event:
            self.frame_event.emit(event)

    def _restart_timer(self) -> None:
        if self._clip is None or self._paused:
            self._timer.stop()
            return
        duration = self._clip.frame_duration_at(self._frame_index)
        interval = max(MIN_FRAME_INTERVAL_MS, round(duration * 1000.0 / self._speed_scale))
        self._timer.start(interval)
