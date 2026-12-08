"""Start-screen thumbnails: pure functions, worker (fake generator), card painting, real mpv generation."""
from __future__ import annotations

import os
import queue
import threading
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from hplayer.core import thumbs as T
from hplayer.core.store import ResumeEntry
from hplayer.core.thumbs import ThumbRequest
from hplayer.core.types import FileKey
from hplayer.engine.thumbs import ThumbService
from hplayer.ui import theme

MEDIA = Path(__file__).resolve().parent.parent / "test_media"
from tests.arabic import AR_DIR  # noqa: E402


# ---------- pure ----------
def test_thumb_time_rules():
    assert T.thumb_time(300.0, 1000.0) == 300.0                # where the user stopped
    assert T.thumb_time(0.0, 1000.0) == 100.0                  # 10 % of the duration
    assert T.thumb_time(0.0, None) == 5.0                      # unknown duration
    assert T.thumb_time(0.0, 0.0) == 5.0
    assert T.thumb_time(999.5, 1000.0) == 999.0                # clamped inside the file
    assert T.thumb_time(50.0, None) == 50.0


def test_cache_key_changes_with_file_and_bucket():
    a = ThumbRequest("C:/v/a.mp4", 100, 1.5, 300.0)
    assert a.key == ThumbRequest("C:/v/a.mp4", 100, 1.5, 303.0).key           # same 10 s bucket
    assert a.key != ThumbRequest("C:/v/a.mp4", 100, 1.5, 312.0).key           # next bucket
    assert a.key != ThumbRequest("C:/v/a.mp4", 101, 1.5, 300.0).key           # size
    assert a.key != ThumbRequest("C:/v/a.mp4", 100, 2.5, 300.0).key           # mtime
    assert a.key != ThumbRequest("C:/v/b.mp4", 100, 1.5, 300.0).key           # path
    b = ThumbRequest("C:/v/a.mp4", 100, 1.5, 312.0)
    assert a.file_id == b.file_id and a.filename != b.filename
    assert T.stale_for_file([a.filename, b.filename, "zzzz_x.jpg"], b) == [a.filename]


def test_evict_oldest_beyond_cap():
    files = [(f"f{i}.jpg", float(i)) for i in range(10)]
    assert T.evict(files, 10) == []
    assert T.evict(files, 7) == ["f0.jpg", "f1.jpg", "f2.jpg"]


# ---------- worker ----------
class FakeGen:
    calls: list[tuple[str, float]] = []
    closed = 0
    fail_paths: set[str] = set()
    delay = 0.0

    def generate(self, path, t, out):
        FakeGen.calls.append((path, t))
        time.sleep(FakeGen.delay)
        if path in FakeGen.fail_paths:
            return False
        img = QImage(T.THUMB_W, T.THUMB_H, QImage.Format.Format_RGB32)
        img.fill(QColor(200, 30, 30))
        return img.save(out, "JPEG")

    def close(self):
        FakeGen.closed += 1


@pytest.fixture
def fake():
    FakeGen.calls, FakeGen.closed, FakeGen.fail_paths, FakeGen.delay = [], 0, set(), 0.0
    return FakeGen


def _wait(cond, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return False


def _video(tmp_path, name="a.mp4"):
    p = tmp_path / name
    p.write_bytes(b"x" * 100)
    st = p.stat()
    return str(p), st.st_size, st.st_mtime


def test_service_generates_dedups_and_caches(tmp_path, fake, qapp):
    path, size, mt = _video(tmp_path)
    svc = ThumbService(tmp_path / "c", FakeGen, idle_close_s=0.3)
    got = []
    svc.ready.connect(got.append)
    req = ThumbRequest(path, size, mt, 20.0)
    fake.delay = 0.2
    assert svc.thumbnail(req) is None
    assert svc.thumbnail(req) is None                           # de-duplicated while pending
    assert _wait(lambda: got)
    assert len(fake.calls) == 1 and got == [path]
    img = svc.thumbnail(req)
    assert img is not None and (img.width(), img.height()) == (T.THUMB_W, T.THUMB_H)
    assert len(fake.calls) == 1                                  # from the cache now
    # a new resume bucket: a new thumb, the old file of the same video is removed
    req2 = ThumbRequest(path, size, mt, 95.0)
    svc.thumbnail(req2)
    assert _wait(lambda: len(got) == 2)
    assert sorted(os.listdir(tmp_path / "c")) == [req2.filename]
    assert _wait(lambda: fake.closed == 1, 5)                     # idle: the generator is released
    svc.shutdown()


def test_service_remembers_failures(tmp_path, fake, qapp):
    path, size, mt = _video(tmp_path)
    fake.fail_paths = {path}
    svc = ThumbService(tmp_path / "c", FakeGen)
    req = ThumbRequest(path, size, mt, 5.0)
    svc.thumbnail(req)
    assert _wait(lambda: svc.failed(req))
    for _ in range(3):
        assert svc.thumbnail(req) is None
    time.sleep(0.2)
    assert len(fake.calls) == 1                                  # never retried this session
    missing = ThumbRequest(str(tmp_path / "gone.mp4"), 1, 1.0, 5.0)
    svc.thumbnail(missing)
    assert _wait(lambda: svc.failed(missing))
    assert len(fake.calls) == 1                                  # a missing file never reaches the generator
    svc.shutdown()


def test_service_waits_for_gate(tmp_path, fake, qapp):
    path, size, mt = _video(tmp_path)
    open_ = threading.Event()
    svc = ThumbService(tmp_path / "c", FakeGen, gate=open_.is_set)
    svc.thumbnail(ThumbRequest(path, size, mt, 5.0))
    time.sleep(0.5)
    assert fake.calls == []                                      # start screen not visible: no work
    open_.set()
    assert _wait(lambda: len(fake.calls) == 1)
    svc.shutdown()


def test_service_cache_cap(tmp_path, fake, qapp):
    svc = ThumbService(tmp_path / "c", FakeGen, cap=3)
    got = []
    svc.ready.connect(got.append)
    for i in range(6):
        p, s, m = _video(tmp_path, f"v{i}.mp4")
        svc.thumbnail(ThumbRequest(p, s, m, 5.0))
        assert _wait(lambda n=i + 1: len(got) == n)
        time.sleep(0.02)
    assert len(os.listdir(tmp_path / "c")) == 3
    svc.shutdown()


# ---------- worker robustness (QA #20c / #20d) ----------
class _RacyQueue(queue.Queue):
    """The moment the worker sees an empty queue (and is about to exit idle), another thread enqueues a request."""
    on_empty = None

    def empty(self):
        r = super().empty()
        cb, self.on_empty = self.on_empty, None
        if r and cb is not None:
            cb()
        return r


def test_request_enqueued_while_the_worker_exits_idle_is_not_stranded(tmp_path, fake, qapp):
    p1, s1, m1 = _video(tmp_path, "one.mp4")
    p2, s2, m2 = _video(tmp_path, "two.mp4")
    svc = ThumbService(tmp_path / "c", FakeGen, idle_close_s=0.2)
    got = []
    svc.ready.connect(got.append)
    rq = _RacyQueue()
    svc._q = rq
    req2 = ThumbRequest(p2, s2, m2, 5.0)

    def other_thread_requests():
        t = threading.Thread(target=svc.thumbnail, args=(req2,))
        t.start()
        time.sleep(0.4)                       # the request is made while the worker sits in its idle-exit decision

    svc.thumbnail(ThumbRequest(p1, s1, m1, 5.0))
    assert _wait(lambda: got == [p1])
    rq.on_empty = other_thread_requests
    assert _wait(lambda: p2 in got, 6.0), "the request was stranded by the idle exit"
    svc.shutdown()


def test_shutdown_is_final_and_cancels_a_running_job(tmp_path, qapp):
    path, size, mt = _video(tmp_path)
    started, release = threading.Event(), threading.Event()

    class SlowGen:
        cancelled = False

        def generate(self, path, t, out):
            started.set()
            release.wait(30)                  # a 20 s mpv job
            return False

        def cancel(self):
            SlowGen.cancelled = True
            release.set()

        def close(self):
            pass

    svc = ThumbService(tmp_path / "c", SlowGen)
    svc.thumbnail(ThumbRequest(path, size, mt, 5.0))
    assert started.wait(5)
    t0 = time.time()
    svc.shutdown()
    assert time.time() - t0 < 3.0 and SlowGen.cancelled
    assert svc._thread is None or not svc._thread.is_alive()
    p2, s2, m2 = _video(tmp_path, "later.mp4")
    assert svc.thumbnail(ThumbRequest(p2, s2, m2, 5.0)) is None
    time.sleep(0.2)
    assert svc._thread is None or not svc._thread.is_alive()             # no restart after shutdown


def test_memory_cache_is_bounded_lru(tmp_path, qapp):
    from hplayer.engine import thumbs as TH
    cache = tmp_path / "c"
    cache.mkdir()
    svc = ThumbService(cache, FakeGen)
    reqs = []
    for i in range(TH.MEM_MAX + 30):
        r = ThumbRequest(f"C:/v/{i}.mp4", 1, 1.0, 5.0)
        img = QImage(8, 8, QImage.Format.Format_RGB32)
        img.fill(QColor(1, 2, 3))
        img.save(str(cache / r.filename), "JPEG")
        reqs.append(r)
        assert svc.thumbnail(r) is not None
    assert len(svc._mem) == TH.MEM_MAX
    assert reqs[-1].key in svc._mem and reqs[0].key not in svc._mem
    svc.shutdown()


def test_stale_temp_files_are_removed_on_start(tmp_path, qapp):
    cache = tmp_path / "c"
    cache.mkdir()
    for n in ("a.jpg.tmp.jpg", "b.jpg.tmp.jpg.raw.jpg", "c.jpg.raw.jpg", "keep.jpg"):
        (cache / n).write_bytes(b"x")
    svc = ThumbService(cache, FakeGen)
    assert sorted(os.listdir(cache)) == ["keep.jpg"]
    svc.shutdown()


def test_failed_job_leaves_no_temp_file(tmp_path, fake, qapp):
    path, size, mt = _video(tmp_path)

    class LeakyGen(FakeGen):
        def generate(self, path, t, out):
            Path(out).write_bytes(b"partial")
            return False

    svc = ThumbService(tmp_path / "c", LeakyGen)
    req = ThumbRequest(path, size, mt, 5.0)
    svc.thumbnail(req)
    assert _wait(lambda: svc.failed(req))
    assert os.listdir(tmp_path / "c") == []
    svc.shutdown()


# ---------- card painting ----------
class _Sig(QObject):
    ready = Signal(str)


class StubThumbs:
    """ThumbService-like: returns a given QImage for every request."""

    def __init__(self, img=None):
        self._s = _Sig()
        self.ready = self._s.ready
        self.img = img
        self.asked = []

    def thumbnail(self, req):
        self.asked.append(req)
        return self.img


def _screen(tmp_path, thumbs, qapp):
    from hplayer.ui.start_screen import StartScreen
    p, size, mt = _video(tmp_path, "movie.mp4")
    e = ResumeEntry(FileKey(p, size, mt), 300.0, 1000.0, False, None, None, False, 1000.0)
    w = StartScreen(lambda: [e], lambda _e: True, lambda: 1000.0, thumbs=thumbs)
    w.resize(1280, 760)
    w.show()
    return w, e


def test_card_paints_image_or_plain_box(tmp_path, qapp):
    img = QImage(640, 360, QImage.Format.Format_RGB32)
    img.fill(QColor(220, 40, 40))
    w, e = _screen(tmp_path, StubThumbs(img), qapp)
    c = w.geo().cards[0]
    assert c.req is not None and c.req.t == 300.0
    assert w._thumbs.asked and w._thumbs.asked[0] == c.req       # requested on refresh
    g = w.grab().toImage()
    mid = c.thumb.center().toPoint()
    px = QColor(g.pixel(mid.x(), mid.y() - 10))
    assert px.red() > 180 and px.green() < 90                    # the frame
    # corners are clipped to the rounded rect (background shows through at the very corner)
    cx, cy = int(c.thumb.x()) + 1, int(c.thumb.y()) + 1
    assert QColor(g.pixel(cx, cy)).red() < 100
    # progress bar overlay still drawn at the bottom
    bar_y = int(c.thumb.bottom()) - 2
    assert QColor(g.pixel(int(c.thumb.x() + 10), bar_y)).green() > 150
    w.close()
    w2, _ = _screen(tmp_path, StubThumbs(None), qapp)
    c2 = w2.geo().cards[0]
    px2 = QColor(w2.grab().toImage().pixel(c2.thumb.center().toPoint().x(), c2.thumb.center().toPoint().y() - 10))
    assert px2.rgb() == theme.SURFACE.rgb()
    w2.close()


def test_card_cover_crop_is_centred(tmp_path, qapp):
    img = QImage(640, 360, QImage.Format.Format_RGB32)           # left half red, right half blue
    img.fill(QColor(0, 0, 255))
    for x in range(320):
        for y in range(360):
            img.setPixelColor(x, y, QColor(255, 0, 0))
    w, _ = _screen(tmp_path, StubThumbs(img), qapp)
    c = w.geo().cards[0]
    g = w.grab().toImage()
    y = int(c.thumb.center().y()) - 10
    assert QColor(g.pixel(int(c.thumb.x() + c.thumb.width() * 0.25), y)).red() > 200
    assert QColor(g.pixel(int(c.thumb.x() + c.thumb.width() * 0.75), y)).blue() > 200
    w.close()


def test_card_fades_in_when_image_arrives(tmp_path, qapp):
    from hplayer.ui import motion
    stub = StubThumbs(None)
    w, _ = _screen(tmp_path, stub, qapp)
    img = QImage(640, 360, QImage.Format.Format_RGB32)
    img.fill(QColor(220, 40, 40))
    stub.img = img
    clock = motion.ManualClock()
    motion.driver().set_clock(clock.now)
    stub.ready.emit(w.geo().cards[0].req.path)
    QApplication.processEvents()
    tw = w._fade[w.geo().cards[0].req.key]
    assert tw.running and tw.value < 0.5
    clock.advance(400)
    assert tw.value == 1.0
    w.close()


# ---------- real mpv ----------
def _have_mpv():
    try:
        import hplayer.engine.player  # noqa: F401
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _have_mpv() or not (MEDIA / "h264.mp4").exists(), reason="libmpv / test media missing")
def test_real_generation_and_seek(tmp_path, qapp):
    from hplayer.engine.thumbs import MpvThumbGenerator
    g = MpvThumbGenerator()
    try:
        a, b = str(tmp_path / "a.jpg"), str(tmp_path / "b.jpg")
        assert g.generate(str(MEDIA / "h264.mp4"), 1.0, a)
        assert g.generate(str(MEDIA / "h264.mp4"), 8.0, b)            # same instance, other position
        ia, ib = QImage(a), QImage(b)
        assert (ia.width(), ia.height()) == (T.THUMB_W, T.THUMB_H)
        assert ia != ib                                                 # a different frame
        arabic = next((MEDIA / AR_DIR).glob("*.mkv"), None)
        if arabic is not None:
            c = str(tmp_path / "c.jpg")
            assert g.generate(str(arabic), 2.0, c) and not QImage(c).isNull()
        assert not g.generate(str(MEDIA / "corrupt.mkv"), 1.0, str(tmp_path / "d.jpg"))
        assert not g.generate(str(MEDIA / "tone.mp3"), 1.0, str(tmp_path / "e.jpg"))   # audio only
        assert g.generate(str(MEDIA / "h264.mp4"), 3.0, str(tmp_path / "f.jpg"))       # still usable after failures
    finally:
        g.close()
