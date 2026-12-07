"""Validated character model.

A ``Character`` is what the app works with after a character pack has been read
and checked.  It contains no Qt objects, so the same model can later be used by
a pack editor, a marketplace validator or a headless test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping

from models.animation import AnimationClip, AnimationLayer
from models.behavior import BehaviorProfile


@dataclass(frozen=True, slots=True)
class Character:
    id: str
    name: str
    universe: str
    description: str
    author: str
    version: str
    directory: Path
    preview: Path | None
    default_animation: str
    animations: Mapping[str, AnimationClip]
    interactions: Mapping[str, str]
    base_scale: float
    # Use nearest-neighbor scaling so low-resolution pixel art stays crisp.
    pixel_art: bool
    # Largest frame size in source pixels; the window canvas is derived from it.
    frame_size: tuple[int, int]
    # Optional data-only personality rules (idle activities, run, pre-sleep).
    behavior: BehaviorProfile = field(default_factory=BehaviorProfile)
    # Optional exact color replacements for a palette variant (source -> target).
    palette: Mapping[str, str] | None = None
    # Set on generated variants, pointing at the base character id.
    variant_of: str | None = None
    # Optional overlay clips (expressions, accessories) drawn over the base.
    layers: tuple[AnimationLayer, ...] = ()
    # Draw a soft ground shadow under the companion.
    shadow: bool = False
    # Character-wide source-pixel offset added to every clip offset.
    anchor_offset: tuple[int, int] = (0, 0)
    # Clips the runtime can never reach; reported by the loader as a lint result.
    unreachable: tuple[str, ...] = ()

    def animation(self, name: str | None) -> AnimationClip | None:
        if not name:
            return None
        return self.animations.get(name)

    @property
    def default_clip(self) -> AnimationClip:
        return self.animations[self.default_animation]

    @property
    def available_animations(self) -> tuple[str, ...]:
        return tuple(self.animations)

    def interaction_animation(self, event: str) -> str | None:
        """Return the configured animation for an interaction, if it still exists."""
        target = self.interactions.get(event)
        if target and target in self.animations:
            return target
        return None

    def supports_walk(self) -> bool:
        return any(name in self.animations for name in ("walk", "walk_left", "walk_right"))
