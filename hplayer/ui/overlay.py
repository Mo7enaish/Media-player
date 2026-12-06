"""Overlay strip over the bottom of the video: scrim (48 px) + timeline + controls row.

Show 150 ms ease-out, hide 250 ms ease-in (spec 11). The opacity is painted by each child
(no QGraphicsOpacityEffect over GL). Once a hide starts the strip stops taking mouse events at once; it is
hidden when the fade has finished.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

from hplayer.ui import motion, theme
from hplayer.ui.control_bar import ControlBar
from hplayer.ui.timeline import Timeline

STRIP_H = theme.SCRIM_H + theme.TIMELINE_H + theme.CONTROLS_H   # 118


class Overlay(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.timeline = Timeline(self)
        self.controls = ControlBar(self)
        self._fade = 1.0
        self._target = 1.0
        self._tw = motion.Tween(1.0, self._on_tween, self._on_anim_done)
        self._grad: QLinearGradient | None = None
        self.setFixedHeight(STRIP_H)

    # ---- layout ----
    def relayout(self, width: int, video_height: int) -> None:
        self.setGeometry(0, video_height - STRIP_H, width, STRIP_H)
        self.timeline.setGeometry(0, theme.SCRIM_H, width, Timeline.HEIGHT)
        self.controls.setGeometry(0, theme.SCRIM_H + theme.TIMELINE_H, width, theme.CONTROLS_H)
        self.controls.raise_()

    # ---- fade ----
    def get_fade(self) -> float:
        return self._fade

    def set_fade(self, v: float) -> None:
        self._fade = v
        self.timeline.set_fade(v)
        self.controls.set_fade(v)
        self.update()

    @property
    def target(self) -> float:
        return self._target

    def fade_to(self, visible: bool, animate: bool = True) -> None:
        target = 1.0 if visible else 0.0
        self._target = target
        if visible:
            self.show()
        # a strip that is on its way out no longer takes the mouse (CSS pointer-events: none)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not visible)
        if not animate or self.parentWidget() is None or not self.isVisibleTo(self.parentWidget()):
            self._tw.set(target)
            return
        if visible:
            self._tw.go(1.0, theme.MOTION_OVERLAY_IN_MS, motion.OUT)
        else:
            self._tw.go(0.0, theme.MOTION_OVERLAY_OUT_MS, motion.EXIT)

    def _on_tween(self) -> None:
        self.set_fade(self._tw.value)

    def _on_anim_done(self) -> None:
        if self._target <= 0.0 and self._tw.value <= 0.0:
            self.timeline.tooltip_widget().hide()
            self.hide()

    # ---- paint ----
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setOpacity(self._fade)
        if self._grad is None:
            g = QLinearGradient(0, 0, 0, STRIP_H)
            g.setColorAt(0.0, theme.SCRIM_TOP)
            g.setColorAt(1.0, theme.SCRIM_BOTTOM)
            self._grad = g
        p.fillRect(self.rect(), self._grad)
