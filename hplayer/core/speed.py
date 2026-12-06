"""Playback speed steps (design §2 Playback)."""
from __future__ import annotations

STEPS: tuple[float, ...] = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0)
NORMAL = 1.0


def up(current: float) -> float:
    """Next step above `current`; stays at the maximum."""
    for s in STEPS:
        if s > current + 1e-9:
            return s
    return STEPS[-1]


def down(current: float) -> float:
    """Next step below `current`; stays at the minimum."""
    for s in reversed(STEPS):
        if s < current - 1e-9:
            return s
    return STEPS[0]


def reset() -> float:
    return NORMAL


HOLD_SPEED = 2.0       # temporary fast-forward while Space / the left mouse button is held
