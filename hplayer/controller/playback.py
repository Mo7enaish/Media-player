"""PlaybackController: all playback rules. Pure Python + Qt signals; no widgets.

`store` = hplayer.core.store.Store. `clock` has now() -> float.
"""
from __future__ import annotations

import os
import sys

import tempfile
from dataclasses import dataclass, replace

from PySide6.QtCore import QObject, QTimer, Signal

from hplayer.core import folder_settings as fset
from hplayer.core import resume, speed, tracks
from hplayer.core import sub_adjust as sa
from hplayer.core import sub_files as sf
from hplayer.core import fsprobe
from hplayer.core.hw_watchdog import HwWatchdog
from hplayer.core.pathkey import norm_key
from hplayer.core.playlist import Playlist, PlaylistItem, build_selection, scan_folder
from hplayer.core.store import SUB_OFF, FileSubs, FolderSettings, PlaylistEntry, ResumeEntry, TrackPref
from hplayer.core.sub_layout import sub_margin
from hplayer.core.timefmt import format_time
from hplayer.core.types import FileKey, PlayerState, PlayState
from hplayer.engine.fsjobs import FsError, FsJobs
from hplayer.engine.protocol import EngineProtocol

SAVE_EVERY_S = 5.0
STALL_GRACE_S = 5.0            # a hardware stall this soon after a load is not trusted (decoder warm-up, switch, resume)
POSITION_EMIT_STEP_S = 0.2     # state_changed throttle for plain position updates
APP_NAME = "7enaish Player"
HOLD_INDICATOR = "2× ▸▸"        # persistent top-centre mark while a hold boost runs
OSD_SOFTWARE = "Switched to software decoding"
OPEN_BUSY_MS = 300               # a folder / selection scan slower than this shows "Reading folder…"
BUSY_READING = "Reading folder\u2026"
OSD_FOLDER_CLEARED = "Folder settings cleared"
OSD_FOLDER_APPLIED = "Folder settings applied"
ADJUST_SAVE_MS = 400            # debounce of the subtitle delay / size writes while a key repeats
OSD_SUB_ERRORS = {"unreadable": "Can't read subtitle file: ", "empty": "Subtitle file is empty: ",
                  "not_subtitle": "Not a subtitle file: ", "too_large": "Subtitle file is too large: "}


@dataclass(frozen=True)
class SubRow:
    """One row of the subtitle menu (kind: 'off' | 'emb' | 'ext')."""
    kind: str
    id: int | None = None            # embedded track id
    path: str | None = None          # external file
    name: str = ""
    detail: str = ""
    checked: bool = False
    missing: bool = False
    removable: bool = False


def tracks_match(tr, pref, subs: bool = False):
    return fset.match_pref(tr, pref, subs=subs)


class _MonotonicClock:
    """The hardware watchdog measures durations: use the clock's monotonic reading when it has one."""

    def __init__(self, clock) -> None:
        self._clock = clock

    def now(self) -> float:
        m = getattr(self._clock, "monotonic", None)
        return m() if m is not None else self._clock.now()


class PlaybackController(QObject):
    resume_prompt = Signal(float, object, str)        # position, duration|None, title
    state_changed = Signal(object)                    # PlayerState
    tracks_changed = Signal(list, list, object, object, bool)  # audio, subs, aid, sid, subs_visible
    fatal = Signal(str)                               # file name -> start screen + toast
    missing_file = Signal(object)                     # recent entry -> File-not-found dialog
    recent_changed = Signal()
    title_changed = Signal(str)                       # "<name> — 7enaish Player" / "7enaish Player"
    # folder playlists (additive)
    playlist_changed = Signal(object)                 # Playlist | None
    playlist_index_changed = Signal(int)              # flat index, -1 = none
    playlist_empty = Signal(str)                      # folder name ("" for a selection): no media found
    # per-folder settings (additive)
    busy_changed = Signal(str)                        # "Reading folder…" while a slow scan runs (> OPEN_BUSY_MS), "" when done
    folder_settings_changed = Signal(bool)            # an applicable saved folder setting exists (menu state)
    # audio mode (additive)
    audio_mode_changed = Signal(bool, dict)           # audio-only file loaded (info: title/artist/album/has_cover) / left
    # external subtitles (additive)
    sub_files_changed = Signal()                      # the list of subtitle rows / the selected external file changed
    sub_adjust_changed = Signal(int, int)             # subtitle delay (ms), size (percent)

    def __init__(self, engine: EngineProtocol, store, clock) -> None:
        super().__init__()
        self._engine = engine
        self._store = store
        self._clock = clock
        self._mono = _MonotonicClock(clock)
        self._wd = HwWatchdog(self._mono, stall_s=5.0)
        self._gen = engine.generation        # generation of the load whose events we accept
        self._load_t = self._mono.now()      # when the file last (re)loaded
        self._speed = 1.0
        self._held = False           # hold-boost active: the engine runs at HOLD_SPEED, self._speed is untouched
        self._last_margin: int | None = None
        self._last_emit_pos = 0.0
        self._playlist: Playlist | None = None
        self._pl_index = -1
        self._audio_mode = False
        self._media_info: dict = {}
        self.sub_cache_dir: str | None = None        # where converted (non UTF-8) subtitle copies go; None = temp folder
        self.listdir = os.listdir                    # replaceable in tests
        self.fs_jobs = FsJobs(self)                  # filesystem work off the Qt thread (scans, stats)
        self._ident: dict[str, fsprobe.Ident | None] = {}     # path -> (size, mtime, store key) of playlist files
        self._open_gen = 0                           # token of the newest open request: older scan results are dropped
        self._busy_shown = False
        self._busy_timer = QTimer(self)
        self._busy_timer.setSingleShot(True)
        self._busy_timer.setInterval(OPEN_BUSY_MS)
        self._busy_timer.timeout.connect(self._busy_start)
        self._adj_pending: dict = {}
        self._adj_timer = QTimer(self)
        self._adj_timer.setSingleShot(True)
        self._adj_timer.setInterval(ADJUST_SAVE_MS)
        self._adj_timer.timeout.connect(self.flush_sub_adjust)
        self._reset_file()
        engine.loaded.connect(self._on_loaded)
        engine.position.connect(self._on_position)
        engine.paused_changed.connect(self._on_paused)
        engine.ended.connect(self._on_ended)
        engine.error.connect(self._on_error)
        engine.set_volume(store.volume)
        engine.set_mute(store.muted)

    # ---- per-file state -------------------------------------------------
    def _reset_file(self) -> None:
        self.flush_sub_adjust()                  # pending delay / size writes belong to the file being left
        self._fsubs = FileSubs()
        self._cands: list[sf.Candidate] = []     # detected sidecars (hidden ones removed)
        self._added: list[str] = []              # manually added / dropped files
        self._ext_sid: dict[str, int] = {}       # normalised path -> mpv track id of a loaded external file
        self._ext_sel: str | None = None         # selected external file
        self._ext_enc: str | None = None         # encoding override of that file (None = Auto)
        self._pending_ext: str | None = None
        self._folder_sub_decided = False
        self._fs_sub_osd: str | None = None
        self._default_sid: int | None = None
        self._delay_ms = 0
        self._scale = sa.SCALE_DEFAULT
        self._path: str | None = None
        self._key: FileKey | None = None
        self._entry: ResumeEntry | None = None
        self._state = PlayState.IDLE
        self._position = 0.0
        self._duration: float | None = None
        self._hw = True
        self._sw_retried = False
        self._sw_dirty = False
        self._needs_sw = False
        self._loaded_once = False
        self._awaiting_load = False
        self._reload_play = False
        self._prompt_open = False
        self._fs: FolderSettings | None = None   # folder settings found when this file was opened
        self._fs_osd: str | None = None          # pending 'applied' OSD, shown once playback begins
        self._silent = False               # playlist hop: resume silently + OSD instead of the prompt
        self._pending_resume = 0.0
        self._dup: str | None = None       # which duplicate failure signal to swallow next
        self._last_save = 0.0
        self._audio: list = []
        self._subs: list = []
        self._aid: int | None = None
        self._sid: int | None = None
        self._audio_choice: int | None = None
        self._sub_choice: int | None = None    # SUB_OFF = Off
        self._subs_visible = True
        self._wd.stop()
        self._drop_boost()
        self._set_audio_mode(False, {})

    @property
    def current_path(self) -> str | None:
        """Path of the file being opened / played (None when nothing is open)."""
        return self._path

    @property
    def play_state(self) -> PlayState:
        return self._state

    @property
    def audio_mode(self) -> bool:
        """True while the loaded file has audio and no real video track (cover art does not count)."""
        return self._audio_mode

    @property
    def media_info(self) -> dict:
        """{'audio_only','title','artist','album','has_cover'} of the loaded file ({} when nothing is loaded)."""
        return dict(self._media_info)

    def _set_audio_mode(self, on: bool, info: dict) -> None:
        if on == self._audio_mode and info == self._media_info:
            return
        self._audio_mode, self._media_info = on, dict(info)
        self.audio_mode_changed.emit(on, dict(info))

    def _name(self) -> str:
        return os.path.basename(self._path) if self._path else ""

    def _emit_state(self) -> None:
        self._last_emit_pos = self._position
        self.state_changed.emit(PlayerState(
            self._state, self._position, self._duration, self._speed, self._store.volume,
            self._store.muted, self._hw, self._path))

    def _emit_tracks(self) -> None:
        self.tracks_changed.emit(list(self._audio), list(self._subs), self._aid, self._sid,
                                 self._subs_visible)

    def _can_transport(self) -> bool:
        return self._path is not None and self._loaded_once and not self._prompt_open \
            and not self._awaiting_load

    # ---- saving ---------------------------------------------------------
    def _put(self, position: float, finished: bool) -> None:
        self._store.put(ResumeEntry(
            self._key, position, self._duration, finished, self._audio_choice,
            self._sub_choice, self._needs_sw, self._clock.now()))

    def _save(self, emit: bool = False) -> None:
        """Save the position per the <30 s / >95 % rules."""
        if self._key is None or not self._loaded_once or self._prompt_open:
            return
        d = resume.decide(self._position, self._duration)
        self._last_save = self._clock.now()
        if d.save:
            self._put(d.position, d.finished)
            if emit:
                self.recent_changed.emit()
            if d.finished:
                self._refresh_playlist_entry()

    def _persist_meta(self) -> None:
        """Store per-file choices without touching the saved position."""
        if self._key is None or not self._loaded_once:
            return
        old = self._store.get(self._key)
        self._put(old.position if old else 0.0, old.finished if old else False)

    # ---- open / resume --------------------------------------------------
    def open(self, path: str) -> None:
        """Open a single file (leaves playlist mode)."""
        self._load(os.path.abspath(path), False, None, -1)

    def _load(self, path: str, silent: bool, playlist: Playlist | None, index: int) -> bool:
        self._cancel_open()                 # whatever scan was still running is moot: this is what the user wants now
        if not os.path.isfile(path):
            self.missing_file.emit(self._missing_entry(path))
            return False
        self._save(emit=True)               # switching file: keep the old position
        st = os.stat(path)
        key = FileKey(path, st.st_size, st.st_mtime)
        self._ident[path] = fsprobe.Ident(st.st_size, st.st_mtime, norm_key(path))
        entry = self._store.get(key)
        self._reset_file()
        self._path, self._key, self._entry = path, key, entry
        self._silent = silent
        self._needs_sw = bool(entry and entry.needs_software)
        self._hw = not (self._store.force_software or self._needs_sw)
        if entry:
            self._audio_choice, self._sub_choice = entry.audio_id, entry.sub_id
        self._fs = self._scope_settings(path, playlist)
        self._init_sub_adjust(key)
        if self._fs is not None and self._fs.speed is not None:
            self._speed = self._fs.speed               # the folder's speed replaces the session carry-over
            self._engine.set_speed(self._speed)
        self._state = PlayState.LOADING
        self._awaiting_load = True
        self._set_playlist(playlist, index)
        self._refresh_playlist_entry()
        self.title_changed.emit(self._title())
        self._emit_state()
        self._emit_folder_settings()
        self._engine_load(path, 0.0, self._hw)
        return True

    def _init_sub_adjust(self, key: FileKey) -> None:
        """Per-file memory + delay / size for this file. mpv keeps sub-delay / sub-scale across files, so both are
        written on EVERY open (a lesson's offset must not leak into the next one)."""
        self._fsubs = self._store.get_file_subs(key)
        self._ext_enc = self._fsubs.choice_enc
        self._added = list(self._fsubs.added)
        fs = self._fs
        own = self._fsubs.delay_ms
        self._delay_ms = sa.clamp_delay(own if own is not None else (fs.sub_delay_ms if fs and fs.sub_delay_ms is not None else 0))
        self._scale = sa.clamp_scale(fs.sub_scale if fs and fs.sub_scale is not None else self._store.default_sub_scale)
        self._engine.set_sub_delay(self._delay_ms)
        self._engine.set_sub_scale(self._scale)
        if fs and ((fs.sub_delay_ms not in (None, 0)) or (fs.sub_scale not in (None, sa.SCALE_DEFAULT)))                 and not sa.is_default(self._delay_ms, self._scale):
            self._fs_sub_osd = "Subtitles · " + sa.summary(self._delay_ms, self._scale)

    def _title(self) -> str:
        if self._playlist is None:
            return f"{self._name()} \u2014 {APP_NAME}"
        return f"{self._name()} ({self._pl_index + 1}/{len(self._playlist)}) \u2014 {APP_NAME}"

    # ---- per-folder settings --------------------------------------------
    def _scope_settings(self, path: str | None, pl: Playlist | None) -> FolderSettings | None:
        """The saved settings that apply to `path`: the opened folder for a folder playlist (its subfolder
        sections share it); nothing for a hand-picked selection; the nearest saved ancestor for a single file."""
        if path is None:
            return None
        if pl is not None:
            return self._store.get_folder_settings(fset.norm_folder(pl.folder)) if pl.folder else None
        return fset.nearest(self._store, path)

    def folder_settings_for(self, path: str) -> FolderSettings | None:
        """Saved settings that would apply to `path` (inside the open folder playlist -> that folder's)."""
        pl = self._playlist
        if pl is not None and pl.folder and pl.index_of(path) is not None:
            return self._scope_settings(path, pl)
        return self._scope_settings(os.path.abspath(path), None)

    @property
    def has_folder_settings(self) -> bool:
        if self._path is None:
            return False
        if self._scope_settings(self._path, self._playlist) is not None:
            return True
        folder = self._save_target()
        return folder is not None and self._store.has_file_subs_state_under(folder)

    def _emit_folder_settings(self) -> None:
        self.folder_settings_changed.emit(self.has_folder_settings)

    def _save_target(self) -> str | None:
        """Folder that receives a change made now; None = out of scope (no file / hand-picked selection)."""
        if self._path is None:
            return None
        pl = self._playlist
        if pl is not None:
            return fset.norm_folder(pl.folder) if pl.folder else None
        found = fset.nearest(self._store, self._path)
        return found.folder if found else fset.norm_folder(os.path.dirname(self._path))

    def _remember(self, **changes) -> None:
        """Merge `changes` (speed / audio / sub) into the target folder's record; other fields stay."""
        if not self._loaded_once:
            return
        folder = self._save_target()
        if folder is None:
            return
        cur = self._store.get_folder_settings(folder) or FolderSettings(folder)
        fields = dict(speed=cur.speed, audio=cur.audio, sub=cur.sub, sub_delay_ms=cur.sub_delay_ms,
                      sub_scale=cur.sub_scale)
        fields.update(changes)
        self._store.put_folder_settings(FolderSettings(cur.folder, updated=self._clock.now(), **fields))
        self._emit_folder_settings()

    def _settings_chain(self) -> list[FolderSettings]:
        """Every saved record that could apply to the current file, nearest first: the opened folder
        (playlist) or the file's folders (single file), then all ancestors that have settings."""
        if self._path is None:
            return []
        pl = self._playlist
        if pl is not None:
            if not pl.folder:
                return []                       # hand-picked selection: no folder settings
            folders = [fset.norm_folder(pl.folder)] + fset.ancestors(pl.folder)
        else:
            folders = fset.ancestors(self._path)
        out = []
        for d in folders:
            fs = self._store.get_folder_settings(d)
            if fs is not None:
                out.append(fs)
        return out

    def forget_folder_settings(self) -> None:
        """One click clears the whole chain (the folder and every ancestor that has saved settings);
        playback is left as it is. The OSD names the folder whose setting was in effect."""
        chain = self._settings_chain()
        target = self._save_target()
        if not chain and not (target and self._store.has_file_subs_state_under(target)):
            return
        for fs in chain:
            self._store.delete_folder_settings(fs.folder)
        for d in {fs.folder for fs in chain} | ({target} if target else set()):
            self._store.clear_file_subs_under(d)      # hidden sidecars come back, own subtitle delays are dropped
        if self._key is not None and self._loaded_once:
            self._fsubs = self._store.get_file_subs(self._key)
            self._rescan_sidecars()
        folder = chain[0].folder if chain else (target or "")
        name = os.path.basename(folder.rstrip("\\/")) or folder
        self._engine.show_osd(f"{OSD_FOLDER_CLEARED}: {name}")
        self._emit_folder_settings()

    def _apply_folder_prefs(self, aid, sid):
        """Folder audio / subtitle preference for choices the file has not made itself. Returns (aid, sid)."""
        fs = self._fs
        if fs is None:
            return aid, sid
        a_ids = [t.id for t in self._audio]
        s_ids = [t.id for t in self._subs]
        applied = False
        if fs.audio is not None and self._audio_choice not in a_ids:
            m = tracks_match(self._audio, fs.audio)
            if m is not None:
                aid = m
                self._engine.set_audio_track(m)
                applied = True
        if (fs.sub is not None and self._sub_choice != SUB_OFF and self._sub_choice not in s_ids
                and not self._fsubs.choice_path and (self._subs or self._cands)):
            if fs.sub.off:
                sid = None
                self._engine.set_sub_track(None)
                self._folder_sub_decided = True
                applied = True
            else:
                m = tracks_match(self._subs, fs.sub, subs=True)       # a match inside the file beats an external one
                if m is not None:
                    sid = m
                    self._engine.set_sub_track(m)
                    self._folder_sub_decided = True
                    applied = True
                else:
                    ext = [(c, sf.as_track(c, i)) for i, c in enumerate(self._cands)]
                    em = tracks_match([t for _, t in ext], fs.sub, subs=True)
                    if em is not None:
                        self._pending_ext = ext[em][0].path
                        self._folder_sub_decided = True
                        applied = True
        if fs.speed is not None and abs(fs.speed - 1.0) > 1e-9:
            self._fs_osd = f"Speed {fs.speed:g}\u00d7 \u00b7 folder"
        elif applied:
            self._fs_osd = OSD_FOLDER_APPLIED
        return aid, sid

    # ---- folder playlist ------------------------------------------------
    @property
    def playlist(self) -> Playlist | None:
        return self._playlist

    @property
    def playlist_index(self) -> int:
        return self._pl_index

    def _set_playlist(self, pl: Playlist | None, index: int) -> None:
        changed = pl is not self._playlist
        self._playlist = pl
        if changed:
            self.playlist_changed.emit(pl)
        if changed or index != self._pl_index:
            self._pl_index = index
            self.playlist_index_changed.emit(index)

    def _ident_of(self, path: str) -> fsprobe.Ident | None:
        """Resume identity of a playlist file: from the scan that built the playlist (no disk access); a file that
        was not scanned (hand-built playlist) is stat'ed once and remembered."""
        if path not in self._ident:
            self._ident[path] = fsprobe.stat_ident(path)
        return self._ident[path]

    def file_identity(self, path: str) -> fsprobe.Ident | None:
        return self._ident_of(path)

    def _finished_paths(self, items) -> set[str]:
        """Paths of the playlist items marked finished: ONE batched store query, no per-file stat / SELECT."""
        keyed = [(it.path, i) for it in items if (i := self._ident_of(it.path)) is not None]
        got = self._store.get_many([FileKey(p, i.size, i.mtime) for p, i in keyed], [i.nk for _p, i in keyed])
        return {p for p, i in keyed if (e := got.get(i.nk)) is not None and e.finished}

    def _is_finished(self, path: str) -> bool:
        return path in self._finished_paths([PlaylistItem(path, os.path.basename(path))])

    def _refresh_playlist_entry(self) -> None:
        """Persist the folder card data (last file, last time, total / finished counts)."""
        pl = self._playlist
        if pl is None or pl.folder is None or not (0 <= self._pl_index < len(pl)):
            return                  # ad-hoc selections have no folder card
        done = len(self._finished_paths(pl.items))
        self._store.put_playlist(PlaylistEntry(pl.folder, pl.item(self._pl_index).path,
                                               self._clock.now(), len(pl), done))

    # ---- scans run on a worker thread (QA #19): the Qt thread never waits for the disk ----
    def _cancel_open(self) -> None:
        self.fs_jobs.cancel(("open", self._open_gen))
        self._open_gen += 1
        self._busy_end()

    def _busy_start(self) -> None:
        self._busy_shown = True
        self.busy_changed.emit(BUSY_READING)

    def _busy_end(self) -> None:
        self._busy_timer.stop()
        if self._busy_shown:
            self._busy_shown = False
            self.busy_changed.emit("")

    def _submit_open(self, work, handler) -> None:
        """Run `work` (filesystem only) on a worker; `handler(result)` runs on the Qt thread unless a newer open
        request (or any load) superseded this one meanwhile. A scan slower than OPEN_BUSY_MS shows the busy hint."""
        self._cancel_open()
        gen = self._open_gen
        self._busy_timer.start()

        def done(res) -> None:
            if gen != self._open_gen:
                return
            self._busy_end()
            if isinstance(res, FsError):
                print(f"[controller] scan failed: {res.exc!r}", file=sys.stderr)
                res = None
            handler(res)
        self.fs_jobs.run(("open", gen), work, done)

    def open_folder(self, path: str) -> None:
        """Open a folder (and subfolders) as a playlist, starting at the first unfinished file."""
        path = os.path.abspath(path)
        self._submit_open(lambda: fsprobe.probe_folder(path, lambda f: scan_folder(f)),
                          lambda r: self._folder_scanned(path, r))

    def _folder_scanned(self, path: str, r) -> None:
        if not isinstance(r, fsprobe.FolderProbe) or r.state != "ok":
            self.missing_file.emit(self._missing_entry(path))
            return
        pl = r.playlist
        if len(pl) == 0:
            self.playlist_empty.emit(pl.name)
            return
        self._ident.update(r.idents)
        start = self._folder_start_index(pl)
        self._load(pl.item(start).path, False, pl, start)

    def _folder_start_index(self, pl) -> int:
        """Where to start a reopened folder: the last file you were watching (if it is not
        finished; if it is, the file after it), else the first unfinished file, else the first."""
        fin = self._finished_paths(pl.items)
        first_unfinished = next((i for i, it in enumerate(pl.items) if it.path not in fin), 0)
        entry = self._store.get_playlist(pl.folder) if pl.folder else None
        if entry and entry.last_path:
            i = pl.index_of(entry.last_path)
            if i is not None and i >= 0:
                if pl.item(i).path not in fin:
                    return i
                if i + 1 < len(pl):
                    return i + 1
        return first_unfinished

    def open_paths(self, paths: list[str]) -> None:
        """Open any mix of files and folders (Open dialog, drop, command line).
        One file -> open(); one folder -> open_folder(); otherwise an ad-hoc playlist (no folder card).
        The existence checks and folder scans run on a worker thread."""
        given = [os.path.abspath(p) for p in paths if p]
        if not given:
            return
        self._submit_open(lambda: self._resolve_paths(given), lambda r: self._paths_resolved(given, r))

    @staticmethod
    def _resolve_paths(given: list[str]):
        """Worker: what `given` turns into. ('none',) | ('file', p) | ('folder', p, FolderProbe) | ('many', pl, any_folder, idents)."""
        found: list[str] = []
        seen: set[str] = set()
        for p in given:
            k = os.path.normcase(p)
            if k not in seen and os.path.exists(p):
                seen.add(k)
                found.append(p)
        if not found:
            return ("none",)
        if len(found) == 1:
            p = found[0]
            if os.path.isdir(p):
                return ("folder", p, fsprobe.probe_folder(p, lambda f: scan_folder(f)))
            return ("file", p)
        pl, any_folder = build_selection(found)
        return ("many", pl, any_folder, fsprobe.idents_of(pl.items))

    def _paths_resolved(self, given: list[str], r) -> None:
        if r is None or r[0] == "none":
            if len(given) == 1:
                self.missing_file.emit(self._missing_entry(given[0]))
            return
        if r[0] == "file":
            self.open(r[1])
        elif r[0] == "folder":
            self._folder_scanned(r[1], r[2])
        else:
            _k, pl, any_folder, idents = r
            if len(pl) == 0:
                self.playlist_empty.emit("")
                return
            if len(pl) == 1 and not any_folder:
                self.open(pl.item(0).path)
                return
            self._ident.update(idents)
            fin = self._finished_paths(pl.items)
            start = next((i for i, it in enumerate(pl.items) if it.path not in fin), 0)
            self._load(pl.item(start).path, False, pl, start)

    def jump_to(self, index: int) -> None:
        """Play playlist item `index` (silent resume, no prompt)."""
        pl = self._playlist
        if pl is None or self._prompt_open or not (0 <= index < len(pl)):
            return
        self._load(pl.item(index).path, True, pl, index)

    def next(self) -> None:
        self._step(1)                              # no-op past the last file

    def previous(self) -> None:
        self._step(-1)                             # no-op before the first file

    def _step(self, direction: int) -> None:
        """N / P: the nearest PLAYABLE file in the direction of travel; files that vanished are skipped (OSD). Only when
        nothing playable is left that way does the File-not-found dialog appear, once, for the nearest missing file."""
        pl = self._playlist
        if pl is None or self._prompt_open:
            return
        skipped: list[str] = []
        i = self._pl_index + direction
        while 0 <= i < len(pl):
            path = pl.item(i).path
            if os.path.isfile(path):
                if self._load(path, True, pl, i) and skipped:
                    self._fs_osd = (f"Skipped missing file: {os.path.basename(skipped[0])}" if len(skipped) == 1
                                    else f"Skipped {len(skipped)} missing files")
                return
            skipped.append(path)
            i += direction
        if skipped:
            self.missing_file.emit(self._missing_entry(skipped[0]))

    def _forget_saved_position(self) -> None:
        """'Start over': the stored position no longer applies (a stop before 30 s saves nothing, so it would be offered again)."""
        if self._key is None:
            return
        old = self._store.get(self._key)
        if old is not None and old.position > 0:
            self._put(0.0, False)

    def restart_from_zero(self) -> None:
        if self._can_transport():
            self._forget_saved_position()
            self._wd.reset()
            self._leave_ended()
            self._position = 0.0
            self._engine.seek_absolute(0.0)

    def _advance_after_eof(self) -> None:
        pl = self._playlist
        for i in range(self._pl_index + 1, len(pl)):
            if os.path.isfile(pl.item(i).path):
                self._load(pl.item(i).path, True, pl, i)
                return
        self.stop()                          # last file done: back to the start screen

    def _missing_entry(self, path: str) -> ResumeEntry:
        for e in self._store.recent():
            if norm_key(e.key.path) == norm_key(path):
                return e
        return ResumeEntry(FileKey(path, 0, 0.0))

    def resume_answer(self, resume_it: bool) -> None:
        if not self._prompt_open:
            return
        self._prompt_open = False
        if resume_it:
            self._position = self._pending_resume
            self._engine.seek_absolute(self._pending_resume)
        else:
            self._forget_saved_position()
        self._begin_play()

    def _begin_play(self) -> None:
        self._engine.play()
        if self._fs_osd:
            self._engine.show_osd(self._fs_osd)
            self._fs_osd = None
        self._state = PlayState.PLAYING
        self._last_save = self._clock.now()
        self._wd.reset()
        self._wd.set_paused(False)
        self._emit_state()

    # ---- engine signals -------------------------------------------------
    def _stale(self) -> bool:
        """The event being delivered belongs to an older engine.load() (a queued signal of a previous file)."""
        g = self._engine.event_generation
        return g is not None and g != self._gen

    def _engine_load(self, path: str, start: float, hwdec: bool) -> None:
        self._engine.load(path, start=start, paused=True, hwdec=hwdec)
        self._gen = self._engine.generation
        self._load_t = self._mono.now()

    def _on_loaded(self, duration, audio, subs, aid, sid) -> None:
        if self._path is None or self._stale():
            return
        self._load_t = self._mono.now()
        self._dup = None
        self._awaiting_load = False
        self._duration = duration if duration and duration > 0 else None
        self._audio, self._subs = list(audio), list(subs)
        self._default_sid = sid if isinstance(sid, int) else None
        self._ext_sid.clear()                  # mpv drops external tracks with the file (also on a software reload)
        self._apply_tracks(aid, sid)
        if not self._loaded_once and self._fs_sub_osd:
            self._fs_osd = (self._fs_osd + "\n" + self._fs_sub_osd) if self._fs_osd else self._fs_sub_osd
            self._fs_sub_osd = None
        self._engine.set_sub_delay(self._delay_ms)
        self._engine.set_sub_scale(self._scale)
        try:
            info = self._engine.media_info()
        except Exception:
            info = {}
        self._set_audio_mode(bool(info.get("audio_only")), info if info.get("audio_only") else {})
        if self._hw:
            self._wd.start()
        first = not self._loaded_once
        self._loaded_once = True
        if first:
            self._store.add_recent(self._key, self._clock.now())
            self.recent_changed.emit()
        if self._sw_dirty:
            self._sw_dirty = False
            self._needs_sw = True
            self._persist_meta()
        self._emit_tracks()
        if first:
            saved = None
            if self._entry:
                saved = resume.saved_position(self._key, self._entry.position, self._entry.key,
                                              self._entry.finished)
            if saved and self._silent:
                self._position = saved
                self._engine.seek_absolute(saved)
                text = f"Resumed from {format_time(saved)} \u00b7 Home = start over"
                if self._fs_osd:
                    text, self._fs_osd = f"{text}\n{self._fs_osd}", None
                self._engine.show_osd(text)
            elif saved:
                self._prompt_open = True
                self._pending_resume = saved
                self._state = PlayState.PAUSED
                self._wd.set_paused(True)
                self._emit_state()
                self.resume_prompt.emit(saved, self._duration, self._name())
                return
            self._begin_play()
        elif self._reload_play:
            self._begin_play()
        else:
            self._state = PlayState.PAUSED
            self._wd.set_paused(True)
            self._emit_state()

    def _apply_tracks(self, aid, sid) -> None:
        first = not self._loaded_once
        if first:
            self._scan_sidecars()
            aid, sid = self._apply_folder_prefs(aid, sid)
        a_ids = [t.id for t in self._audio]
        s_ids = [t.id for t in self._subs]
        if self._audio_choice in a_ids:
            aid = self._audio_choice
            self._engine.set_audio_track(aid)
        ext_path = self._initial_external(first, bool(s_ids))
        got = self._open_external(ext_path) if ext_path else None
        if got is not None:
            sid = got
            self._ext_sel = ext_path
        elif self._sub_choice == SUB_OFF:
            sid = None
            self._engine.set_sub_track(None)
        elif self._sub_choice in s_ids:
            sid = self._sub_choice
            self._engine.set_sub_track(sid)
        self._aid = aid if aid in a_ids else None
        self._sid = sid if sid in s_ids or sid in self._ext_sid.values() else None
        if not self._subs_visible:
            self._subs_visible = True
            self._engine.set_sub_visible(True)

    def _on_position(self, p: float) -> None:
        if self._path is None or not self._loaded_once or self._awaiting_load or self._stale():
            return
        self._position = p
        self._wd.on_position(p)
        # mpv reports time-pos at the frame rate (up to 60/s); the UI only needs ~5 updates a second
        if abs(p - self._last_emit_pos) >= POSITION_EMIT_STEP_S:
            self._emit_state()

    def _on_paused(self, paused: bool) -> None:
        if not self._can_transport():
            return
        self._set_paused(paused)

    def _leave_ended(self) -> None:
        """A seek / restart after the end: the file is paused at its end position, not ended any more."""
        if self._state == PlayState.ENDED:
            self._state = PlayState.PAUSED
            self._emit_state()

    def _set_paused(self, paused: bool) -> None:
        if paused and self._state == PlayState.ENDED:
            return                      # mpv keep-open pauses right after eof: the file stays ENDED until a seek / play
        new = PlayState.PAUSED if paused else PlayState.PLAYING
        if self._state == new:
            return
        self._state = new
        self._wd.set_paused(paused)
        if paused:
            self._drop_boost()
            self._save(emit=True)
        self._emit_state()

    def _on_ended(self, reason: str) -> None:
        if self._path is None or self._stale():
            return
        self._drop_boost()                 # eof / error / stopped all end a hold boost (and its indicator)
        if reason == "error":
            if self._dup == "ended":
                self._dup = None
                return
            self._dup = "error"
            self._on_failure()
        elif reason == "eof" and self._can_transport():
            if self._duration:
                self._position = self._duration
            self._state = PlayState.ENDED
            self._drop_boost()
            self._wd.stop()
            self._save(emit=True)
            self._emit_state()
            if self._playlist is not None:
                self._advance_after_eof()

    def _on_error(self, msg: str) -> None:
        if self._path is None or self._stale():
            return
        if self._dup == "error":
            self._dup = None
            return
        self._dup = "ended"
        self._on_failure()

    # ---- failure / hardware fallback --------------------------------------
    def _on_failure(self) -> None:
        # Software decoding only helps a real DECODER failure: the file loaded (so it demuxes and has a video stream)
        # and then died. A load / demux failure (not media, corrupt) or an audio-only file has no hardware involved.
        if self._loaded_once and not self._audio_mode and self._try_software():
            return
        name = self._name()
        self._reset_file()
        self._engine.stop()
        self._emit_state()
        self.title_changed.emit(APP_NAME)
        self._set_playlist(None, -1)
        self._emit_folder_settings()
        self.fatal.emit(name)

    def _try_software(self) -> bool:
        if not self._hw or self._sw_retried or self._path is None:
            return False
        self._sw_retried = True
        self._hw = False
        self._sw_dirty = True           # persisted once the software load succeeds
        self._wd.stop()
        self._reload_play = self._loaded_once and self._state == PlayState.PLAYING
        self._drop_boost()
        start = self._position if self._loaded_once else 0.0
        self._awaiting_load = True
        self._state = PlayState.LOADING
        self._emit_state()
        self._engine_load(self._path, start, False)
        self._engine.show_osd(OSD_SOFTWARE)
        return True

    def reopen_software(self) -> None:
        if self._can_transport():
            self._try_software()

    # ---- transport ------------------------------------------------------
    def toggle_pause(self) -> None:
        if not self._can_transport():
            return
        if self._state == PlayState.PLAYING:
            self._engine.pause()
            self._set_paused(True)
        else:
            self._engine.play()
            if self._state == PlayState.ENDED:
                self._position = 0.0
                self._state = PlayState.PAUSED
                if self._hw:
                    self._wd.start()
            self._set_paused(False)

    def stop(self) -> None:
        if self._path is None:
            return
        self._save(emit=False)
        self._refresh_playlist_entry()
        self._reset_file()
        self._engine.stop()
        self._emit_state()
        self.title_changed.emit(APP_NAME)
        self._set_playlist(None, -1)
        self._emit_folder_settings()
        self.recent_changed.emit()

    def seek_by(self, s: float) -> None:
        if self._can_transport():
            self._wd.reset()
            self._leave_ended()
            self._engine.seek_relative(s)

    def seek_to(self, s: float) -> None:
        if self._can_transport():
            self._wd.reset()
            self._leave_ended()
            self._engine.seek_absolute(max(0.0, s))

    def frame_step(self) -> None:
        if self._can_transport():
            self._engine.frame_step()
            self._set_paused(True)

    def frame_back_step(self) -> None:
        if self._can_transport():
            self._leave_ended()
            self._engine.frame_back_step()
            self._set_paused(True)

    # ---- speed ----------------------------------------------------------
    def speed_up(self) -> None: self.set_speed(speed.up(self._speed))
    def speed_down(self) -> None: self.set_speed(speed.down(self._speed))
    def speed_reset(self) -> None: self.set_speed(speed.reset())

    def set_speed(self, x: float) -> None:
        if self._held:                     # an explicit speed choice replaces a running hold boost
            self._held = False
            self._engine.clear_hold_indicator()
        self._speed = x
        self._engine.set_speed(x)
        self._engine.show_osd(f"Speed {x:g}\u00d7")
        self._emit_state()
        self._remember(speed=x)

    # ---- temporary hold boost (hold Space / left mouse button) -------------
    @property
    def hold_boost_active(self) -> bool:
        return self._held

    def begin_hold_boost(self) -> bool:
        """Run at HOLD_SPEED until end_hold_boost(). Only while playing, and never as a slowdown. Temporary:
        the real speed (`_speed`), the speed badge, folder settings and resume data are not touched."""
        if (self._held or self._state != PlayState.PLAYING or not self._can_transport()
                or self._speed >= speed.HOLD_SPEED - 1e-9):
            return False
        self._held = True
        self._engine.set_speed(speed.HOLD_SPEED)
        self._engine.show_hold_indicator(HOLD_INDICATOR)
        return True

    def end_hold_boost(self) -> None:
        if self._held:
            self._drop_boost()

    def _drop_boost(self) -> None:
        if self._held:
            self._held = False
            self._engine.clear_hold_indicator()
            self._engine.set_speed(self._speed)

    # ---- tracks / subs --------------------------------------------------
    def cycle_audio(self) -> None:
        nxt = tracks.cycle_audio(self._audio, self._aid)
        if nxt is not None:
            self.select_audio(nxt)

    def cycle_sub(self) -> None:
        """J: embedded tracks, then the external files (not yet loaded ones are loaded on demand), then Off."""
        entries: list[tuple[str, object]] = [("emb", t.id) for t in self._subs]
        entries += [("ext", c.path) for c in self._all_cands() if os.path.isfile(c.path)]
        if not entries:
            return
        cur = None
        if self._ext_sel and self._sid is not None and self._sid in self._ext_sid.values():
            cur = ("ext", next((c.path for c in self._all_cands() if sf.norm(c.path) == sf.norm(self._ext_sel)), self._ext_sel))
        elif self._sid is not None:
            cur = ("emb", self._sid)
        idx = entries.index(cur) if cur in entries else -1
        nxt = entries[idx + 1] if idx + 1 < len(entries) else None
        if idx == -1 and cur is None:
            nxt = entries[0]
        if nxt is None:
            self.select_sub(None)
        elif nxt[0] == "emb":
            self.select_sub(nxt[1])
        else:
            self.select_external(nxt[1])

    def toggle_subs(self) -> None:
        if not self._subs and not self._ext_sid:
            return
        self._subs_visible = not self._subs_visible
        self._engine.set_sub_visible(self._subs_visible)
        self._emit_tracks()
        if not self._subs_visible:
            self._remember(sub=TrackPref(off=True))
        else:
            t = next((t for t in self._subs if t.id == self._sid), None)
            pref = fset.pref_from_track(t) if t else self._ext_pref()
            if pref is not None:
                self._remember(sub=pref)

    def select_audio(self, track_id: int) -> None:
        if track_id not in [t.id for t in self._audio]:
            return
        self._aid = self._audio_choice = track_id
        self._engine.set_audio_track(track_id)
        self._persist_meta()
        self._emit_tracks()
        t = next((t for t in self._audio if t.id == track_id), None)
        pref = fset.pref_from_track(t) if t else None
        if pref is not None:
            self._remember(audio=pref)

    def select_sub(self, track_id: int | None) -> None:
        if track_id is not None and track_id not in [t.id for t in self._subs]:
            return
        self._sid = track_id
        self._sub_choice = SUB_OFF if track_id is None else track_id
        self._set_ext_choice(None)
        self._engine.set_sub_track(track_id)
        if track_id is not None and not self._subs_visible:
            self._subs_visible = True
            self._engine.set_sub_visible(True)
        self._persist_meta()
        self._emit_tracks()
        if track_id is None:
            self._remember(sub=TrackPref(off=True))
        else:
            t = next((t for t in self._subs if t.id == track_id), None)
            pref = fset.pref_from_track(t) if t else None
            if pref is not None:
                self._remember(sub=pref)

    # ---- external subtitles ----------------------------------------------
    def _cache_dir(self) -> str:
        return self.sub_cache_dir or os.path.join(tempfile.gettempdir(), "7enaish-subs")

    def _osd(self, text: str) -> None:
        self._engine.show_osd(text)

    def _scan_sidecars(self) -> None:
        hidden = {sf.norm(h) for h in self._fsubs.hidden}
        try:
            det = sf.find_sidecars(self._path, self.listdir) if self._path else []
        except Exception:                      # a dead network path must never break opening a file
            det = []
        self._cands = [c for c in det if sf.norm(c.path) not in hidden]

    def _rescan_sidecars(self) -> None:
        self._added = list(self._fsubs.added)
        self._scan_sidecars()
        self.sub_files_changed.emit()

    def _all_cands(self) -> list[sf.Candidate]:
        out = list(self._cands)
        have = {sf.norm(c.path) for c in out}
        for p in self._added:
            if sf.norm(p) not in have:
                have.add(sf.norm(p))
                out.append(sf.candidate_for_file(p, self._path, "added"))
        return out

    def _cand_for(self, path: str) -> sf.Candidate:
        k = sf.norm(path)
        return next((c for c in self._all_cands() if sf.norm(c.path) == k), None) \
            or sf.candidate_for_file(path, self._path, "added")

    def _save_fsubs(self) -> None:
        if self._key is not None and self._loaded_once:
            self._store.put_file_subs(self._key, self._fsubs)

    def _initial_external(self, first: bool, has_embedded: bool) -> str | None:
        """The external file to select when a file opens (design 8.2): the file's own choice, a folder-preference
        match, the single Arabic file of a video without embedded subtitles. Nothing else is selected by itself."""
        if not first:
            return self._ext_sel                          # software reload: bring the same file back
        cp = self._fsubs.choice_path
        if cp:
            if os.path.isfile(cp):
                return cp
            self._osd(f"Subtitle file not found: {sf.shorten_middle(os.path.basename(cp))}")
        if self._pending_ext and os.path.isfile(self._pending_ext):
            return self._pending_ext
        s_ids = [t.id for t in self._subs]
        if self._sub_choice == SUB_OFF or self._sub_choice in s_ids or self._folder_sub_decided or has_embedded:
            return None
        cands = [c for c in self._cands if os.path.isfile(c.path)]
        if not cands:
            return None
        pick = sf.auto_pick(cands)
        if pick is not None:
            return pick.path
        hint = sf.found_hint(cands)
        self._fs_osd = f"{self._fs_osd}\n{hint}" if self._fs_osd else hint
        return None

    def _load_external(self, path: str, enc: str | None = None) -> int | None:
        """Prepare (check, detect the encoding, convert if needed) and add `path` to mpv. OSD error and None on failure."""
        if enc is None and self._fsubs.choice_path and sf.norm(self._fsubs.choice_path) == sf.norm(path):
            enc = self._fsubs.choice_enc
        try:
            prep = sf.prepare_subtitle(path, enc, self._cache_dir())
        except sf.SubFileError as e:
            self._osd(OSD_SUB_ERRORS[e.kind] + sf.shorten_middle(os.path.basename(path)))
            return None
        c = self._cand_for(path)
        name, detail = sf.label_parts(c)
        sid = self._engine.add_external_sub(prep.load_path, title=name + (f" {detail}" if detail else ""), lang=c.lang)
        if sid is None:
            self._osd(OSD_SUB_ERRORS["unreadable"] + sf.shorten_middle(os.path.basename(path)))
            return None
        self._ext_sid[sf.norm(path)] = sid
        return sid

    def _open_external(self, path: str) -> int | None:
        return self._load_external(path)

    def _set_ext_choice(self, path: str | None) -> None:
        """Remember which external file (if any) is the selected one of this video; an embedded track / Off clears it."""
        if path is None and self._ext_sel is None and self._fsubs.choice_path is None:
            return
        same = path is not None and self._fsubs.choice_path is not None \
            and sf.norm(path) == sf.norm(self._fsubs.choice_path)
        enc = self._fsubs.choice_enc if same else None
        self._ext_sel = path
        self._ext_enc = enc
        self._fsubs = replace(self._fsubs, choice_path=path, choice_enc=enc)
        self._save_fsubs()
        self.sub_files_changed.emit()

    def _ext_pref(self) -> TrackPref | None:
        if not self._ext_sel:
            return None
        return fset.pref_from_track(sf.as_track(self._cand_for(self._ext_sel), 0))

    def select_external(self, path: str) -> bool:
        """Choose an external subtitle file for this video (loaded on first use)."""
        if not self._loaded_once or self._path is None:
            return False
        sid = self._ext_sid.get(sf.norm(path))
        if sid is None:
            if not os.path.isfile(path):
                self._osd(f"Subtitle file not found: {sf.shorten_middle(os.path.basename(path))}")
                self.sub_files_changed.emit()
                return False
            sid = self._load_external(path)
            if sid is None:
                return False
        else:
            self._engine.set_sub_track(sid)
        self._sid = sid
        self._sub_choice = None
        if not self._subs_visible:
            self._subs_visible = True
            self._engine.set_sub_visible(True)
        self._set_ext_choice(path)
        self._persist_meta()
        self._emit_tracks()
        pref = self._ext_pref()
        if pref is not None:
            self._remember(sub=pref)
        return True

    def add_subtitle_file(self, path: str, select: bool = True) -> bool:
        """Manual add / drop: check the file, list it as an External row of this video, select it."""
        if not self._loaded_once or self._path is None:
            return False
        path = os.path.abspath(path)
        try:
            sf.prepare_subtitle(path, None, self._cache_dir())
        except sf.SubFileError as e:
            self._osd(OSD_SUB_ERRORS[e.kind] + sf.shorten_middle(os.path.basename(path)))
            return False
        k = sf.norm(path)
        hidden = [h for h in self._fsubs.hidden if sf.norm(h) != k]
        added = list(self._fsubs.added)
        if not any(sf.norm(c.path) == k for c in self._all_cands()) and k not in {sf.norm(a) for a in added}:
            added.append(path)
        self._fsubs = replace(self._fsubs, added=tuple(added), hidden=tuple(hidden))
        self._added = list(added)
        self._save_fsubs()
        self._scan_sidecars()
        ok = True
        if select:
            ok = self.select_external(path)
            if ok:
                self._osd(f"Subtitles loaded: {sf.shorten_middle(os.path.basename(path))}")
        self.sub_files_changed.emit()
        return ok

    def add_subtitle_files(self, paths: list[str]) -> bool:
        """Drop of several subtitle files on the player: the first is loaded and selected, the others join the menu."""
        ok = False
        for i, p in enumerate(paths):
            r = self.add_subtitle_file(p, select=(i == 0))
            ok = ok or r
        return ok

    def remove_external(self, path: str) -> None:
        """The x on a row: forget a manual file, hide a detected one (both for this video only; the file is untouched)."""
        k = sf.norm(path)
        sid = self._ext_sid.pop(k, None)
        if sid is not None:
            self._engine.remove_sub(sid)
        added = tuple(a for a in self._fsubs.added if sf.norm(a) != k)
        hidden = list(self._fsubs.hidden)
        if any(sf.norm(c.path) == k for c in self._cands):
            hidden.append(path)
        self._fsubs = replace(self._fsubs, added=added, hidden=tuple(hidden))
        self._added = list(added)
        was_sel = self._ext_sel is not None and sf.norm(self._ext_sel) == k
        self._scan_sidecars()
        if was_sel:
            self._ext_sel, self._ext_enc = None, None
            self._fsubs = replace(self._fsubs, choice_path=None, choice_enc=None)
            emb = [t.id for t in self._subs]
            self._sid = self._default_sid if self._default_sid in emb else None
            self._engine.set_sub_track(self._sid)
        self._save_fsubs()
        self._emit_tracks()
        self._emit_folder_settings()
        self.sub_files_changed.emit()

    def set_sub_encoding(self, enc: str) -> None:
        """Re-read the selected external file with another encoding ('auto' = detect)."""
        if not self._ext_sel or not self._loaded_once:
            return
        path = self._ext_sel
        enc_store = None if enc in (None, sf.ENC_AUTO) else enc
        old = self._ext_sid.pop(sf.norm(path), None)
        if old is not None:
            self._engine.remove_sub(old)
        sid = self._load_external(path, enc_store or sf.ENC_AUTO)
        self._ext_enc = enc_store
        self._fsubs = replace(self._fsubs, choice_enc=enc_store)
        self._save_fsubs()
        self._sid = sid
        if sid is not None:
            self._osd(f"Subtitle encoding: {sf.encoding_label(enc_store)}")
        self._emit_tracks()
        self.sub_files_changed.emit()

    @property
    def sub_encoding(self) -> str:
        return self._ext_enc or sf.ENC_AUTO

    @property
    def external_selected(self) -> str | None:
        """Path of the selected external file while it is the shown track."""
        if self._ext_sel and self._sid is not None and self._sid in self._ext_sid.values():
            return self._ext_sel
        return None

    @property
    def encoding_applies(self) -> bool:
        """The Encoding row of the Adjust popup: an external TEXT subtitle is the selected track."""
        p = self.external_selected
        return bool(p) and os.path.splitext(p)[1].lower() in (".srt", ".ass", ".ssa", ".vtt")

    def sub_rows(self) -> list[SubRow]:
        eff = self._sid if self._subs_visible else None
        rows = [SubRow("off", checked=eff is None)]
        for t in self._subs:
            name, detail = tracks.sub_parts(t)
            if detail and detail.strip().lower() == name.strip().lower():
                detail = None
            rows.append(SubRow("emb", id=t.id, name=name, detail=detail or "", checked=eff == t.id))
        cands = self._all_cands()
        for c in cands:
            name, detail = sf.label_parts(c, others=cands)
            sid = self._ext_sid.get(sf.norm(c.path))
            rows.append(SubRow("ext", path=c.path, name=name, detail=detail,
                               checked=eff is not None and sid is not None and eff == sid,
                               missing=not os.path.isfile(c.path), removable=True))
        return rows

    def sub_status_text(self) -> str | None:
        """OSD text after J / V (None: this video has no subtitles at all)."""
        if not self._subs and not self._all_cands():
            return None
        if self._sid is None or not self._subs_visible:
            return "Subtitles: Off"
        p = self.external_selected
        if p:
            name, detail = sf.label_parts(self._cand_for(p))
            return "Subtitles: " + " \u2014 ".join(x for x in (name, detail, "External") if x)
        t = next((x for x in self._subs if x.id == self._sid), None)
        return "Subtitles: " + (tracks.sub_label(t) if t else "Off")

    # ---- subtitle delay / size ---------------------------------------------
    @property
    def sub_delay_ms(self) -> int:
        return self._delay_ms

    @property
    def sub_scale(self) -> int:
        return self._scale

    def _can_adjust(self) -> bool:
        return self._path is not None and self._loaded_once

    def _set_adjust(self, delay: int | None = None, scale: int | None = None, clear: bool = False) -> None:
        """Apply at once; the Store write is debounced (a held key must not write 30 rows a second)."""
        if delay is not None:
            self._delay_ms = delay
            self._engine.set_sub_delay(delay)
            self._adj_pending["delay"] = None if clear else delay
        if scale is not None:
            self._scale = scale
            self._engine.set_sub_scale(scale)
            self._adj_pending["scale"] = None if clear else scale
        self._adj_timer.start()
        self.sub_adjust_changed.emit(self._delay_ms, self._scale)

    def flush_sub_adjust(self) -> None:
        """Write the pending delay / size to the file and the folder (also called when the file is left)."""
        if not self._adj_pending:
            return
        self._adj_timer.stop()
        pend, self._adj_pending = self._adj_pending, {}
        if self._key is None or not self._loaded_once:
            return
        if "delay" in pend:
            self._fsubs = replace(self._fsubs, delay_ms=pend["delay"])
            self._save_fsubs()
            self._remember(sub_delay_ms=pend["delay"])
        if "scale" in pend:
            self._remember(sub_scale=pend["scale"])

    def adjust_sub_delay(self, direction: int, coarse: bool = False, osd: bool = True) -> None:
        if not self._can_adjust():
            return
        self._set_adjust(delay=sa.step_delay(self._delay_ms, direction, coarse))
        if osd:
            lim = " \u00b7 max" if sa.at_delay_limit(self._delay_ms, direction) and direction > 0 else \
                  " \u00b7 min" if sa.at_delay_limit(self._delay_ms, direction) else ""
            self._osd(f"Subtitle delay {sa.format_delay(self._delay_ms)}{lim}")

    def adjust_sub_scale(self, direction: int, osd: bool = True) -> None:
        if not self._can_adjust():
            return
        self._set_adjust(scale=sa.step_scale(self._scale, direction))
        if osd:
            lim = " \u00b7 max" if sa.at_scale_limit(self._scale, direction) and direction > 0 else \
                  " \u00b7 min" if sa.at_scale_limit(self._scale, direction) else ""
            self._osd(f"Subtitle size {sa.format_scale(self._scale)}{lim}")

    def reset_sub_delay(self, osd: bool = True) -> None:
        if self._can_adjust():
            self._set_adjust(delay=0, clear=True)
            if osd:
                self._osd(f"Subtitle delay {sa.format_delay(0)}")

    def reset_sub_scale(self, osd: bool = True) -> None:
        if self._can_adjust():
            self._set_adjust(scale=sa.SCALE_DEFAULT, clear=True)
            if osd:
                self._osd(f"Subtitle size {sa.format_scale(sa.SCALE_DEFAULT)}")

    def reset_sub_adjust(self, osd: bool = True) -> None:
        """Shift+Backspace: 0 s / 100 %, and the saved values (file and folder) are cleared."""
        if self._can_adjust():
            self._set_adjust(delay=0, scale=sa.SCALE_DEFAULT, clear=True)
            if osd:
                self._osd("Subtitle delay and size reset")

    # ---- volume ---------------------------------------------------------
    def volume_by(self, d: int) -> None:
        self.set_volume(self._store.volume + d)
        self._engine.show_osd(f"Volume {self._store.volume} %")

    def set_volume(self, v: int) -> None:
        v = max(0, min(100, int(v)))
        self._store.volume = v
        self._engine.set_volume(v)
        self._emit_state()

    def toggle_mute(self) -> None:
        m = not self._store.muted
        self._store.muted = m
        self._engine.set_mute(m)
        self._engine.show_osd("Muted" if m else "Unmuted")
        self._emit_state()

    # ---- settings / recent ----------------------------------------------
    def set_force_software(self, b: bool) -> None:
        self._store.force_software = bool(b)

    def clear_recent(self) -> None:
        self._store.clear_recent()
        self.recent_changed.emit()

    def remove_entry(self, key) -> None:
        self._store.remove(key)
        self.recent_changed.emit()

    def file_exists(self, entry) -> bool:
        return os.path.isfile(entry.key.path)

    def file_unchanged(self, entry) -> bool:
        """True while the file still has the size / mtime its saved entry was made for (the resume identity check)."""
        try:
            st = os.stat(entry.key.path)
        except OSError:
            return False
        return st.st_size == entry.key.size and st.st_mtime == entry.key.mtime

    # ---- lifecycle ------------------------------------------------------
    def shutdown(self) -> None:
        """Save position (unless resume prompt is open), stop engine."""
        for label, fn in (("save", lambda: self._save(emit=False)), ("playlist entry", self._refresh_playlist_entry), ("fs jobs", self.fs_jobs.close),
                          ("reset", self._reset_file), ("engine stop", self._engine.stop)):
            try:                                   # one failing step must not skip the rest
                fn()
            except Exception as ex:
                print(f"[controller] shutdown: {label} failed: {ex!r}", file=sys.stderr)

    def tick(self) -> None:
        """Called periodically: 5 s position save, hw watchdog."""
        gap = self._wd.note_tick()              # waking from sleep / a frozen UI: restart the stall timer
        if self._state != PlayState.PLAYING or not self._can_transport():
            return
        if self._hw and not gap and self._wd.is_stalled():
            if self._mono.now() - self._load_t < STALL_GRACE_S:
                self._wd.reset()                # right after a load: not trusted, never persists the software flag
            else:
                self._try_software()
                return
        if self._clock.now() - self._last_save >= SAVE_EVERY_S:
            self._save()

    # ---- overlay <-> subtitles ------------------------------------------
    def on_overlay_changed(self, visible: bool, video_h_px: int) -> None:
        """Calls engine.set_sub_margin(sub_margin(...)) only if the value changed."""
        m = sub_margin(visible, video_h_px)
        if m != self._last_margin:
            self._last_margin = m
            self._engine.set_sub_margin(m)
