"""+5 s / -5 s (and +-30 s) feedback bubbles on the video (spec 11 / playlist-motion.html).

A 120 px dark circle with the text in the middle-left / middle-right of the video. In: opacity + scale
0.8 -> 1 in 180 ms; held 370 ms; out 180 ms. Painted alpha only (no graphics effect over the GL surface),
never takes the mouse.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from hplayer.ui import motion, theme
from hplayer.ui.fonts import font


class _Bubble(QWidget):
    def __init__(self, parent: QWidget, side: str) -> None:
        super().__init__(parent)
        self.side = side
        self.text = ""
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.resize(theme.MOTION_BUBBLE_D, theme.MOTION_BUBBLE_D)
        self._f = font(theme.MOTION_BUBBLE_PX, 600)
        self._v = motion.Tween(0.0, self.update, self._done)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.fade_out)
        self.hide()

    def value(self) -> float:
        return self._v.value

    def flash(self, text: str) -> None:
        self.text = text
        self.show()
        self.raise_()
        self._v.go(1.0, theme.MOTION_BUBBLE_IN_MS, motion.LINEAR)
        self._timer.start(theme.MOTION_BUBBLE_IN_MS + theme.MOTION_BUBBLE_HOLD_MS)
        self.update()

    def fade_out(self) -> None:
        self._timer.stop()
        self._v.go(0.0, theme.MOTION_BUBBLE_OUT_MS, motion.LINEAR)

    def _done(self) -> None:
        if self._v.value <= 0.0 and self._v.target <= 0.0:
            self.hide()

    def paintEvent(self, _e) -> None:
        v = self._v.value
        if v <= 0.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setOpacity(motion.OUT(v))
        sc = theme.MOTION_BUBBLE_SCALE + (1.0 - theme.MOTION_BUBBLE_SCALE) * motion.ENTER(v)
        c = self.rect().center()
        p.translate(c.x() + 0.5, c.y() + 0.5)
        p.scale(sc, sc)
        d = theme.MOTION_BUBBLE_D
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.MOTION_BUBBLE_BG)
        p.drawEllipse(-d / 2, -d / 2, d, d)
        p.setPen(theme.TEXT)
        p.setFont(self._f)
        p.drawText(-d / 2, -d / 2, d, d, int(Qt.AlignmentFlag.AlignCenter), self.text)


class SeekBubbles:
    def __init__(self, parent: QWidget) -> None:
        self.back = _Bubble(parent, "back")
        self.fwd = _Bubble(parent, "fwd")

    def place(self, w: int, h: int) -> None:
        d, inset = theme.MOTION_BUBBLE_D, theme.MOTION_BUBBLE_INSET
        y = h // 2 - d // 2 + theme.MOTION_BUBBLE_DY
        self.back.move(inset, y)
        self.fwd.move(w - inset - d, y)

    def flash(self, seconds: int, text: str) -> None:
        """Show the bubble of the matching side; the other one fades out."""
        on, off = (self.fwd, self.back) if seconds > 0 else (self.back, self.fwd)
        off.fade_out()
        on.flash(text)
