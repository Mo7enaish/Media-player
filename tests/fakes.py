"""FakeEngine / FakeClock for controller tests."""
from __future__ import annotations

from hplayer.core.types import Track
from hplayer.engine.protocol import EngineProtocol


class FakeClock:
    def __init__(self, t: float = 0.0) -> None:
        self.t = t

    def now(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


class FakeEngine(EngineProtocol):
    """Records every call in self.calls as (name, args, kwargs) and lets tests
    emit signals (fake_loaded, fake_position, fake_error, ...)."""

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple] = []
        self._next_sid = 100          # ids of externally added subtitle tracks
        self.reject_subs = False      # True: add_external_sub fails like mpv refusing the file
        self.generation = 0           # +1 per load(), like PlayerEngine

    # ---- recording helpers ----
    def _rec(self, name: str, *args, **kwargs) -> None:
        self.calls.append((name, args, kwargs))

    def of(self, name: str) -> list[tuple]:
        """(args, kwargs) of every call to `name`."""
        return [(a, k) for n, a, k in self.calls if n == name]

    def names(self) -> list[str]:
        return [n for n, _, _ in self.calls]

    def count(self, name: str) -> int:
        return len(self.of(name))

    def clear_calls(self) -> None:
        self.calls.clear()

    # ---- test-side signal emitters ----
    # gen=None: an event of the current load. gen=<older generation>: a stale event queued by a previous file.
    def _emit(self, sig, *args, gen=None) -> None:
        self.event_generation = gen
        try:
            sig.emit(*args)
        finally:
            self.event_generation = None

    def fake_loaded(self, duration=3600.0, audio=None, subs=None, aid=None, sid=None, gen=None) -> None:
        self._emit(self.loaded, duration, list(audio or []), list(subs or []), aid, sid, gen=gen)

    def fake_position(self, p: float, gen=None) -> None:
        self._emit(self.position, p, gen=gen)

    def fake_paused(self, b: bool) -> None:
        self.paused_changed.emit(b)

    def fake_eof(self, gen=None) -> None:
        self._emit(self.ended, "eof", gen=gen)

    def fake_error(self, msg: str = "boom", gen=None) -> None:
        """Like the real engine: error(msg) and ended("error")."""
        self._emit(self.error, msg, gen=gen)
        self._emit(self.ended, "error", gen=gen)

    # ---- EngineProtocol ----
    def load(self, path, start=0.0, paused=True, hwdec=True):
        self.generation += 1
        self._rec("load", path, start=start, paused=paused, hwdec=hwdec)
    def play(self): self._rec("play")
    def pause(self): self._rec("pause")

    def stop(self):
        self._rec("stop")
        self.ended.emit("stopped")

    def seek_absolute(self, s): self._rec("seek_absolute", s)
    def seek_relative(self, s): self._rec("seek_relative", s)
    def frame_step(self): self._rec("frame_step")
    def frame_back_step(self): self._rec("frame_back_step")
    def set_speed(self, x): self._rec("set_speed", x)
    def set_volume(self, v): self._rec("set_volume", v)
    def set_mute(self, b): self._rec("set_mute", b)
    def set_audio_track(self, track_id): self._rec("set_audio_track", track_id)
    def set_sub_track(self, track_id): self._rec("set_sub_track", track_id)
    def set_sub_visible(self, b): self._rec("set_sub_visible", b)
    def set_sub_margin(self, units): self._rec("set_sub_margin", units)
    def add_external_sub(self, path, title=None, lang=None):
        self._rec("add_external_sub", path, title=title, lang=lang)
        if self.reject_subs:
            return None
        self._next_sid += 1
        return self._next_sid

    def remove_sub(self, track_id): self._rec("remove_sub", track_id)
    def set_sub_delay(self, ms): self._rec("set_sub_delay", ms)
    def set_sub_scale(self, pct): self._rec("set_sub_scale", pct)
    def show_osd(self, text, ms=1500): self._rec("show_osd", text, ms)
    def start_level_meter(self): self._rec("start_level_meter")
    def stop_level_meter(self): self._rec("stop_level_meter")
    def fake_level(self, v: float) -> None:
        self.level.emit(v)

    def show_hold_indicator(self, text): self._rec("show_hold_indicator", text)
    def clear_hold_indicator(self): self._rec("clear_hold_indicator")

    def info(self) -> dict:
        return {"hwdec-current": "no", "codec": "", "size": (0, 0), "dropped": 0}

    def attach_render(self, get_proc_address): self._rec("attach_render")
    def render(self, fbo, w, h): self._rec("render", fbo, w, h)
    def detach_render(self): self._rec("detach_render")


A1 = Track(1, "eng", None, "ac3", "5.1", default=True)
A2 = Track(2, "ara", None, "aac", "stereo")
S1 = Track(1, "eng", "SDH", "subrip", default=True)
S2 = Track(2, "ara", None, "subrip")
S3 = Track(3, "fre", None, "subrip")
