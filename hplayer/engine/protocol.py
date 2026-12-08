"""EngineProtocol: the only surface the controller and UI use to talk to mpv.

Implemented by PlayerEngine (python-mpv, phase 2) and FakeEngine (tests).
Stub owned by Opus/lead. Do not change; ask.
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QObject, Signal

from hplayer.core.types import Track


class EngineProtocol(QObject):
    # --- signals (must be emitted on the Qt/main thread) ---
    loaded = Signal(object, list, list, object, object)  # duration|None, audio[Track], subs[Track], default_aid|None, default_sid|None
    position = Signal(float)
    paused_changed = Signal(bool)
    ended = Signal(str)          # reason: "eof" | "error" | "stopped"
    error = Signal(str)
    level = Signal(float)        # Audio mode live loudness 0..1 (raw, ~25 per second while the meter runs and the file plays)
    frame_ready = Signal()       # a new frame can be rendered -> widget.update()

    # --- load identity (additive) ---
    # `generation` is incremented by every load(). While a signal is being emitted, `event_generation` is the generation
    # the event belongs to (None = "the current one"); the controller drops events of an older generation.
    generation: int = 0
    event_generation: int | None = None

    # --- transport ---
    def load(self, path: str, start: float = 0.0, paused: bool = True, hwdec: bool = True) -> None:
        """Load a file. Emits loaded() or error()."""
        raise NotImplementedError

    def play(self) -> None: raise NotImplementedError
    def pause(self) -> None: raise NotImplementedError
    def stop(self) -> None: raise NotImplementedError

    # --- seeking / stepping ---
    def seek_absolute(self, s: float) -> None: raise NotImplementedError
    def seek_relative(self, s: float) -> None: raise NotImplementedError
    def frame_step(self) -> None:
        """Next frame (pauses first)."""
        raise NotImplementedError
    def frame_back_step(self) -> None:
        """Previous frame (pauses first). Repeats are dropped while one is running."""
        raise NotImplementedError

    # --- audio / subs / speed ---
    def set_speed(self, x: float) -> None: raise NotImplementedError
    def set_volume(self, v: int) -> None: raise NotImplementedError
    def set_mute(self, b: bool) -> None: raise NotImplementedError
    def set_audio_track(self, track_id: int | None) -> None: raise NotImplementedError
    def set_sub_track(self, track_id: int | None) -> None: raise NotImplementedError
    def set_sub_visible(self, b: bool) -> None: raise NotImplementedError
    def set_sub_margin(self, units: int) -> None:
        """mpv sub-margin-y, in 720-line script units."""
        raise NotImplementedError

    # --- external subtitles (additive; engines that predate them ignore the calls) ---
    def add_external_sub(self, path: str, title: str | None = None, lang: str | None = None) -> int | None:
        """Load a subtitle file into the current video and select it. Returns the new subtitle track id, or None
        when mpv refused the file. `path` must already be UTF-8 text (the controller converts other encodings)."""
        return None

    def remove_sub(self, track_id: int) -> None:
        """Unload an external subtitle track added with add_external_sub."""

    def set_sub_delay(self, ms: int) -> None:
        """Subtitle delay in milliseconds (positive = later). Persists across files in mpv, so it is written on every open."""

    def set_sub_scale(self, pct: int) -> None:
        """Subtitle size in percent (mpv sub-scale = pct / 100)."""

    # --- misc ---
    def show_osd(self, text: str, ms: int = 1500) -> None: raise NotImplementedError
    def show_hold_indicator(self, text: str) -> None:
        """Persistent small indicator at top-centre (hold-to-2x) until clear_hold_indicator()."""
        raise NotImplementedError
    def clear_hold_indicator(self) -> None: raise NotImplementedError

    def info(self) -> dict:
        """{'hwdec-current': str, 'codec': str, 'size': (w, h), 'dropped': int}"""
        raise NotImplementedError

    def start_level_meter(self) -> None:
        """Audio mode only: add the loudness-measuring audio filter (after the rest of the chain) and start emitting
        `level`. Additive: engines that predate it ignore it."""

    def stop_level_meter(self) -> None:
        """Remove the measuring filter and stop polling (safe to call when it is not running)."""

    def media_info(self) -> dict:
        """Audio-mode facts of the loaded file (additive; valid after `loaded`):
        {'audio_only': bool, 'title': str, 'artist': str, 'album': str, 'has_cover': bool}.
        Default: a plain video file (so engines that predate Audio mode keep working)."""
        from hplayer.core.waveform import EMPTY_INFO
        return dict(EMPTY_INFO)

    # --- rendering (OpenGL render API) ---
    def attach_render(self, get_proc_address: Callable[[bytes], int]) -> None: raise NotImplementedError
    def render(self, fbo: int, w: int, h: int) -> None: raise NotImplementedError
    def detach_render(self) -> None: raise NotImplementedError
