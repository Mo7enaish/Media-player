"""ModalCard: the dialog card shared by the resume prompt and the File-not-found dialog (UI spec 6, 6.1).

A full-window child widget: dims the window with DIALOG_SCRIM and centres a 400 px card (surface, 1 px border,
radius 20, shadow). Title (optionally with a warning icon), a subtitle line or a wrapped body, an optional
4 px progress bar and two right-aligned pill buttons. Enter = primary, Esc = secondary. It takes keyboard
focus and swallows all other keys and every click outside its buttons.

Signals: primary(), secondary(), dismissed() (emitted once when the card has closed itself).
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen, QTextLayout, QTextOption
from PySide6.QtWidgets import QWidget

from hplayer.ui import motion, theme
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon
from hplayer.ui.keymap import logical_key
from hplayer.ui.shadow import paint_shadow

AL = Qt.AlignmentFlag


def wrap_lines(text: str, f, width: float) -> list[str]:
    """Word-wrap `text` to `width` px with font `f` (long words are broken)."""
    lay = QTextLayout(text, f)
    opt = QTextOption()
    opt.setWrapMode(QTextOption.WrapMode.WordWrap)
    lay.setTextOption(opt)
    lay.beginLayout()
    lines = []
    while True:
        ln = lay.createLine()
        if not ln.isValid():
            break
        ln.setLineWidth(width)
        lines.append(text[ln.textStart(): ln.textStart() + ln.textLength()].rstrip())
    lay.endLayout()
    return lines or [""]


class ModalCard(QWidget):
    primary = Signal()
    secondary = Signal()
    dismissed = Signal()

    def __init__(self, parent: QWidget, title: str, *, secondary_label: str, primary_label: str,
                 subtitle: str = "", body: str = "", warn_icon: bool = False,
                 progress: float | None = None, secondary_hint: str = "Esc",
                 primary_hint: str = "Enter") -> None:
        super().__init__(parent)
        self.title, self.subtitle, self.body = title, subtitle, body
        self.warn_icon = warn_icon
        self.progress = progress
        self.secondary_label, self.secondary_hint = secondary_label, secondary_hint
        self.primary_label, self.primary_hint = primary_label, primary_hint
        self._closed = False
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._f_title = font(theme.DIALOG_TITLE_PX, 600)
        self._f_sub = font(theme.DIALOG_SUB_PX, 400)
        self._f_btn_sec = font(theme.DIALOG_BTN_PX, 500)
        self._f_btn_pri = font(theme.DIALOG_BTN_PX, 600)
        self._f_hint = font(theme.DIALOG_HINT_PX, 400)
        self._press: str | None = None
        self._scrim = QColor(theme.DIALOG_SCRIM)
        self._bd = motion.Tween(0.0, self.update, self._on_anim_done)      # backdrop opacity
        self._cv = motion.Tween(0.0, self.update, self._on_anim_done)      # card opacity + scale 0.96 -> 1
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.show()
        self.raise_()
        self.setFocus(Qt.FocusReason.PopupFocusReason)
        self._bd.go(1.0, theme.MOTION_DIALOG_BACKDROP_MS, motion.OUT)
        self._cv.go(1.0, theme.MOTION_DIALOG_IN_MS, motion.ENTER)

    def _on_anim_done(self) -> None:
        if self._closed and self._bd.value <= 0.0 and self._cv.value <= 0.0:
            self.hide()
            self.deleteLater()

    # ---- geometry ----
    card_w = theme.DIALOG_W

    def _inner_w(self) -> int:
        return self.card_w - 2 * theme.DIALOG_PAD_X

    def _body_lines(self) -> list[str]:
        return wrap_lines(self.body, self._f_sub, self._inner_w()) if self.body else []

    def _body_line_h(self) -> float:
        return theme.DIALOG_SUB_PX * theme.DIALOG_BODY_LINE

    def card_height(self) -> float:
        h = theme.DIALOG_PAD_TOP + QFontMetrics(self._f_title).height()
        if self.subtitle:
            h += theme.DIALOG_TEXT_GAP + QFontMetrics(self._f_sub).height()
        elif self.body:
            h += theme.DIALOG_TEXT_GAP + len(self._body_lines()) * self._body_line_h()
        if self.progress is not None:
            h += theme.DIALOG_GAP + theme.DIALOG_PROGRESS_H
        h += theme.DIALOG_GAP + theme.DIALOG_BTN_H + theme.DIALOG_PAD_BOTTOM
        return h

    def card_rect(self) -> QRectF:
        w, h = self.card_w, self.card_height()
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def _btn_width(self, label: str, hint: str, f, pad: int) -> float:
        return 2 * pad + QFontMetrics(f).horizontalAdvance(label) + theme.DIALOG_HINT_GAP \
            + QFontMetrics(self._f_hint).horizontalAdvance(hint)

    def button_rects(self) -> dict[str, QRectF]:
        c = self.card_rect()
        y = c.bottom() - theme.DIALOG_PAD_BOTTOM - theme.DIALOG_BTN_H
        wp = self._btn_width(self.primary_label, self.primary_hint, self._f_btn_pri, theme.DIALOG_BTN_PRIMARY_PAD_X)
        ws = self._btn_width(self.secondary_label, self.secondary_hint, self._f_btn_sec,
                             theme.DIALOG_BTN_SECONDARY_PAD_X)
        xp = c.right() - theme.DIALOG_PAD_X - wp
        xs = xp - theme.DIALOG_BTN_GAP - ws
        return {"secondary": QRectF(xs, y, ws, theme.DIALOG_BTN_H),
                "primary": QRectF(xp, y, wp, theme.DIALOG_BTN_H)}

    # ---- paint ----
    def _paint_frame(self, p: QPainter) -> QRectF | None:
        """Scrim, then the animated card (opacity / scale, shadow, surface, border). Returns the card rect, or
        None while the card is not visible yet. Leaves `p` scaled / translated for the card content."""
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        self._scrim.setAlphaF(theme.DIALOG_SCRIM.alphaF() * max(0.0, min(1.0, self._bd.value)))
        p.fillRect(self.rect(), self._scrim)
        v = self._cv.value
        if v <= 0.0:
            return None
        c = self.card_rect()
        p.setOpacity(min(1.0, v))
        sc = theme.MOTION_DIALOG_SCALE + (1.0 - theme.MOTION_DIALOG_SCALE) * v
        p.translate(c.center())
        p.scale(sc, sc)
        p.translate(-c.center().x(), -c.center().y())
        paint_shadow(p, c, theme.RADIUS_DIALOG, theme.DIALOG_SHADOW_DY, theme.DIALOG_SHADOW_BLUR,
                     theme.DIALOG_SHADOW_ALPHA)
        p.setPen(QPen(theme.BORDER, 1))
        p.setBrush(theme.SURFACE)
        p.drawRoundedRect(c.adjusted(0.5, 0.5, -0.5, -0.5), theme.RADIUS_DIALOG, theme.RADIUS_DIALOG)
        return c

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        c = self._paint_frame(p)
        if c is None:
            return
        x = c.x() + theme.DIALOG_PAD_X
        y = c.y() + theme.DIALOG_PAD_TOP
        # title (+ warning icon)
        th = QFontMetrics(self._f_title).height()
        tx = x
        if self.warn_icon:
            paint_icon(p, "warning", QRectF(x, y + (th - theme.DIALOG_TITLE_ICON) / 2,
                                            theme.DIALOG_TITLE_ICON, theme.DIALOG_TITLE_ICON), theme.WARN)
            tx += theme.DIALOG_TITLE_ICON + theme.DIALOG_TITLE_ICON_GAP
        p.setFont(self._f_title)
        p.setPen(theme.TEXT)
        p.drawText(QRectF(tx, y, c.right() - theme.DIALOG_PAD_X - tx, th), int(AL.AlignVCenter | AL.AlignLeft),
                   self.title)
        y += th
        p.setFont(self._f_sub)
        p.setPen(theme.MUTED)
        if self.subtitle:
            y += theme.DIALOG_TEXT_GAP
            sh = QFontMetrics(self._f_sub).height()
            txt = QFontMetrics(self._f_sub).elidedText(self.subtitle, Qt.TextElideMode.ElideRight, self._inner_w())
            p.drawText(QRectF(x, y, self._inner_w(), sh), int(AL.AlignVCenter | AL.AlignLeft), txt)
            y += sh
        elif self.body:
            y += theme.DIALOG_TEXT_GAP
            lh = self._body_line_h()
            for ln in self._body_lines():
                p.drawText(QRectF(x, y, self._inner_w(), lh), int(AL.AlignVCenter | AL.AlignLeft), ln)
                y += lh
        if self.progress is not None:
            y += theme.DIALOG_GAP
            r = QRectF(x, y, self._inner_w(), theme.DIALOG_PROGRESS_H)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.DIALOG_PROGRESS_TRACK)
            p.drawRoundedRect(r, 2, 2)
            p.setBrush(theme.ACCENT)
            p.drawRoundedRect(QRectF(r.x(), r.y(), r.width() * max(0.0, min(1.0, self.progress)), r.height()), 2, 2)
        # buttons
        rects = self.button_rects()
        self._paint_button(p, rects["secondary"], self.secondary_label, self.secondary_hint, self._f_btn_sec,
                           theme.SURFACE_2, theme.TEXT, theme.MUTED, 1.0, theme.DIALOG_BTN_SECONDARY_PAD_X)
        self._paint_button(p, rects["primary"], self.primary_label, self.primary_hint, self._f_btn_pri,
                           theme.ACCENT, theme.ON_ACCENT, theme.ON_ACCENT, theme.DIALOG_PRIMARY_HINT_OPACITY,
                           theme.DIALOG_BTN_PRIMARY_PAD_X)

    def _paint_button(self, p, r: QRectF, label, hint, f, bg, fg, hint_color, hint_opacity, pad) -> None:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, theme.DIALOG_BTN_RADIUS, theme.DIALOG_BTN_RADIUS)
        lw = QFontMetrics(f).horizontalAdvance(label)
        p.setFont(f)
        p.setPen(fg)
        p.drawText(QRectF(r.x() + pad, r.y(), lw + 2, r.height()), int(AL.AlignVCenter | AL.AlignLeft), label)
        p.save()
        p.setOpacity(hint_opacity)
        p.setFont(self._f_hint)
        p.setPen(hint_color)
        hx = r.x() + pad + lw + theme.DIALOG_HINT_GAP
        p.drawText(QRectF(hx, r.y(), r.right() - pad - hx + 2, r.height()), int(AL.AlignVCenter | AL.AlignLeft), hint)
        p.restore()

    # ---- input ----
    def _hit(self, pos: QPointF) -> str | None:
        for name, r in self.button_rects().items():
            if r.contains(pos):
                return name
        return None

    def mousePressEvent(self, e) -> None:
        self._press = self._hit(e.position()) if e.button() == Qt.MouseButton.LeftButton else None
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        hit = self._hit(e.position())
        if hit and hit == self._press:
            self.trigger(hit)
        self._press = None
        e.accept()

    def mouseMoveEvent(self, e) -> None:
        self.setCursor(Qt.CursorShape.PointingHandCursor if self._hit(e.position())
                       else Qt.CursorShape.ArrowCursor)
        e.accept()

    def keyPressEvent(self, e) -> None:
        k = logical_key(e)
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.trigger("primary")
        elif k == Qt.Key.Key_Escape:
            self.trigger("secondary")
        e.accept()                      # modal: no other key gets through

    def trigger(self, which: str) -> None:
        if self._closed:
            return
        (self.primary if which == "primary" else self.secondary).emit()
        self.close_card()

    def close_card(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.parentWidget() is not None:
            self.parentWidget().removeEventFilter(self)
        # logic first: no more mouse / keyboard for this card, the owner learns about it now
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.clearFocus()
        self.dismissed.emit()
        self._bd.go(0.0, theme.MOTION_DIALOG_OUT_MS, motion.EXIT)
        self._cv.go(0.0, theme.MOTION_DIALOG_OUT_MS, motion.EXIT)

    def eventFilter(self, obj, ev) -> bool:
        if obj is self.parentWidget() and ev.type() == QEvent.Type.Resize:
            self.setGeometry(self.parentWidget().rect())
        return False
