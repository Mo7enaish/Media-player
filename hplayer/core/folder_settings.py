"""Per-folder settings: which folder applies to a file, and matching a remembered track preference. No Qt."""
from __future__ import annotations

import os

from .store import FolderSettings, Store, TrackPref
from .tracks import language_name
from .types import Track

MAX_DEPTH = 32     # ancestors examined per lookup (including the drive root)


def norm_folder(path: str) -> str:
    return os.path.normpath(os.path.abspath(path))


def ancestors(path: str, max_depth: int = MAX_DEPTH) -> list[str]:
    """Parent folders of `path`, nearest first, ending at the drive root."""
    out: list[str] = []
    cur = norm_folder(path)
    while len(out) < max_depth:
        parent = os.path.dirname(cur)
        if not parent or parent == cur:
            break
        out.append(parent)
        cur = parent
    return out


def nearest(store: Store, file_path: str) -> FolderSettings | None:
    """Saved settings of the nearest ancestor folder of `file_path` that has any."""
    for d in ancestors(file_path):
        fs = store.get_folder_settings(d)
        if fs is not None:
            return fs
    return None


def _lang_key(code: str | None) -> str | None:
    if not code:
        return None
    name = language_name(code)
    return name.lower() if name else None      # "und" -> None; "ara" / "ar" -> "arabic"


def _title_key(t: str | None) -> str | None:
    t = (t or "").strip().casefold()
    return t or None


def pref_from_track(t: Track) -> TrackPref | None:
    """Remember language (+ title). A track with neither language nor title cannot be remembered."""
    lang = (t.lang or "").strip().lower() or None
    title = (t.title or "").strip() or None
    if lang is None and title is None:
        return None
    return TrackPref(lang, title)


def match_pref(tracks: list[Track], pref: TrackPref | None, *, subs: bool = False) -> int | None:
    """Track id in `tracks` that matches `pref`: same language; with a title in the pref the same title wins,
    otherwise any track of that language. Ties: default first, then not forced (subs: forced last)."""
    if pref is None or pref.off:
        return None
    lk = _lang_key(pref.lang)
    cand = [t for t in tracks if _lang_key(t.lang) == lk and (lk is not None or _title_key(t.title))]
    if lk is None:
        cand = [t for t in cand if _title_key(t.title) == _title_key(pref.title)]
    if not cand:
        return None
    pt = _title_key(pref.title)
    if pt:
        same = [t for t in cand if _title_key(t.title) == pt]
        cand = same or cand
    cand.sort(key=lambda t: (not t.default, t.forced))      # sort is stable: file order breaks ties
    return cand[0].id
