"""QA #5 / #20: engine events of a previous file never touch the current one; a hardware stall right after a load or
a resume from sleep never persists the per-file software flag."""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from hplayer.core.types import PlayState
from tests.fakes import FakeEngine
from tests.test_controller_playback import Env


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.store.close()


def two_files(env):
    a, b = env.file("a.mp4"), env.file("b.mp4")
    env.ctrl.open(a)
    gen_a = env.eng.generation
    env.ctrl.open(b)
    assert env.eng.generation == gen_a + 1
    return a, b, gen_a


def test_stale_loaded_of_previous_file_is_ignored(env):
    a, b, ga = two_files(env)
    env.eng.fake_loaded(100.0, gen=ga)
    assert env.ctrl._awaiting_load and env.ctrl._state == PlayState.LOADING
    assert env.eng.count("play") == 0
    env.eng.fake_loaded(200.0)                       # B's own
    assert env.state == PlayState.PLAYING and env.ctrl._duration == 200.0


def test_stale_error_does_not_trigger_software_retry_or_persist_flag(env):
    a, b, ga = two_files(env)
    env.eng.fake_error("A failed", gen=ga)
    assert env.eng.count("load") == 2                # no software reload of B
    assert env.eng.of("load")[-1][1]["hwdec"] is True
    assert not env.fatals
    env.eng.fake_loaded(200.0)
    assert env.saved(b) is None or not env.saved(b).needs_software
    assert not env.ctrl._needs_sw


def test_stale_eof_and_position_are_ignored(env):
    a, b, ga = two_files(env)
    env.eng.fake_loaded(200.0)
    env.eng.fake_position(10.0)
    env.eng.fake_position(999.0, gen=ga)
    env.eng.fake_eof(gen=ga)
    assert env.ctrl._position == 10.0 and env.state == PlayState.PLAYING


def test_stale_position_while_b_still_loading_is_ignored(env):
    a, b, ga = two_files(env)
    env.eng.fake_position(55.0, gen=ga)
    assert env.ctrl._position == 0.0


def test_current_generation_error_still_retries_in_software(env):
    a, b, ga = two_files(env)
    env.eng.fake_loaded(200.0)                       # B's own load, then its decoder dies
    env.eng.fake_error("B failed")                   # current generation
    assert env.eng.of("load")[-1][1]["hwdec"] is False


# ---- watchdog: resume from sleep / right after a load -------------------------------------------------------
def test_tick_gap_resets_the_watchdog_instead_of_firing(env):
    p = env.file()
    env.start(p)
    env.play_to(50.0)
    env.ctrl.tick()
    env.clock.advance(120.0)                         # laptop slept: next tick comes 2 minutes later
    env.ctrl.tick()
    assert env.eng.count("load") == 1 and not env.ctrl._sw_dirty and not env.ctrl._needs_sw
    # the watchdog works again afterwards: a real stall is still caught
    for _ in range(7):
        env.clock.advance(1.0)
        env.ctrl.tick()
    assert env.eng.count("load") == 2 and env.eng.of("load")[-1][1]["hwdec"] is False


def test_watchdog_gap_unit():
    from hplayer.core.hw_watchdog import HwWatchdog
    from tests.fakes import FakeClock
    c = FakeClock()
    w = HwWatchdog(c, stall_s=5.0)
    w.start()
    w.on_position(1.0)
    w.note_tick()
    c.advance(60)
    assert w.note_tick() is True and not w.is_stalled()
    c.advance(1)
    assert w.note_tick() is False


def test_stall_within_5s_of_a_load_does_not_persist_flag(env):
    p = env.file()
    env.start(p)
    env.ctrl._wd.stall_s = 1.0                       # watchdog fires quickly, the load is still fresh
    env.play_to(10.0)
    env.ctrl.tick()
    env.clock.advance(2.0)
    env.ctrl.tick()
    assert env.eng.count("load") == 1 and not env.ctrl._sw_dirty
    assert env.saved(p) is None or not env.saved(p).needs_software


# ---- real libmpv ------------------------------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "test_media"
needs_media = pytest.mark.skipif(
    not ((ROOT / "vendor" / "libmpv-2.dll").exists() and (MEDIA / "h264.mp4").exists()
         and (MEDIA / "noaudio_nosubs.mp4").exists()), reason="libmpv or test media missing")


def _pump(qapp, cond, timeout=15.0):
    import time
    end = time.time() + timeout
    while time.time() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    qapp.processEvents()
    return cond()


@needs_media
def test_real_engine_ignores_stale_events_of_previous_entry(qapp):
    from hplayer.engine.player import PlayerEngine
    eng = PlayerEngine(dict(vo="null", ao="null"))
    try:
        seen = {"err": [], "ended": [], "loaded": [], "pos": []}
        eng.error.connect(seen["err"].append)
        eng.ended.connect(seen["ended"].append)
        eng.loaded.connect(lambda *a: seen["loaded"].append(a))
        eng.position.connect(seen["pos"].append)
        eng.load(str(MEDIA / "h264.mp4"))
        old = eng.current_entry
        gen_a = eng.generation
        eng.load(str(MEDIA / "noaudio_nosubs.mp4"))
        assert eng.generation == gen_a + 1 and eng.current_entry != old
        assert _pump(qapp, lambda: len(seen["loaded"]) >= 1)
        n_loaded, n_pos = len(seen["loaded"]), len(seen["pos"])
        eng._s_end_file.emit("error", "late error of A", old)
        eng._s_end_file.emit("eof", "", old)
        eng._s_file_loaded.emit(old)
        eng._s_position.emit(777.0, old)
        _pump(qapp, lambda: False, timeout=0.3)
        assert not seen["err"] and "error" not in seen["ended"] and "eof" not in seen["ended"]
        assert len(seen["loaded"]) == n_loaded and 777.0 not in seen["pos"]
        # ...while an event of the current entry still passes
        eng._s_end_file.emit("error", "real", eng.current_entry)
        _pump(qapp, lambda: bool(seen["err"]))
        assert seen["err"] == ["real"]
    finally:
        eng.shutdown()


@needs_media
def test_real_open_a_then_b_immediately_ends_playing_with_hardware_decoding(qapp):
    import random
    import time

    from hplayer.controller.playback import PlaybackController
    from hplayer.core.store import Store
    from hplayer.engine.player import PlayerEngine
    from tests.fakes import FakeClock

    class Clock:
        def now(self):
            return time.time()

    eng = PlayerEngine(dict(vo="null", ao="null"))
    store = Store(":memory:")
    ctrl = PlaybackController(eng, store, Clock())
    a, b = str(MEDIA / "h264.mp4"), str(MEDIA / "noaudio_nosubs.mp4")
    try:
        rnd = random.Random(5)
        for i in range(12):
            ctrl.open(a)
            if i % 3:
                _pump(qapp, lambda: False, timeout=rnd.random() * 0.15)
            ctrl.open(b)
            assert _pump(qapp, lambda: ctrl._state == PlayState.PLAYING and not ctrl._awaiting_load)
            assert ctrl._hw and not ctrl._needs_sw and not ctrl._sw_dirty and ctrl.current_path == os.path.abspath(b)
            st = os.stat(b)
            from hplayer.core.types import FileKey
            e = store.get(FileKey(os.path.abspath(b), st.st_size, st.st_mtime))
            assert e is None or not e.needs_software
    finally:
        ctrl.shutdown()
        eng.shutdown()
