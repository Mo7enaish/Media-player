"""QA #7: every shutdown step runs even when an earlier one raises; mpv is always terminated; engine calls after
shutdown are safe no-ops."""
from __future__ import annotations

from pathlib import Path

import pytest

from hplayer.ui import main_window as mw
from tests.test_ui_mainwindow import Env

ROOT = Path(__file__).resolve().parent.parent

STEPS = ["controller", "thumbs", "waveforms", "stage", "meter", "release_icons", "surface", "engine_stop_meter"]


class Spy:
    def __init__(self):
        self.n = 0

    def shutdown(self):
        self.n += 1


@pytest.mark.parametrize("failing", ["controller", "thumbs", "waveforms", "stage", "meter", "release_icons", "surface"])
def test_close_runs_every_step_when_one_raises(qtbot, tmp_path, monkeypatch, failing, capsys):
    env = Env(qtbot, tmp_path)
    win, eng = env.win, env.eng
    win.thumbs, win.waveforms = Spy(), Spy()
    calls = []
    eng.shutdown = lambda: calls.append("engine")           # spy: FakeEngine has no shutdown of its own

    def wrap(obj, name, label):
        orig = getattr(obj, name)

        def f(*a, **k):
            calls.append(label)
            if failing == label:
                raise RuntimeError(f"boom in {label}")
            return orig(*a, **k)
        monkeypatch.setattr(obj, name, f)

    wrap(win.controller, "shutdown", "controller")
    wrap(win.thumbs, "shutdown", "thumbs")
    wrap(win.waveforms, "shutdown", "waveforms")
    wrap(win.stage, "hide_now", "stage")
    wrap(eng, "stop_level_meter", "meter")
    wrap(win.surface, "shutdown_render", "surface")
    if failing == "release_icons":
        def boom():
            calls.append("release_icons")
            raise RuntimeError("boom in release_icons")
        monkeypatch.setattr(mw, "release_icons", boom)
    assert win.close()
    assert not win.isVisible()
    assert "engine" in calls, f"engine.shutdown skipped after {failing} raised: {calls}"
    assert calls.count("engine") == 1
    for label in ("controller", "thumbs", "waveforms", "stage", "meter", "surface"):
        assert label in calls
    assert f"boom in {failing}" in capsys.readouterr().err


def test_close_still_terminates_engine_when_all_steps_raise(qtbot, tmp_path, monkeypatch):
    env = Env(qtbot, tmp_path)
    win = env.win
    boom = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x"))
    monkeypatch.setattr(win.controller, "shutdown", boom)
    monkeypatch.setattr(win.stage, "hide_now", boom)
    monkeypatch.setattr(win.surface, "shutdown_render", boom)
    monkeypatch.setattr(mw, "release_icons", boom)
    done = []
    env.eng.shutdown = lambda: done.append(1)
    win.close()
    assert done == [1]


# ---- real engine ------------------------------------------------------------------------------------------------
needs_dll = pytest.mark.skipif(not (ROOT / "vendor" / "libmpv-2.dll").exists(), reason="libmpv missing")


@needs_dll
def test_engine_calls_after_shutdown_do_not_raise(qapp):
    from hplayer.engine.player import PlayerEngine
    eng = PlayerEngine(dict(vo="null", ao="null"))
    eng.shutdown()
    eng.shutdown()                                           # idempotent
    eng.set_sub_margin(30)
    eng.set_speed(1.5); eng.set_volume(3); eng.set_mute(True)
    eng.set_audio_track(1); eng.set_sub_track(None); eng.set_sub_visible(True)
    eng.set_sub_delay(10); eng.set_sub_scale(110)
    eng.load("x.mkv"); eng.play(); eng.pause(); eng.stop()
    eng.seek_absolute(1); eng.seek_relative(1); eng.frame_step(); eng.frame_back_step()
    eng.show_osd("hi"); eng.show_hold_indicator("x"); eng.clear_hold_indicator()
    eng.start_level_meter(); eng.stop_level_meter(); eng._meter_poll()
    assert eng.add_external_sub("a.srt") is None
    eng.remove_sub(1)
    assert isinstance(eng.info(), dict) and isinstance(eng.media_info(), dict)
    eng.render(0, 10, 10)
    eng._on_file_loaded(0); eng._on_end_file("error", "x", 0); eng._on_position(1.0, 0)


@needs_dll
def test_engine_shutdown_terminates_mpv_even_if_render_detach_raises(qapp):
    from hplayer.engine.player import PlayerEngine
    eng = PlayerEngine(dict(vo="null", ao="null"))
    real = eng._mpv
    terminated = []

    class Proxy:
        def __getattr__(self, n):
            return getattr(real, n)

        def terminate(self):
            terminated.append(1)
            real.terminate()
    eng._mpv = Proxy()
    eng.detach_render = lambda: (_ for _ in ()).throw(RuntimeError("gl context gone"))
    eng.shutdown()
    assert terminated == [1]


def test_controller_shutdown_continues_after_a_failing_step(tmp_path, monkeypatch):
    from tests.test_controller_playback import Env as CEnv
    e = CEnv(tmp_path)
    p = e.file()
    e.start(p)
    monkeypatch.setattr(e.ctrl, "_save", lambda **k: (_ for _ in ()).throw(RuntimeError("disk")))
    e.eng.clear_calls()
    e.ctrl.shutdown()
    assert e.eng.count("stop") == 1
    e.store.close()
