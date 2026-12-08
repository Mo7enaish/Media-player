"""Drop hint over the video while a subtitle file is dragged onto the player (UI spec 12.5).

Painted widget (no graphics effect over the GL surface): scrim, inset dashed accent border and a pill with
"Drop to load subtitles" + "for <video name>". Fades in / out through the motion driver (180 ms).
"""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from hplayer.ui import motion, theme
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon


class DropHint(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._name = ""
        self._text = theme.DROP_HINT_TEXT
        self._radius = theme.RADIUS_VIDEO
        self._tw = motion.Tween(0.0, self.update, self._done)
        self.hide()

    def _done(self) -> None:
        if self._tw.value <= 0.0:
            self.hide()

    def is_showing(self) -> bool:
        return self.isVisible() and self._tw.target > 0.0

    def text(self) -> str:
        return self._text

    def show_for(self, video_name: str, text: str | None = None, region: QRect | None = None) -> None:
        """Over the whole parent (the video), or over `region` only (the start screen's drop zone, 12.5)."""
        self._name = video_name
        self._text = text or theme.DROP_HINT_TEXT
        self._radius = theme.RADIUS_VIDEO if region is None else theme.START_DROP_RADIUS
        self.setGeometry(self.parentWidget().rect() if region is None else region)
        self.show()
        self.raise_()
        self._tw.go(1.0, theme.MOTION_DROPHINT_MS, motion.OUT)

    def hide_hint(self) -> None:
        if self.isVisible():
            self._tw.go(0.0, theme.MOTION_DROPHINT_MS, motion.OUT)

    def paintEvent(self, _e) -> None:
        v = self._tw.value
        if v <= 0.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(v)
        r = QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.DROP_HINT_BG)
        p.drawRoundedRect(r, self._radius, self._radius)
        inset = theme.DROP_HINT_INSET
        pen = QPen(theme.ACCENT, theme.DROP_HINT_BORDER_W, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(inset, inset, -inset, -inset), 14, 14)
        f = font(theme.DROP_HINT_PX, 600)
        tw = QFontMetrics(f).horizontalAdvance(self._text)
        w = 2 * theme.DROP_HINT_PILL_PAD_X + theme.DROP_HINT_ICON + 8 + tw
        pill = QRectF(r.center().x() - w / 2, r.center().y() - theme.DROP_HINT_PILL_H, w, theme.DROP_HINT_PILL_H)
        p.setPen(QPen(theme.BORDER, 1))
        p.setBrush(theme.SURFACE)
        p.drawRoundedRect(pill, theme.DROP_HINT_PILL_RADIUS, theme.DROP_HINT_PILL_RADIUS)
        ix = pill.x() + theme.DROP_HINT_PILL_PAD_X
        paint_icon(p, "upload", QRectF(ix, pill.center().y() - theme.DROP_HINT_ICON / 2, theme.DROP_HINT_ICON,
                                       theme.DROP_HINT_ICON), theme.ACCENT)
        p.setFont(f)
        p.setPen(theme.TEXT)
        p.drawText(QRectF(ix + theme.DROP_HINT_ICON + 8, pill.y(), tw + 2, pill.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._text)
        if self._name:
            f2 = font(theme.DROP_HINT_SUB_PX, 400)
            p.setFont(f2)
            p.setPen(theme.MUTED)
            txt = QFontMetrics(f2).elidedText("for " + self._name, Qt.TextElideMode.ElideMiddle, int(r.width() - 80))
            p.drawText(QRectF(r.x(), pill.bottom() + 10, r.width(), 20), Qt.AlignmentFlag.AlignCenter, txt)
