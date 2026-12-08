"""Start-screen thumbnails: a headless mpv frame grabber (MpvThumbGenerator) and the background ThumbService.

The generator is a SEPARATE mpv instance (vo=null, no audio, no window, no scripts); it never touches the main
playback engine. mpv's `screenshot-to-file` writes the frame; Qt crops it to a 16:9 640x360 JPEG in the cache dir.
The service owns one worker thread (one generator at a time, created lazily, closed when idle).
"""
from __future__ import annotations

import os
import queue
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage

from hplayer.core import thumbs as T
from hplayer.core.thumbs import ThumbRequest

IDLE_CLOSE_S = 8.0
MEM_MAX = 64                 # decoded thumbnails kept in memory (LRU); the rest is read from the cache folder on demand
SHUTDOWN_JOIN_S = 5.0


def cover_crop(img: QImage, w: int = T.THUMB_W, h: int = T.THUMB_H) -> QImage:
    """Aspect-fill: scale so the image covers w x h, then crop the centre."""
    s = img.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    x, y = max(0, (s.width() - w) // 2), max(0, (s.height() - h) // 2)
    return s.copy(x, y, w, h)


class MpvThumbGenerator:
    """generate(path, t, out_jpg) -> bool. Lazily creates the headless mpv; close() releases it."""

    def __init__(self) -> None:
        self._m = None
        self._restart = threading.Event()
        self._failed = threading.Event()
        self._cancel = threading.Event()

    def cancel(self) -> None:
        """Abort a running generate() at its next poll (another thread; shutdown): it returns False quickly."""
        self._cancel.set()

    def _open(self):
        if self._m is not None:
            return self._m
        import hplayer.engine.player  # noqa: F401  (puts libmpv-2.dll on the path)
        import mpv
        m = mpv.MPV(vo="null", ao="null", audio="no", sub="no", hwdec="no", hr_seek="yes", load_scripts="no",
                    load_osd_console="no", load_stats_overlay="no", ytdl="no", terminal="no", osc="no",
                    input_default_bindings="no", input_vo_keyboard="no", pause="yes", keep_open="yes",
                    idle="yes", config="no", screenshot_format="jpeg", screenshot_jpeg_quality=95,
                    cache="no", loglevel="no")

        @m.event_callback("playback-restart")
        def _r(_e):
            self._restart.set()

        @m.event_callback("end-file")
        def _f(e):
            try:
                reason = e.as_dict().get("reason")
            except Exception:
                reason = None
            if reason in (b"error", "error"):
                self._failed.set()

        self._m = m
        return m

    def generate(self, path: str, t: float, out: str, timeout: float = 20.0) -> bool:
        import time
        m = self._open()
        self._restart.clear()
        self._failed.clear()
        try:
            m.command("loadfile", path, "replace", -1, f"start={t:.3f}")
            end = time.monotonic() + timeout
            while not self._restart.is_set():
                if self._failed.is_set() or self._cancel.is_set() or time.monotonic() > end:
                    return False
                time.sleep(0.02)
            tracks = m.track_list or []
            if not any(x.get("type") == "video" and not x.get("albumart") for x in tracks):
                return False                       # audio-only (cover art does not count)
            raw = out + ".raw.jpg"
            for _ in range(5):
                try:
                    m.command("screenshot-to-file", raw, "video")
                    break
                except Exception:
                    time.sleep(0.1)
            else:
                return False
            img = QImage(raw)
            try:
                os.remove(raw)
            except OSError:
                pass
            if img.isNull():
                return False
            ok = cover_crop(img).save(out, "JPEG", T.THUMB_QUALITY)
            return bool(ok)
        except Exception:
            self.close()                          # a wedged instance is dropped; the next job makes a new one
            return False

    def close(self) -> None:
        m, self._m = self._m, None
        if m is not None:
            try:
                m.terminate()
            except Exception:
                pass


class ThumbService(QObject):
    """thumbnail(req) returns the cached QImage or None and queues a job; `ready(path)` fires when one arrives."""
    ready = Signal(str)

    def __init__(self, cache_dir: str | Path, generator_factory: Callable[[], object] | None = None,
                 gate: Callable[[], bool] | None = None, idle_close_s: float = IDLE_CLOSE_S,
                 cap: int = T.CACHE_MAX, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._dir = Path(cache_dir)
        self._factory = generator_factory or MpvThumbGenerator
        self._gate = gate
        self._idle = idle_close_s
        self._cap = cap
        self._mem: OrderedDict[str, QImage] = OrderedDict()
        self._pending: set[str] = set()
        self._failed: set[str] = set()
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.RLock()
        self._stop = False
        self._closed = False                   # shutdown() is final: no request starts a worker again
        self._gen = None                       # the generator the worker is using (so shutdown can cancel its job)
        self._thread: threading.Thread | None = None
        self.generated = 0                     # jobs that produced an image (diagnostics / tests)
        self._clean_temp_files()

    def _clean_temp_files(self) -> None:
        """Half-written *.tmp.jpg / *.raw.jpg left by a crash or a killed job."""
        try:
            names = os.listdir(self._dir)
        except OSError:
            return
        for n in names:
            if n.endswith(".tmp.jpg") or n.endswith(".raw.jpg"):
                self._rm(n)

    # ---- main-thread API ----
    def thumbnail(self, req: ThumbRequest) -> QImage | None:
        img = self._mem.get(req.key)
        if img is not None:
            self._mem.move_to_end(req.key)
            return img
        f = self._dir / req.filename
        if f.exists():
            img = QImage(str(f))
            if not img.isNull():
                self._mem[req.key] = img
                while len(self._mem) > MEM_MAX:
                    self._mem.popitem(last=False)
                return img
        with self._lock:
            if self._closed:
                return None                       # enqueue + thread start are atomic against the worker's idle-exit decision
            if req.key in self._failed or req.key in self._pending:
                return None
            self._pending.add(req.key)
            self._q.put(req)
            self._ensure_thread()
        return None

    def set_gate(self, gate: Callable[[], bool] | None) -> None:
        self._gate = gate

    def failed(self, req: ThumbRequest) -> bool:
        return req.key in self._failed

    def shutdown(self) -> None:
        """Final: stops the worker, cancels the running mpv job (a job can take 20 s), never restarts."""
        with self._lock:
            self._closed = True
            self._stop = True
            gen = self._gen
        c = getattr(gen, "cancel", None)
        if c is not None:
            try:
                c()
            except Exception:
                pass
        self._q.put(None)
        t = self._thread
        if t is not None:
            t.join(timeout=SHUTDOWN_JOIN_S)

    # ---- worker ----
    def _ensure_thread(self) -> None:
        with self._lock:
            if self._closed:
                return
            if self._thread is None or not self._thread.is_alive():
                self._stop = False
                self._thread = threading.Thread(target=self._run, name="thumbs", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        gen = None
        try:
            while not self._stop:
                try:
                    req = self._q.get(timeout=self._idle)
                except queue.Empty:
                    if gen is not None:               # idle: release the mpv instance
                        self._close(gen)
                        gen = None
                        self._gen = None
                    with self._lock:                  # decide AND mark the thread gone under the lock thumbnail() holds
                        if self._q.empty():
                            self._thread = None       # ends here; the next request starts a new one
                            return
                    continue
                if req is None:
                    break
                while self._gate is not None and not self._stop and not self._gate():
                    threading.Event().wait(0.2)       # wait for the start screen to be visible
                if self._stop:
                    break
                if gen is None:
                    gen = self._factory()
                    self._gen = gen
                    if self._stop:                    # shutdown arrived while the instance was being made
                        break
                ok = self._do(gen, req)
                with self._lock:
                    self._pending.discard(req.key)
                    if not ok:
                        self._failed.add(req.key)
                if ok:
                    self.generated += 1
                    self.ready.emit(req.path)
        finally:
            self._gen = None
            if gen is not None:
                self._close(gen)

    @staticmethod
    def _close(gen) -> None:
        c = getattr(gen, "close", None)
        if c:
            try:
                c()
            except Exception:
                pass

    def _do(self, gen, req: ThumbRequest) -> bool:
        try:
            if not os.path.isfile(req.path):
                return False
            self._dir.mkdir(parents=True, exist_ok=True)
            out = self._dir / req.filename
            tmp = self._dir / (req.filename + ".tmp.jpg")
            if not gen.generate(req.path, req.t, str(tmp)):
                self._rm(tmp.name)
                return False
            os.replace(tmp, out)
            names = os.listdir(self._dir)
            for n in T.stale_for_file(names, req):
                self._rm(n)
            files = []
            for n in names:
                if n.endswith(".jpg") and ".tmp" not in n and ".raw" not in n:
                    try:
                        files.append((n, (self._dir / n).stat().st_mtime))
                    except OSError:
                        pass
            for n in T.evict(files, self._cap):
                self._rm(n)
            return True
        except Exception:
            self._rm(req.filename + ".tmp.jpg")
            return False

    def _rm(self, name: str) -> None:
        try:
            (self._dir / name).unlink()
        except OSError:
            pass
