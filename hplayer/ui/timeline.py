"""Timeline (UI spec 3.1): thin seek bar with hover growth, hover fill and time tooltip.

Signals (contract, see signals_stubs.md): seek_requested(float), drag_started(),
drag_moved(float), drag_finished(float), hover_changed(bool).
A click emits seek_requested; a drag emits drag_started, drag_moved..., drag_finished.
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from hplayer.core.timefmt import format_time  # noqa: F401  (re-exported)
from hplayer.ui import motion, theme
from hplayer.ui.fonts import font

DRAG_THRESHOLD_PX = 3


class TimeTip(QWidget):
    """The hover tooltip above the timeline (surface, 1 px border, radius 8, 12 px 600)."""

    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._text = ""
        self._fade = 1.0
        self._font = font(theme.TL_TIP_PX, 600, tabular=True)
        self.hide()

    def set_fade(self, v: float) -> None:
        self._fade = v
        self.update()

    def set_text(self, text: str) -> None:
        self._text = text
        w = QFontMetrics(self._font).horizontalAdvance(text)
        self.resize(w + 2 * theme.TL_TIP_PAD_X + 2, theme.TL_TIP_H)
        self.update()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._fade)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(theme.BORDER, 1))
        p.setBrush(theme.SURFACE)
        p.drawRoundedRect(r, theme.TL_TIP_RADIUS, theme.TL_TIP_RADIUS)
        p.setPen(theme.TEXT)
        p.setFont(self._font)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._text)


class Timeline(QWidget):
    seek_requested = Signal(float)
    drag_started = Signal()
    drag_moved = Signal(float)
    drag_finished = Signal(float)
    hover_changed = Signal(bool)

    HEIGHT = 16   # 14 px hit area + 2 px so the 14 px hover knob is not clipped

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFixedHeight(self.HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._pos = 0.0
        self._dur: float | None = None
        self._hover = False
        self._cx = 0.0
        self._pressed = False
        self._dragging = False
        self._press_x = 0.0
        self._fade = 1.0
        self._hot = motion.Tween(0.0, self.update)       # track 3->5 px, knob 0.86->1 (120 ms ease-out)
        self._tip = TimeTip(parent if parent is not None else self)

    # ---- state ----
    def set_progress(self, position: float, duration: float | None) -> None:
        self._pos = max(0.0, position or 0.0)
        self._dur = duration if duration and duration > 0 else None
        self.update()

    def set_fade(self, v: float) -> None:
        self._fade = v
        self._tip.set_fade(v)
        if v <= 0.0:
            self._tip.hide()
        self.update()

    @property
    def dragging(self) -> bool:
        return self._dragging

    def tooltip_widget(self) -> TimeTip:
        return self._tip

    # ---- geometry ----
    def _track_x(self) -> tuple[float, float]:
        return float(theme.TL_INSET), float(self.width() - theme.TL_INSET)

    def x_to_time(self, x: float) -> float:
        x0, x1 = self._track_x()
        if not self._dur or x1 <= x0:
            return 0.0
        f = min(1.0, max(0.0, (x - x0) / (x1 - x0)))
        return f * self._dur

    def _frac(self) -> float:
        if not self._dur:
            return 0.0
        return min(1.0, max(0.0, self._pos / self._dur))

    # ---- painting ----
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._fade)
        x0, x1 = self._track_x()
        hot = self._hot.value
        hovering = hot > 0.0
        th = theme.TL_TRACK_H + (theme.TL_TRACK_H_HOVER - theme.TL_TRACK_H) * hot
        ty = float(theme.TL_TRACK_TOP) - (th - theme.TL_TRACK_H) / 2      # grows around its centre line
        kd = theme.TL_KNOB_HOVER * (theme.MOTION_TL_KNOB_SCALE + (1.0 - theme.MOTION_TL_KNOB_SCALE) * hot)
        w = x1 - x0
        px = x0 + self._frac() * w
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.TRACK)
        p.drawRoundedRect(QRectF(x0, ty, w, th), 2, 2)
        if hovering and self._dur and self._cx > px:
            cx = min(self._cx, x1)
            p.setBrush(theme.HOVER_FILL)
            p.drawRect(QRectF(px, ty, cx - px, th))
        if px > x0:
            p.setBrush(theme.ACCENT)
            p.drawRoundedRect(QRectF(x0, ty, px - x0, th), 2, 2)
        p.setBrush(theme.ACCENT)
        p.drawEllipse(QPointF(px, ty + th / 2), kd / 2, kd / 2)

    # ---- tooltip ----
    def _sync_hot(self) -> None:
        self._hot.go(1.0 if (self._hover or self._dragging) else 0.0, theme.MOTION_TL_MS, motion.OUT)

    def _update_tip(self) -> None:
        if not (self._hover or self._dragging) or not self._dur or self._fade <= 0:
            self._tip.hide()
            return
        t = self.x_to_time(self._cx)
        self._tip.set_text(format_time(t, hours=self._dur >= 3600))
        # 18 px above the track bottom edge, centred on the cursor, kept inside the video
        track_bottom = theme.TL_TRACK_TOP + theme.TL_TRACK_H_HOVER
        top_in_self = track_bottom - theme.TL_TIP_GAP - theme.TL_TIP_H
        pos = self.mapTo(self._tip.parentWidget(), QPointF(self._cx, top_in_self).toPoint()) \
            if self._tip.parentWidget() is not self else QPointF(self._cx, top_in_self).toPoint()
        pw = self._tip.parentWidget().width() if self._tip.parentWidget() else self.width()
        x = int(pos.x() - self._tip.width() / 2)
        x = max(0, min(pw - self._tip.width(), x))
        self._tip.move(x, pos.y())
        self._tip.show()
        self._tip.raise_()

    # ---- mouse ----
    def enterEvent(self, e) -> None:
        self._hover = True
        self.hover_changed.emit(True)
        self._sync_hot()
        self.update()

    def leaveEvent(self, e) -> None:
        self._hover = False
        self.hover_changed.emit(False)
        self._sync_hot()
        self._update_tip()
        self.update()

    def mouseMoveEvent(self, e) -> None:
        self._cx = e.position().x()
        if not self._hover:
            self._hover = True
            self.hover_changed.emit(True)
            self._sync_hot()
        if self._pressed:
            if not self._dragging and abs(self._cx - self._press_x) >= DRAG_THRESHOLD_PX:
                self._dragging = True
                self._sync_hot()
                self.drag_started.emit()
            if self._dragging:
                t = self.x_to_time(self._cx)
                self._pos = t
                self.drag_moved.emit(t)
        self._update_tip()
        self.update()
        e.accept()

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        self._pressed = True
        self._press_x = self._cx = e.position().x()
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton or not self._pressed:
            e.ignore()
            return
        self._pressed = False
        t = self.x_to_time(e.position().x())
        if self._dragging:
            self._dragging = False
            self._sync_hot()
            self._pos = t
            self.drag_finished.emit(t)
        elif self._dur:
            self._pos = t
            self.seek_requested.emit(t)
        self._update_tip()
        self.update()
        e.accept()
