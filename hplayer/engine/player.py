"""PlayerEngine: EngineProtocol implemented on python-mpv + MpvRenderContext (OpenGL).

No business rules here (resume, hw fallback, ...) -- those live in the controller.
mpv callbacks arrive on mpv's own threads. They never touch the public Qt
signals directly: they emit private signals that are connected with
Qt.QueuedConnection, so every public signal fires on the Qt (main) thread.
"""
from __future__ import annotations

import functools
import os
import sys
import time
from collections import deque
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QTimer, Qt, Signal


def _setup_dll_path() -> None:
    """Make vendor/libmpv-2.dll findable before `import mpv`."""
    from hplayer.paths import dll_dirs
    for r in dll_dirs():
        if (r / "libmpv-2.dll").exists():
            os.environ["PATH"] = str(r) + os.pathsep + os.environ.get("PATH", "")
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(str(r))
            return


_setup_dll_path()
import mpv  # noqa: E402

from hplayer.core.types import Track  # noqa: E402
from hplayer.core.waveform import EMPTY_INFO, parse_level  # noqa: E402
from hplayer.engine.protocol import EngineProtocol  # noqa: E402

from hplayer.paths import assets_dir  # noqa: E402

FONTS_DIR = assets_dir() / "fonts"
_BACKSTEP_TIMEOUT = 5.0  # safety: forget a back-step that never reported completion


HOLD_OVERLAY_ID = 7
HOLD_RES_X, HOLD_RES_Y = 1280, 720   # osd-overlay coordinate space; mpv scales it to the real window (osd-scale-by-window)


ARROW_GLYPH = "\u25b8"


def _arrows(n: int) -> str:
    """n right-pointing triangles (14 x 20 script units, 11 apart) as one ASS drawing, vertically on the text."""
    d = " ".join("m %d 0 l %d 20 l %d 10" % (k * 25, k * 25, k * 25 + 14) for k in range(n))
    return r"{\bord3\p1\pbo-3}%s{\p0}" % d


def hold_indicator_ass(text: str) -> str:
    """ASS event for the hold indicator, top-centre (an8), same font / size / border as the other OSD. Runs of
    U+25B8 in `text` are drawn as vector triangles: Sora has no such glyph and mpv's fallback glyph is oversized
    and widely spaced."""
    head = r"{\an8\pos(%d,22)\fnSora\b1\fs41\bord3\shad0\1c&HFFFFFF&\3c&H000000&}" % (HOLD_RES_X // 2)
    out: list[str] = []
    run = 0
    for ch in list(text) + [None]:
        if ch == ARROW_GLYPH:
            run += 1
            continue
        if run:
            out.append(_arrows(run))
            run = 0
        if ch is not None:
            out.append(ch)
    return head + "".join(out)


def _tracks(track_list: list[dict], kind: str) -> list[Track]:
    out = []
    for t in track_list or []:
        if t.get("type") != kind:
            continue
        ch = t.get("demux-channels")
        if ch is None and t.get("demux-channel-count"):
            ch = str(t["demux-channel-count"])
        out.append(Track(
            id=int(t["id"]), lang=t.get("lang"), title=t.get("title"), codec=t.get("codec"),
            channels=ch, default=bool(t.get("default")), forced=bool(t.get("forced")),
        ))
    return out


LEVEL_LABEL = "lvl"
LEVEL_FILTER = ("@lvl:lavfi=[astats=metadata=1:reset=1:measure_perchannel=none:measure_overall=RMS_level]")
LEVEL_POLL_MS = 40                      # 25 readings per second


def _live(default=None):
    """After shutdown() (or once libmpv refuses the call because it is terminating) a late timer / queued signal calling an
    engine method is a harmless no-op returning `default` (a callable default is called)."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(self, *a, **k):
            def dflt():
                return default() if callable(default) else default
            if self._dead:
                return dflt()
            try:
                return fn(self, *a, **k)
            except Exception:
                if self._dead or self._closing:
                    return dflt()
                raise
        return wrapper
    return deco


_LIVE_DEFAULTS = {          # public / timer-driven methods and what they return once the engine is gone
    "load": None, "play": None, "pause": None, "stop": None, "seek_absolute": None, "seek_relative": None,
    "frame_step": None, "frame_back_step": None, "set_speed": None, "set_volume": None, "set_mute": None,
    "set_audio_track": None, "set_sub_track": None, "set_sub_visible": None, "set_sub_margin": None,
    "add_external_sub": None, "remove_sub": None, "set_sub_delay": None, "set_sub_scale": None, "show_osd": None,
    "show_hold_indicator": None, "clear_hold_indicator": None,
    "info": lambda: {"hwdec-current": "no", "codec": "", "size": (0, 0), "dropped": 0},
    "start_level_meter": None, "stop_level_meter": None, "_meter_poll": None, "render": None,
    "media_info": lambda: dict(EMPTY_INFO),
    "_on_file_loaded": None, "_on_end_file": None, "_on_position": None,
}


class PlayerEngine(EngineProtocol):
    # private, emitted from mpv threads; queued onto the public signals
    # file-bound events carry mpv's playlist entry id of the file they belong to (see load()); 0 = unknown
    _s_position = Signal(float, int)
    _s_paused = Signal(bool)
    _s_file_loaded = Signal(int)
    _s_end_file = Signal(str, str, int)   # kind ("eof"|"error"), message, entry id
    _s_frame = Signal()

    def __init__(self, mpv_overrides: dict | None = None) -> None:
        """mpv_overrides: extra/replacement mpv options (tests use vo='null', ao='null')."""
        super().__init__()
        self._ctx: mpv.MpvRenderContext | None = None
        self._gpa = None  # keep the ctypes proc-address callback alive
        self._back_since: float | None = None
        self._log: deque[str] = deque(maxlen=2000)
        self._last_error_line = ""
        self._eof_sent = False
        self.generation = 0                 # +1 per load(): see EngineProtocol
        self.event_generation = None
        self._dead = False                  # shutdown() ran: every later call is a no-op
        self._closing = False
        self.current_entry: int | None = None   # mpv playlist entry of the latest load(); None = never loaded
        self._ev_entry = 0                  # mpv event thread only: entry of the last start-file event

        q = Qt.ConnectionType.QueuedConnection
        self._s_position.connect(self._on_position, q)
        self._s_paused.connect(self.paused_changed, q)
        self._s_file_loaded.connect(self._on_file_loaded, q)
        self._s_end_file.connect(self._on_end_file, q)
        self._s_frame.connect(self.frame_ready, q)
        self._meter_on = False
        self._meter_paused = True
        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(LEVEL_POLL_MS)
        self._meter_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._meter_timer.timeout.connect(self._meter_poll)
        self.paused_changed.connect(self._meter_pause)

        opts = dict(
            vo="libmpv",
            hwdec="auto-copy-safe",
            hr_seek="yes",
            af="scaletempo2=min-speed=0.2:max-speed=5",
            keep_open="yes",
            idle="yes",
            pause="yes",
            input_default_bindings="no",
            input_builtin_bindings="no",
            input_cursor="no",
            input_vo_keyboard="no",
            osc="no",
            osd_bar="no",
            terminal="no",
            ytdl="no",
            load_scripts="no",   # no lua/js (LuaJIT SEH crashes seen under rapid loadfile)
            load_osd_console="no",
            load_stats_overlay="no",
            osd_fonts_dir=str(FONTS_DIR),
            sub_fonts_dir=str(FONTS_DIR),
            osd_font="Sora",
            osd_bold="yes",
            sub_font="Noto Naskh Arabic",
            osd_align_x="left",
            osd_align_y="top",
            osd_margin_x=26,
            osd_margin_y=22,
            osd_duration=1500,
            osd_font_size=41,        # 720-line script units; measured: matches the mockup's 30 px CSS text at a 1280x800 window
            osd_scale_by_window="yes",
            osd_border_color="#000000",
            sub_margin_y=22,
            sub_auto="no",                # the app finds sidecars itself (core/sub_files.py); mpv must not add them again
            sub_ass_override="scale",     # sub-scale also resizes ASS text; styles and positions of the file are kept
        )
        opts.update(mpv_overrides or {})
        self._mpv = mpv.MPV(log_handler=self._on_log, loglevel="info", **opts)
        m = self._mpv

        @m.property_observer("time-pos")
        def _tp(_n, v):
            if v is not None:
                self._s_position.emit(float(v), self._ev_entry)

        @m.property_observer("pause")
        def _pa(_n, v):
            if v is not None:
                self._s_paused.emit(bool(v))

        @m.property_observer("eof-reached")
        def _eof(_n, v):
            if v:
                self._s_end_file.emit("eof", "", self._ev_entry)

        @m.event_callback("start-file")
        def _sf(e):
            # events reach this thread in order: everything after start-file(N) up to the next start-file is entry N's
            try:
                self._ev_entry = int(e.data.playlist_entry_id)
            except Exception:
                self._ev_entry = 0

        @m.event_callback("file-loaded")
        def _fl(_e):
            self._s_file_loaded.emit(self._ev_entry)

        @m.event_callback("playback-restart")
        def _pr(_e):
            self._back_since = None

        @m.event_callback("end-file")
        def _ef(e):
            try:
                reason = e.data.reason
                entry = int(e.data.playlist_entry_id)
            except Exception:
                return
            if reason == mpv.MpvEventEndFile.ERROR:
                self._back_since = None
                self._s_end_file.emit("error", self._last_error_line or "Can't play this file", entry)

    # ---- thread-safe plumbing -------------------------------------------------
    def _on_log(self, level: str, prefix: str, text: str) -> None:
        line = f"[{prefix}] {level}: {text.rstrip()}"
        self._log.append(line)
        if level in ("error", "fatal"):
            self._last_error_line = text.strip()

    @property
    def mpv(self) -> "mpv.MPV":
        return self._mpv

    @property
    def log_lines(self) -> list[str]:
        return list(self._log)

    def _current(self, entry: int) -> bool:
        """Main thread: does this queued event belong to the file loaded last? (unknown ids are not filtered)"""
        return self.current_entry is None or entry == self.current_entry

    def _tagged(self, sig, *args) -> None:
        self.event_generation = self.generation
        try:
            sig.emit(*args)
        finally:
            self.event_generation = None

    def _on_position(self, p: float, entry: int) -> None:  # main thread
        if self._current(entry):
            self._tagged(self.position, p)

    def _on_file_loaded(self, entry: int) -> None:  # main thread
        if not self._current(entry):
            return
        m = self._mpv
        tl = m.track_list or []
        aid, sid = m.aid, m.sid
        dur = m.duration
        self._tagged(
            self.loaded,
            dur if dur else None,
            _tracks(tl, "audio"),
            _tracks(tl, "sub"),
            aid if isinstance(aid, int) and not isinstance(aid, bool) else None,
            sid if isinstance(sid, int) and not isinstance(sid, bool) else None,
        )

    def _on_end_file(self, kind: str, message: str, entry: int) -> None:  # main thread
        if not self._current(entry):
            return
        if kind == "eof":
            if self._eof_sent:
                return
            self._eof_sent = True
        if kind == "error":
            self._tagged(self.error, message)
        self._tagged(self.ended, kind)

    # ---- transport -------------------------------------------------------------
    def load(self, path: str, start: float = 0.0, paused: bool = True, hwdec: bool = True) -> None:
        m = self._mpv
        self._eof_sent = False
        self._back_since = None
        self._last_error_line = ""
        m["hwdec"] = "auto-copy-safe" if hwdec else "no"
        opts = {"pause": "yes" if paused else "no"}
        if start and start > 0:
            opts["start"] = f"{start:.3f}"
        self.generation += 1
        self.current_entry = 0                    # nothing is accepted until loadfile reports the new entry id
        self.current_entry = self._loadfile(path, opts)

    def _loadfile(self, path: str, opts: dict) -> int | None:
        """loadfile(replace) returning mpv's playlist entry id of the new file (None: this libmpv does not say, events are
        then not filtered)."""
        m = self._mpv
        if m.mpv_version_tuple >= (0, 38, 0):
            rv = m.command("loadfile", path.encode(mpv.fs_enc), "replace", -1, mpv.MPV._encode_options(opts))
        else:
            m.loadfile(path, "replace", **opts)
            return None
        if isinstance(rv, dict) and rv.get("playlist_entry_id"):
            return int(rv["playlist_entry_id"])
        return None

    def play(self) -> None:
        m = self._mpv
        if m.eof_reached:
            m.command("seek", 0, "absolute")
            self._eof_sent = False
        m.pause = False

    def pause(self) -> None:
        self._mpv.pause = True

    def stop(self) -> None:
        self.generation += 1
        self.current_entry = 0                    # the stopped file's late events are stale
        self._mpv.command("stop")
        self._eof_sent = False
        self.ended.emit("stopped")

    # ---- seeking ---------------------------------------------------------------
    def seek_absolute(self, s: float) -> None:
        self._eof_sent = False
        self._mpv.command("seek", max(0.0, float(s)), "absolute")

    def seek_relative(self, s: float) -> None:
        self._eof_sent = False
        self._mpv.command("seek", float(s), "relative")

    def frame_step(self) -> None:
        self._mpv.pause = True
        self._mpv.command("frame-step")

    def frame_back_step(self) -> None:
        now = time.monotonic()
        if self._back_since is not None and now - self._back_since < _BACKSTEP_TIMEOUT:
            return  # a back-step is still running: drop the repeat
        self._back_since = now
        self._eof_sent = False
        self._mpv.pause = True
        try:
            self._mpv.command_async("frame-back-step")
        except Exception:
            self._back_since = None
            raise

    # ---- audio / subs / speed --------------------------------------------------
    def set_speed(self, x: float) -> None:
        self._mpv.speed = float(x)

    def set_volume(self, v: int) -> None:
        self._mpv.volume = int(v)

    def set_mute(self, b: bool) -> None:
        self._mpv.mute = bool(b)

    def set_audio_track(self, track_id: int | None) -> None:
        self._mpv.aid = "no" if track_id is None else int(track_id)

    def set_sub_track(self, track_id: int | None) -> None:
        self._mpv.sid = "no" if track_id is None else int(track_id)

    def set_sub_visible(self, b: bool) -> None:
        self._mpv.sub_visibility = bool(b)

    def set_sub_margin(self, units: int) -> None:
        self._mpv.sub_margin_y = int(units)

    def add_external_sub(self, path: str, title: str | None = None, lang: str | None = None) -> int | None:
        m = self._mpv
        before = {int(t["id"]) for t in (m.track_list or []) if t.get("type") == "sub"}
        try:
            m.command("sub-add", str(path), "select", title or "", lang or "")
        except Exception:
            return None
        for t in m.track_list or []:
            if t.get("type") == "sub" and int(t["id"]) not in before:
                return int(t["id"])
        return None

    def remove_sub(self, track_id: int) -> None:
        try:
            self._mpv.command("sub-remove", int(track_id))
        except Exception:
            pass

    def set_sub_delay(self, ms: int) -> None:
        self._mpv.sub_delay = int(ms) / 1000.0

    def set_sub_scale(self, pct: int) -> None:
        self._mpv.sub_scale = int(pct) / 100.0

    # ---- misc ------------------------------------------------------------------
    def show_osd(self, text: str, ms: int = 1500) -> None:
        self._mpv.command("show-text", text, int(ms))

    def show_hold_indicator(self, text: str) -> None:
        """Persistent top-centre indicator (osd-overlay ASS, stays until clear_hold_indicator)."""
        self._mpv.command("osd-overlay", HOLD_OVERLAY_ID, "ass-events", hold_indicator_ass(text),
                          HOLD_RES_X, HOLD_RES_Y, 0, False, False)

    def clear_hold_indicator(self) -> None:
        self._mpv.command("osd-overlay", HOLD_OVERLAY_ID, "none", "", 0, 0, 0, False, False)

    def info(self) -> dict:
        m = self._mpv
        vp = m.video_params or {}
        return {
            "hwdec-current": m.hwdec_current or "no",
            "codec": m.video_codec or m.video_format or "",
            "size": (int(vp.get("w") or m.width or 0), int(vp.get("h") or m.height or 0)),
            "dropped": int(m.frame_drop_count or 0),
        }

    # ---- Audio mode live loudness ----------------------------------------------------------------------------
    def start_level_meter(self) -> None:
        """Add `lavfi astats` BEFORE scaletempo2 (mpv logs "speed changing filters before libavfilter are not supported and can cause desyncs" when it is after) and poll its metadata on the Qt thread
        about 25 times a second while the file plays. Never installed for video files (the caller only starts it in
        Audio mode)."""
        if self._meter_on:
            return
        try:
            self._mpv.command("af", "pre", LEVEL_FILTER)
        except Exception:
            return
        self._meter_on = True
        self._meter_sync()

    def stop_level_meter(self) -> None:
        if not self._meter_on:
            return
        self._meter_on = False
        self._meter_timer.stop()
        try:
            self._mpv.command("af", "remove", "@" + LEVEL_LABEL)
        except Exception:
            pass

    def _meter_sync(self) -> None:
        if self._meter_on and not self._meter_paused:
            if not self._meter_timer.isActive():
                self._meter_timer.start()
        else:
            self._meter_timer.stop()

    def _meter_pause(self, paused: bool) -> None:
        self._meter_paused = paused
        self._meter_sync()

    def _meter_poll(self) -> None:
        if not self._meter_on or self._meter_paused:
            return
        try:
            v = parse_level(self._mpv._get_property("af-metadata/" + LEVEL_LABEL))
        except Exception:
            return
        if v is not None:
            self.level.emit(v)

    def media_info(self) -> dict:
        """{'audio_only','title','artist','album','has_cover'} from mpv's track list and metadata."""
        from hplayer.core.waveform import build_media_info
        m = self._mpv
        try:
            return build_media_info(m.track_list or [], m.metadata or {})
        except Exception:
            from hplayer.core.waveform import EMPTY_INFO
            return dict(EMPTY_INFO)

    # ---- rendering ---------------------------------------------------------------
    def attach_render(self, get_proc_address: Callable[[bytes], int]) -> None:
        if self._ctx is not None:
            return

        def _gpa(_ctx, name):
            return get_proc_address(name) or 0

        self._gpa = mpv.MpvGlGetProcAddressFn(_gpa)
        self._ctx = mpv.MpvRenderContext(
            self._mpv, "opengl", opengl_init_params={"get_proc_address": self._gpa})
        self._ctx.update_cb = self._s_frame.emit  # any thread -> queued signal

    def render(self, fbo: int, w: int, h: int) -> None:
        if self._ctx is None:
            return
        self._ctx.update()
        # block_for_target_time=False: UI repaints (animations) must not wait for the next video frame's due time,
        # otherwise every repaint of the GL surface is throttled to the video frame rate (see measure_motion.py)
        self._ctx.render(opengl_fbo={"fbo": int(fbo), "w": int(w), "h": int(h)}, flip_y=True,
                         block_for_target_time=False)

    def detach_render(self) -> None:
        """Call with the GL context current."""
        if self._ctx is not None:
            self._ctx.update_cb = None
            self._ctx.free()
            self._ctx = None

    def shutdown(self) -> None:
        """Free the render context and terminate mpv; each step is independent, so mpv always ends. Idempotent."""
        if self._dead:
            return
        self._closing = True
        try:
            self._meter_on = False
            try:
                self._meter_timer.stop()
            except Exception as ex:
                print(f"[engine] meter stop failed: {ex!r}", file=sys.stderr)
            try:
                self.detach_render()
            except Exception as ex:
                print(f"[engine] detach_render failed: {ex!r}", file=sys.stderr)
        finally:
            self._dead = True
            try:
                self._mpv.terminate()
            except Exception as ex:
                print(f"[engine] terminate failed: {ex!r}", file=sys.stderr)


for _name, _dflt in _LIVE_DEFAULTS.items():
    setattr(PlayerEngine, _name, _live(_dflt)(getattr(PlayerEngine, _name)))
