"""Audio mode foundation: detection (pure + real mpv), peaks (real PyAV on generated signals), cache, service,
cover art, level_at and the seek / bar maths. No widgets."""
from __future__ import annotations

import math
import os
import struct
import threading
import time
import wave
from pathlib import Path

import pytest
from PySide6.QtGui import QImage

from hplayer.core import waveform as W
from hplayer.engine import waveform as EW
from hplayer.engine.waveform import Cancelled, WaveformError, WaveformService

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "test_media"
AUDIO = MEDIA / "audio"
from tests.arabic import AR_DIR, AR_TITLE_TAG, AR_TEXT  # noqa: E402

needs_av = pytest.importorskip("av")


# ======================================================================= detection (pure)
A = {"type": "audio", "codec": "aac"}
V = {"type": "video", "codec": "h264", "demux-fps": 25.0}


@pytest.mark.parametrize("tracks,expected", [
    ([], False),
    (None, False),
    ([A], True),
    ([V], False),                                                          # no audio
    ([A, V], False),                                                       # real video
    ([V, A], False),
    ([A, {"type": "video", "codec": "png", "albumart": True}], True),      # mpv albumart
    ([A, {"type": "video", "codec": "mjpeg", "attached_pic": True}], True),
    ([A, {"type": "video", "codec": "h264", "image": True}], True),        # mpv still image
    ([A, {"type": "video", "codec": "mjpeg"}], True),                      # single-frame image codec, no fps
    ([A, {"type": "video", "codec": "mjpeg", "demux-fps": 1.0}], True),
    ([A, {"type": "video", "codec": "bmp", "demux-fps": 0}], True),
    ([A, {"type": "video", "codec": "mjpeg", "demux-fps": 25.0}], False),  # motion-jpeg video is real video
    ([A, {"type": "video", "codec": "png", "demux-fps": 30.0}], False),
    ([A, {"type": "video", "codec": "h264"}], False),                      # h264 without fps is still video
    ([A, {"type": "sub", "codec": "subrip"}], True),
    ([A, {"type": "video", "codec": "png", "albumart": True}, V], False),  # cover + real video
    ([{"type": "sub"}], False),
])
def test_is_audio_only_table(tracks, expected):
    assert W.is_audio_only(tracks) is expected


def test_has_embedded_cover():
    cover = {"type": "video", "codec": "png", "albumart": True}
    assert W.has_embedded_cover([A, cover])
    assert not W.has_embedded_cover([A, dict(cover, external=True)])       # cover.jpg found beside the file
    assert not W.has_embedded_cover([A])
    assert not W.has_embedded_cover([A, V])


def test_extract_tags_variants():
    assert W.extract_tags({"title": "T", "artist": "A", "album": "B"}) == {"title": "T", "artist": "A", "album": "B"}
    assert W.extract_tags({"TITLE": "T", "ARTIST": "A", "ALBUM": "B"}) == {"title": "T", "artist": "A", "album": "B"}
    assert W.extract_tags({"TIT2": "T", "TPE1": "A", "TALB": "B"}) == {"title": "T", "artist": "A", "album": "B"}
    assert W.extract_tags({"Title": " T ", "album_artist": "AA"}) == {"title": "T", "artist": "AA", "album": ""}
    assert W.extract_tags({"artist": "A", "album_artist": "AA"})["artist"] == "A"        # artist wins
    assert W.extract_tags(None) == {"title": "", "artist": "", "album": ""}
    assert W.extract_tags({"title": None}) == {"title": "", "artist": "", "album": ""}


def test_build_media_info():
    info = W.build_media_info([A, {"type": "video", "codec": "png", "albumart": True}], {"TITLE": "x"})
    assert info == {"title": "x", "artist": "", "album": "", "audio_only": True, "has_cover": True}


# ======================================================================= pure peak helpers
def test_normalize_peaks_scales_by_max_with_floor():
    assert W.normalize_peaks([0.1, 0.5, 0.25]) == pytest.approx([0.2, 1.0, 0.5])
    quiet = W.normalize_peaks([0.0, 0.005, 0.0])                    # below the floor: stays flat, not blown up
    assert max(quiet) == pytest.approx(0.005 / W.NORM_FLOOR) and max(quiet) < 0.3
    assert W.normalize_peaks([0.0, 0.0]) == [0.0, 0.0]               # silence
    assert W.normalize_peaks([]) == []
    assert W.normalize_peaks([float("nan"), 2.0, -1.0]) == [0.0, 1.0, 0.0]


def test_display_curve_compresses_but_keeps_ends():
    c = W.display_curve([0.0, 0.25, 1.0])
    assert c == pytest.approx([0.0, 0.5, 1.0])
    assert W.display_curve([0.25], gamma=1.0) == [0.25]


def test_pool_max_keeps_spikes():
    v = [0.0] * 100
    v[37] = 1.0
    out = W.pool_max(v, 10)
    assert len(out) == 10 and max(out) == 1.0 and sum(1 for x in out if x) == 1
    assert W.pool_max([1, 2, 3], 10) == [1, 2, 3]


def test_cache_roundtrip_and_bad_data():
    peaks = [0.0, 0.25, 0.5, 1.0]
    got, dur = W.decode_peaks(W.encode_peaks(peaks, 12.5))
    assert got == pytest.approx(peaks, abs=1e-4) and dur == pytest.approx(12.5)
    assert W.decode_peaks(W.encode_peaks(peaks, None))[1] is None
    assert W.decode_peaks(b"") is None
    assert W.decode_peaks(b"XXXX" + b"\0" * 20) is None
    assert W.decode_peaks(W.encode_peaks(peaks, 1.0)[:-1]) is None   # truncated
    assert len(W.encode_peaks([0.5] * 2000, 1.0)) == 16 + 4000        # compact: 16-byte header + uint16 per peak


def test_cache_key_changes_with_size_and_mtime():
    k = W.path_key("C:/a.mp3", 100, 1.5)
    assert k == W.path_key("C:/a.mp3", 100, 1.5)
    assert k != W.path_key("C:/a.mp3", 101, 1.5) and k != W.path_key("C:/a.mp3", 100, 2.5)
    assert k != W.path_key("C:/b.mp3", 100, 1.5)


def test_evict_oldest():
    files = [(f"f{i}", float(i)) for i in range(10)]
    assert W.evict(files, 10) == []
    assert W.evict(files, 7) == ["f0", "f1", "f2"]


# ======================================================================= level_at
def test_level_at_window_and_edges():
    peaks = [0.0] * 50 + [1.0] * 50
    assert W.level_at(peaks, 10, 100) == 0.0
    assert W.level_at(peaks, 90, 100) == 1.0
    mid = W.level_at(peaks, 50, 100)                       # straddles the step
    assert 0.2 < mid < 0.8
    assert W.level_at(peaks, 5, 0) == 0.0 and W.level_at([], 5, 10) == 0.0 and W.level_at(peaks, 5, None) == 0.0
    assert W.level_at(peaks, 1e9, 100) == 1.0              # position past the end clamps
    assert W.level_at(peaks, -5, 100) == 0.0


def test_level_at_attack_release_smoothing():
    peaks = [0.0] * 50 + [1.0] * 50
    st = W.LevelState()
    ups = [W.level_at(peaks, 90, 100, st, attack=0.5, release=0.1) for _ in range(4)]
    assert ups == pytest.approx([0.5, 0.75, 0.875, 0.9375])          # fast rise, monotone, approaches 1
    downs = [W.level_at(peaks, 10, 100, st, attack=0.5, release=0.1) for _ in range(3)]
    assert downs[0] == pytest.approx(0.9375 * 0.9)                   # slow fall
    assert downs[0] > downs[1] > downs[2] > 0.6
    st2 = W.LevelState()
    assert W.level_at(peaks, 90, 100, st2, attack=1.0, release=1.0) == 1.0   # no smoothing
    for v in ups + downs:
        assert 0.0 <= v <= 1.0


# ======================================================================= seek mapping / bars
@pytest.mark.parametrize("width,duration,margin", [(800, 3600.0, 0), (800, 3600.0, 12), (1600, 95.5, 24), (37, 10.0, 0)])
def test_x_time_roundtrip(width, duration, margin):
    for t in (0.0, duration * 0.25, duration * 0.5, duration):
        x = W.time_to_x(t, width, duration, margin)
        assert margin <= x <= width - margin
        assert W.x_to_time(x, width, duration, margin) == pytest.approx(t, abs=1e-6)
    for x in (-50, margin - 1, width + 99):                        # clamped
        assert 0.0 <= W.x_to_time(x, width, duration, margin) <= duration
    assert W.x_to_time(margin, width, duration, margin) == 0.0
    assert W.x_to_time(width - margin, width, duration, margin) == pytest.approx(duration)


def test_x_time_degenerate():
    assert W.x_to_time(10, 100, None) == 0.0 and W.x_to_time(10, 100, 0) == 0.0
    assert W.x_to_time(10, 0, 100) == 0.0 and W.x_to_time(10, 20, 100, margin=10) == 0.0
    assert W.time_to_x(5, 100, None, 3) == 3.0 and W.time_to_x(5, 0, 100) == 0.0
    assert W.time_to_x(-5, 100, 10) == 0.0 and W.time_to_x(99, 100, 10) == 100.0


@pytest.mark.parametrize("width", [1, 4, 5, 6, 100, 640, 1280, 1920, 3840, 2560 * 2, 20000])
def test_bars_for_width_counts_and_range(width):
    peaks = [(i % 7) / 6.0 for i in range(2000)]
    bars = W.bars_for_width(width, peaks)
    assert len(bars) == max(1, (width + 2) // 5)
    assert all(0.0 <= b <= 1.0 for b in bars)
    assert (len(bars) * 3 + (len(bars) - 1) * 2 <= width) or len(bars) == 1       # they fit


def test_bars_max_pooling_preserves_peaks():
    peaks = [0.1] * 2000
    peaks[1234] = 1.0
    for width in (100, 333, 1200, 1999):
        assert max(W.bars_for_width(width, peaks)) == 1.0
    assert W.bars_for_width(640, [0.0] * 2000) == [0.0] * 128


def test_bars_hidpi_scales_with_device_pixels():
    peaks = [0.5] * 2000
    n1 = len(W.bars_for_width(800, peaks, bar_w=3, gap=2))
    n2 = len(W.bars_for_width(1600, peaks, bar_w=6, gap=4))        # 2x device pixels, bar sizes doubled
    assert abs(n1 - n2) <= 1
    assert len(W.bars_for_width(1600, peaks, bar_w=3, gap=2)) > 2 * n1 - 5       # same bar size: more bars


def test_bars_fewer_peaks_than_bars_step_upsamples():
    bars = W.bars_for_width(1000, [0.2, 0.9, 0.4])                 # 200 bars from 3 peaks
    assert len(bars) == 200
    assert set(bars) == {0.2, 0.9, 0.4}                            # no interpolated values
    assert bars[0] == 0.2 and bars[-1] == 0.4
    assert bars == sorted(bars, key=bars.index) and bars[:66] == [0.2] * 66
    assert W.bars_for_width(100, []) == [0.0] * 20
    assert W.bars_for_width(0, [0.5]) == []
    assert W.bar_index_at(0, 100, 10) == 0 and W.bar_index_at(100, 100, 10) == 9 and W.bar_index_at(50, 100, 10) == 5


# ======================================================================= PyAV peaks on generated signals
def write_wav(path: Path, segments, rate: int = 8000, freq: float = 1000.0) -> Path:
    """segments = [(seconds, amplitude 0..1)], mono 16-bit sine."""
    frames = bytearray()
    n = 0
    for secs, amp in segments:
        for _ in range(int(secs * rate)):
            frames += struct.pack("<h", int(amp * 32767 * math.sin(2 * math.pi * freq * n / rate)))
            n += 1
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return path


def test_peaks_follow_known_envelope(tmp_path):
    p = write_wav(tmp_path / "steps.wav", [(4, 0.2), (2, 0.0), (4, 0.8)])           # 10 s
    peaks, dur = EW.pyav_peaks(str(p))
    assert len(peaks) == 2000
    assert dur == pytest.approx(10.0, abs=0.05)
    assert max(peaks) == pytest.approx(1.0)                                         # normalised by the global max
    a, b, c = peaks[:700], peaks[850:1150], peaks[1300:]
    assert sum(a) / len(a) == pytest.approx(0.25, abs=0.05)                         # 0.2 / 0.8
    assert max(b) < 0.02                                                            # the silent gap stays at the bottom
    assert sum(c) / len(c) == pytest.approx(1.0, abs=0.05)
    assert all(0.0 <= x <= 1.0 for x in peaks)


def test_peaks_two_thousand_for_any_normal_length(tmp_path):
    for secs in (12, 31):
        p = write_wav(tmp_path / f"t{secs}.wav", [(secs, 0.5)])
        peaks, _ = EW.pyav_peaks(str(p))
        assert 1990 <= len(peaks) <= 2000


def test_short_and_silent_files(tmp_path):
    short = write_wav(tmp_path / "short.wav", [(0.3, 0.5)])
    peaks, dur = EW.pyav_peaks(str(short))
    assert 100 <= len(peaks) <= 2000 and dur == pytest.approx(0.3, abs=0.05) and max(peaks) == pytest.approx(1.0)
    tiny = write_wav(tmp_path / "tiny.wav", [(0.02, 0.5)])                          # 160 samples
    peaks, _ = EW.pyav_peaks(str(tiny))
    assert len(peaks) >= 1
    silent = write_wav(tmp_path / "silent.wav", [(4, 0.0)])
    peaks, _ = EW.pyav_peaks(str(silent))
    assert len(peaks) == 2000 and max(peaks) == 0.0
    hush = write_wav(tmp_path / "hush.wav", [(4, 0.004)])                           # below the floor: flat and low
    peaks, _ = EW.pyav_peaks(str(hush))
    assert max(peaks) < 0.3


def test_no_audio_and_corrupt_fail_cleanly(tmp_path):
    for name in ("noaudio_nosubs.mp4", "corrupt.mkv", "notvideo.mkv"):
        f = MEDIA / name
        if not f.exists():
            pytest.skip("test_media missing")
        with pytest.raises(WaveformError):
            EW.pyav_peaks(str(f))
    with pytest.raises(WaveformError):
        EW.pyav_peaks(str(tmp_path / "missing.mp3"))
    trunc = tmp_path / "trunc.wav"
    full = write_wav(tmp_path / "full.wav", [(4, 0.5)])
    trunc.write_bytes(full.read_bytes()[:30000])                                    # cut mid-stream: keeps what decoded
    peaks, _ = EW.pyav_peaks(str(trunc))
    assert peaks and max(peaks) == pytest.approx(1.0)


def test_unicode_path(tmp_path):
    d = tmp_path / AR_DIR
    d.mkdir()
    p = write_wav(d / (AR_TEXT + ".wav"), [(1, 0.5)])
    peaks, _ = EW.pyav_peaks(str(p))
    assert peaks and max(peaks) == pytest.approx(1.0)


def test_cancel_stops_decode(tmp_path):
    p = write_wav(tmp_path / "c.wav", [(6, 0.5)])
    with pytest.raises(Cancelled):
        EW.pyav_peaks(str(p), should_cancel=lambda: True)


def test_multiple_audio_tracks_uses_default_or_first():
    f = MEDIA / "multi.mkv"
    if not f.exists():
        pytest.skip("test_media missing")
    peaks, dur = EW.pyav_peaks(str(f))
    assert len(peaks) > 0 and dur == pytest.approx(20.0, abs=0.5)


# ======================================================================= service (fake decoder)
class FakeDecoder:
    def __init__(self, peaks=None, duration=10.0, gate: threading.Event | None = None, error: Exception | None = None):
        self.calls: list[str] = []
        self.peaks = peaks or [0.1, 0.9, 0.5]
        self.duration = duration
        self.gate = gate
        self.error = error
        self.started = threading.Event()

    def __call__(self, path, n, should_cancel):
        self.calls.append(path)
        self.started.set()
        if self.gate is not None:
            end = time.time() + 10
            while not self.gate.is_set() and time.time() < end:
                if should_cancel():
                    raise Cancelled()
                time.sleep(0.01)
        if self.error:
            raise self.error
        return list(self.peaks), self.duration


class Spy:
    def __init__(self, svc):
        self.ready, self.failed, self.cover = [], [], []
        svc.ready.connect(lambda k, p: self.ready.append((k, p)))
        svc.failed.connect(lambda k, r: self.failed.append((k, r)))
        svc.cover_ready.connect(lambda k, b: self.cover.append((k, b)))


def pump(qapp, cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        qapp.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    qapp.processEvents()
    return cond()


def settle(qapp, secs=0.15):
    end = time.time() + secs
    while time.time() < end:
        qapp.processEvents()
        time.sleep(0.005)


@pytest.fixture
def svc_factory(qapp, tmp_path):
    made = []

    def make(decoder=None, **kw):
        s = WaveformService(tmp_path / "wf", decoder or FakeDecoder(), enabled=True, **kw)
        made.append(s)
        return s
    yield make
    for s in made:
        s.shutdown()


def mkfile(tmp_path, name="a.mp3", size=100):
    p = tmp_path / name
    p.write_bytes(b"x" * size)
    return str(p)


def test_service_delivers_and_second_open_uses_cache(qapp, tmp_path, svc_factory):
    dec = FakeDecoder()
    svc = svc_factory(dec)
    spy = Spy(svc)
    f = mkfile(tmp_path)
    key = svc.request(f)
    assert pump(qapp, lambda: spy.ready)
    assert spy.ready[0][0] == key and spy.ready[0][1] == pytest.approx([0.1, 0.9, 0.5], abs=1e-3)
    assert len(dec.calls) == 1 and any(n.endswith(".wf") for n in os.listdir(tmp_path / "wf"))
    # a brand-new service (new session) reads the file cache: the decoder is not called
    svc2 = svc_factory(FakeDecoder())
    spy2 = Spy(svc2)
    svc2.request(f)
    assert pump(qapp, lambda: spy2.ready)
    assert svc2._decoder.calls == [] and spy2.ready[0][1] == pytest.approx([0.1, 0.9, 0.5], abs=1e-3)
    assert svc2.cached(f) == pytest.approx([0.1, 0.9, 0.5], abs=1e-3)
    # same service, same file again: from memory
    svc.request(f)
    assert pump(qapp, lambda: len(spy.ready) == 2) and len(dec.calls) == 1


def test_cache_invalidated_when_size_or_mtime_changes(qapp, tmp_path, svc_factory):
    dec = FakeDecoder()
    svc = svc_factory(dec)
    spy = Spy(svc)
    f = mkfile(tmp_path, size=100)
    svc.request(f)
    assert pump(qapp, lambda: len(spy.ready) == 1)
    old = set(os.listdir(tmp_path / "wf"))
    with open(f, "ab") as fh:                                   # size changes
        fh.write(b"yy")
    assert svc.cached(f) is None
    svc.request(f)
    assert pump(qapp, lambda: len(spy.ready) == 2) and len(dec.calls) == 2
    new = set(os.listdir(tmp_path / "wf"))
    assert len(new) == 1 and new != old                          # the older file of the same path was deleted
    st = os.stat(f)
    os.utime(f, (st.st_atime, st.st_mtime + 100))                # mtime changes
    svc.request(f)
    assert pump(qapp, lambda: len(spy.ready) == 3) and len(dec.calls) == 3
    assert len(os.listdir(tmp_path / "wf")) == 1


def test_cache_cap_evicts_oldest(qapp, tmp_path, svc_factory):
    svc = svc_factory(cap=3)
    spy = Spy(svc)
    paths = [mkfile(tmp_path, f"f{i}.mp3", 10 + i) for i in range(5)]
    for i, f in enumerate(paths):
        svc.request(f)
        assert pump(qapp, lambda: len(spy.ready) == i + 1)
        wf = tmp_path / "wf"
        for n in os.listdir(wf):                                  # spread mtimes so "oldest" is well defined
            if n.endswith(".wf"):
                pass
        time.sleep(0.02)
    names = [n for n in os.listdir(tmp_path / "wf") if n.endswith(".wf")]
    assert len(names) == 3
    assert svc.cached(paths[0]) is None and svc.cached(paths[1]) is None
    assert svc.cached(paths[4]) is not None


def test_stale_result_is_dropped_when_file_changes(qapp, tmp_path, svc_factory):
    gate = threading.Event()
    dec = FakeDecoder(gate=gate)
    svc = svc_factory(dec)
    spy = Spy(svc)
    a, b = mkfile(tmp_path, "a.mp3", 10), mkfile(tmp_path, "b.mp3", 20)
    ka = svc.request(a)
    assert dec.started.wait(3)
    kb = svc.request(b)                                           # user opened another file while A decodes
    gate.set()
    assert pump(qapp, lambda: spy.ready)
    settle(qapp)
    assert [k for k, _ in spy.ready] == [kb] and ka != kb         # A was never delivered
    assert not spy.failed


def test_stale_result_after_cancel_is_dropped(qapp, tmp_path, svc_factory):
    gate = threading.Event()
    dec = FakeDecoder(gate=gate)
    svc = svc_factory(dec)
    spy = Spy(svc)
    svc.request(mkfile(tmp_path))
    assert dec.started.wait(3)
    svc.cancel()                                                  # file closed
    gate.set()
    settle(qapp, 0.4)
    assert not spy.ready and not spy.failed


def test_service_deduplicates_requests(qapp, tmp_path, svc_factory):
    gate = threading.Event()
    dec = FakeDecoder(gate=gate)
    svc = svc_factory(dec)
    spy = Spy(svc)
    f = mkfile(tmp_path)
    k1 = svc.request(f)
    assert dec.started.wait(3)
    k2 = svc.request(f)
    k3 = svc.request(f)
    gate.set()
    assert pump(qapp, lambda: spy.ready)
    settle(qapp)
    assert k1 == k2 == k3 and len(dec.calls) == 1 and len(spy.ready) == 1


def test_service_failures(qapp, tmp_path, svc_factory):
    svc = svc_factory(FakeDecoder(error=WaveformError("no audio stream")))
    spy = Spy(svc)
    f = mkfile(tmp_path)
    k = svc.request(f)
    assert pump(qapp, lambda: spy.failed)
    assert spy.failed[0] == (k, "no audio stream") and not spy.ready
    svc.request(f)                                                # remembered: no second decode
    assert pump(qapp, lambda: len(spy.failed) == 2) and len(svc._decoder.calls) == 1
    svc.request(str(tmp_path / "gone.mp3"))
    assert pump(qapp, lambda: len(spy.failed) == 3) and spy.failed[2][1] == "file not found"
    boom = svc_factory(FakeDecoder(error=RuntimeError("kaboom")))
    spy2 = Spy(boom)
    boom.request(f)
    assert pump(qapp, lambda: spy2.failed) and "kaboom" in spy2.failed[0][1]


def test_service_disabled_by_env(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("HPLAYER_WAVEFORMS", "off")
    dec = FakeDecoder()
    svc = WaveformService(tmp_path / "wf", dec)
    spy = Spy(svc)
    assert not svc.enabled
    svc.request(mkfile(tmp_path))
    assert pump(qapp, lambda: spy.failed) and spy.failed[0][1] == "disabled"
    assert dec.calls == [] and not (tmp_path / "wf").exists()
    svc.shutdown()


# ======================================================================= service with the real PyAV decoder + covers
def test_service_real_decoder_and_cache(qapp, tmp_path):
    f = write_wav(tmp_path / "x.wav", [(5, 0.3), (5, 0.9)])
    svc = WaveformService(tmp_path / "wf", enabled=True)
    spy = Spy(svc)
    svc.request(str(f))
    assert pump(qapp, lambda: spy.ready, 10)
    peaks = spy.ready[0][1]
    assert len(peaks) == 2000 and peaks[500] == pytest.approx(0.3 / 0.9, abs=0.05) and peaks[1500] == pytest.approx(1.0, abs=0.02)
    svc.shutdown()
    calls = []
    real = EW.pyav_peaks
    svc2 = WaveformService(tmp_path / "wf", lambda *a: calls.append(a) or real(*a), enabled=True)
    spy2 = Spy(svc2)
    svc2.request(str(f))
    assert pump(qapp, lambda: spy2.ready) and calls == []
    assert spy2.ready[0][1] == pytest.approx(peaks, abs=2e-5)
    svc2.shutdown()


def test_cover_extraction_and_cache(qapp, tmp_path):
    f = AUDIO / "cover.m4a"
    if not f.exists():
        pytest.skip("audio fixtures missing (scripts/make_test_media.py)")
    data = EW.cover_bytes(str(f), tmp_path / "covers")
    img = QImage.fromData(data)
    assert not img.isNull() and img.width() == 320
    assert len(os.listdir(tmp_path / "covers")) == 1
    boom = lambda p: pytest.fail("extractor must not run on a cache hit")     # noqa: E731
    assert EW.cover_bytes(str(f), tmp_path / "covers", boom) == data
    assert EW.cover_bytes(str(AUDIO / "nocover.mp3"), tmp_path / "covers") is None
    for name in ("cover.mp3", "cover_attach.mkv"):
        assert not QImage.fromData(EW.cover_bytes(str(AUDIO / name), tmp_path / "covers")).isNull()


def test_service_cover_ready(qapp, tmp_path):
    f = AUDIO / "cover.m4a"
    if not f.exists():
        pytest.skip("audio fixtures missing")
    svc = WaveformService(tmp_path / "wf", FakeDecoder(), enabled=True)
    spy = Spy(svc)
    k = svc.request_cover(str(f))
    assert pump(qapp, lambda: spy.cover) and spy.cover[0][0] == k and not QImage.fromData(spy.cover[0][1]).isNull()
    svc.shutdown()


# ======================================================================= real mpv detection matrix + controller
mpv_dll = ROOT / "vendor" / "libmpv-2.dll"


@pytest.fixture
def real_engine(qapp):
    if not mpv_dll.exists() or not (AUDIO / "nocover.mp3").exists():
        pytest.skip("libmpv or audio fixtures missing")
    from hplayer.engine.player import PlayerEngine
    e = PlayerEngine(dict(vo="null", ao="null"))
    yield e
    e.shutdown()


def load_info(qapp, e, path):
    got = []
    e.loaded.connect(lambda *a: got.append(1))
    e.load(str(path), paused=True)
    assert pump(qapp, lambda: got, 15), f"{path} did not load"
    return e.media_info()


MATRIX = [
    ("audio/nocover.mp3", True, False, "Test Tone", "The Sines", "Waves"),
    ("audio/tone.flac", True, False, "Flac Tone", "Flac Artist", "Flac Album"),
    ("audio/cover.m4a", True, True, "M4A Tone", "M4A Artist", "M4A Album"),
    ("audio/cover.mp3", True, True, "Test Tone", "The Sines", "Waves"),
    ("audio/cover_attach.mkv", True, True, "Test Tone", "The Sines", "Waves"),
    ("audio/arabic_tags.mp3", True, False, AR_TITLE_TAG, AR_TEXT, "Waves"),
    ("h264.mp4", False, False, "", "", ""),
    ("hevc8.mkv", False, False, "", "", ""),
    ("noaudio_nosubs.mp4", False, False, "", "", ""),
]


@pytest.mark.parametrize("rel,audio_only,cover,title,artist,album", MATRIX)
def test_real_mpv_detection(qapp, real_engine, rel, audio_only, cover, title, artist, album):
    f = MEDIA / rel
    if not f.exists():
        pytest.skip(f"{rel} missing")
    info = load_info(qapp, real_engine, f)
    assert info["audio_only"] is audio_only
    assert info["has_cover"] is cover
    assert (info["title"], info["artist"], info["album"]) == (title, artist, album)


def test_controller_audio_mode_with_real_engine(qapp, real_engine, tmp_path):
    from hplayer.controller.playback import PlaybackController
    from hplayer.core.store import Store
    from tests.fakes import FakeClock
    ctrl = PlaybackController(real_engine, Store(tmp_path / "db.sqlite"), FakeClock(1000.0))
    ev = []
    ctrl.audio_mode_changed.connect(lambda on, info: ev.append((on, dict(info))))
    assert ctrl.audio_mode is False
    ctrl.open(str(AUDIO / "cover.m4a"))
    assert pump(qapp, lambda: ev)
    assert ev[-1][0] is True and ev[-1][1]["title"] == "M4A Tone" and ev[-1][1]["has_cover"] is True
    assert ctrl.audio_mode is True and ctrl.media_info["artist"] == "M4A Artist"
    ctrl.open(str(MEDIA / "h264.mp4"))                       # new file: audio mode ends at once, video stays off
    assert ctrl.audio_mode is False and ev[-1][0] is False
    n = len(ev)
    pump(qapp, lambda: False, 1.0)
    assert ctrl.audio_mode is False and len(ev) == n
    ctrl.open(str(AUDIO / "tone.flac"))
    assert pump(qapp, lambda: ctrl.audio_mode)
    ctrl.stop()
    assert ctrl.audio_mode is False and ev[-1] == (False, {})


# ======================================================================= controller with the fake engine
def test_controller_audio_mode_fake_engine(qapp, tmp_path):
    from hplayer.controller.playback import PlaybackController
    from hplayer.core.store import Store
    from tests.fakes import A1, FakeClock, FakeEngine
    eng = FakeEngine()
    ctrl = PlaybackController(eng, Store(tmp_path / "db.sqlite"), FakeClock(1000.0))
    ev = []
    ctrl.audio_mode_changed.connect(lambda on, info: ev.append((on, dict(info))))
    f1, f2 = mkfile(tmp_path, "a.mp3", 10), mkfile(tmp_path, "b.mp4", 20)
    ctrl.open(f1)
    assert not ctrl.audio_mode and ev == []                    # not decided until the engine reports the file
    eng.media_info = lambda: {"audio_only": True, "title": "T", "artist": "A", "album": "B", "has_cover": False}
    eng.fake_loaded(60.0, [A1], [], 1, None)
    assert ctrl.audio_mode and ev == [(True, {"audio_only": True, "title": "T", "artist": "A", "album": "B",
                                              "has_cover": False})]
    ctrl.open(f2)                                              # new file -> False immediately
    assert not ctrl.audio_mode and ev[-1] == (False, {})
    eng.media_info = lambda: {"audio_only": False, "title": "", "artist": "", "album": "", "has_cover": False}
    eng.fake_loaded(60.0, [A1], [], 1, None)
    assert not ctrl.audio_mode and len(ev) == 2                # video file: no extra emission
    eng.media_info = lambda: {"audio_only": True, "title": "", "artist": "", "album": "", "has_cover": True}
    ctrl.open(f1)
    eng.fake_loaded(60.0, [A1], [], 1, None)
    assert ctrl.audio_mode
    ctrl.stop()
    assert not ctrl.audio_mode and ev[-1] == (False, {})
    assert FakeEngine().media_info()["audio_only"] is False     # protocol default keeps old engines working


def test_superseded_job_does_not_clear_the_inflight_flag_of_the_new_job(qapp, tmp_path):
    """QA #20e: A runs, the user goes to B and back to A; when the OLD A job finishes it must not mark the NEW A job
    (same key) as not running, or the next request would queue a duplicate decode."""
    gates = [threading.Event(), threading.Event()]
    calls = []

    def decoder(path, n, cancelled):
        calls.append(os.path.basename(path))
        i = len(calls) - 1
        if i < len(gates):
            assert gates[i].wait(10)
        if i == 0:
            raise WaveformError("old job died")          # nothing reaches the cache: a duplicate would really decode
        return [0.5] * n, 1.0

    svc = WaveformService(tmp_path / "wf", decoder, enabled=True)
    try:
        a, b = mkfile(tmp_path, "a.mp3"), mkfile(tmp_path, "b.mp3", 200)
        svc.request(a)                                   # job 1 (A): decoding, blocked
        assert pump(qapp, lambda: len(calls) == 1)
        svc.request(b)                                   # supersedes A (cancel set, but the fake decoder ignores it)
        svc.request(a)                                   # back to A: a new A job is queued
        gates[0].set()                                   # the OLD A job finishes now
        assert pump(qapp, lambda: len(calls) == 2)       # the new A job is decoding (B was skipped as superseded)
        svc.request(a)                                   # the UI asks again: must be de-duplicated
        gates[1].set()
        settle(qapp, 0.5)
        assert calls == ["a.mp3", "a.mp3"], calls
    finally:
        for g in gates:
            g.set()
        svc.shutdown()
