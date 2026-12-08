"""SQLite store in %APPDATA%\\7enaish\\ : resume entries, recent list, settings."""
from __future__ import annotations

import functools
import json
import os
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .pathkey import norm_key
from .types import FileKey

SUB_OFF = -1          # sub_id value meaning "subtitles Off" (None = no choice stored)
RECENT_MAX = 10
LOCK_RETRY_S = 2.0
NOTICE_RESET = "Saved positions were reset (database was damaged)"
NOTICE_LOCKED = "Another 7enaish window is using your history · changes won't be saved"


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
  path TEXT PRIMARY KEY, disp TEXT, size INTEGER NOT NULL, mtime REAL NOT NULL,
  position REAL NOT NULL DEFAULT 0, duration REAL, finished INTEGER NOT NULL DEFAULT 0,
  audio_id INTEGER, sub_id INTEGER, needs_software INTEGER NOT NULL DEFAULT 0,
  last_watched REAL NOT NULL DEFAULT 0, in_recent INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS playlists(
  folder TEXT PRIMARY KEY, disp TEXT, last_path TEXT, last_watched REAL NOT NULL DEFAULT 0,
  total INTEGER NOT NULL DEFAULT 0, finished INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS folder_settings(
  folder TEXT PRIMARY KEY, disp TEXT, speed REAL, audio_pref TEXT, sub_pref TEXT,
  updated REAL NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS file_subs(
  path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL,
  choice_path TEXT, choice_enc TEXT, added TEXT, hidden TEXT, delay_ms INTEGER);
"""
# Every column of every table with an ALTER-able declaration (NOT NULL needs a DEFAULT): what an older database may lack.
_TABLE_COLS = {
    "files": (("path", None), ("size", "INTEGER NOT NULL DEFAULT 0"), ("mtime", "REAL NOT NULL DEFAULT 0"),
              ("position", "REAL NOT NULL DEFAULT 0"), ("duration", "REAL"),
              ("finished", "INTEGER NOT NULL DEFAULT 0"), ("audio_id", "INTEGER"), ("sub_id", "INTEGER"),
              ("needs_software", "INTEGER NOT NULL DEFAULT 0"), ("last_watched", "REAL NOT NULL DEFAULT 0"),
              ("in_recent", "INTEGER NOT NULL DEFAULT 1")),
    "settings": (("name", None), ("value", "TEXT NOT NULL DEFAULT ''")),
    "playlists": (("folder", None), ("last_path", "TEXT"), ("last_watched", "REAL NOT NULL DEFAULT 0"),
                  ("total", "INTEGER NOT NULL DEFAULT 0"), ("finished", "INTEGER NOT NULL DEFAULT 0")),
    "folder_settings": (("folder", None), ("speed", "REAL"), ("audio_pref", "TEXT"), ("sub_pref", "TEXT"),
                        ("updated", "REAL NOT NULL DEFAULT 0"), ("sub_delay_ms", "INTEGER"),
                        ("sub_scale", "INTEGER")),
    "file_subs": (("path", None), ("size", "INTEGER NOT NULL DEFAULT 0"), ("mtime", "REAL NOT NULL DEFAULT 0"),
                  ("choice_path", "TEXT"), ("choice_enc", "TEXT"), ("added", "TEXT"), ("hidden", "TEXT"),
                  ("delay_ms", "INTEGER")),
}
# `path` / `folder` columns hold norm_key(display path); `disp` holds the path as the user opened it (shown in the UI).
_PL_COLS = "COALESCE(disp, folder), last_path, last_watched, total, finished"
_COLS = ("path, size, mtime, position, duration, finished, audio_id, sub_id, "
         "needs_software, last_watched")
_SEL = ("COALESCE(disp, path), size, mtime, position, duration, finished, audio_id, sub_id, "
        "needs_software, last_watched")


def _entry(r: tuple, shown: str | None = None) -> ResumeEntry:
    return ResumeEntry(FileKey(shown or r[0], r[1], r[2]), r[3], r[4], bool(r[5]), r[6], r[7],
                       bool(r[8]), r[9])


def _log(msg: str) -> None:
    print(f"[store] {msg}", file=sys.stderr)


def _m1_columns(db: sqlite3.Connection) -> None:
    """v1: CREATE TABLE IF NOT EXISTS never adds columns; add what an older database lacks (idempotent)."""
    for table, cols in _TABLE_COLS.items():
        have = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        for name, decl in cols:
            if name in have:
                continue
            if decl is None:                      # the key column itself: the table is unusable
                raise sqlite3.DatabaseError(f"table {table} has no {name} column")
            db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


# table -> (key column, has display column, "newest" ordering column)
_KEYED = {"files": ("path", True, "last_watched"), "playlists": ("folder", True, "last_watched"),
          "folder_settings": ("folder", True, "updated"), "file_subs": ("path", False, None)}


def _m2_path_keys(db: sqlite3.Connection) -> None:
    """v2: paths are case-insensitive on Windows. Re-key every row with norm_key (keeping the old text in `disp`)
    and merge rows that now collide, keeping the newest (idempotent)."""
    for table, (kcol, has_disp, newest) in _KEYED.items():
        have = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        if has_disp and "disp" not in have:
            db.execute(f"ALTER TABLE {table} ADD COLUMN disp TEXT")
        cur = db.execute(f"SELECT rowid, * FROM {table}")
        cols = [d[0] for d in cur.description][1:]
        rows = cur.fetchall()
        best: dict[str, tuple] = {}
        for r in rows:
            d = dict(zip(cols, r[1:]))
            shown = (d.get("disp") if has_disp else None) or d[kcol]
            nk = norm_key(shown)
            order = (d[newest] or 0.0 if newest else 0.0, r[0])
            if nk not in best or order > best[nk][0]:
                d[kcol] = nk
                if has_disp:
                    d["disp"] = shown
                best[nk] = (order, d)
        db.execute(f"DELETE FROM {table}")
        names = ", ".join(cols)
        marks = ", ".join("?" * len(cols))
        db.executemany(f"INSERT INTO {table}({names}) VALUES({marks})",
                       [tuple(d[c] for c in cols) for _o, d in best.values()])


# Ordered, versioned (PRAGMA user_version); each step is idempotent. Append only.
_MIGRATIONS = {1: _m1_columns, 2: _m2_path_keys}


def _migrate(db: sqlite3.Connection) -> None:
    ver = db.execute("PRAGMA user_version").fetchone()[0]
    for v in sorted(_MIGRATIONS):
        if v > ver:
            _MIGRATIONS[v](db)
            db.execute(f"PRAGMA user_version={v}")
            db.commit()


def _is_locked(ex: sqlite3.Error) -> bool:
    m = str(ex).lower()
    return isinstance(ex, sqlite3.OperationalError) and ("locked" in m or "busy" in m)


def _is_unopenable(ex: sqlite3.Error) -> bool:
    """Environment problems (not a damaged file): never rename the database for these."""
    m = str(ex).lower()
    return isinstance(ex, sqlite3.OperationalError) and any(
        t in m for t in ("unable to open", "readonly", "read-only", "disk i/o", "disk is full", "permission"))


def _guard(default=None, write: bool = False):
    """Public store methods never raise: a database error is logged and `default` returned; while read-only
    (locked / unusable file) writes are skipped."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(self, *a, **k):
            if write and self.read_only:
                return default
            try:
                return fn(self, *a, **k)
            except sqlite3.Error as ex:
                _log(f"{fn.__name__}: {ex}")
                return default
        return wrapper
    return deco


class Store:
    def __init__(self, path: str | Path | None = None) -> None:
        if path is None:
            path = default_path()
        self.read_only = False
        self.startup_notice: str | None = None     # shown once on the start screen by MainWindow
        self._overlay: dict[str, str] = {}         # settings changed in this session while read-only
        self._path = str(path)
        try:
            if self._path == ":memory:":
                self._db = self._open_rw(":memory:")
            else:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                self._db = self._open_file(Path(path))
        except Exception as ex:                    # last resort: never stop the app from starting
            _log(f"opening {path}: {ex!r}; running without saving")
            self._db = self._memory_fallback()
            self.startup_notice = self.startup_notice or NOTICE_LOCKED

    # -- opening -------------------------------------------------------
    @staticmethod
    def _open_rw(target: str) -> sqlite3.Connection:
        db = sqlite3.connect(target, timeout=0.05)
        try:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("quick_check failed")
            db.executescript(_SCHEMA)
            _migrate(db)
            db.commit()
            db.execute("PRAGMA busy_timeout=1000")
            return db
        except BaseException:
            db.close()
            raise

    def _memory_fallback(self) -> sqlite3.Connection:
        self.read_only = True
        db = sqlite3.connect(":memory:")
        db.executescript(_SCHEMA)
        return db

    def _open_file(self, p: Path) -> sqlite3.Connection:
        deadline = time.monotonic() + LOCK_RETRY_S
        delay = 0.05
        while True:
            try:
                return self._open_rw(str(p))
            except sqlite3.Error as ex:
                if _is_locked(ex):
                    left = deadline - time.monotonic()
                    if left > 0:
                        time.sleep(min(delay, left))
                        delay *= 2
                        continue
                    return self._open_read_only(p, ex)
                if _is_unopenable(ex):
                    return self._open_read_only(p, ex)
                return self._reset_damaged(p, ex)

    def _open_read_only(self, p: Path, ex: Exception) -> sqlite3.Connection:
        _log(f"database unavailable ({ex}); read-only")
        self.startup_notice = NOTICE_LOCKED
        self.read_only = True
        try:
            db = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.05)
            db.execute("SELECT count(*) FROM sqlite_master").fetchone()
            db.execute("PRAGMA query_only=ON")
            return db
        except sqlite3.Error as e2:
            _log(f"read-only open failed too ({e2}); empty in-memory history")
            return self._memory_fallback()

    def _reset_damaged(self, p: Path, ex: Exception) -> sqlite3.Connection:
        """Damaged / half-written file: keep its bytes as 7enaish.db.corrupt-<stamp>, start a fresh database."""
        _log(f"database damaged ({ex}); moving it aside")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        n = 0
        while True:
            dest = p.with_name(f"{p.name}.corrupt-{stamp}" + (f"-{n}" if n else ""))
            if not dest.exists():
                break
            n += 1
        try:
            os.replace(p, dest)
            for suffix in ("-wal", "-shm", "-journal"):
                sib = p.with_name(p.name + suffix)
                if sib.exists():
                    os.replace(sib, dest.with_name(dest.name + suffix))
        except OSError as e:
            _log(f"cannot move the damaged database ({e}); read-only")
            return self._open_read_only(p, e)
        db = self._open_rw(str(p))                  # a second failure goes to Store.__init__'s last resort
        self.startup_notice = NOTICE_RESET
        return db

    @_guard()
    def close(self) -> None:
        self._db.close()

    # -- files ---------------------------------------------------------
    def _purge_if_changed(self, key: FileKey) -> None:
        self._db.execute("DELETE FROM files WHERE path=? AND (size!=? OR mtime!=?)",
                         (norm_key(key.path), key.size, key.mtime))

    @_guard()
    def get(self, key: FileKey) -> ResumeEntry | None:
        """Entry for this exact identity. Same path with other size/mtime is a different file: nothing is returned.
        Read-only (one SELECT, no write, no commit): the stale row is purged lazily by the next write for that path
        (put / add_recent), so opening a 200-file folder does not write 200 times."""
        r = self._db.execute(f"SELECT {_SEL} FROM files WHERE path=?", (norm_key(key.path),)).fetchone()
        if r and (r[1] != key.size or r[2] != key.mtime):
            return None
        return _entry(r, key.path) if r else None

    @_guard({})
    def get_many(self, keys: list[FileKey], nkeys: list[str] | None = None) -> dict[str, ResumeEntry]:
        """Entries of many files at once (a playlist's finished marks): {norm_key(path): entry} for the keys whose
        identity matches. `nkeys` = precomputed norm_key of each key's path (computed off the Qt thread); read-only."""
        nks = nkeys if nkeys is not None else [norm_key(k.path) for k in keys]
        want = {nk: k for nk, k in zip(nks, keys)}
        out: dict[str, ResumeEntry] = {}
        names = list(want)
        for i in range(0, len(names), 400):                 # stay under SQLite's variable limit
            chunk = names[i:i + 400]
            rows = self._db.execute(f"SELECT {_SEL}, path FROM files WHERE path IN ({','.join('?' * len(chunk))})",
                                    chunk).fetchall()
            for r in rows:
                k = want.get(r[-1])
                if k is not None and r[1] == k.size and r[2] == k.mtime:
                    out[r[-1]] = _entry(r[:-1], k.path)
        return out

    @_guard(write=True)
    def put(self, e: ResumeEntry) -> None:
        """Insert/replace the full entry and (re)list it as recent."""
        k = e.key
        with self._db:
            self._purge_if_changed(k)
            self._db.execute(
                f"INSERT OR REPLACE INTO files({_COLS}, in_recent, disp) VALUES(?,?,?,?,?,?,?,?,?,?,1,?)",
                (norm_key(k.path), k.size, k.mtime, e.position, e.duration, int(e.finished),
                 e.audio_id, e.sub_id, int(e.needs_software), e.last_watched, k.path))

    @_guard(write=True)
    def add_recent(self, key: FileKey, now: float | None = None) -> None:
        """List a file as just opened; keeps any saved position for the same identity."""
        now = time.time() if now is None else now
        with self._db:
            self._purge_if_changed(key)
            self._db.execute(
                "INSERT INTO files(path,size,mtime,last_watched,in_recent,disp) VALUES(?,?,?,?,1,?) "
                "ON CONFLICT(path) DO UPDATE SET last_watched=excluded.last_watched, in_recent=1, disp=excluded.disp",
                (norm_key(key.path), key.size, key.mtime, now, key.path))

    @_guard([])
    def recent(self, limit: int = RECENT_MAX) -> list[ResumeEntry]:
        rows = self._db.execute(
            f"SELECT {_SEL} FROM files WHERE in_recent=1 ORDER BY last_watched DESC, rowid DESC LIMIT ?",
            (min(limit, RECENT_MAX),)).fetchall()
        return [_entry(r) for r in rows]

    @_guard(write=True)
    def clear_recent(self) -> None:
        """Empty the recent list; resume positions are kept."""
        with self._db:
            self._db.execute("UPDATE files SET in_recent=0")

    @_guard(write=True)
    def remove(self, key: FileKey) -> None:
        """Delete the entry completely (list and saved position)."""
        with self._db:
            self._db.execute("DELETE FROM files WHERE path=?", (norm_key(key.path),))

    # -- folder playlists (separate from the file recent list) ---------
    @_guard(write=True)
    def put_playlist(self, e: PlaylistEntry) -> None:
        with self._db:
            self._db.execute("INSERT OR REPLACE INTO playlists(folder, disp, last_path, last_watched, total, finished) "
                             "VALUES(?,?,?,?,?,?)",
                             (norm_key(e.folder), e.folder, e.last_path, e.last_watched, e.total, e.finished))

    @_guard()
    def get_playlist(self, folder: str) -> PlaylistEntry | None:
        r = self._db.execute(f"SELECT {_PL_COLS} FROM playlists WHERE folder=?", (norm_key(folder),)).fetchone()
        return PlaylistEntry(*r) if r else None

    @_guard([])
    def recent_playlists(self, limit: int = RECENT_MAX) -> list[PlaylistEntry]:
        rows = self._db.execute(
            f"SELECT {_PL_COLS} FROM playlists ORDER BY last_watched DESC, rowid DESC LIMIT ?",
            (limit,)).fetchall()
        return [PlaylistEntry(*r) for r in rows]

    @_guard(write=True)
    def remove_playlist(self, folder: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM playlists WHERE folder=?", (norm_key(folder),))

    # -- per-folder settings (speed, audio / subtitle preference) --------
    @_guard()
    def get_folder_settings(self, folder: str) -> FolderSettings | None:
        r = self._db.execute("SELECT COALESCE(disp, folder), speed, audio_pref, sub_pref, updated, sub_delay_ms, sub_scale "
                             "FROM folder_settings WHERE folder=?", (norm_key(folder),)).fetchone()
        return FolderSettings(r[0], r[1], _pref_load(r[2]), _pref_load(r[3]), r[4], r[5], r[6]) if r else None

    @_guard(write=True)
    def put_folder_settings(self, fs: FolderSettings) -> None:
        """Replace the row for fs.folder (an all-empty record deletes it)."""
        with self._db:
            if fs.is_empty:
                self._db.execute("DELETE FROM folder_settings WHERE folder=?", (norm_key(fs.folder),))
                return
            self._db.execute(
                "INSERT OR REPLACE INTO folder_settings(folder, disp, speed, audio_pref, sub_pref, updated, "
                "sub_delay_ms, sub_scale) VALUES(?,?,?,?,?,?,?,?)",
                (norm_key(fs.folder), fs.folder, fs.speed, _pref_dump(fs.audio), _pref_dump(fs.sub), fs.updated,
                 fs.sub_delay_ms, fs.sub_scale))

    @_guard(write=True)
    def delete_folder_settings(self, folder: str) -> None:
        with self._db:
            self._db.execute("DELETE FROM folder_settings WHERE folder=?", (norm_key(folder),))

    # -- per-file external subtitles ------------------------------------
    @_guard(FileSubs())
    def get_file_subs(self, key: FileKey) -> FileSubs:
        """Memory of this exact file identity (path, size, mtime); a replaced video forgets it."""
        if not self.read_only:
            with self._db:
                self._db.execute("DELETE FROM file_subs WHERE path=? AND (size!=? OR mtime!=?)",
                                 (norm_key(key.path), key.size, key.mtime))
        r = self._db.execute("SELECT choice_path, choice_enc, added, hidden, delay_ms, size, mtime FROM file_subs "
                             "WHERE path=?", (norm_key(key.path),)).fetchone()
        if r and self.read_only and (r[5] != key.size or r[6] != key.mtime):
            r = None
        if not r:
            return FileSubs()
        return FileSubs(r[0], r[1], _list_load(r[2]), _list_load(r[3]), r[4])

    @_guard(write=True)
    def put_file_subs(self, key: FileKey, fs: FileSubs) -> None:
        with self._db:
            if fs.is_empty:
                self._db.execute("DELETE FROM file_subs WHERE path=?", (norm_key(key.path),))
                return
            self._db.execute(
                "INSERT OR REPLACE INTO file_subs(path, size, mtime, choice_path, choice_enc, added, hidden, delay_ms) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (norm_key(key.path), key.size, key.mtime, fs.choice_path, fs.choice_enc,
                 json.dumps(list(fs.added), ensure_ascii=False), json.dumps(list(fs.hidden), ensure_ascii=False),
                 fs.delay_ms))

    @_guard(write=True)
    def clear_file_subs_under(self, folder: str) -> None:
        """Forget settings for a folder: the own delay and the hidden list of every video below it (the chosen /
        added files stay: they belong to the file)."""
        with self._db:
            self._db.execute(
                "UPDATE file_subs SET delay_ms=NULL, hidden='[]' WHERE substr(path,1,?) = ?",
                (len(_prefix(norm_key(folder))), _prefix(norm_key(folder))))
            self._db.execute("DELETE FROM file_subs WHERE choice_path IS NULL AND choice_enc IS NULL "
                             "AND (added IS NULL OR added='[]') AND (hidden IS NULL OR hidden='[]') AND delay_ms IS NULL")

    @_guard(False)
    def has_file_subs_state_under(self, folder: str) -> bool:
        """True when some video below `folder` has a hidden sidecar or its own delay (so Forget has work to do)."""
        r = self._db.execute(
            "SELECT 1 FROM file_subs WHERE substr(path,1,?) = ? AND (delay_ms IS NOT NULL "
            "OR (hidden IS NOT NULL AND hidden!='[]')) LIMIT 1",
            (len(_prefix(norm_key(folder))), _prefix(norm_key(folder)))).fetchone()
        return r is not None

    # -- settings ------------------------------------------------------
    def _get(self, name: str, default: str) -> str:
        if name in self._overlay:
            return self._overlay[name]
        try:
            r = self._db.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
        except sqlite3.Error as ex:
            _log(f"_get({name}): {ex}")
            return default
        return r[0] if r else default

    def set_setting(self, name: str, value: object) -> None:
        """Persist a setting. Read-only (or a failing write): it is kept for this session only."""
        self._overlay.pop(name, None)
        if not self.read_only:
            try:
                with self._db:
                    self._db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (name, str(value)))
                return
            except sqlite3.Error as ex:
                _log(f"set_setting({name}): {ex}")
        self._overlay[name] = str(value)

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
