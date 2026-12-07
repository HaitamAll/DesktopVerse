"""Declarative behavior rules for a character pack.

The engine understands five abstract states.  A pack can make those states
richer without code by describing which extra clips it already ships: a cat may
sit or groom while idle, break into a run on some walks, and lie down before it
sleeps.  Every rule is optional and every animation reference is validated by
the loader, so older packs keep working unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class IdleActivity:
    """One clip the companion may play instead of plain idle."""

    animation: str
    weight: float = 1.0
    duration_ms: int = 4_000
    cooldown_ms: int = 0


@dataclass(frozen=True, slots=True)
class WalkVariant:
    """An alternate walk clip (for example a run) and its speed multiplier."""

    animation: str
    chance: float = 0.3
    speed: float = 1.5


@dataclass(frozen=True, slots=True)
class BehaviorProfile:
    """Optional personality rules attached to a character pack."""

    idle_activities: tuple[IdleActivity, ...] = ()
    idle_activity_chance: float = 0.0
    walk_variant: WalkVariant | None = None
    pre_sleep: str | None = None
    notice_cursor: bool = False
