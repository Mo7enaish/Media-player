"""Motion engine (UI spec section 11): one shared driver, interruptible tweens, CSS-style easing curves.

* `Tween` animates a unit value (usually 0..1). `go(target, ms, curve)` starts from the CURRENT value, so a
  new state interrupts a running animation without a jump (open/close, hover/leave flipped mid-way).
  The duration is scaled by the remaining distance, so reversing half way takes half the time.
* A single `MotionDriver` owns one 16 ms QTimer for every running tween. It only runs while something
  animates. Time based (not tick counting), so a late tick still lands on the right value.
* Widgets read `tween.value` in paintEvent (painter opacity / transform). Nothing here touches the GL
  surface: no QGraphicsEffect anywhere.
* Reduced motion: when Windows "animation effects" (SPI_GETCLIENTAREAANIMATION) is off the driver is
  disabled and every `go()` jumps straight to its target (state changes still apply immediately).
* Tests: `driver().set_clock(fn)` plus `ManualClock` give deterministic stepping; `finish_all()` completes
  every running tween.
"""
from __future__ import annotations

import ctypes
import sys
import time
from typing import Callable

from PySide6.QtCore import QObject, Qt, QTimer

from hplayer.ui import theme

FRAME_MS = 16
_LUT_N = 256


class Curve:
    """A CSS cubic-bezier(x1, y1, x2, y2) sampled into a lookup table (no per-frame allocation)."""
    __slots__ = ("_lut", "linear")

    def __init__(self, x1: float, y1: float, x2: float, y2: float, linear: bool = False) -> None:
        self.linear = linear
        self._lut: list[float] = []
        if linear:
            return
        steps = 4096
        xs, ys = [0.0], [0.0]
        for i in range(1, steps + 1):
            t = i / steps
            u = 1 - t
            xs.append(3 * u * u * t * x1 + 3 * u * t * t * x2 + t ** 3)
            ys.append(3 * u * u * t * y1 + 3 * u * t * t * y2 + t ** 3)
        j = 0
        for k in range(_LUT_N + 1):
            x = k / _LUT_N
            while j < steps and xs[j + 1] < x:
                j += 1
            x0, x1_ = xs[j], xs[min(j + 1, steps)]
            f = 0.0 if x1_ <= x0 else (x - x0) / (x1_ - x0)
            self._lut.append(ys[j] + (ys[min(j + 1, steps)] - ys[j]) * f)
        self._lut[0], self._lut[-1] = 0.0, 1.0

    def __call__(self, x: float) -> float:
        if x <= 0.0:
            return 0.0
        if x >= 1.0:
            return 1.0
        if self.linear:
            return x
        f = x * _LUT_N
        i = int(f)
        lut = self._lut
        return lut[i] + (lut[i + 1] - lut[i]) * (f - i)


LINEAR = Curve(0, 0, 1, 1, linear=True)
ENTER = Curve(*theme.MOTION_EASE_ENTER)
EXIT = Curve(*theme.MOTION_EASE_EXIT)
OUT = Curve(*theme.MOTION_EASE_OUT)
SPRING = Curve(*theme.MOTION_EASE_SPRING)


def system_animations_enabled() -> bool:
    """Windows 'Animation effects' (SPI_GETCLIENTAREAANIMATION). True elsewhere / when unknown."""
    if sys.platform != "win32":
        return True
    try:
        v = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0)
        return bool(v.value) if ok else True
    except Exception:       # noqa: BLE001
        return True


class MotionDriver(QObject):
    def __init__(self) -> None:
        super().__init__()
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self.tick)
        self._active: list[Tween] = []
        self._clock: Callable[[], float] = _real_clock
        self.system_enabled = system_animations_enabled()
        self.forced: bool | None = None          # tests / scripts: True = animate, False = instant
        self.frame_log: list[float] | None = None
        self._last_tick = 0.0

    # ---- switches ----
    @property
    def enabled(self) -> bool:
        return self.system_enabled if self.forced is None else self.forced

    def refresh_system_setting(self) -> None:
        self.system_enabled = system_animations_enabled()

    def set_clock(self, fn: Callable[[], float] | None) -> None:
        self._clock = fn or _real_clock

    def now(self) -> float:
        return self._clock()

    # ---- running ----
    def start(self, tw: "Tween") -> None:
        if not tw._queued:
            tw._queued = True
            self._active.append(tw)
        if not self._timer.isActive():
            self._last_tick = self._clock()
            self._timer.start()

    def tick(self) -> None:
        now = self._clock()
        if self.frame_log is not None:
            self.frame_log.append(now - self._last_tick)
        self._last_tick = now
        act = self._active
        i = 0
        while i < len(act):
            tw = act[i]
            try:
                alive = tw._step(now)
            except RuntimeError:        # the widget that owned this tween is gone
                tw._running = False
                alive = False
            if alive:
                i += 1
            else:
                tw._queued = False
                act.pop(i)
        if not act:
            self._timer.stop()

    def running(self) -> int:
        return len(self._active)

    def finish_all(self) -> None:
        """Jump every running tween to its target (callbacks included)."""
        for tw in list(self._active):
            tw.finish()
        self.tick()

    def reset(self) -> None:
        for tw in self._active:
            tw._running = False
            tw._queued = False
        self._active.clear()
        self._timer.stop()
        self._clock = _real_clock
        self.forced = None
        self.frame_log = None


def _real_clock() -> float:
    return time.perf_counter() * 1000.0


_driver: MotionDriver | None = None


def driver() -> MotionDriver:
    global _driver
    if _driver is None:
        _driver = MotionDriver()
        from PySide6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app is not None:
            _driver.setParent(app)
            app.applicationStateChanged.connect(lambda _s: _driver.refresh_system_setting())
    return _driver


class ManualClock:
    """Deterministic time for tests: `advance(ms)` steps the driver in 16 ms frames."""

    def __init__(self) -> None:
        self.t = 1000.0
        driver().set_clock(self.now)

    def now(self) -> float:
        return self.t

    def advance(self, ms: float, step: float = FRAME_MS) -> None:
        end = self.t + ms
        d = driver()
        while self.t < end - 1e-9:
            self.t = min(end, self.t + step)
            d.tick()


class Tween:
    """A value in [0, 1] (or a little beyond, for the spring) that moves toward a target."""
    __slots__ = ("value", "_start", "_target", "_t0", "_dur", "_curve", "_running", "_queued",
                 "on_change", "on_done")

    def __init__(self, value: float = 0.0, on_change: Callable[[], None] | None = None,
                 on_done: Callable[[], None] | None = None) -> None:
        self.value = float(value)
        self._start = self._target = float(value)
        self._t0 = 0.0
        self._dur = 0.0
        self._curve: Curve = ENTER
        self._running = False
        self._queued = False
        self.on_change = on_change
        self.on_done = on_done

    @property
    def target(self) -> float:
        return self._target

    @property
    def running(self) -> bool:
        return self._running

    def go(self, target: float, ms: float, curve: Curve = ENTER) -> None:
        """Move to `target` from the current value. A call that repeats the running target is ignored."""
        target = float(target)
        if target == self._target and (self._running or self.value == target):
            return
        d = driver()
        dist = abs(target - self.value)
        if not d.enabled or ms <= 0 or dist == 0.0:
            self._running = False
            self._target = target
            self._jump(target)
            return
        self._start = self.value
        self._target = target
        self._curve = curve
        self._dur = ms * min(1.0, dist)
        self._t0 = d.now()
        self._running = True
        d.start(self)

    def set(self, value: float) -> None:
        """Jump (no animation), cancelling any running move."""
        self._running = False
        self._target = float(value)
        self._jump(self._target)

    def finish(self) -> None:
        if self._running:
            self._running = False
            self._jump(self._target)

    def _jump(self, v: float) -> None:
        changed = v != self.value
        self.value = v
        if changed and self.on_change is not None:
            self.on_change()
        if self.on_done is not None:
            self.on_done()

    def _step(self, now: float) -> bool:
        if not self._running:
            return False
        p = (now - self._t0) / self._dur if self._dur > 0 else 1.0
        if p >= 1.0:
            self._running = False
            self.value = self._target
            if self.on_change is not None:
                self.on_change()
            if self.on_done is not None:
                self.on_done()
        else:
            self.value = self._start + (self._target - self._start) * self._curve(p)
            if self.on_change is not None:
                self.on_change()
        return self._running


class Ticker:
    """A steady per-frame callback on the shared driver (the live waveform pulse). `callback(dt_ms)` runs on every
    driver frame while started; `stop()` ends it. Unlike a Tween it has no end value and does not jump."""
    __slots__ = ("_running", "_queued", "callback", "_last")

    def __init__(self, callback: Callable[[float], None]) -> None:
        self._running = False
        self._queued = False
        self.callback = callback
        self._last = 0.0

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        d = driver()
        self._running = True
        self._last = d.now()
        d.start(self)

    def stop(self) -> None:
        self._running = False

    def finish(self) -> None:
        pass

    def _step(self, now: float) -> bool:
        if not self._running:
            return False
        dt = now - self._last
        self._last = now
        self.callback(dt)
        return self._running


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


class ButtonFx:
    """Hover / press / active state of one `.b` button of the prototype (bg 100 ms, press scale 80 ms)."""
    __slots__ = ("hover", "press", "act")

    def __init__(self, on_change: Callable[[], None]) -> None:
        self.hover = Tween(0.0, on_change)
        self.press = Tween(0.0, on_change)
        self.act = Tween(0.0, on_change)

    def set_hover(self, b: bool) -> None:
        self.hover.go(1.0 if b else 0.0, theme.MOTION_BTN_HOVER_MS, OUT)

    def set_press(self, b: bool) -> None:
        self.press.go(1.0 if b else 0.0, theme.MOTION_BTN_PRESS_MS, OUT)

    def set_active(self, b: bool) -> None:
        self.act.go(1.0 if b else 0.0, theme.MOTION_BTN_HOVER_MS, OUT)

    def scale(self) -> float:
        return 1.0 - (1.0 - theme.MOTION_BTN_PRESS_SCALE) * self.press.value
