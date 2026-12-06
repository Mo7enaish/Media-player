"""Pure resume rules (design §2 Resume). No I/O."""
from __future__ import annotations

from dataclasses import dataclass

from .types import FileKey

MIN_SAVE_S = 30.0
FINISHED_RATIO = 0.95


@dataclass(frozen=True)
class SaveDecision:
    save: bool          # write a position at all?
    position: float     # position to store (0.0 when finished)
    finished: bool


def decide(position: float, duration: float | None) -> SaveDecision:
    """Unknown/zero duration or position < 30 s -> save nothing;
    > 95 % -> finished (stored position 0, restart from the beginning)."""
    if not duration or duration <= 0:
        return SaveDecision(False, 0.0, False)
    if position / duration > FINISHED_RATIO:
        return SaveDecision(True, 0.0, True)
    if position < MIN_SAVE_S:
        return SaveDecision(False, 0.0, False)
    return SaveDecision(True, float(position), False)


def saved_position(current: FileKey | None, position: float, saved: FileKey | None,
                   finished: bool = False) -> float | None:
    """Position to offer for resuming `current`, or None.
    A different path/size/mtime means a different file: old position is discarded."""
    if current is None or saved is None or current != saved or finished:
        return None
    return position if position > 0 else None
