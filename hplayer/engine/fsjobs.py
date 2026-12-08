"""Filesystem work off the Qt thread (QA #19).

`FsJobs.run(key, fn, on_done, timeout_s=None, on_timeout=None)` runs `fn()` on a daemon thread and delivers its result
to `on_done(result)` ON THE QT THREAD (a queued signal). `fn` may only touch the filesystem (stat, scandir, isdir, ...):
never SQLite, never a widget. Rules:
  * One job per `key` at a time. `run` with a key that is still in flight does not start another thread (a hung
    drive must not pile up threads); it replaces the callbacks, so the older request's result is dropped.
  * `timeout_s`: if `fn` has not returned by then, `on_timeout()` is called (on the Qt thread) so the UI can say "not
    available" instead of waiting. The thread cannot be killed; if it answers later, that result is still delivered
    to the current callbacks (an offline drive that comes back fixes itself).
  * An exception in `fn` is delivered to `on_done` as the result `FsError(exc)`.
`FsJobs.inline = True` (tests): everything runs synchronously inside `run` and there are no timeouts.
"""
from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer, Signal


class FsError:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc

    def __repr__(self) -> str:
        return f"FsError({self.exc!r})"


class _Job:
    def __init__(self, key, on_done, on_timeout) -> None:
        self.key = key
        self.on_done = on_done
        self.on_timeout = on_timeout
        self.token = 0                    # bumped when the callbacks are replaced
        self.timer: QTimer | None = None
        self.finished = False
        self.timed_out = False


class FsJobs(QObject):
    inline = False                        # class switch: run synchronously (the test suite's default)

    _done = Signal(object, object)        # (job, result): emitted from the worker thread, delivered on the Qt thread

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._jobs: dict[object, _Job] = {}
        self._closed = False
        self._done.connect(self._deliver)

    # ---- API ----
    def run(self, key: object, fn: Callable[[], Any], on_done: Callable[[Any], None],
            timeout_s: float | None = None, on_timeout: Callable[[], None] | None = None) -> None:
        if self._closed:
            return
        if self.inline:
            try:
                res = fn()
            except Exception as ex:                     # same contract as the threaded path
                res = FsError(ex)
            on_done(res)
            return
        job = self._jobs.get(key)
        if job is not None and not job.finished:         # still running: reattach, do not start another thread
            job.on_done, job.on_timeout = on_done, on_timeout
            job.token += 1
            job.timed_out = False
            self._arm(job, timeout_s)
            return
        job = _Job(key, on_done, on_timeout)
        self._jobs[key] = job
        self._arm(job, timeout_s)
        threading.Thread(target=self._work, args=(job, fn), name="fsjob", daemon=True).start()

    def pending(self, key: object) -> bool:
        j = self._jobs.get(key)
        return j is not None and not j.finished

    def cancel(self, key: object) -> None:
        """Forget the callbacks of `key`: a result that arrives later is dropped."""
        j = self._jobs.get(key)
        if j is not None:
            j.on_done = j.on_timeout = None
            if j.timer is not None:
                j.timer.stop()

    def close(self) -> None:
        self._closed = True
        for j in self._jobs.values():
            if j.timer is not None:
                j.timer.stop()
        self._jobs.clear()

    # ---- internals ----
    def _work(self, job: _Job, fn: Callable[[], Any]) -> None:
        try:
            res = fn()
        except Exception as ex:
            res = FsError(ex)
        try:
            self._done.emit(job, res)
        except RuntimeError:                              # the QObject is gone (application exit)
            pass

    def _arm(self, job: _Job, timeout_s: float | None) -> None:
        if job.timer is not None:
            job.timer.stop()
            job.timer = None
        if timeout_s is not None and job.on_timeout is not None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(lambda j=job, tok=job.token: self._expired(j, tok))
            job.timer = t
            t.start(max(1, int(timeout_s * 1000)))

    def _expired(self, job: _Job, token: int) -> None:
        if job.finished or token != job.token or job.timed_out:
            return
        job.timed_out = True
        if job.on_timeout is not None:
            job.on_timeout()

    def _deliver(self, job: _Job, res: Any) -> None:
        job.finished = True
        if job.timer is not None:
            job.timer.stop()
            job.timer = None
        if self._jobs.get(job.key) is job:
            del self._jobs[job.key]
        cb = job.on_done
        if self._closed or cb is None:
            return
        cb(res)
