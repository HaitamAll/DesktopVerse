"""Companion state names and the pure walking movement model."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class PetState(StrEnum):
    """States the behavior engine understands.

    The values are also the animation keys a character pack should provide.
    A pack may omit any of them; the player and the engine fall back to the
    character's default animation instead of assuming every clip exists.
    """

    IDLE = "idle"
    WALKING = "walk"
    SLEEPING = "sleep"
    REACTING = "react"
    SPECIAL = "special"


@dataclass(slots=True)
class WalkMovement:
    """Horizontal walking constrained to the screen.

    Kept deliberately free of Qt: the window is moved by the engine using the
    ``position`` this object reports.  That makes boundary behavior easy to
    unit-test without opening a window.
    """

    x: float
    y: int
    direction: int
    speed: float
    min_x: int
    max_x: int

    def __post_init__(self) -> None:
        self.direction = 1 if self.direction >= 0 else -1
        self.max_x = max(self.min_x, self.max_x)
        self.x = min(max(self.x, float(self.min_x)), float(self.max_x))

    def advance(self, dt: float) -> None:
        """Move for ``dt`` seconds, bouncing off the screen edges."""
        if dt <= 0 or self.speed <= 0:
            return

        self.x += self.direction * self.speed * dt
        if self.x <= self.min_x:
            self.x = float(self.min_x)
            self.direction = 1
        elif self.x >= self.max_x:
            self.x = float(self.max_x)
            self.direction = -1

    @property
    def position(self) -> tuple[int, int]:
        return (round(self.x), self.y)
