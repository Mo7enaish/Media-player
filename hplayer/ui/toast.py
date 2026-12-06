"""Error toast on the start screen (UI spec 6.1): "Can't play this file: <name>".

Bottom-centre, 28 px from the bottom of its parent. Visible 4 s, then a 200 ms fade. A click dismisses it.
`show_error(name)` replaces whatever toast is showing. `clock` hooks exist for tests (timers are Qt timers).
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from hplayer.ui import motion, theme
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon
from hplayer.ui.shadow import paint_shadow

PREFIX = "Can't play this file: "
MARGIN = theme.TOAST_SHADOW_BLUR + theme.TOAST_SHADOW_DY


class Toast(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._f = font(theme.TOAST_PX, 400)
        self._fb = font(theme.TOAST_PX, 600)
        self._name = ""
        self._prefix = PREFIX
        self._opacity = 1.0
        self._dy = 0.0
        self._exiting = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._start_fade)
        self._tw = motion.Tween(0.0, self._on_tween, self._on_done)
        self.hide()

    def _on_tween(self) -> None:
        v = self._tw.value
        self._opacity = v
        self._dy = theme.MOTION_TOAST_DY * (1.0 - v) if not self._exiting else 0.0
        self.update()

    def _on_done(self) -> None:
        if self._tw.value <= 0.0 and self._tw.target <= 0.0:
            self._exiting = False
            self.hide()

    # ---- API ----
    def name(self) -> str:
        return self._name

    def is_showing(self) -> bool:
        return self.isVisible()

    def is_fading(self) -> bool:
        return self._exiting and self._tw.running

    def show_error(self, name: str, prefix: str = PREFIX) -> None:
        """Show (or replace) the toast. Restarts the 4 s timer. `prefix` = the regular-weight text before the name."""
        self._timer.stop()
        self._name = name
        self._prefix = prefix
        self._exiting = False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self._relayout()
        self.show()
        self.raise_()
        self._tw.go(1.0, theme.MOTION_TOAST_IN_MS, motion.ENTER)
        self.update()
        self._timer.start(theme.TOAST_VISIBLE_MS)

    def dismiss(self, animate: bool = False) -> None:
        self._timer.stop()
        if animate and self.isVisible():
            self._start_fade()
        else:
            self._tw.set(0.0)
            self._exiting = False
            self.hide()

    # ---- internals ----
    def _start_fade(self) -> None:
        self._exiting = True
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._tw.go(0.0, theme.MOTION_TOAST_OUT_MS, motion.EXIT)

    def box_width(self) -> int:
        fm, fb = QFontMetrics(self._f), QFontMetrics(self._fb)
        return (theme.TOAST_PAD_L + theme.TOAST_ICON + theme.TOAST_GAP + fm.horizontalAdvance(self._prefix)
                + fb.horizontalAdvance(self._name) + theme.TOAST_PAD_R + 1)     # +1: never elide by rounding

    def _relayout(self) -> None:
        pw = self.parentWidget()
        bw = min(self.box_width(), max(0, pw.width() - 16)) if pw else self.box_width()
        w, h = bw + 2 * MARGIN, theme.TOAST_H + 2 * MARGIN
        self.resize(w, h)
        if pw:
            self.move((pw.width() - bw) // 2 - MARGIN,
                      pw.height() - theme.TOAST_BOTTOM - theme.TOAST_H - MARGIN)

    def reposition(self) -> None:
        if self.isVisible():
            self._relayout()

    def box_rect(self) -> QRectF:
        return QRectF(MARGIN, MARGIN, self.width() - 2 * MARGIN, theme.TOAST_H)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setOpacity(self._opacity)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.translate(0, self._dy)
        b = self.box_rect()
        paint_shadow(p, b, theme.TOAST_RADIUS, theme.TOAST_SHADOW_DY, theme.TOAST_SHADOW_BLUR,
                     theme.TOAST_SHADOW_ALPHA)
        p.setPen(QPen(theme.BORDER, 1))
        p.setBrush(theme.SURFACE)
        p.drawRoundedRect(b.adjusted(0.5, 0.5, -0.5, -0.5), theme.TOAST_RADIUS, theme.TOAST_RADIUS)
        x = b.x() + theme.TOAST_PAD_L
        paint_icon(p, "warning", QRectF(x, b.center().y() - theme.TOAST_ICON / 2, theme.TOAST_ICON,
                                        theme.TOAST_ICON), theme.WARN)
        x += theme.TOAST_ICON + theme.TOAST_GAP
        fm, fb = QFontMetrics(self._f), QFontMetrics(self._fb)
        avail = b.right() - theme.TOAST_PAD_R - x
        al = int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        pw = fm.horizontalAdvance(self._prefix)
        p.setFont(self._f)
        p.setPen(theme.TEXT)
        p.drawText(QRectF(x, b.y(), pw + 2, b.height()), al, self._prefix)
        p.setFont(self._fb)
        name = fb.elidedText(self._name, Qt.TextElideMode.ElideMiddle, max(0, int(avail - pw)))
        p.drawText(QRectF(x + pw, b.y(), max(0.0, avail - pw) + 2, b.height()), al, name)

    def mousePressEvent(self, e) -> None:
        if self.box_rect().contains(e.position()):
            self.dismiss(True)
            e.accept()
        else:
            e.ignore()
