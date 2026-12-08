"""Playlist panel (UI spec 9.2): docked on the right inside the video area, custom painted.

`info(path)` -> (position, duration | None, finished) | None gives the saved state of a file.
Signals: jump_requested(int flat index), close_requested(), opened(), closed().
The panel never takes keyboard focus; the main window handles L / Esc.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from hplayer.core.playlist import Playlist
from hplayer.core.timefmt import format_time
from hplayer.ui import motion, theme
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon

AL = Qt.AlignmentFlag
LEFT_V = int(AL.AlignVCenter | AL.AlignLeft)
_NUM = re.compile(r"^\s*(\d+)[\s._\-]+(.*)$")


def split_name(name: str) -> tuple[str | None, str]:
    """'33 NN Backpropagation.mp4' -> ('33', 'NN Backpropagation'); no leading number -> (None, title)."""
    base = os.path.splitext(name)[0]
    m = _NUM.match(base)
    if m and m.group(2).strip():
        return m.group(1), m.group(2).strip()
    return None, base


@dataclass
class Entry:
    kind: str               # "sec" | "row"
    y: int                  # content coordinates (top of the list content, before scrolling)
    h: int
    text: str = ""
    index: int = -1         # flat playlist index (rows)
    num: str = ""
    title: str = ""
    meta: str = ""
    pct: float | None = None    # progress bar fill (started, unfinished files)
    done: bool = False


class PlaylistPanel(QWidget):
    jump_requested = Signal(int)
    close_requested = Signal()
    opened = Signal()
    closed = Signal()

    def __init__(self, info: Callable[[str], object], parent: QWidget) -> None:
        super().__init__(parent)
        self._info = info
        self._bottom = theme.PANEL_BOTTOM
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._pl: Playlist | None = None
        self._cur = -1
        self._entries: list[Entry] = []
        self._content_h = 0
        self._scroll = 0
        self._hover = -1                # index into _entries
        self._hover_close = False
        self._press: tuple[str, int] | None = None
        self._f_title = font(theme.PANEL_TITLE_PX, 600)
        self._f_sub = font(theme.PANEL_SUB_PX, 400)
        self._f_sec = font(theme.PANEL_SEC_PX, 400, spacing=theme.PANEL_SEC_SPACING)
        self._f_num = font(theme.PANEL_NUM_PX, 400)
        self._f_rt = font(theme.PANEL_ROW_TITLE_PX, 400)
        self._f_rt_b = font(theme.PANEL_ROW_TITLE_PX, 600)
        self._f_meta = font(theme.PANEL_ROW_META_PX, 400)
        self._f_foot = font(theme.PANEL_FOOT_PX, 400)
        # ---- motion (spec 11): `_open` is the logical state; the widget stays visible while it slides out
        self._open = False
        self._op = motion.Tween(0.0, self.update, self._on_anim_done)      # opacity
        self._tx = motion.Tween(0.0, self.update, self._on_anim_done)      # translateX 24 -> 0
        self._hov: dict[int, motion.Tween] = {}
        self._cfx = motion.ButtonFx(self._repaint_close)
        self._bg = QColor(255, 255, 255)
        self.hide()

    def _repaint_close(self) -> None:
        self.update(self.close_rect().adjusted(-3, -3, 3, 3).toRect())

    def _on_anim_done(self) -> None:
        if not self._open and self._op.value <= 0.0 and self._tx.value <= 0.0:
            self.hide()

    def _row_tween(self, i: int) -> motion.Tween:
        t = self._hov.get(i)
        if t is None:
            def cb(i=i) -> None:
                if i < len(self._entries):
                    e = self._entries[i]
                    top = self.list_rect().y() + e.y - self._scroll
                    self.update(int(theme.PANEL_LIST_PAD[1]) - 2, int(top) - 2,
                                self.width() - 2 * theme.PANEL_LIST_PAD[1] + 4, e.h + 4)
            t = self._hov[i] = motion.Tween(0.0, cb)
        return t

    def _set_hover(self, i: int) -> None:
        if i == self._hover:
            return
        old, self._hover = self._hover, i
        if old >= 0:
            self._row_tween(old).go(0.0, theme.MOTION_ROW_HOVER_MS, motion.OUT)
        if i >= 0:
            self._row_tween(i).go(1.0, theme.MOTION_ROW_HOVER_MS, motion.OUT)

    # ---- state ----
    def is_open(self) -> bool:
        return self._open

    def set_playlist(self, pl: Playlist | None) -> None:
        self._pl = pl
        self._cur = -1
        if pl is None:
            self.close_panel(animate=False)
        self._scroll = 0
        self._rebuild()

    def set_index(self, index: int) -> None:
        self._cur = index
        self._rebuild()
        if self._open:
            self.scroll_to_current()

    def refresh(self) -> None:
        """Re-read the saved state of every file (progress, watched)."""
        self._rebuild()

    def open_panel(self) -> None:
        if self._pl is None or self._open:
            return
        self.place()
        self._rebuild()
        self._open = True
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.show()
        self.raise_()
        mask = getattr(self.parentWidget(), "mask", None)
        if mask is not None:
            mask.raise_()                      # rounded video corners clip the panel too
        self.scroll_to_current()
        self._op.go(1.0, theme.MOTION_PANEL_FADE_IN_MS, motion.ENTER)
        self._tx.go(1.0, theme.MOTION_PANEL_SLIDE_IN_MS, motion.ENTER)
        self.opened.emit()

    def close_panel(self, animate: bool = True) -> None:
        """State changes at once (closed() is emitted now); the widget is hidden when the slide-out ends."""
        if not self._open:
            return
        self._open = False
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._set_hover(-1)
        if animate:
            self._op.go(0.0, theme.MOTION_PANEL_OUT_MS, motion.EXIT)
            self._tx.go(0.0, theme.MOTION_PANEL_OUT_MS, motion.EXIT)
        else:
            self._op.set(0.0)
            self._tx.set(0.0)
        self.closed.emit()

    def toggle(self) -> None:
        if self._open:
            self.close_panel()
        elif self._pl is not None:
            self.open_panel()

    def set_bottom(self, px: int) -> None:
        """How far above the bottom the panel stops (84 px by default; 64 px in audio mode, 13.15)."""
        self._bottom = px

    def place(self) -> None:
        pw = self.parentWidget()
        if pw is not None:
            self.setGeometry(pw.width() - theme.PANEL_W, 0, theme.PANEL_W,
                             max(0, pw.height() - self._bottom))

    # ---- geometry ----
    def list_rect(self) -> QRectF:
        top = theme.PANEL_HEAD_H
        foot = self._foot_h()
        return QRectF(0, top, self.width(), max(0, self.height() - top - foot))

    def _foot_h(self) -> int:
        t, _x, b = theme.PANEL_FOOT_PAD
        return 1 + t + QFontMetrics(self._f_foot).height() + b

    def close_rect(self) -> QRectF:
        s = theme.PANEL_CLOSE
        return QRectF(self.width() - theme.PANEL_HEAD_PAD_R - s, (theme.PANEL_HEAD_H - s) / 2, s, s)

    def _rebuild(self) -> None:
        self._entries = []
        pl = self._pl
        y = theme.PANEL_LIST_PAD[0]
        if pl is not None:
            show_sec = any(s.title is not None for s in pl.sections)
            sec_h = theme.PANEL_SEC_PAD[0] + QFontMetrics(self._f_sec).height() + theme.PANEL_SEC_PAD[2]
            flat = 0
            for s in pl.sections:
                if show_sec and s.title is not None:
                    self._entries.append(Entry("sec", y, sec_h, text=s.title.upper()))
                    y += sec_h
                for it in s.items:
                    self._entries.append(self._row(y, flat, it))
                    y += theme.PANEL_ROW_H
                    flat += 1
        self._content_h = y + theme.PANEL_LIST_PAD[2]
        self._scroll = max(0, min(self._scroll, self._max_scroll()))
        self._hover = -1
        self._hov.clear()
        self.update()

    def _row(self, y: int, idx: int, it) -> Entry:
        num, title = split_name(it.name)
        e = Entry("row", y, theme.PANEL_ROW_H, index=idx, num=num or str(idx + 1), title=title)
        info = self._info(it.path)
        if info:
            pos, dur, fin = info
            e.done = bool(fin)
            d = format_time(dur) if dur else ""
            if fin:
                e.meta = "Watched · " + d if d else "Watched"
            elif pos and pos > 0 and dur:
                pct = max(0.0, min(1.0, pos / dur))
                e.meta = f"{d} · {round(pct * 100)}%"
                e.pct = pct
            else:
                e.meta = d
        return e

    def _max_scroll(self) -> int:
        return max(0, int(self._content_h - self.list_rect().height()))

    def set_scroll(self, v: int) -> None:
        self._scroll = max(0, min(int(v), self._max_scroll()))
        self.update()

    def scroll_value(self) -> int:
        return self._scroll

    def row_entry(self, flat_index: int) -> Entry | None:
        return next((e for e in self._entries if e.kind == "row" and e.index == flat_index), None)

    def row_rect(self, flat_index: int) -> QRectF | None:
        """Row rect in panel coordinates (scroll applied; may lie outside the visible list)."""
        e = self.row_entry(flat_index)
        if e is None:
            return None
        lr = self.list_rect()
        return QRectF(theme.PANEL_LIST_PAD[1], lr.y() + e.y - self._scroll,
                      self.width() - 2 * theme.PANEL_LIST_PAD[1], e.h)

    def row_visible(self, flat_index: int) -> bool:
        r = self.row_rect(flat_index)
        lr = self.list_rect()
        return r is not None and r.top() >= lr.top() and r.bottom() <= lr.bottom()

    def scroll_to_current(self) -> None:
        """Bring the current row into view (centred when it is off screen)."""
        e = self.row_entry(self._cur)
        if e is None:
            return
        view = self.list_rect().height()
        if e.y - self._scroll < 0 or e.y + e.h - self._scroll > view:
            self.set_scroll(int(e.y + e.h / 2 - view / 2))

    # ---- painting ----
    def _bg_path(self) -> QPainterPath:
        w, h, r = float(self.width()), float(self.height()), float(theme.PANEL_RADIUS)
        p = QPainterPath()
        p.moveTo(0, 0)
        p.lineTo(w, 0)
        p.lineTo(w, h)
        p.lineTo(r, h)
        p.arcTo(QRectF(0, h - 2 * r, 2 * r, 2 * r), 270, -90)
        p.closeSubpath()
        return p

    def paintEvent(self, _e) -> None:
        if self._op.value <= 0.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setOpacity(min(1.0, self._op.value))
        p.translate(theme.MOTION_PANEL_DX * (1.0 - self._tx.value), 0)
        w, h = self.width(), self.height()
        p.fillPath(self._bg_path(), theme.PANEL_BG)
        # 1 px border on the left (follows the bottom-left radius)
        edge = QPainterPath()
        r = float(theme.PANEL_RADIUS)
        edge.moveTo(0.5, 0)
        edge.lineTo(0.5, h - r)
        edge.arcTo(QRectF(0.5, h - 2 * r - 0.5, 2 * r, 2 * r), 180, 90)
        p.setPen(QPen(theme.BORDER, 1))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(edge)
        self._paint_header(p)
        lr = self.list_rect()
        p.save()
        p.setClipRect(lr)
        for i, e in enumerate(self._entries):
            top = lr.y() + e.y - self._scroll
            if top > lr.bottom() or top + e.h < lr.top():
                continue
            if e.kind == "sec":
                self._paint_section(p, e, top)
            else:
                self._paint_row(p, e, top, self._hov[i].value if i in self._hov else 0.0)
        p.restore()
        # footer
        fh = self._foot_h()
        p.fillRect(QRectF(0, h - fh, w, 1), theme.BORDER)
        pt, px, _pb = theme.PANEL_FOOT_PAD
        p.setFont(self._f_foot)
        p.setPen(theme.MUTED)
        p.drawText(QRectF(px, h - fh + 1 + pt, w - 2 * px, QFontMetrics(self._f_foot).height()), LEFT_V,
                   theme.PANEL_FOOT_TEXT)

    def _paint_header(self, p: QPainter) -> None:
        w = self.width()
        hh = theme.PANEL_HEAD_H
        p.fillRect(QRectF(1, hh - 1, w - 1, 1), theme.BORDER)
        tf, sf = QFontMetrics(self._f_title), QFontMetrics(self._f_sub)
        block = tf.height() + theme.PANEL_SUB_TOP + sf.height()
        y = (hh - block) / 2
        x = theme.PANEL_HEAD_PAD_L
        p.setFont(self._f_title)
        p.setPen(theme.TEXT)
        p.drawText(QRectF(x, y, w, tf.height()), LEFT_V, "Playlist")
        sub = ""
        if self._pl is not None:
            n = len(self._pl)
            sub = f"{self._pl.name} · {self._cur + 1} / {n}" if self._cur >= 0 else self._pl.name
        avail = int(self.close_rect().x() - x)
        p.setFont(self._f_sub)
        p.setPen(theme.MUTED)
        p.drawText(QRectF(x, y + tf.height() + theme.PANEL_SUB_TOP, avail, sf.height()), LEFT_V,
                   sf.elidedText(sub, Qt.TextElideMode.ElideRight, avail))
        cr = self.close_rect()
        s = theme.PANEL_CLOSE_ICON
        p.save()
        sc = self._cfx.scale()
        if sc != 1.0:
            p.translate(cr.center())
            p.scale(sc, sc)
            p.translate(-cr.center().x(), -cr.center().y())
        if self._cfx.hover.value > 0.004:
            self._bg.setRgb(255, 255, 255)
            self._bg.setAlphaF(theme.MOTION_BTN_HOVER_ALPHA * self._cfx.hover.value)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self._bg)
            p.drawRoundedRect(cr, theme.RADIUS_BUTTON, theme.RADIUS_BUTTON)
        paint_icon(p, "x", QRectF(cr.center().x() - s / 2, cr.center().y() - s / 2, s, s), theme.MUTED)
        p.restore()

    def _paint_section(self, p: QPainter, e: Entry, top: float) -> None:
        t, x, _b = theme.PANEL_SEC_PAD
        fm = QFontMetrics(self._f_sec)
        left = theme.PANEL_LIST_PAD[1] + x
        avail = int(self.width() - left - theme.PANEL_LIST_PAD[1] - x)
        p.setFont(self._f_sec)
        p.setPen(theme.MUTED)
        p.drawText(QRectF(left, top + t, avail, fm.height()), LEFT_V,
                   fm.elidedText(e.text, Qt.TextElideMode.ElideRight, avail))

    def _paint_row(self, p: QPainter, e: Entry, top: float, hovered: float) -> None:
        cur = e.index == self._cur
        R = QRectF(theme.PANEL_LIST_PAD[1], top, self.width() - 2 * theme.PANEL_LIST_PAD[1], e.h)
        if cur or hovered > 0.0:
            p.setPen(Qt.PenStyle.NoPen)
            if cur:
                p.setBrush(theme.SURFACE_2)
            else:                                     # background-color 80 ms: alpha ramp of #1F2231
                self._bg.setRgb(theme.PANEL_ROW_HOVER.rgb())
                self._bg.setAlphaF(min(1.0, hovered))
                p.setBrush(self._bg)
            p.drawRoundedRect(R, theme.PANEL_ROW_RADIUS, theme.PANEL_ROW_RADIUS)
        x = R.x() + theme.PANEL_ROW_PAD_X
        num = QRectF(x, R.y(), theme.PANEL_NUM_W, R.height())
        if cur:
            s = 14
            paint_icon(p, "play", QRectF(num.center().x() - s / 2, num.center().y() - s / 2, s, s), theme.ACCENT)
        else:
            p.setFont(self._f_num)
            p.setPen(theme.MUTED)
            p.drawText(num, int(AL.AlignCenter), e.num)
        x += theme.PANEL_NUM_W + theme.PANEL_ROW_GAP
        right = R.right() - theme.PANEL_ROW_PAD_X
        if e.pct is not None:
            bar = QRectF(right - theme.PANEL_BAR_W, R.center().y() - theme.PANEL_BAR_H / 2,
                         theme.PANEL_BAR_W, theme.PANEL_BAR_H)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.TRACK)
            p.drawRoundedRect(bar, 2, 2)
            p.setBrush(theme.ACCENT)
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * e.pct, bar.height()), 2, 2)
        # the bar's slot stays reserved on every row (mockup: invisible bar, flex-shrink 0)
        right -= theme.PANEL_BAR_W + theme.PANEL_ROW_GAP
        avail = int(right - x)
        tfont = self._f_rt_b if cur else self._f_rt
        tfm, mfm = QFontMetrics(tfont), QFontMetrics(self._f_meta)
        block = tfm.height() + (theme.PANEL_ROW_TEXT_GAP + mfm.height() if e.meta else 0)
        y = R.center().y() - block / 2
        p.setFont(tfont)
        p.setPen(theme.ACCENT if cur else (theme.MUTED if e.done else theme.TEXT))
        p.drawText(QRectF(x, y, avail + 2, tfm.height()), LEFT_V,
                   tfm.elidedText(e.title, Qt.TextElideMode.ElideRight, avail))
        if e.meta:
            p.setFont(self._f_meta)
            p.setPen(theme.MUTED)
            p.drawText(QRectF(x, y + tfm.height() + theme.PANEL_ROW_TEXT_GAP, avail + 2, mfm.height()),
                       LEFT_V, e.meta)

    # ---- input (everything is consumed: nothing falls through to the video) ----
    def _entry_at(self, pos: QPointF) -> int:
        lr = self.list_rect()
        if not lr.contains(pos):
            return -1
        for i, e in enumerate(self._entries):
            if e.kind == "row":
                top = lr.y() + e.y - self._scroll
                if top <= pos.y() < top + e.h and theme.PANEL_LIST_PAD[1] <= pos.x() < self.width() - theme.PANEL_LIST_PAD[1]:
                    return i
        return -1

    def mouseMoveEvent(self, e) -> None:
        i = self._entry_at(e.position())
        c = self.close_rect().contains(e.position())
        if i != self._hover or c != self._hover_close:
            self._set_hover(i)
            self._hover_close = c
            self._cfx.set_hover(c)
            self.setCursor(Qt.CursorShape.PointingHandCursor if (i >= 0 or c) else Qt.CursorShape.ArrowCursor)
        e.accept()

    def leaveEvent(self, e) -> None:
        if self._hover != -1 or self._hover_close:
            self._set_hover(-1)
            self._hover_close = False
            self._cfx.set_hover(False)

    def mousePressEvent(self, e) -> None:
        self._press = None
        if e.button() == Qt.MouseButton.LeftButton:
            if self.close_rect().contains(e.position()):
                self._press = ("close", 0)
                self._cfx.set_press(True)
            else:
                i = self._entry_at(e.position())
                if i >= 0:
                    self._press = ("row", self._entries[i].index)
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        pr, self._press = self._press, None
        self._cfx.set_press(False)
        if pr and e.button() == Qt.MouseButton.LeftButton:
            if pr[0] == "close" and self.close_rect().contains(e.position()):
                self.close_requested.emit()
            elif pr[0] == "row":
                i = self._entry_at(e.position())
                if i >= 0 and self._entries[i].index == pr[1] and pr[1] != self._cur:
                    self.jump_requested.emit(pr[1])
        e.accept()

    def mouseDoubleClickEvent(self, e) -> None:
        e.accept()

    def wheelEvent(self, e) -> None:
        self.set_scroll(self._scroll - e.angleDelta().y() * 0.5)
        e.accept()

    def event(self, ev) -> bool:
        if ev.type() == QEvent.Type.ToolTip:
            if self.close_rect().contains(QPointF(ev.pos())):
                QToolTip.showText(ev.globalPos(), "Close playlist (L)", self)
            else:
                QToolTip.hideText()
            return True
        return super().event(ev)
