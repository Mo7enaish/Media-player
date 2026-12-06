"""PlayerEngine against real libmpv + generated test media (skipped if either is missing).

vo/ao are nulled (no window / sound device); the decoder, seeking, filters and
track code paths are the real ones. Rendering is covered by spikes/render_spike.py.
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "test_media"
from tests.arabic import AR_DIR, AR_FILE  # noqa: E402
AR_PATH = MEDIA / AR_DIR / AR_FILE

if not (ROOT / "vendor" / "libmpv-2.dll").exists():
    pytest.skip("vendor/libmpv-2.dll missing", allow_module_level=True)
if not (MEDIA / "h264.mp4").exists():
    pytest.skip("test_media missing (run scripts/make_test_media.py)", allow_module_level=True)

from hplayer.engine.player import PlayerEngine  # noqa: E402

FPS = 25.0
FRAME = 1.0 / FPS


def wait_until(cond, timeout=10.0, step=0.02):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(step)
    return cond()


@pytest.fixture
def eng(qapp):
    e = PlayerEngine(dict(vo="null", ao="null"))
    yield e
    e.shutdown()


def open_paused(e, path, start=0.0, hwdec=True):
    e.load(str(path), start=start, paused=True, hwdec=hwdec)
    assert wait_until(lambda: e.mpv.duration and e.mpv.time_pos is not None, 15), "file did not load"
    wait_until(lambda: e.mpv.estimated_frame_number is not None)
    settled_time(e, quiet=0.5)


def settled_time(e, quiet=0.25, timeout=15.0):
    """time-pos once it has stopped changing."""
    last, since = None, time.time()
    end = time.time() + timeout
    while time.time() < end:
        t = e.mpv.time_pos
        if t != last:
            last, since = t, time.time()
        elif time.time() - since >= quiet:
            return t
        time.sleep(0.02)
    return last


def step_settled(e, prev, quiet=0.4):
    """Wait for time-pos to leave `prev`, then settle (slow 4K decode on a null VO)."""
    wait_until(lambda: e.mpv.time_pos is not None and abs(e.mpv.time_pos - prev) > 0.005, 20)
    return settled_time(e, quiet=quiet)


def frame_no(e):
    return round(settled_time(e) * FPS)


VIDEOS = ["h264.mp4", "hevc8.mkv", "hevc10.mkv", "hevc4k10_longgop.mkv"]


@pytest.mark.parametrize("name", VIDEOS)
def test_frame_step_forward_and_back(eng, name):
    open_paused(eng, MEDIA / name, start=3.0)
    n0 = frame_no(eng)
    assert n0 == 75
    eng.frame_step()
    assert step_settled(eng, n0 * FRAME) == pytest.approx((n0 + 1) * FRAME, abs=0.005)
    eng.frame_step()
    assert step_settled(eng, (n0 + 1) * FRAME) == pytest.approx((n0 + 2) * FRAME, abs=0.005)
    assert eng.mpv.pause is True

    t = settled_time(eng)
    for expect in (n0 + 1, n0, n0 - 1):   # the last one crosses the 3.00 s boundary
        eng.frame_back_step()
        t = step_settled(eng, t)
        assert t == pytest.approx(expect * FRAME, abs=0.005)
        assert wait_until(lambda: eng._back_since is None, 20)


def test_back_step_pauses_first(eng):
    open_paused(eng, MEDIA / "h264.mp4", start=3.0)
    eng.play()
    assert wait_until(lambda: eng.mpv.pause is False)
    eng.frame_back_step()
    assert wait_until(lambda: eng.mpv.pause is True)


def test_held_back_step_repeats_are_dropped(eng):
    open_paused(eng, MEDIA / "hevc4k10_longgop.mkv", start=8.0)
    n0 = frame_no(eng)
    t0 = n0 * FRAME
    for _ in range(12):               # a held ',' key: 12 repeats in a burst
        eng.frame_back_step()
    moved = n0 - round(step_settled(eng, t0, quiet=1.0) * FPS)
    assert wait_until(lambda: eng._back_since is None, 30)
    assert 1 <= moved < 12, f"expected dropped repeats, moved {moved} frames"
    # the engine must accept a new back-step once the first finished
    t1 = settled_time(eng)
    eng.frame_back_step()
    step_settled(eng, t1, quiet=1.0)
    assert n0 - frame_no(eng) == moved + 1


def test_arabic_path_loads(eng, qtbot):
    assert AR_PATH.exists()
    with qtbot.waitSignal(eng.loaded, timeout=15000) as blocker:
        eng.load(str(AR_PATH), paused=True)
    duration = blocker.args[0]
    assert duration and duration > 1


@pytest.mark.parametrize("speed", [0.25, 0.5, 1.5, 2.0, 3.0, 4.0])
def test_speed_with_audio(eng, speed):
    eng.load(str(MEDIA / "hevc8.mkv"), paused=False)
    assert wait_until(lambda: eng.mpv.audio_pts is not None and eng.mpv.time_pos is not None, 15)
    eng.set_speed(speed)
    assert eng.mpv.speed == pytest.approx(speed)
    time.sleep(0.6)  # let the filter chain reconfigure

    af = eng.mpv.af
    assert any(f.get("name") == "scaletempo2" for f in af), af
    assert eng.mpv.mute is False

    a0, w0 = eng.mpv.audio_pts, time.time()
    time.sleep(1.0)
    a1, w1 = eng.mpv.audio_pts, time.time()
    assert a0 is not None and a1 is not None and a1 > a0, "audio-pts did not advance"
    rate = (a1 - a0) / (w1 - w0)
    assert rate == pytest.approx(speed, rel=0.35), f"audio ran at {rate:.2f}x, expected {speed}x"
    # filter still in place after playing at this speed, and nothing complained
    assert any(f.get("name") == "scaletempo2" for f in eng.mpv.af)
    bad = [ln for ln in eng.log_lines
           if "scaletempo2" in ln.lower() and any(k in ln.lower() for k in ("mut", "warn", "error", "fatal"))]
    assert not bad, bad
    assert eng.mpv.core_idle is False


@pytest.mark.parametrize("speed", [0.25, 1.0, 2.0, 4.0])
def test_speed_with_audio_and_level_meter(eng, qapp, speed):
    """Audio mode's measuring filter (astats, added AFTER scaletempo2) must not disturb pitch-corrected speeds."""
    got = []
    eng.level.connect(got.append)
    eng.load(str(MEDIA / "audio" / "nocover.mp3"), paused=False)
    assert wait_until(lambda: eng.mpv.audio_pts is not None and eng.mpv.time_pos is not None, 15)
    eng.start_level_meter()
    af = eng.mpv.af
    assert [f["name"] for f in af] == ["lavfi", "scaletempo2"] and af[0]["label"] == "lvl"   # mpv wants lavfi BEFORE the speed filter
    eng.set_speed(speed)
    end = time.time() + 0.8
    while time.time() < end:                      # the meter polls on the Qt thread
        qapp.processEvents()
        time.sleep(0.01)
    assert eng.mpv.mute is False and eng.mpv.speed == pytest.approx(speed)
    a0, w0 = eng.mpv.audio_pts, time.time()
    end = time.time() + 1.0
    while time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)
    a1, w1 = eng.mpv.audio_pts, time.time()
    assert a1 > a0, "audio-pts did not advance"
    assert (a1 - a0) / (w1 - w0) == pytest.approx(speed, rel=0.4)
    assert any(f.get("name") == "scaletempo2" for f in eng.mpv.af) and got
    bad = [ln for ln in eng.log_lines if any(k in ln.lower() for k in ("scaletempo2", "astats", "lavfi"))
           and any(k in ln.lower() for k in ("mut", "warn", "error", "fatal"))]
    assert not bad, bad
    eng.stop_level_meter()
    assert [f["name"] for f in eng.mpv.af] == ["scaletempo2"]


@pytest.mark.parametrize("name", ["corrupt.mkv", "notvideo.mkv"])
def test_unplayable_files_error(eng, qtbot, name):
    errors, ended = [], []
    eng.error.connect(errors.append)
    eng.ended.connect(ended.append)
    eng.load(str(MEDIA / name), paused=True)
    qtbot.waitUntil(lambda: bool(errors), timeout=10000)
    assert errors[0]
    qtbot.waitUntil(lambda: "error" in ended, timeout=2000)


def test_multi_tracks(eng, qtbot):
    with qtbot.waitSignal(eng.loaded, timeout=15000) as blocker:
        eng.load(str(MEDIA / "multi.mkv"), paused=True)
    duration, audio, subs, aid, sid = blocker.args
    assert duration == pytest.approx(20.0, abs=0.5)
    assert [t.lang for t in audio] == ["ara", "eng"]
    assert [t.title for t in audio] == ["Arabic", "English"]
    assert [t.lang for t in subs] == ["ara", "eng", "eng"]
    assert subs[2].title == "SDH"
    assert len(audio) == 2 and len(subs) == 3
    assert aid == audio[0].id and sid == subs[0].id

    eng.set_audio_track(2)
    eng.set_sub_track(None)
    assert wait_until(lambda: eng.mpv.aid == 2)
    assert wait_until(lambda: eng.mpv.sid in (False, "no", None))


def test_software_decode_option_and_info(eng):
    open_paused(eng, MEDIA / "h264.mp4", hwdec=False)
    assert eng.mpv.hwdec in ("no", ["no"])
    info = eng.info()
    assert info["size"] == (1920, 1080)
    assert set(info) == {"hwdec-current", "codec", "size", "dropped"}
    assert info["dropped"] >= 0


def test_osd_options_match_ui_spec(eng):
    m = eng.mpv
    assert m.osd_font == "Sora" and m.osd_bold and m.osd_scale_by_window
    assert m.osd_margin_x == 26 and m.osd_margin_y == 22
    assert m.osd_font_size == 41     # measured against the mockup's 30 px "+30 s" at 1280x800
