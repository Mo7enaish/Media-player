"""Shared m:ss / h:mm:ss time format (UI timeline and controller OSD text)."""
from __future__ import annotations


def format_time(s: float | None, hours: bool | None = None) -> str:
    """'42:10' or '1:48:32'. `hours` forces h:mm:ss when True."""
    if s is None or s < 0:
        s = 0
    s = int(s)
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h or hours:
        return f"{h}:{m:02d}:{sec:02d}"
    return f"{m}:{sec:02d}"
