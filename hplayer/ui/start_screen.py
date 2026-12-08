"""Start screen (UI spec 7): "Continue watching" cards, Recent list, drop zone, empty state, error toast.

One custom-painted widget (all rects come from `geo()` so painting and hit-testing agree).

Constructor: StartScreen(entries, exists, now, parent)
    entries()   -> list[ResumeEntry]   (store.recent(), newest first)
    exists(e)   -> bool                (controller.file_exists)
    now()       -> float               (epoch seconds, for Today / Yesterday)
Signals:
    open_requested()           the "Open file" button
    folder_open_requested()    the "Open folder" button (secondary pill left of Open file)
    file_chosen(str)           a card or a Recent row was clicked (path)
    remove_requested(object)   the x button of a card (FileKey)
Folder playlists (spec 10, additive; all optional constructor args):
    playlists()      -> list[PlaylistEntry]   (store.recent_playlists())
    folder_info(pe)  -> FolderInfo | None     (scan: video count, next unfinished file)
    folder_exists(folder) -> bool             (default os.path.isdir)
  signals folder_chosen(str) and folder_remove_requested(str).
Optional, also keyword: thumbs; same_file(entry) -> bool (False: the file changed since it was saved, so its progress is
dropped, as on open); unavailable(path) -> bool (True: the drive did not answer, shown as "Not available").
The MainWindow feeds exists / folder_exists / folder_info / same_file / unavailable from answers of worker threads (no disk
access happens in refresh()).
Call refresh() whenever the recent list changes. show_error(name) shows the toast.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Callable

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from hplayer.core.store import PlaylistEntry, ResumeEntry
from hplayer.core.thumbs import ThumbRequest, thumb_time
from hplayer.ui import motion, theme
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon
from hplayer.ui.toast import Toast

AL = Qt.AlignmentFlag
LEFT_V = int(AL.AlignVCenter | AL.AlignLeft)
RIGHT_V = int(AL.AlignVCenter | AL.AlignRight)
PAGE = theme.START_COLS          # cards per page of the carousel
WHEEL_STEP = 60.0                # accumulated wheel units (120 = one notch) that make one page
WHEEL_IDLE_S = 0.25              # silence that ends a wheel / swipe gesture


def date_label(ts: float, now: float) -> str:
    """Today | Yesterday | YYYY-MM-DD (local time)."""
    d = datetime.fromtimestamp(ts).date()
    delta = (datetime.fromtimestamp(now).date() - d).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Yesterday"
    return d.strftime("%Y-%m-%d")


def time_left_label(position: float, duration: float) -> str:
    """'1:06 left' (an hour or more, H:MM) or '52 min left'."""
    left = max(0.0, duration - position)
    if left >= 3600:
        h, rem = divmod(int(left), 3600)
        return f"{h}:{rem // 60:02d} left"
    return f"{max(1, round(left / 60))} min left"


@dataclass
class FolderInfo:
    """What the folder card needs besides the stored PlaylistEntry."""
    count: int                 # videos in the folder tree
    next_index: int            # 1-based position of the next unfinished file
    next_title: str            # its display title (no number / extension)
    next_path: str = ""        # its path + saved state, for the card thumbnail (optional)
    next_position: float = 0.0
    next_duration: float | None = None
    next_size: int | None = None         # its identity when the caller already knows it (no stat on the Qt thread)
    next_mtime: float | None = None


@dataclass
class CardGeo:
    entry: ResumeEntry | None
    thumb: QRectF
    text: QRectF
    remove: QRectF
    full: QRectF
    frac: float
    meta: str
    folder: PlaylistEntry | None = None
    title: str = ""
    count: int = 0
    req: ThumbRequest | None = None      # thumbnail wanted for this card (None: plain box)
    index: int = 0                       # position in the whole Continue-watching list


@dataclass
class RowGeo:
    entry: ResumeEntry | None
    rect: QRectF
    exists: bool
    status: str
    folder: PlaylistEntry | None = None


@dataclass
class Geo:
    h1: QRectF = field(default_factory=QRectF)
    open_btn: QRectF = field(default_factory=QRectF)
    folder_btn: QRectF = field(default_factory=QRectF)
    prev_btn: QRectF | None = None       # carousel arrows (None: 4 cards or fewer)
    next_btn: QRectF | None = None
    view: QRectF = field(default_factory=QRectF)   # the 4-card viewport (cards are clipped to it)
    all_cards: list[CardGeo] = field(default_factory=list)   # every card at scroll 0
    cards: list[CardGeo] = field(default_factory=list)       # the cards visible now, scrolled
    heading: QRectF | None = None
    rows: list[RowGeo] = field(default_factory=list)
    drop: QRectF | None = None


class StartScreen(QWidget):
    open_requested = Signal()
    folder_open_requested = Signal()
    file_chosen = Signal(str)
    remove_requested = Signal(object)
    folder_chosen = Signal(str)
    folder_remove_requested = Signal(str)

    def __init__(self, entries: Callable[[], list], exists: Callable[[object], bool],
                 now: Callable[[], float], parent: QWidget | None = None,
                 playlists: Callable[[], list] | None = None,
                 folder_info: Callable[[PlaylistEntry], FolderInfo | None] | None = None,
                 folder_exists: Callable[[str], bool] | None = None,
                 thumbs=None, same_file: Callable[[ResumeEntry], bool] | None = None,
                 unavailable: Callable[[str], bool] | None = None) -> None:
        super().__init__(parent)
        self._unavailable_fn = unavailable          # path -> True when the drive did not answer in time ("Not available")
        self._same_file_fn = same_file              # entry -> True when the file still has the saved size / mtime
        self._thumbs = thumbs                       # ThumbService-like: thumbnail(req) -> QImage | None, ready(path)
        self._fade: dict[str, motion.Tween] = {}    # thumbnail cross-fade, per request key (absent = fully shown)
        if thumbs is not None:
            thumbs.ready.connect(self._on_thumb_ready)
        self._entries_fn, self._exists_fn, self._now_fn = entries, exists, now
        self._playlists_fn = playlists
        self._folder_info_fn = folder_info
        self._folder_exists_fn = folder_exists or os.path.isdir
        self._fdata: list[tuple[PlaylistEntry, bool, FolderInfo | None]] = []
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self._f_h1 = font(theme.START_H1_PX, 600)
        self._f_open = font(theme.START_OPEN_PX, 600)
        self._f_ct = font(theme.START_CARD_TITLE_PX, 600)
        self._f_cm = font(theme.START_CARD_META_PX, 400)
        self._f_h2 = font(theme.START_RECENT_HEAD_PX, 600)
        self._f_rn = font(theme.START_RECENT_NAME_PX, 400)
        self._f_rs = font(theme.START_RECENT_STATUS_PX, 400)
        self._f_drop = font(theme.START_DROP_PX, 400)
        self._f_drop_b = font(theme.START_DROP_PX, 700)
        self._f_pill = font(theme.FOLDER_PILL_PX, 600)
        self._data: list[tuple[ResumeEntry, bool]] = []
        self._geo: Geo | None = None
        self._press: tuple[str, object] | None = None
        self.toast = Toast(self)
        self._alpha = 1.0               # view cross-fade (spec 11), driven by the main window
        self._scale = 1.0
        self._ch: dict[int, motion.Tween] = {}      # card hover (lift + brightness)
        self._hover_card = -1
        self._bfx = {n: motion.ButtonFx(self._repaint_btn(n)) for n in ("open", "folder_open", "prev", "next")}
        self._wheel_acc, self._wheel_t, self._wheel_locked = 0.0, -1e9, False
        self._scroll = motion.Tween(0.0, self._on_scroll)   # first visible card (card units); slides on arrow clicks
        self._hover_btn: str | None = None
        self.refresh()

    def _repaint_btn(self, name: str) -> Callable[[], None]:
        def cb() -> None:
            g = self.geo()
            r = {"open": g.open_btn, "folder_open": g.folder_btn, "prev": g.prev_btn, "next": g.next_btn}[name]
            if r is not None:
                self.update(r.adjusted(-3, -3, 3, 3).toRect())
        return cb

    def set_transition(self, alpha: float, scale: float = 1.0) -> None:
        """Painted opacity / scale of the whole view (start <-> player cross-fade)."""
        self._alpha, self._scale = alpha, scale
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, alpha >= 1.0 and scale == 1.0)
        self.update()

    def _card_tween(self, i: int) -> motion.Tween:
        t = self._ch.get(i)
        if t is None:
            def cb(i=i) -> None:
                for c in self.geo().cards:
                    if c.index == i:
                        self.update(c.full.adjusted(-4, -6, 4, 6).toRect())
            t = self._ch[i] = motion.Tween(0.0, cb)
        return t

    def _set_hover_card(self, i: int) -> None:
        if i == self._hover_card:
            return
        old, self._hover_card = self._hover_card, i
        if old >= 0:
            self._card_tween(old).go(0.0, theme.MOTION_CARD_HOVER_MS, motion.ENTER)
        if i >= 0:
            self._card_tween(i).go(1.0, theme.MOTION_CARD_HOVER_MS, motion.ENTER)

    # ---- data ----
    def refresh(self) -> None:
        self._data = []
        for e in self._entries_fn():
            ok = bool(self._exists_fn(e))
            if ok and self._same_file_fn is not None and not self._same_file_fn(e):
                e = replace(e, position=0.0, finished=False)      # a replaced file: the saved progress no longer applies (as on open)
            self._data.append((e, ok))
        self._fdata = []
        for pe in (self._playlists_fn() if self._playlists_fn else []):
            ok = bool(self._folder_exists_fn(pe.folder))
            info = self._folder_info_fn(pe) if (ok and self._folder_info_fn) else None
            self._fdata.append((pe, ok, info))
        if self._fdata:
            # a file inside a listed folder is represented by that folder's card / row
            roots = [os.path.normcase(os.path.abspath(pe.folder)) + os.sep for pe, _o, _i in self._fdata]
            self._data = [(e, ok) for e, ok in self._data
                          if not os.path.normcase(os.path.abspath(e.key.path)).startswith(tuple(roots))]
        self._geo = None
        self._ch.clear()
        self._hover_card = -1
        self._scroll.set(min(self._scroll.value, float(self._max_first())))     # a removal on the last page clamps
        self._request_thumbs()
        self.update()

    # ---- carousel (spec 7, "More than 4 items") ----
    def _n_cards(self) -> int:
        return len(self.geo().all_cards)

    def _max_first(self) -> int:
        return max(0, self._n_cards() - PAGE)

    def has_arrows(self) -> bool:
        return self._n_cards() > PAGE

    def page_first(self) -> int:
        """Index of the first card of the page the row is on / sliding to."""
        return int(round(self._scroll.target))

    def prev_enabled(self) -> bool:
        return self.has_arrows() and self._scroll.target > 0.001

    def next_enabled(self) -> bool:
        return self.has_arrows() and self._scroll.target < self._max_first() - 0.001

    def scroll_page(self, direction: int) -> None:
        """One page (4 cards) back / forward with the 300 ms `enter` slide; clamped to the ends."""
        if direction > 0 and not self.next_enabled() or direction < 0 and not self.prev_enabled():
            return
        tgt = max(0, min(self._max_first(), round(self._scroll.target) + direction * PAGE))
        self._scroll.go(float(tgt), theme.MOTION_CAROUSEL_MS, motion.ENTER)
        self._request_thumbs()
        self.update()

    def scroll_by_cards(self, delta: float) -> None:
        """Direct (wheel / trackpad) scroll by `delta` card widths; no animation, interrupts a slide."""
        v = max(0.0, min(float(self._max_first()), self._scroll.value + delta))
        self._scroll.set(v)
        self._request_thumbs()

    def _on_scroll(self) -> None:
        self._place_cards()
        self.update(self.geo().view.adjusted(-6, -24, 6, 24).toRect())

    def _place_cards(self) -> None:
        """Fill geo.cards: the cards intersecting the viewport at the current scroll value."""
        g = self._geo
        if g is None:
            return
        v = g.view
        n = len(g.all_cards)
        if n <= PAGE or v.isEmpty():
            g.cards = list(g.all_cards)
            return
        step = g.all_cards[1].thumb.x() - g.all_cards[0].thumb.x()
        dx = -min(self._scroll.value, float(n - PAGE)) * step
        out = []
        for c in g.all_cards:
            x = c.full.x() + dx
            if x + c.full.width() > v.left() + 0.5 and x < v.right() - 0.5:
                out.append(replace(c, thumb=c.thumb.translated(dx, 0), text=c.text.translated(dx, 0),
                                   remove=c.remove.translated(dx, 0), full=c.full.translated(dx, 0)))
        g.cards = out

    def _request_thumbs(self) -> None:
        """Thumbnails for the visible page and the next one only (a long history must not spawn many jobs)."""
        if self._thumbs is None:
            return
        lo = int(min(self._scroll.value, self._scroll.target))      # a running slide: where it is and where it lands
        hi = int(max(self._scroll.value, self._scroll.target)) + 2 * PAGE
        for c in self.geo().all_cards[lo:hi]:
            if c.req is not None:
                self._thumbs.thumbnail(c.req)       # queues generation when missing (no-op when cached)

    def _on_thumb_ready(self, path: str) -> None:
        for c in self.geo().cards:
            if c.req is not None and c.req.path == path:
                if c.req.key not in self._fade:
                    def cb(r=c.full) -> None:
                        self.update(r.adjusted(-4, -6, 4, 6).toRect())
                    tw = self._fade[c.req.key] = motion.Tween(0.0, cb)
                    tw.go(1.0, theme.MOTION_PANEL_FADE_IN_MS, motion.ENTER)
                self.update(c.full.adjusted(-4, -6, 4, 6).toRect())

    def show_error(self, name: str) -> None:
        self.toast.show_error(name)

    def is_empty_state(self) -> bool:
        return not self._data and not self._fdata

    def card_entries(self) -> list[ResumeEntry]:
        return [c.entry for c in self.geo().cards if c.folder is None]

    def recent_entries(self) -> list[ResumeEntry]:
        return [r.entry for r in self.geo().rows if r.folder is None]

    def folder_cards(self) -> list[CardGeo]:
        return [c for c in self.geo().cards if c.folder is not None]

    def folder_rows(self) -> list[RowGeo]:
        return [r for r in self.geo().rows if r.folder is not None]

    # ---- layout ----
    def geo(self) -> Geo:
        if self._geo is None or self._geo_size != self.size():
            self._geo = self._compute()
            self._geo_size = self.size()
        return self._geo

    def resizeEvent(self, e) -> None:
        self._geo = None
        self.toast.reposition()
        super().resizeEvent(e)

    def _compute(self) -> Geo:
        g = Geo()
        W, H = float(self.width()), float(self.height())
        x0 = float(theme.START_PAD_X)
        cw = W - 2 * x0
        # heading row
        h1h = QFontMetrics(self._f_h1).height()
        bw = (2 * theme.START_OPEN_PAD_X + theme.START_OPEN_ICON + theme.START_OPEN_GAP
              + QFontMetrics(self._f_open).horizontalAdvance("Open file"))
        top = float(theme.START_PAD_TOP)
        g.open_btn = QRectF(W - x0 - bw, top, bw, theme.START_OPEN_H)
        fw = (2 * theme.START_OPEN_PAD_X + theme.START_OPEN_ICON + theme.START_OPEN_GAP
              + QFontMetrics(self._f_open).horizontalAdvance("Open folder"))
        g.folder_btn = QRectF(g.open_btn.x() - theme.START_BTN_GAP - fw, top, fw, theme.START_OPEN_H)
        g.h1 = QRectF(x0, top + theme.START_OPEN_H - h1h, cw, h1h)
        g.view = QRectF(x0, 0.0, cw, H)
        y = top + theme.START_OPEN_H + theme.START_BLOCK_GAP
        bottom_limit = H - theme.START_PAD_BOTTOM
        if self.is_empty_state():                # empty state: one large drop zone
            g.drop = QRectF(x0, y, cw, max(0.0, bottom_limit - y))
            return g
        # partition into cards / recent rows. Files and folders share one list, newest first (spec 10:
        # a folder card is "one card, same size as a file card"; the 4-card cap is shared).
        merged: list[tuple[float, str, object, bool, FolderInfo | None]] = []
        for e, ok in self._data:
            merged.append((e.last_watched, "file", e, ok, None))
        for pe, ok, info in self._fdata:
            merged.append((pe.last_watched, "folder", pe, ok, info))
        merged.sort(key=lambda t: -t[0])            # stable: files first on a tie
        cards: list[tuple[str, object, bool, FolderInfo | None]] = []
        rows: list[tuple[str, object, bool, FolderInfo | None]] = []
        for _t, kind, obj, ok, info in merged:
            if kind == "file":
                in_progress = ok and not obj.finished and obj.position > 0 and obj.duration
            else:        # a folder with unfinished videos
                in_progress = ok and obj.total > 0 and obj.finished < obj.total
            if in_progress:
                cards.append((kind, obj, ok, info))
            else:
                rows.append((kind, obj, ok, info))
        now = self._now_fn()
        by = y
        if cards:
            n = theme.START_COLS
            w = (cw - (n - 1) * theme.START_GRID_GAP) / n
            th = w * 9 / 16
            tfm, mfm = QFontMetrics(self._f_ct), QFontMetrics(self._f_cm)
            block = tfm.height() + theme.START_CARD_META_TOP + mfm.height()
            row_h = max(block, theme.START_REMOVE)
            if len(cards) > PAGE:                 # arrows, just left of Open folder (gap 8), vertically centred on the row
                d, ag = theme.START_ARROW_D, theme.START_ARROW_GAP
                ay = top + (theme.START_OPEN_H - d) / 2
                g.next_btn = QRectF(g.folder_btn.x() - ag - d, ay, d, d)
                g.prev_btn = QRectF(g.next_btn.x() - ag - d, ay, d, d)
                g.h1.setWidth(max(0.0, g.prev_btn.x() - 16 - x0))
            for i, (kind, e, _ok, info) in enumerate(cards):
                x = x0 + i * (w + theme.START_GRID_GAP)
                thumb = QRectF(x, y, w, th)
                iy = y + th + theme.START_CARD_GAP
                text = QRectF(x, iy, w - theme.START_CARD_ROW_GAP - theme.START_REMOVE, row_h)
                rem = QRectF(x + w - theme.START_REMOVE, iy, theme.START_REMOVE, theme.START_REMOVE)
                full = QRectF(x, y - theme.FOLDER_PLATE2_DY if kind == "folder" else y, w,
                              th + theme.START_CARD_GAP + row_h + (theme.FOLDER_PLATE2_DY if kind == "folder" else 0))
                req = None
                if kind == "file":
                    req = _request(e.key.path, e.key.size, e.key.mtime, e.position, e.duration)
                elif info is not None and info.next_path:
                    req = _request(info.next_path, info.next_size, info.next_mtime, info.next_position, info.next_duration)
                if kind == "file":
                    meta = f"{time_left_label(e.position, e.duration)} · {date_label(e.last_watched, now)}"
                    g.all_cards.append(CardGeo(
                        e, thumb, text, rem, full,
                        max(0.0, min(1.0, e.position / e.duration)), meta, req=req, index=i))
                else:
                    total = info.count if info else e.total
                    meta = (f"{info.next_index} / {info.count} \u00b7 Next up: {info.next_title}" if info
                            else f"{e.finished} / {e.total}")
                    g.all_cards.append(CardGeo(
                        None, thumb, text, rem, full,
                        max(0.0, min(1.0, e.finished / e.total)) if e.total else 0.0, meta,
                        folder=e, title=_folder_name(e.folder), count=total, req=req, index=i))
            by = y + th + theme.START_CARD_GAP + row_h + theme.START_BLOCK_GAP
            self._geo = g
            self._place_cards()
        by += theme.START_BOTTOM_TOP
        avail = bottom_limit - by
        h2h = QFontMetrics(self._f_h2).height()
        head_block = h2h + theme.START_RECENT_HEAD_BOTTOM
        step = theme.START_RECENT_GAP + theme.START_RECENT_ROW_H
        fit = int(max(0.0, avail - head_block) // step)
        rows = rows[:fit]
        three_rows = head_block + 3 * step
        if rows:
            col_w = (cw - theme.START_GRID_GAP) / 2
            col_h = head_block + len(rows) * step
            g.heading = QRectF(x0, by, col_w, h2h)
            for i, (kind, e, ok, info) in enumerate(rows):
                ry = by + head_block + theme.START_RECENT_GAP + i * step
                rr = QRectF(x0, ry, col_w, theme.START_RECENT_ROW_H)
                if not ok:
                    path = e.folder if kind == "folder" else e.key.path
                    status = ("Not available" if self._unavailable_fn is not None and self._unavailable_fn(path)
                              else "File not found")
                elif kind == "folder":
                    status = f"Folder \u00b7 {e.total} videos"
                elif e.finished:
                    status = f"Finished · {date_label(e.last_watched, now)}"
                else:
                    status = date_label(e.last_watched, now)
                g.rows.append(RowGeo(e, rr, ok, status) if kind == "file"
                              else RowGeo(None, rr, ok, status, folder=e))
            h = max(col_h, min(avail, three_rows))
            g.drop = QRectF(x0 + col_w + theme.START_GRID_GAP, by, col_w, h)
        else:
            g.drop = QRectF(x0, by, cw, max(0.0, min(avail, three_rows)))
        return g

    _geo_size = None

    # ---- paint ----
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        if self._alpha < 1.0:
            p.setOpacity(max(0.0, self._alpha))
        if self._scale != 1.0:
            c = self.rect().center()
            p.translate(c.x(), c.y())
            p.scale(self._scale, self._scale)
            p.translate(-c.x(), -c.y())
        p.fillRect(self.rect(), theme.BG)
        g = self.geo()
        p.setFont(self._f_h1)
        p.setPen(theme.TEXT)
        p.drawText(g.h1, LEFT_V, QFontMetrics(self._f_h1).elidedText(
            "Continue watching", Qt.TextElideMode.ElideRight, int(g.h1.width())))
        if g.prev_btn is not None:
            self._paint_arrow(p, g.prev_btn, "prev", self.prev_enabled())
            self._paint_arrow(p, g.next_btn, "next", self.next_enabled())
        self._paint_open(p, g.folder_btn, "folder_open")
        self._paint_open(p, g.open_btn, "open")
        p.save()
        if g.prev_btn is not None:
            p.setClipRect(g.view)               # cards slide under the viewport edges
        for c in g.cards:
            t = self._ch.get(c.index)
            self._paint_card(p, c, t.value if t is not None else 0.0)
        p.restore()
        if g.heading is not None:
            p.setFont(self._f_h2)
            p.setPen(theme.RECENT_HEADING)
            p.drawText(g.heading, LEFT_V, "Recent")
        for r in g.rows:
            self._paint_row(p, r)
        if g.drop is not None and g.drop.height() > 0:
            self._paint_drop(p, g.drop)

    def _paint_arrow(self, p: QPainter, r: QRectF, kind: str, enabled: bool) -> None:
        """Round 36 px carousel arrow: surface fill, 1 px border, 14 px chevron in `text`; 45 % when disabled."""
        fx = self._bfx[kind]
        p.save()
        if not enabled:
            p.setOpacity(p.opacity() * theme.START_ARROW_DISABLED_ALPHA)
        sc = fx.scale()
        c = r.center()
        if sc != 1.0:
            p.translate(c.x(), c.y())
            p.scale(sc, sc)
            p.translate(-c.x(), -c.y())
        rad = r.width() / 2
        p.setPen(QPen(theme.BORDER, 1))
        p.setBrush(theme.SURFACE)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), rad, rad)
        if fx.hover.value > 0.004:
            wash = QColor(255, 255, 255)
            wash.setAlpha(int(theme.MOTION_BTN_HOVER_ALPHA * fx.hover.value * 255 + 0.5))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(wash)
            p.drawRoundedRect(r, rad, rad)
        if kind == "prev":                       # the chevron icon points right: mirror it
            p.translate(c.x(), 0)
            p.scale(-1, 1)
            p.translate(-c.x(), 0)
        s = theme.START_ARROW_ICON
        paint_icon(p, "chevron", QRectF(c.x() - s / 2, c.y() - s / 2, s, s), theme.TEXT)
        p.restore()

    def _paint_open(self, p: QPainter, r: QRectF, kind: str = "open") -> None:
        """The heading-row pills: accent "Open file", secondary (surface-2) "Open folder"."""
        primary = kind == "open"
        fx = self._bfx[kind]
        p.save()
        sc = fx.scale()
        if sc != 1.0:                                   # press scale about the centre (as the header buttons)
            c = r.center()
            p.translate(c.x(), c.y())
            p.scale(sc, sc)
            p.translate(-c.x(), -c.y())
        rad = theme.START_OPEN_H / 2
        fg = theme.ON_ACCENT if primary else theme.TEXT
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.ACCENT if primary else theme.SURFACE_2)
        p.drawRoundedRect(r, rad, rad)
        if fx.hover.value > 0.004:                      # hover: same white wash as the other buttons
            wash = QColor(255, 255, 255)
            wash.setAlpha(int(theme.MOTION_BTN_HOVER_ALPHA * fx.hover.value * 255 + 0.5))
            p.setBrush(wash)
            p.drawRoundedRect(r, rad, rad)
        x = r.x() + theme.START_OPEN_PAD_X
        paint_icon(p, "plus" if primary else "folder",
                   QRectF(x, r.center().y() - theme.START_OPEN_ICON / 2, theme.START_OPEN_ICON,
                          theme.START_OPEN_ICON), fg)
        p.setFont(self._f_open)
        p.setPen(fg)
        p.drawText(QRectF(x + theme.START_OPEN_ICON + theme.START_OPEN_GAP, r.y(), 200, r.height()), LEFT_V,
                   "Open file" if primary else "Open folder")
        p.restore()

    def _paint_card(self, p: QPainter, c: CardGeo, hov: float = 0.0) -> None:
        p.save()
        if hov > 0.0:
            p.translate(0, -theme.MOTION_CARD_LIFT * hov)        # card hover: lift 2 px
        self._paint_card_body(p, c, 1.0 + (theme.MOTION_CARD_BRIGHTNESS - 1.0) * hov)
        p.restore()

    def _paint_card_body(self, p: QPainter, c: CardGeo, bright: float) -> None:
        t = c.thumb
        if c.folder is not None:
            for dy, inset, rad, col in ((theme.FOLDER_PLATE2_DY, theme.FOLDER_PLATE2_INSET,
                                         theme.FOLDER_PLATE2_RADIUS, theme.FOLDER_PLATE2),
                                        (theme.FOLDER_PLATE1_DY, theme.FOLDER_PLATE1_INSET,
                                         theme.FOLDER_PLATE1_RADIUS, theme.FOLDER_PLATE1)):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(t.x() + inset, t.y() - dy, t.width() - 2 * inset, t.height()), rad, rad)
        path = QPainterPath()
        path.addRoundedRect(t, theme.RADIUS_CARD, theme.RADIUS_CARD)
        p.save()
        p.setClipPath(path)
        p.fillRect(t, _brighten(theme.SURFACE, bright))
        img = self._thumbs.thumbnail(c.req) if (self._thumbs is not None and c.req is not None) else None
        if img is not None:
            tw = self._fade.get(c.req.key)
            _paint_cover(p, t, img, tw.value if tw is not None else 1.0, bright)
        bar = QRectF(t.x(), t.bottom() - theme.START_THUMB_PROGRESS_H, t.width(), theme.START_THUMB_PROGRESS_H)
        p.fillRect(bar, theme.THUMB_PROGRESS_TRACK)
        p.fillRect(QRectF(bar.x(), bar.y(), bar.width() * c.frac, bar.height()), _brighten(theme.ACCENT, bright))
        p.restore()
        if c.folder is not None:
            self._paint_pill(p, t, c.count)
        tfm = QFontMetrics(self._f_ct)
        name = tfm.elidedText(c.title if c.folder is not None else _display_name(c.entry),
                              Qt.TextElideMode.ElideRight, int(c.text.width()))
        p.setFont(self._f_ct)
        p.setPen(theme.TEXT)
        p.drawText(QRectF(c.text.x(), c.text.y(), c.text.width(), tfm.height()), LEFT_V, name)
        mfm = QFontMetrics(self._f_cm)
        p.setFont(self._f_cm)
        p.setPen(theme.MUTED)
        p.drawText(QRectF(c.text.x(), c.text.y() + tfm.height() + theme.START_CARD_META_TOP, c.text.width(),
                          mfm.height()), LEFT_V,
                   mfm.elidedText(c.meta, Qt.TextElideMode.ElideRight, int(c.text.width())))
        s = theme.START_REMOVE_ICON
        paint_icon(p, "x", QRectF(c.remove.center().x() - s / 2, c.remove.center().y() - s / 2, s, s),
                   theme.MUTED)

    def _paint_pill(self, p: QPainter, t: QRectF, count: int) -> None:
        """Bottom-right "list icon + N videos" pill on a folder thumbnail."""
        txt = f"{count} videos"
        fm = QFontMetrics(self._f_pill)
        w = 2 * theme.FOLDER_PILL_PAD_X + theme.FOLDER_PILL_ICON + theme.FOLDER_PILL_GAP + fm.horizontalAdvance(txt)
        r = QRectF(t.right() - theme.FOLDER_PILL_RIGHT - w, t.bottom() - theme.FOLDER_PILL_BOTTOM - theme.FOLDER_PILL_H,
                   w, theme.FOLDER_PILL_H)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.FOLDER_PILL_BG)
        p.drawRoundedRect(r, theme.FOLDER_PILL_RADIUS, theme.FOLDER_PILL_RADIUS)
        x = r.x() + theme.FOLDER_PILL_PAD_X
        s = theme.FOLDER_PILL_ICON
        paint_icon(p, "playlist", QRectF(x, r.center().y() - s / 2, s, s), theme.FOLDER_PILL_TEXT)
        p.setFont(self._f_pill)
        p.setPen(theme.FOLDER_PILL_TEXT)
        p.drawText(QRectF(x + s + theme.FOLDER_PILL_GAP, r.y(), fm.horizontalAdvance(txt) + 2, r.height()), LEFT_V, txt)

    def _paint_row(self, p: QPainter, r: RowGeo) -> None:
        R = r.rect
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.RECENT_ROW)
        p.drawRoundedRect(R, theme.START_RECENT_ROW_RADIUS, theme.START_RECENT_ROW_RADIUS)
        x = R.x() + theme.START_RECENT_PAD_X
        s = theme.START_RECENT_ICON
        paint_icon(p, "folder" if r.folder is not None else "file-video",
                   QRectF(x, R.center().y() - s / 2, s, s), theme.MUTED)
        x += s + theme.START_RECENT_GAP_X
        sfm = QFontMetrics(self._f_rs)
        sw = sfm.horizontalAdvance(r.status)
        right = R.right() - theme.START_RECENT_PAD_X
        p.setFont(self._f_rs)
        p.setPen(theme.MUTED if r.exists else theme.WARN)
        p.drawText(QRectF(right - sw - 1, R.y(), sw + 2, R.height()), RIGHT_V, r.status)
        nfm = QFontMetrics(self._f_rn)
        avail = max(0, int(right - sw - theme.START_RECENT_GAP_X - x))
        p.setFont(self._f_rn)
        p.setPen(theme.TEXT)
        p.drawText(QRectF(x, R.y(), avail + 2, R.height()), LEFT_V,
                   nfm.elidedText(_folder_name(r.folder.folder) if r.folder is not None
                                  else _display_name(r.entry, True), Qt.TextElideMode.ElideRight, avail))

    def _paint_drop(self, p: QPainter, r: QRectF) -> None:
        w = theme.START_DROP_BORDER_W
        pen = QPen(theme.DROP_BORDER, w)
        pen.setDashPattern([2.0, 1.4])      # ~3 px dash, ~2 px gap (as rendered from the mockup)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(r.adjusted(w / 2, w / 2, -w / 2, -w / 2), theme.START_DROP_RADIUS, theme.START_DROP_RADIUS)
        fm, fb = QFontMetrics(self._f_drop), QFontMetrics(self._f_drop_b)
        lh = fm.height()
        block = theme.START_DROP_ICON + theme.START_DROP_GAP + lh
        y = r.center().y() - block / 2
        paint_icon(p, "upload", QRectF(r.center().x() - theme.START_DROP_ICON / 2, y, theme.START_DROP_ICON,
                                       theme.START_DROP_ICON), theme.MUTED)
        y += theme.START_DROP_ICON + theme.START_DROP_GAP
        a, b = "Drop a video here or press ", "Ctrl+O"
        wa, wb = fm.horizontalAdvance(a), fb.horizontalAdvance(b)
        x = r.center().x() - (wa + wb) / 2
        p.setPen(theme.MUTED)
        p.setFont(self._f_drop)
        p.drawText(QRectF(x, y, wa + 2, lh), LEFT_V, a)
        p.setPen(theme.TEXT)
        p.setFont(self._f_drop_b)
        p.drawText(QRectF(x + wa, y, wb + 2, lh), LEFT_V, b)

    # ---- input ----
    def _hit(self, pos: QPointF) -> tuple[str, object] | None:
        g = self.geo()
        if g.open_btn.contains(pos):
            return ("open", None)
        if g.folder_btn.contains(pos):
            return ("folder_open", None)
        if g.prev_btn is not None:
            if g.prev_btn.contains(pos):
                return ("prev", None) if self.prev_enabled() else ("dead", None)
            if g.next_btn.contains(pos):
                return ("next", None) if self.next_enabled() else ("dead", None)
        for c in g.cards:
            if not g.view.contains(pos.x(), pos.y()):    # a half-hidden card only reacts inside the viewport
                break
            if c.remove.contains(pos):
                return ("fremove", c.folder) if c.folder is not None else ("remove", c.entry)
            if c.full.contains(pos):
                return ("folder", c.folder) if c.folder is not None else ("card", c.entry)
        for r in g.rows:
            if r.rect.contains(pos):
                return ("folder", r.folder) if r.folder is not None else ("row", r.entry)
        return None

    def mouseMoveEvent(self, e) -> None:
        h0 = self._hit(e.position())
        self.setCursor(Qt.CursorShape.PointingHandCursor if h0 and h0[0] != "dead"
                       else Qt.CursorShape.ArrowCursor)
        idx = -1
        if self.geo().view.contains(e.position()):
            for c in self.geo().cards:
                if c.full.contains(e.position()):
                    idx = c.index
                    break
        self._set_hover_card(idx)
        hit = self._hit(e.position())
        name = hit[0] if hit and hit[0] in self._bfx else None
        if name != self._hover_btn:
            self._hover_btn = name
            for n, fx in self._bfx.items():
                fx.set_hover(n == name)
        e.accept()

    def leaveEvent(self, e) -> None:
        self._set_hover_card(-1)
        self._hover_btn = None
        for fx in self._bfx.values():
            fx.set_hover(False)
        super().leaveEvent(e)

    def mousePressEvent(self, e) -> None:
        self._press = self._hit(e.position()) if e.button() == Qt.MouseButton.LeftButton else None
        if self._press and self._press[0] in self._bfx:
            self._bfx[self._press[0]].set_press(True)
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        for fx in self._bfx.values():
            fx.set_press(False)
        hit = self._hit(e.position())
        if hit and self._press and hit[0] == self._press[0] and hit[1] is self._press[1]:
            kind, entry = hit
            if kind == "prev":
                self.scroll_page(-1)
            elif kind == "next":
                self.scroll_page(1)
            elif kind == "dead":
                pass
            elif kind == "open":
                self.open_requested.emit()
            elif kind == "folder_open":
                self.folder_open_requested.emit()
            elif kind == "remove":
                self.remove_requested.emit(entry.key)
            elif kind == "fremove":
                self.folder_remove_requested.emit(entry.folder)
            elif kind == "folder":
                self.folder_chosen.emit(entry.folder)
            else:
                self.file_chosen.emit(entry.key.path)
        self._press = None
        e.accept()

    def _mono(self) -> float:
        return time.monotonic()

    def wheelEvent(self, e) -> None:
        """Horizontal scroll (touchpad sideways swipe, tilt wheel, Shift + vertical wheel) pages like the arrows.

        One gesture = one page: deltas accumulate to WHEEL_STEP, then the gesture is locked until the events stop
        for WHEEL_IDLE_S (touchpad inertia keeps sending events). Plain vertical wheel is left alone."""
        if not self.has_arrows():
            e.ignore()
            return
        ad, pd = e.angleDelta(), e.pixelDelta()
        shift = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        d = ad.x() or (ad.y() if shift else 0)
        if not d:
            d = 2 * (pd.x() or (pd.y() if shift else 0))
        if not d:
            e.ignore()
            return
        e.accept()
        now = self._mono()
        if now - self._wheel_t > WHEEL_IDLE_S:           # a new gesture
            self._wheel_acc, self._wheel_locked = 0.0, False
        self._wheel_t = now
        if self._wheel_locked:
            return
        self._wheel_acc += d
        if abs(self._wheel_acc) >= WHEEL_STEP:
            self._wheel_locked = True
            self.scroll_page(1 if self._wheel_acc < 0 else -1)     # same sign convention as before: content follows

    def event(self, ev) -> bool:
        if ev.type() == QEvent.Type.ToolTip:
            hit = self._hit(QPointF(ev.pos()))
            if hit and hit[0] in ("remove", "fremove"):
                QToolTip.showText(ev.globalPos(), "Remove from list", self)
            else:
                QToolTip.hideText()
            return True
        return super().event(ev)


def _request(path: str, size: int | None, mtime: float | None, position: float,
             duration: float | None) -> ThumbRequest | None:
    if size is None or mtime is None:
        try:
            st = os.stat(path)
        except OSError:
            return None
        size, mtime = st.st_size, st.st_mtime
    return ThumbRequest(path, size, mtime, thumb_time(position, duration))


def _paint_cover(p: QPainter, r: QRectF, img: QImage, opacity: float, bright: float) -> None:
    """Aspect-fill `img` into `r` (centred crop); `opacity` cross-fades it over what is already painted."""
    iw, ih = float(img.width()), float(img.height())
    if iw <= 0 or ih <= 0 or opacity <= 0.0:
        return
    k = max(r.width() / iw, r.height() / ih)
    sw, sh = r.width() / k, r.height() / k
    src = QRectF((iw - sw) / 2, (ih - sh) / 2, sw, sh)
    p.save()
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.setOpacity(p.opacity() * opacity)
    p.drawImage(r, img, src)
    if bright > 1.0:                                  # hover brightness as a faint white wash over the picture
        wash = QColor(255, 255, 255)
        wash.setAlpha(min(255, round((bright - 1.0) * 255 * 0.8)))
        p.fillRect(r, wash)
    p.restore()


def _brighten(c: QColor, f: float) -> QColor:
    """CSS filter: brightness(f) on a colour."""
    if f == 1.0:
        return c
    return QColor(min(255, round(c.red() * f)), min(255, round(c.green() * f)), min(255, round(c.blue() * f)),
                  c.alpha())


def _display_name(e: ResumeEntry, with_ext: bool = False) -> str:
    """Card titles drop the extension (mockup: 'Night Market'); Recent rows keep it ('Old Harbor.mkv')."""
    import os
    base = os.path.basename(e.key.path)
    return base if with_ext else os.path.splitext(base)[0]


def _folder_name(folder: str) -> str:
    return os.path.basename(folder.rstrip("\\/")) or folder
