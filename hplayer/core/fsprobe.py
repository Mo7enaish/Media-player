"""Filesystem probes that run on a worker thread (QA #19): stat / scan only, never SQLite, never Qt.

Each function may block on a slow or offline drive; callers run them through hplayer.engine.fsjobs.FsJobs.
`Ident` carries what the Qt thread needs afterwards without touching the disk again: the resume identity
(size, mtime) and the store key of the path (norm_key does a realpath, also disk work).
"""
from __future__ import annotations

import os
import stat as _stat
from dataclasses import dataclass, field

from .pathkey import norm_key
from .playlist import Playlist, scan_folder


@dataclass(frozen=True)
class Ident:
    size: int
    mtime: float
    nk: str


@dataclass(frozen=True)
class FileProbe:
    """state: 'ok' | 'missing' | 'unavailable' (the probe timed out) | 'pending' (no answer yet)."""
    state: str
    ident: Ident | None = None


@dataclass
class FolderProbe:
    state: str
    playlist: Playlist | None = None
    idents: dict[str, Ident] = field(default_factory=dict)       # item path -> identity (items that could be stat'ed)


def stat_ident(path: str) -> Ident | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return Ident(st.st_size, st.st_mtime, norm_key(path))


def probe_file(path: str) -> FileProbe:
    try:
        st = os.stat(path)
    except OSError:
        return FileProbe("missing")
    if not _stat.S_ISREG(st.st_mode):
        return FileProbe("missing")
    return FileProbe("ok", Ident(st.st_size, st.st_mtime, norm_key(path)))


def idents_of(items) -> dict[str, Ident]:
    out: dict[str, Ident] = {}
    for it in items:
        i = stat_ident(it.path)
        if i is not None:
            out[it.path] = i
    return out


def probe_folder(folder: str, scan=None) -> FolderProbe:
    """isdir + scan + stat of every item (`scan` replaceable: the controller passes its own reference)."""
    if not os.path.isdir(folder):
        return FolderProbe("missing")
    pl = (scan or scan_folder)(folder)
    return FolderProbe("ok", pl, idents_of(pl.items))
