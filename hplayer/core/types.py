"""Shared plain types. Owned by Opus/lead; do not change without asking."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True)
class Track:
    id: int
    lang: str | None = None      # ISO code, e.g. "ara"
    title: str | None = None
    codec: str | None = None
    channels: str | None = None  # e.g. "5.1"
    default: bool = False
    forced: bool = False


@dataclass(frozen=True)
class FileKey:
    """File identity = full path + size + mtime (design §2 Resume)."""
    path: str
    size: int
    mtime: float


class PlayState(Enum):
    IDLE = "idle"
    LOADING = "loading"
    PLAYING = "playing"
    PAUSED = "paused"
    ENDED = "ended"


@dataclass(frozen=True)
class PlayerState:
    state: PlayState = PlayState.IDLE
    position: float = 0.0
    duration: float | None = None
    speed: float = 1.0
    volume: int = 100
    muted: bool = False
    hw_active: bool = True
    path: str | None = None
