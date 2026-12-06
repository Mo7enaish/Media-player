"""Subtitle delay and size: stepping, clamping and text (design 8.8, UI spec 12.2-12.4). Pure, no Qt.

Delay is an integer number of milliseconds (no float drift): +/-0.1 s per step, +/-1.0 s coarse, -300 s .. +300 s.
Positive = subtitles appear LATER (mpv `sub-delay`). Size is an integer percent: 50 .. 300, step 10, default 100
(applied to mpv as `sub-scale = pct / 100`).
"""
from __future__ import annotations

MINUS = "−"

DELAY_STEP_MS = 100
DELAY_COARSE_MS = 1000
DELAY_MIN_MS = -300_000
DELAY_MAX_MS = 300_000
SCALE_STEP = 10
SCALE_MIN = 50
SCALE_MAX = 300
SCALE_DEFAULT = 100


def clamp_delay(ms: int) -> int:
    return max(DELAY_MIN_MS, min(DELAY_MAX_MS, int(ms)))


def clamp_scale(pct: int) -> int:
    return max(SCALE_MIN, min(SCALE_MAX, int(pct)))


def step_delay(ms: int, direction: int, coarse: bool = False) -> int:
    """One step later (direction > 0) or earlier (< 0); clamped, never wraps."""
    if direction == 0:
        return clamp_delay(ms)
    step = DELAY_COARSE_MS if coarse else DELAY_STEP_MS
    return clamp_delay(int(ms) + (step if direction > 0 else -step))


def step_scale(pct: int, direction: int) -> int:
    if direction == 0:
        return clamp_scale(pct)
    return clamp_scale(int(pct) + (SCALE_STEP if direction > 0 else -SCALE_STEP))


def at_delay_limit(ms: int, direction: int) -> bool:
    return (direction > 0 and ms >= DELAY_MAX_MS) or (direction < 0 and ms <= DELAY_MIN_MS)


def at_scale_limit(pct: int, direction: int) -> bool:
    return (direction > 0 and pct >= SCALE_MAX) or (direction < 0 and pct <= SCALE_MIN)


def format_delay(ms: int) -> str:
    """'+0.3 s', '0.0 s', '−1.5 s' (U+2212 as in the other OSD texts)."""
    ms = int(ms)
    tenths = abs(ms) // 100 if abs(ms) % 100 == 0 else round(abs(ms) / 100)
    sign = "+" if ms > 0 else (MINUS if ms < 0 else "")
    if tenths == 0:
        sign = ""
    return f"{sign}{tenths // 10}.{tenths % 10} s"


def format_scale(pct: int) -> str:
    return f"{int(pct)} %"


def is_default(delay_ms: int, scale_pct: int) -> bool:
    return int(delay_ms) == 0 and int(scale_pct) == SCALE_DEFAULT


def summary(delay_ms: int, scale_pct: int) -> str:
    """'+0.3 s · 110 %' (the Adjust row of the subtitle menu)."""
    return f"{format_delay(delay_ms)} · {format_scale(scale_pct)}"


def mpv_delay(ms: int) -> float:
    return int(ms) / 1000.0


def mpv_scale(pct: int) -> float:
    return int(pct) / 100.0
