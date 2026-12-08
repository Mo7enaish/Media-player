"""Play / pause flash in the centre of the video (spec 11; added at the user's request 2026-12-08).

A 96 px dark circle with the NEW state's icon (drawn shapes: play triangle / two pause bars, 40 px, white).
In: opacity 0 -> 1 and scale 0.8 -> 1 over 120 ms (`enter`); then out: opacity 1 -> 0 and scale 1 -> 1.1 over 350 ms.
Painted alpha only (no graphics effect over the GL surface); the widget covers the video, is transparent for
the mouse and never touches the overlay controls. With Windows animation effects off it is shown statically
for the out duration and then hidden (same end state, no motion).
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPolygonF
from PySide6.QtWidgets import QWidget

from hplayer.ui import motion, theme


class PlayFlash(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.kind = "play"              # the icon: the state the toggle led to ("pause" = now paused)
        self.count = 0                  # flashes started (tests / diagnostics)
        self._static = False
        self._in = motion.Tween(0.0, self.update, self._in_done)
        self._out = motion.Tween(0.0, self.update, self._out_done)
        # logic delay of the motion-off path (the static display), not an animation step
        self._static_timer = QTimer(self)
        self._static_timer.setSingleShot(True)
        self._static_timer.timeout.connect(self.cancel)
        self.hide()

    def place(self, w: int, h: int) -> None:
        self.setGeometry(0, 0, w, h)

    # ---- state ----
    def flash(self, paused: bool) -> None:
        """Start (or restart) the flash for a toggle that led to `paused`."""
        self.kind = "pause" if paused else "play"
        self.count += 1
        self._reset()
        self._static = not motion.driver().enabled
        self.show()
        self.raise_()
        if self._static:
            self._in.set(1.0)
            self._static_timer.start(theme.FLASH_OUT_MS)
        else:
            self._in.go(1.0, theme.FLASH_IN_MS, motion.ENTER)
        self.update()

    def cancel(self) -> None:
        """Remove the flash at once (the 2x hold took over, or the static display ended)."""
        self._reset()
        self.hide()

    def _reset(self) -> None:
        self._static_timer.stop()
        self._static = False
        self._out.set(0.0)
        self._in.set(0.0)

    def _in_done(self) -> None:
        if not self._static and self._in.value >= 1.0 and self._out.target <= 0.0:
            self._out.go(1.0, theme.FLASH_OUT_MS, motion.OUT)

    def _out_done(self) -> None:
        if self._out.value >= 1.0:
            self.cancel()

    # ---- values ----
    def alpha(self) -> float:
        return 1.0 - self._out.value if self._out.value > 0.0 else self._in.value

    def scale(self) -> float:
        if self._out.value > 0.0:
            return 1.0 + (theme.FLASH_SCALE_TO - 1.0) * self._out.value
        return theme.FLASH_SCALE_FROM + (1.0 - theme.FLASH_SCALE_FROM) * self._in.value

    # ---- paint ----
    def paintEvent(self, _e) -> None:
        a = self.alpha()
        if a <= 0.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(a)
        sc = self.scale()
        p.translate(self.width() / 2, self.height() / 2)
        p.scale(sc, sc)
        d = theme.FLASH_D
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.FLASH_BG)
        p.drawEllipse(QRectF(-d / 2, -d / 2, d, d))
        p.setBrush(theme.FLASH_ICON)
        h = theme.FLASH_ICON_PX
        if self.kind == "pause":
            bw, gap = theme.FLASH_BAR_W, theme.FLASH_BAR_GAP
            x = -(2 * bw + gap) / 2
            for i in range(2):
                p.drawRoundedRect(QRectF(x + i * (bw + gap), -h / 2, bw, h), 2, 2)
        else:
            w = theme.FLASH_PLAY_W
            x = -w / 2 + w / 12                  # optical centring: the triangle's centroid, not its bounding box
            p.drawPolygon(QPolygonF([QPointF(x, -h / 2), QPointF(x + w, 0), QPointF(x, h / 2)]))
