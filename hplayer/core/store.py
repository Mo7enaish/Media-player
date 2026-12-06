"""SQLite store in %APPDATA%\\7enaish\\ : resume entries, recent list, settings."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path

from .types import FileKey

SUB_OFF = -1          # sub_id value meaning "subtitles Off" (None = no choice stored)
RECENT_MAX = 10


@dataclass(frozen=True)
class ResumeEntry:
    key: FileKey
    position: float = 0.0
    duration: float | None = None
    finished: bool = False
    audio_id: int | None = None
    sub_id: int | None = None          # SUB_OFF = Off, None = not chosen
    needs_software: bool = False
    last_watched: float = 0.0


@dataclass(frozen=True)
class PlaylistEntry:
    """One folder playlist (independent of the per-file recent list)."""
    folder: str
    last_path: str | None = None       # last played file
    last_watched: float = 0.0
    total: int = 0                     # video files in the folder tree
    finished: int = 0                  # of those, marked finished


@dataclass(frozen=True)
class TrackPref:
    """A remembered audio/subtitle choice: language (+ optional title), or subtitles Off."""
    lang: str | None = None
    title: str | None = None
    off: bool = False


@dataclass(frozen=True)
class FolderSettings:
    """What a course folder remembers. None = nothing saved for that part."""
    folder: str
    speed: float | None = None
    audio: TrackPref | None = None
    sub: TrackPref | None = None
    updated: float = 0.0
    sub_delay_ms: int | None = None    # external-subtitles step: remembered subtitle delay (None = nothing saved)
    sub_scale: int | None = None       # remembered subtitle size in percent

    @property
    def is_empty(self) -> bool:
        return (self.speed is None and self.audio is None and self.sub is None
                and self.sub_delay_ms is None and self.sub_scale is None)


@dataclass(frozen=True)
class FileSubs:
    """Per-video external subtitle memory (table file_subs)."""
    choice_path: str | None = None     # selected external file (absolute), None = none
    choice_enc: str | None = None      # encoding override of that file
    added: tuple[str, ...] = ()        # manually added / dropped files
    hidden: tuple[str, ...] = ()       # detected sidecars hidden with the x button
    delay_ms: int | None = None        # own subtitle delay (None = inherit)

    @property
    def is_empty(self) -> bool:
        return (self.choice_path is None and self.choice_enc is None and not self.added and not self.hidden
                and self.delay_ms is None)


def _pref_dump(p: TrackPref | None) -> str | None:
    if p is None:
        return None
    return json.dumps({"lang": p.lang, "title": p.title, "off": p.off}, ensure_ascii=False)


def _pref_load(s: str | None) -> TrackPref | None:
    if not s:
        return None
    try:
        d = json.loads(s)
        return TrackPref(d.get("lang"), d.get("title"), bool(d.get("off")))
    except (ValueError, AttributeError):
        return None


def _list_load(s: str | None) -> tuple[str, ...]:
    try:
        v = json.loads(s) if s else []
        return tuple(str(x) for x in v) if isinstance(v, list) else ()
    except ValueError:
        return ()


def _prefix(folder: str) -> str:
    return folder.rstrip("\\/") + os.sep


def default_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "7enaish" / "7enaish.db"


_SCHEMA = """
CREATE TABLE IF NOT EXISTS files(
  path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL,
  position REAL NOT NULL DEFAULT 0, duration REAL, finished INTEGER NOT NULL DEFAULT 0,
  audio_id INTEGER, sub_id INTEGER, needs_software INTEGER NOT NULL DEFAULT 0,
  last_watched REAL NOT NULL DEFAULT 0, in_recent INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS playlists(
  folder TEXT PRIMARY KEY COLLATE NOCASE, last_path TEXT, last_watched REAL NOT NULL DEFAULT 0,
  total INTEGER NOT NULL DEFAULT 0, finished INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS folder_settings(
  folder TEXT PRIMARY KEY COLLATE NOCASE, speed REAL, audio_pref TEXT, sub_pref TEXT,
  updated REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS file_subs(
  path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL,
  choice_path TEXT, choice_enc TEXT, added TEXT, hidden TEXT, delay_ms INTEGER);
"""
_FOLDER_ADD_COLS = (("sub_delay_ms", "INTEGER"), ("sub_scale", "INTEGER"))
_PL_COLS = "folder, last_path, last_watched, total, finished"
_COLS = ("path, size, mtime, position, duration, finished, audio_id, sub_id, "
         "needs_software, last_watched")


def _entry(r: tuple) -> ResumeEntry:
    return ResumeEntry(FileKey(r[0], r[1], r[2]), r[3], r[4], bool(r[5]), r[6], r[7],
                       bool(r[8]), r[9])


class Store:
    def __init__(self, path: str | Path | None = None) -> None:
        if path is None:
            path = default_path()
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path))
        self._db.executescript(_SCHEMA)
        self._migrate()
        self._db.commit()

    def _migrate(self) -> None:
        """CREATE TABLE IF NOT EXISTS never adds columns: add the ones an older database lacks (idempotent)."""
        have = {r[1] for r in self._db.execute("PRAGMA table_info(folder_settings)")}
        for name, typ in _FOLDER_ADD_COLS:
            if name not in have:
                self._db.execute(f"ALTER TABLE folder_settings ADD COLUMN {name} {typ}")

    def close(self) -> None:
        self._db.close()

    # -- files ---------------------------------------------------------
    def _purge_if_changed(self, key: FileKey) -> None:
        self._db.execute("DELETE FROM files WHERE path=? AND (size!=? OR mtime!=?)",
                         (key.path, key.size, key.mtime))

    def get(self, key: FileKey) -> ResumeEntry | None:
        """Entry for this exact identity. Same path with other size/mtime is
        a different file: the old entry is discarded."""
        with self._db:
            self._purge_if_changed(key)
        r = self._db.execute(f"SELECT {_COLS} FROM files WHERE path=?", (key.path,)).fetchone()
        return _entry(r) if r else None

    def put(self, e: ResumeEntry) -> None:
        """Insert/replace the full entry and (re)list it as recent."""
        k = e.key
        with self._db:
            self._purge_if_changed(k)
            self._db.execute(
                f"INSERT OR REPLACE INTO files({_COLS}, in_recent) VALUES(?,?,?,?,?,?,?,?,?,?,1)",
                (k.path, k.size, k.mtime, e.position, e.duration, int(e.finished),
                 e.audio_id, e.sub_id, int(e.needs_software), e.last_watched))

    def add_recent(self, key: FileKey, now: float | None = None) -> None:
        """List a file as just opened; keeps any saved position for the same identity."""
        now = time.time() if now is None else now
        with self._db:
            self._purge_if_changed(key)
            self._db.execute(
                "INSERT INTO files(path,size,mtime,last_watched,in_recent) VALUES(?,?,?,?,1) "
                "ON CONFLICT(path) DO UPDATE SET last_watched=excluded.last_watched, in_recent=1",
                (key.path, key.size, key.mtime, now))

    def recent(self, limit: int = RECENT_MAX) -> list[ResumeEntry]:
        rows = self._db.execute(
            f"SELECT {_COLS} FROM files WHERE in_recent=1 ORDER BY last_watched DESC, rowid DESC LIMIT ?",
            (min(limit, RECENT_MAX),)).fetchall()
        return [_entry(r) for r in rows]

    def clear_recent(self) -> None:
        """Empty the recent list; resume positions are kept."""
        with self._db:
            self._db.execute("UPDATE files SET in_recent=0")

    def remove(self, key: FileKey) -> None:
        """Delete the entry completely (list and saved position)."""
        with self._db:
            self._db.execute("DELETE FROM files WHERE path=?", (key.path,))

    # -- folder playlists (separate from the file recent list) ---------
    def put_playlist(self, e: PlaylistEntry) -> None:
        with self._db:
            self._db.execute(f"INSERT OR REPLACE INTO playlists({_PL_COLS}) VALUES(?,?,?,?,?)",
                             (e.folder, e.last_path, e.last_watched, e.total, e.finished))

    def get_playlist(self, folder: str) -> PlaylistEntry | None:
        r = self._db.execute(f"SELECT {_PL_COLS} FROM playlists WHERE folder=?", (folder,)).fetchone()
        return PlaylistEntry(*r) if r else None

    def recent_playlists(self, limit: int = RECENT_MAX) -> list[PlaylistEntry]:
        rows = self._db.execute(
            f"SELECT {_PL_COLS} FROM playlists ORDER BY last_watched DESC, rowid DESC LIMIT ?",
            (limit,)).fetchall()
        return [PlaylistEntry(*r) for r in rows]

    def remove_playlist(self, folder: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM playlists WHERE folder=?", (folder,))

    # -- per-folder settings (speed, audio / subtitle preference) --------
    def get_folder_settings(self, folder: str) -> FolderSettings | None:
        r = self._db.execute("SELECT folder, speed, audio_pref, sub_pref, updated, sub_delay_ms, sub_scale "
                             "FROM folder_settings WHERE folder=?", (folder,)).fetchone()
        return FolderSettings(r[0], r[1], _pref_load(r[2]), _pref_load(r[3]), r[4], r[5], r[6]) if r else None

    def put_folder_settings(self, fs: FolderSettings) -> None:
        """Replace the row for fs.folder (an all-empty record deletes it)."""
        with self._db:
            if fs.is_empty:
                self._db.execute("DELETE FROM folder_settings WHERE folder=?", (fs.folder,))
                return
            self._db.execute(
                "INSERT OR REPLACE INTO folder_settings(folder, speed, audio_pref, sub_pref, updated, "
                "sub_delay_ms, sub_scale) VALUES(?,?,?,?,?,?,?)",
                (fs.folder, fs.speed, _pref_dump(fs.audio), _pref_dump(fs.sub), fs.updated,
                 fs.sub_delay_ms, fs.sub_scale))

    def delete_folder_settings(self, folder: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM folder_settings WHERE folder=?", (folder,))

    # -- per-file external subtitles ------------------------------------
    def get_file_subs(self, key: FileKey) -> FileSubs:
        """Memory of this exact file identity (path, size, mtime); a replaced video forgets it."""
        with self._db:
            self._db.execute("DELETE FROM file_subs WHERE path=? AND (size!=? OR mtime!=?)",
                             (key.path, key.size, key.mtime))
        r = self._db.execute("SELECT choice_path, choice_enc, added, hidden, delay_ms FROM file_subs WHERE path=?",
                             (key.path,)).fetchone()
        if not r:
            return FileSubs()
        return FileSubs(r[0], r[1], _list_load(r[2]), _list_load(r[3]), r[4])

    def put_file_subs(self, key: FileKey, fs: FileSubs) -> None:
        with self._db:
            if fs.is_empty:
                self._db.execute("DELETE FROM file_subs WHERE path=?", (key.path,))
                return
            self._db.execute(
                "INSERT OR REPLACE INTO file_subs(path, size, mtime, choice_path, choice_enc, added, hidden, delay_ms) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (key.path, key.size, key.mtime, fs.choice_path, fs.choice_enc,
                 json.dumps(list(fs.added), ensure_ascii=False), json.dumps(list(fs.hidden), ensure_ascii=False),
                 fs.delay_ms))

    def clear_file_subs_under(self, folder: str) -> None:
        """Forget settings for a folder: the own delay and the hidden list of every video below it (the chosen /
        added files stay: they belong to the file)."""
        with self._db:
            self._db.execute(
                "UPDATE file_subs SET delay_ms=NULL, hidden='[]' WHERE substr(path,1,?) = ? COLLATE NOCASE",
                (len(_prefix(folder)), _prefix(folder)))
            self._db.execute("DELETE FROM file_subs WHERE choice_path IS NULL AND choice_enc IS NULL "
                             "AND (added IS NULL OR added='[]') AND (hidden IS NULL OR hidden='[]') AND delay_ms IS NULL")

    def has_file_subs_state_under(self, folder: str) -> bool:
        """True when some video below `folder` has a hidden sidecar or its own delay (so Forget has work to do)."""
        r = self._db.execute(
            "SELECT 1 FROM file_subs WHERE substr(path,1,?) = ? COLLATE NOCASE AND (delay_ms IS NOT NULL "
            "OR (hidden IS NOT NULL AND hidden!='[]')) LIMIT 1", (len(_prefix(folder)), _prefix(folder))).fetchone()
        return r is not None

    # -- settings ------------------------------------------------------
    def _get(self, name: str, default: str) -> str:
        r = self._db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        return r[0] if r else default

    def set_setting(self, name: str, value: object) -> None:
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (name, str(value)))

    @property
    def volume(self) -> int:
        return int(self._get("volume", "100"))

    @volume.setter
    def volume(self, v: int) -> None:
        self.set_setting("volume", int(v))

    @property
    def muted(self) -> bool:
        return self._get("muted", "0") in ("1", "True")

    @muted.setter
    def muted(self, b: bool) -> None:
        self.set_setting("muted", int(bool(b)))

    @property
    def default_sub_scale(self) -> int:
        """Global fallback subtitle size in percent (setting `sub_scale`, default 100)."""
        try:
            return int(self._get("sub_scale", "100"))
        except ValueError:
            return 100

    @property
    def force_software(self) -> bool:
        return self._get("force_software", "0") in ("1", "True")

    @force_software.setter
    def force_software(self, b: bool) -> None:
        self.set_setting("force_software", int(bool(b)))
