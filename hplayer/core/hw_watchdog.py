"""Pure stall watchdog for hardware decoding. Clock injected (`now() -> float`)."""
from __future__ import annotations

from typing import Protocol


class _Clock(Protocol):
    def now(self) -> float: ...


class HwWatchdog:
    def __init__(self, clock: _Clock, stall_s: float = 5.0, epsilon: float = 0.01, gap_s: float = 3.0) -> None:
        self._clock = clock
        self.stall_s = stall_s
        self.gap_s = gap_s                   # a tick later than this after the previous one = suspend / UI freeze
        self._last_tick: float | None = None
        self._eps = epsilon
        self._active = False
        self._paused = False
        self._last_pos: float | None = None
        self._last_move = 0.0

    def start(self) -> None:
        """Begin watching (call when playback starts/loads)."""
        self._active = True
        self.reset()

    def stop(self) -> None:
        self._active = False

    def reset(self) -> None:
        self._last_pos = None
        self._last_move = self._clock.now()

    def note_tick(self) -> bool:
        """Call once per controller tick. A big gap since the previous tick means the machine slept (or the UI froze):
        the frozen position is not the decoder's fault, so the stall timer restarts. Returns True when it did."""
        now = self._clock.now()
        last, self._last_tick = self._last_tick, now
        if last is not None and now - last > self.gap_s:
            self.reset()
            return True
        return False

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self._last_move = self._clock.now()

    def on_position(self, pos: float) -> None:
        if self._last_pos is None or abs(pos - self._last_pos) > self._eps:
            self._last_pos = pos
            self._last_move = self._clock.now()

    def is_stalled(self) -> bool:
        if not self._active or self._paused:
            return False
        return self._clock.now() - self._last_move >= self.stall_s
