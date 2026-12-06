"""Start-screen thumbnails, pure parts: which frame to show, cache key / file names, cache eviction."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass

THUMB_W, THUMB_H = 640, 360          # 2x of the card thumbnail, 16:9
THUMB_QUALITY = 85
BUCKET_S = 10.0                      # resume positions are rounded to 10 s buckets for the cache key
CACHE_MAX = 300
DEFAULT_T = 5.0                      # duration unknown, no resume position


def thumb_time(position: float, duration: float | None) -> float:
    """Seconds to grab: where the user stopped, else ~10 % of the duration (5 s if unknown)."""
    dur = duration if duration and duration > 0 else None
    if position and position > 0:
        t = position
    elif dur:
        t = 0.10 * dur
    else:
        t = DEFAULT_T
    if dur:
        t = min(t, max(0.0, dur - 1.0))
    return max(0.0, float(t))


def time_bucket(t: float) -> int:
    return int(round(t / BUCKET_S))


@dataclass(frozen=True)
class ThumbRequest:
    path: str
    size: int
    mtime: float
    t: float                          # seconds to grab

    @property
    def file_id(self) -> str:         # same for every thumb of one file (used to clean up older ones)
        return hashlib.sha1(self.path.encode("utf-8", "surrogatepass")).hexdigest()[:12]

    @property
    def key(self) -> str:             # (path, size, mtime, rounded time)
        raw = f"{self.path}|{self.size}|{self.mtime!r}|{time_bucket(self.t)}|{THUMB_W}x{THUMB_H}"
        return hashlib.sha1(raw.encode("utf-8", "surrogatepass")).hexdigest()[:20]

    @property
    def filename(self) -> str:
        return f"{self.file_id}_{self.key}.jpg"


def stale_for_file(names: list[str], req: ThumbRequest) -> list[str]:
    """Cache files of the same video that are not the requested thumb."""
    return [n for n in names if n.startswith(req.file_id + "_") and n != req.filename]


def evict(files: list[tuple[str, float]], cap: int = CACHE_MAX) -> list[str]:
    """files = (name, mtime). Names to delete so that at most `cap` remain (oldest go first)."""
    if len(files) <= cap:
        return []
    old = sorted(files, key=lambda f: (f[1], f[0]))
    return [n for n, _m in old[:len(files) - cap]]
