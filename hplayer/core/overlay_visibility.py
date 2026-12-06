"""OverlayVisibility: pure show/hide rules of UI spec §3.3. No Qt widgets.

Clock is any object with `now() -> float` (seconds).
"""
from __future__ import annotations

from typing import Callable, Protocol


class Clock(Protocol):
    def now(self) -> float: ...


class OverlayVisibility:
    def __init__(self, clock: Clock, idle_s: float = 2.5) -> None:
        """visible / cursor_visible start True. Calls every callback in
        `on_changed` (no args) whenever either value changes."""
        self.visible: bool = True
        self.cursor_visible: bool = True
        self.on_changed: list[Callable[[], None]] = []
        self._clock = clock
        self._idle_s = idle_s
        self._last_activity = clock.now()
        self._left = False
        self._paused = self._hover = self._menu = self._drag = False

    # -- helpers
    @property
    def _blocked(self) -> bool:
        return self._paused or self._hover or self._menu or self._drag

    def _set(self, visible: bool, cursor: bool) -> None:
        if (visible, cursor) != (self.visible, self.cursor_visible):
            self.visible, self.cursor_visible = visible, cursor
            for cb in list(self.on_changed):
                cb()

    def _activity(self) -> None:
        self._last_activity = self._clock.now()
        self._left = False
        self._set(True, True)

    def _set_block(self, name: str, b: bool) -> None:
        was = self._blocked
        setattr(self, name, bool(b))
        if self._blocked:
            self._set(True, True)
        elif was:
            # condition cleared: the idle timer starts again
            self._last_activity = self._clock.now()
            self._left = False

    # inputs
    def mouse_moved_in_video(self) -> None:
        self._activity()

    def mouse_left_video(self) -> None:
        if self._blocked:
            return
        self._left = True
        self._set(False, True)   # cursor is outside the video; nothing to hide

    def key_pressed(self) -> None:
        self._activity()

    def set_paused(self, b: bool) -> None: self._set_block("_paused", b)
    def set_hover_controls(self, b: bool) -> None: self._set_block("_hover", b)
    def set_menu_open(self, b: bool) -> None: self._set_block("_menu", b)   # overlay AND header menus
    def set_dragging(self, b: bool) -> None: self._set_block("_drag", b)

    def tick(self) -> None:
        """Called periodically (~100 ms) by the UI timer."""
        if self._blocked:
            self._set(True, True)
        elif self._left:
            self._set(False, True)
        elif self._clock.now() - self._last_activity >= self._idle_s:
            self._set(False, False)
