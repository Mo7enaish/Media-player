"""Audio mode background work: peak extraction with PyAV, embedded cover extraction, disk cache, WaveformService.

Decoding is streaming: packets are decoded one at a time, pushed through an FFmpeg filter graph
(aresample 8 kHz mono -> asetnsamples -> astats) that reports the peak level of every small block; only one float
per block is kept (a 2 h file = a few thousand floats), so memory is bounded and nothing is buffered. It runs on the
service's single worker thread, never on the UI thread, and never touches the main mpv instance. The decoder needs
no ffmpeg executable (PyAV bundles the libraries).

Multiple audio tracks: the peaks are those of the file's default-flagged audio track, else the first one; they are
not recomputed when the user switches track (the envelope of alternative dubs is nearly identical).
"""
from __future__ import annotations

import os
import queue
import threading
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QTimer, Signal
from PySide6.QtGui import QImage

from hplayer.core import waveform as W

PEAK_RATE = 8000                 # Hz the audio is downmixed to for peak computing
MIN_BLOCK = 16                   # samples (2 ms): smallest block, so a 1 s file still gets ~500 peaks
UNKNOWN_DUR_BLOCK = 400          # samples (50 ms) when the duration is unknown
IDLE_EXIT_S = 8.0
ATTACHED_PIC = 1 << 10           # AV_DISPOSITION_ATTACHED_PIC


class WaveformError(Exception):
    """The file has no usable audio (reason is a short human-readable string)."""


class Cancelled(Exception):
    pass


def _db_to_lin(s) -> float:
    try:
        db = float(s)
    except (TypeError, ValueError):
        return 0.0
    if db != db:
        return 0.0
    return 0.0 if db < -200 else 10.0 ** (db / 20.0)


def _pick_audio(container):
    streams = list(container.streams.audio)
    if not streams:
        return None
    for s in streams:
        if int(s.disposition) & 1:           # AV_DISPOSITION_DEFAULT
            return s
    return streams[0]


def _duration_of(container, stream) -> float | None:
    try:
        if container.duration:
            return container.duration / 1_000_000.0
        if stream.duration and stream.time_base:
            return float(stream.duration * stream.time_base)
    except Exception:
        pass
    return None


def pyav_peaks(path: str, n: int = W.PEAK_COUNT, should_cancel: Callable[[], bool] | None = None
               ) -> tuple[list[float], float | None]:
    """(normalised peaks, duration|None) of the file's audio. Raises WaveformError / Cancelled."""
    try:
        import av
    except ImportError as e:                               # pragma: no cover
        raise WaveformError("PyAV is not available") from e
    try:
        container = av.open(path)
    except Exception as e:
        raise WaveformError(f"cannot open: {e}") from e
    try:
        stream = _pick_audio(container)
        if stream is None:
            raise WaveformError("no audio stream")
        dur = _duration_of(container, stream)
        block = max(MIN_BLOCK, int(round(dur * PEAK_RATE / n))) if dur and dur > 0 else UNKNOWN_DUR_BLOCK
        graph = av.filter.Graph()
        src = graph.add_abuffer(template=stream)
        chain = [graph.add("aresample", str(PEAK_RATE)),
                 graph.add("aformat", "channel_layouts=mono"),
                 graph.add("asetnsamples", f"n={block}:p=0"),
                 graph.add("astats", "metadata=1:reset=1:measure_perchannel=none:measure_overall=Peak_level"),
                 graph.add("abuffersink")]
        prev = src
        for f in chain:
            prev.link_to(f)
            prev = f
        graph.configure()
        sink = chain[-1]

        raw: list[float] = []
        state = {"group": 1, "cur": 0.0, "cnt": 0, "samples": 0}

        def add(v: float) -> None:
            state["cur"] = max(state["cur"], v)
            state["cnt"] += 1
            if state["cnt"] >= state["group"]:
                raw.append(state["cur"])
                state["cur"], state["cnt"] = 0.0, 0
                if len(raw) >= 16 * n:                       # bounded memory for very long / unknown-length files
                    raw[:] = [max(raw[i:i + 2]) for i in range(0, len(raw), 2)]
                    state["group"] *= 2

        def drain() -> None:
            while True:
                try:
                    fr = sink.pull()
                except (av.error.BlockingIOError, av.error.EOFError):
                    return
                state["samples"] += fr.samples
                add(_db_to_lin(fr.metadata.get("lavfi.astats.Overall.Peak_level")))

        bad = 0
        try:
            for packet in container.demux(stream):
                if should_cancel is not None and should_cancel():
                    raise Cancelled()
                try:
                    frames = packet.decode()
                except av.error.FFmpegError:
                    bad += 1
                    if bad > 2000 and not raw:
                        raise WaveformError("undecodable audio")
                    continue
                for fr in frames:
                    graph.push(fr)
                    drain()
            graph.push(None)
            drain()
        except (Cancelled, WaveformError):
            raise
        except Exception as e:
            if not raw and not state["samples"]:             # truncated files keep what was decoded so far
                raise WaveformError(f"cannot decode: {e}") from e
        if state["cnt"]:
            raw.append(state["cur"])
        if not raw:
            raise WaveformError("no audio data")
        if state["samples"]:
            dur = state["samples"] / float(PEAK_RATE)
        return W.normalize_peaks(W.pool_max(raw, n)), dur
    finally:
        container.close()


# ---------------------------------------------------------------- covers
_EXT = {"mjpeg": "jpg", "jpeg": "jpg", "png": "png", "bmp": "bmp", "webp": "webp", "tiff": "tiff", "gif": "gif"}


def extract_cover(path: str) -> tuple[bytes, str] | None:
    """(image bytes, extension) of the embedded cover (attached picture / mkv attachment), else None."""
    try:
        import av
        container = av.open(path)
    except Exception:
        return None
    try:
        for s in container.streams.video:
            if not int(s.disposition) & ATTACHED_PIC:
                continue
            for pkt in container.demux(s):
                if pkt.size:
                    return bytes(pkt), _EXT.get(s.codec_context.name, s.codec_context.name)
            return None
    except Exception:
        return None
    finally:
        container.close()
    return None


def _to_png(data: bytes) -> bytes | None:
    img = QImage.fromData(data)
    if img.isNull():
        return None
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def cover_bytes(path: str, cache_dir: str | Path, extractor: Callable[[str], tuple[bytes, str] | None] | None = None,
                cap: int = W.CACHE_MAX) -> bytes | None:
    """PNG / JPEG bytes of the embedded cover (QImage.fromData-able), cached in `cache_dir` keyed like the waveforms.
    None when the file has no cover. Blocking: call it from a worker (CoverRequest in the service) or accept the ~ms
    cost of a cache hit on the UI thread."""
    d = Path(cache_dir)
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = W.path_key(path, st.st_size, st.st_mtime)
    pre = f"{W.file_id(path)}_{key}."
    if d.is_dir():
        for n in os.listdir(d):
            if n.startswith(pre) and not n.endswith(".tmp"):
                try:
                    return (d / n).read_bytes()
                except OSError:
                    pass
    got = (extractor or extract_cover)(path)
    if not got:
        return None
    data, ext = got
    if ext not in ("jpg", "png"):
        png = _to_png(data)
        if png is None:
            return None
        data, ext = png, "png"
    try:
        d.mkdir(parents=True, exist_ok=True)
        name = f"{pre}{ext}"
        tmp = d / (name + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, d / name)
        names = os.listdir(d)
        for n in W.stale_for_file(names, path, name):
            _rm(d / n)
        files = [(n, (d / n).stat().st_mtime) for n in names if not n.endswith(".tmp")]
        for n in W.evict(files, cap):
            _rm(d / n)
    except OSError:
        pass
    return data


def _rm(p: Path) -> None:
    try:
        p.unlink()
    except OSError:
        pass


# ---------------------------------------------------------------- service
class WaveformService(QObject):
    """request(path) -> path_key. ready(path_key, peaks) / failed(path_key, reason) arrive (queued) on the thread
    that owns the service. Only the MOST RECENT request is ever delivered: asking for another file, or cancel(),
    abandons the running / queued job (its result is dropped, never emitted for the wrong file).

    peaks = list[float], 0..1 linear (see hplayer.core.waveform); use W.display_curve() to draw."""
    ready = Signal(str, object)
    failed = Signal(str, str)
    cover_ready = Signal(str, bytes)          # path_key, PNG/JPEG bytes (never emitted when there is no cover)

    def __init__(self, cache_dir: str | Path, decoder: Callable | None = None, enabled: bool | None = None,
                 cover_dir: str | Path | None = None, cover_extractor: Callable | None = None,
                 cap: int = W.CACHE_MAX, n_peaks: int = W.PEAK_COUNT, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._dir = Path(cache_dir)
        self._cover_dir = Path(cover_dir) if cover_dir is not None else self._dir.parent / "covers"
        self._decoder = decoder or pyav_peaks
        self._cover_extractor = cover_extractor
        self._enabled = (os.environ.get("HPLAYER_WAVEFORMS", "on") != "off") if enabled is None else enabled
        self._cap = cap
        self._n = n_peaks
        self._q: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._current: str | None = None          # key of the file the UI wants now
        self._cancel: threading.Event = threading.Event()   # cancels the running job
        self._result: tuple[str, list[float]] | None = None
        self._failed: dict[str, str] = {}
        self._inflight: str | None = None
        self._inflight_ev: threading.Event | None = None   # token of the job that owns `_inflight` (a superseded job must not clear it)
        self.decodes = 0                          # decoder calls that finished (diagnostics / tests)

    # ---- main-thread API ----
    @property
    def enabled(self) -> bool:
        return self._enabled

    def key_for(self, path: str) -> str | None:
        try:
            st = os.stat(path)
        except OSError:
            return None
        return W.path_key(path, st.st_size, st.st_mtime)

    def cached(self, path: str) -> list[float] | None:
        """Peaks from the disk cache (no decoding), or None."""
        try:
            st = os.stat(path)
        except OSError:
            return None
        return self._read_cache(path, W.path_key(path, st.st_size, st.st_mtime))

    def request(self, path: str) -> str:
        """Ask for the peaks of `path` (the current file). Returns its path_key; the result arrives via ready/failed."""
        try:
            st = os.stat(path)
        except OSError:
            key = W.path_key(path, 0, 0.0)
            self._current = key
            self._defer(self.failed.emit, key, "file not found")
            return key
        key = W.path_key(path, st.st_size, st.st_mtime)
        if not self._enabled:
            self._defer(self.failed.emit, key, "disabled")
            return key
        with self._lock:
            same = key == self._current
            self._current = key
            if not same:
                self._cancel.set()               # abandon whatever ran for the previous file
                self._cancel = threading.Event()
            res = self._result if self._result and self._result[0] == key else None
            fail = self._failed.get(key)
            busy = same and (self._inflight == key)
        if res:
            self._defer(self.ready.emit, key, res[1])
            return key
        if fail:
            self._defer(self.failed.emit, key, fail)
            return key
        if busy:                                 # de-duplicated: the running job will deliver
            return key
        peaks = self._read_cache(path, key)
        if peaks is not None:
            with self._lock:
                self._result = (key, peaks)
            self._defer(self.ready.emit, key, peaks)
            return key
        with self._lock:
            self._inflight = key
            ev = self._inflight_ev = self._cancel
        self._q.put(("peaks", path, key, ev))
        self._ensure_thread()
        return key

    def request_cover(self, path: str) -> str | None:
        """Extract (or load from cache) the embedded cover on the worker; cover_ready(path_key, bytes) if there is one."""
        key = self.key_for(path)
        if key is None or not self._enabled:
            return key
        self._q.put(("cover", path, key, None))
        self._ensure_thread()
        return key

    def cancel(self) -> None:
        """The file was closed: drop any running / queued job."""
        with self._lock:
            self._current = None
            self._result = None
            self._inflight = None
            self._inflight_ev = None
            self._cancel.set()
            self._cancel = threading.Event()

    def shutdown(self) -> None:
        self.cancel()
        self._q.put(None)
        t = self._thread
        if t is not None:
            t.join(timeout=5)

    def _defer(self, fn, *a) -> None:
        QTimer.singleShot(0, lambda: fn(*a))

    # ---- cache ----
    def _read_cache(self, path: str, key: str) -> list[float] | None:
        f = self._dir / W.cache_filename(path, key)
        try:
            got = W.decode_peaks(f.read_bytes())
        except OSError:
            return None
        if got is None:
            return None
        try:
            os.utime(f)                          # most recently used survives eviction
        except OSError:
            pass
        return got[0]

    def _write_cache(self, path: str, key: str, peaks: list[float], duration: float | None) -> None:
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            name = W.cache_filename(path, key)
            tmp = self._dir / (name + ".tmp")
            tmp.write_bytes(W.encode_peaks(peaks, duration))
            os.replace(tmp, self._dir / name)
            names = os.listdir(self._dir)
            for n in W.stale_for_file(names, path, name):
                _rm(self._dir / n)
            files = []
            for n in names:
                if n.endswith(".wf"):
                    try:
                        files.append((n, (self._dir / n).stat().st_mtime))
                    except OSError:
                        pass
            for n in W.evict(files, self._cap):
                _rm(self._dir / n)
        except OSError:
            pass

    # ---- worker ----
    def _ensure_thread(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="waveforms", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        while True:
            try:
                job = self._q.get(timeout=IDLE_EXIT_S)
            except queue.Empty:
                return
            if job is None:
                return
            kind, path, key, ev = job
            try:
                if kind == "peaks":
                    self._do_peaks(path, key, ev)
                else:
                    self._do_cover(path, key)
            except Exception:
                pass

    def _release(self, key: str, ev: threading.Event) -> None:
        """The job (key, ev) is over: clear the in-flight mark only if THIS job owns it. Caller holds the lock."""
        if self._inflight == key and self._inflight_ev is ev:
            self._inflight = None
            self._inflight_ev = None

    def _do_peaks(self, path: str, key: str, ev: threading.Event) -> None:
        with self._lock:
            if key != self._current or ev.is_set():
                self._release(key, ev)
                return                           # superseded while queued
        try:
            peaks, dur = self._decoder(path, self._n, ev.is_set)
            self.decodes += 1
        except Cancelled:
            with self._lock:
                self._release(key, ev)
            return
        except Exception as e:                   # WaveformError or anything unexpected: a clean failure
            reason = str(e) or e.__class__.__name__
            with self._lock:
                self._release(key, ev)
                current = key == self._current and not ev.is_set()
                if current:
                    self._failed[key] = reason
            if current:
                self.failed.emit(key, reason)
            return
        self._write_cache(path, key, peaks, dur)
        with self._lock:
            self._release(key, ev)
            current = key == self._current and not ev.is_set()
            if current:
                self._result = (key, peaks)
        if current:
            self.ready.emit(key, peaks)

    def _do_cover(self, path: str, key: str) -> None:
        data = cover_bytes(path, self._cover_dir, self._cover_extractor, self._cap)
        if data and key == self.key_for(path):
            self.cover_ready.emit(key, data)
