"""Animation clip and layer models shared by the loader and the animation player.

A clip is deliberately plain data: an ordered list of frames plus playback
rules.  Frames can be individual PNG files or cells cut from one sprite sheet,
described by ``frame_rects``.  Optional per-frame events and hold times let a
pack attach sounds or effects to exact poses without changing the runtime.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

# (left, top, width, height) in source pixels.
FrameRect = tuple[int, int, int, int]


@dataclass(frozen=True, slots=True)
class AnimationClip:
    """One named animation: an ordered list of frames plus playback rules.

    ``priority`` decides which animations may interrupt each other.  Higher
    numbers win, so a one-shot "special" move (60) cannot be cut off by idle
    breathing (0), while a low-priority idle can never interrupt a special.
    """

    name: str
    frames: tuple[Path, ...]
    fps: float
    loop: bool
    priority: int
    # Optional per-frame hold times in seconds.  When omitted, every frame uses
    # 1/fps, which keeps older packs and hand-written clips fully compatible.
    frame_durations: tuple[float, ...] | None = None
    # Optional source rectangles, one per frame, for clips cut from a sheet.
    # ``None`` means the whole image is the frame.
    frame_rects: tuple[FrameRect | None, ...] | None = None
    # Optional 1-based frame index -> event name (for example "footstep").
    frame_events: Mapping[int, str] | None = None
    # Source-pixel offset applied when painting this clip.
    offset: tuple[int, int] = (0, 0)
    # Whether the renderer may mirror this clip when the companion faces left.
    mirror: bool = True

    @property
    def frame_count(self) -> int:
        return len(self.frames)

    @property
    def frame_duration(self) -> float:
        """The default hold time for a frame, in seconds."""
        return 1.0 / self.fps if self.fps > 0 else 0.1

    def frame_duration_at(self, index: int) -> float:
        """Seconds the frame at ``index`` stays on screen."""
        if self.frame_durations is not None and 0 <= index < len(self.frame_durations):
            return max(0.001, float(self.frame_durations[index]))
        return self.frame_duration

    def frame_rect_at(self, index: int) -> FrameRect | None:
        """Source rectangle for the frame at ``index``, or ``None`` for a full image."""
        if self.frame_rects is not None and 0 <= index < len(self.frame_rects):
            return self.frame_rects[index]
        return None

    def event_at(self, index: int) -> str | None:
        """Event name attached to the 1-based frame number ``index + 1``."""
        if not self.frame_events:
            return None
        return self.frame_events.get(index + 1)

    @property
    def duration(self) -> float:
        """Total length of one pass through the clip, in seconds."""
        return sum(self.frame_duration_at(index) for index in range(self.frame_count))


@dataclass(frozen=True, slots=True)
class AnimationLayer:
    """An optional overlay drawn on top of the base animation.

    Layers are indexed by the base clip's frame number (wrapping when the layer
    is shorter), so an expression or accessory stays in sync without its own
    timer.  ``states`` limits the layer to named states; empty means every state.
    """

    name: str
    clip: AnimationClip
    states: tuple[str, ...] = ()

    def shows_in(self, state: str | None) -> bool:
        if state is None:
            return False
        return not self.states or state in self.states
