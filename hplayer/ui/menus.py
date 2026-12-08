"""PopupMenu: one custom menu widget for every menu in the app (not a styled QMenu).

Variants: "speed", "track" (subtitles / audio), "header" (File / Playback / Settings) and
"submenu" (e.g. Recent files). Metrics live in theme.MENU_METRICS.

Signals (contract): chosen(object), opened(), closed().
The menu is a child widget of `parent` (the video surface for overlay menus, the main window for
header menus). It never takes keyboard focus; Esc / outside clicks are handled by the main window
through `close_menu()` and `contains_global()`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from hplayer.ui import motion, theme
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon

SHADOW_MARGIN = theme.MENU_SHADOW_BLUR


@dataclass
class MenuItem:
    text: str = ""
    value: object = None
    shortcut: str = ""            # right side, muted 12 px (header variants)
    detail: str = ""              # right side, muted 12 px (track menus, e.g. "SDH")
    checked: bool = False
    checkable: bool = False       # header variants: reserve a 16 px check slot on the left
    disabled: bool = False
    submenu: "PopupMenu | None" = None
    kind: str = "item"            # "item" | "separator" | "header" | "footer" | "note"
    # external subtitles (spec 12.1)
    tag: str = ""                 # small outlined tag at the right ("External", "Missing")
    tag_kind: str = ""            # "" | "missing"
    removable: bool = False       # hover shows the x (remove slot reserved either way); emits remove_requested(value)
    icon: str = ""                # icon in the check slot (action rows), muted
    value_text: str = ""          # right side, accent 12 px ("+0.3 s \u00b7 110 %")
    chevron: bool = False         # right side muted chevron (action row that opens a popup)
    scroll: bool = False          # part of the scrolling list (menu shows at most theme.MENU_ROWS_MAX of them)
    tooltip: str = ""             # row tooltip (full path)


def header_item(text: str) -> MenuItem:
    return MenuItem(text=text, kind="header")


def separator() -> MenuItem:
    return MenuItem(kind="separator")


def footer_item(text: str) -> MenuItem:
    return MenuItem(text=text, kind="footer")


class PopupMenu(QWidget):
    chosen = Signal(object)
    opened = Signal()
    closed = Signal()
    remove_requested = Signal(object)        # x on a removable row (value of the item)

    def __init__(self, variant: str, parent: QWidget, title: str = "", footer: str = "") -> None:
        super().__init__(parent)
        if variant not in theme.MENU_METRICS:
            raise ValueError(variant)
        self.variant = variant
        self.m = theme.MENU_METRICS[variant]
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._items: list[MenuItem] = []
        self._rows: list[tuple[MenuItem, QRect]] = []     # rows in menu-local coords (no shadow margin)
        self._hover: int = -1
        self._title = title
        self._footer = footer
        self._submenu_open: PopupMenu | None = None
        self._parent_menu: PopupMenu | None = None
        self._f_item = font(theme.MENU_ITEM_PX, 400)
        self._f_head = font(theme.MENU_HEADER_PX, 400, spacing=theme.MENU_HEADER_SPACING)
        self._f_small = font(theme.MENU_SHORTCUT_PX, 400)
        self._f_foot = font(theme.MENU_FOOTER_PX, 400)
        # ---- motion (spec 11): `_open` is the logical state, the widget stays visible while it animates out
        self._open = False
        self._origin = "tl"                    # transform origin: "br" overlay menus, "tl" header menus
        self._tw = motion.Tween(0.0, self.update, self._on_anim_done)
        self._hov: list[motion.Tween] = []
        self._rmv: list[motion.Tween] = []      # remove-x visibility per row
        self._rmw: list[motion.Tween] = []      # remove-x hover wash per row
        self._rm_hot = -1
        self._max_h: int | None = None          # audio mode (13.15): the box is at most this tall, the list scrolls inside
        self._vp: QRect | None = None           # viewport of the scrolling list (menu coords)
        self._scroll = 0
        self._scroll_max = 0
        self._thumb = motion.Tween(0.0, self.update)
        self._f_tag = font(theme.TAG_PX, 600, spacing=theme.TAG_SPACING)
        self._f_note = font(theme.NOTE_PX, 400)
        self._hov_col = QColor(theme.SURFACE_2)
        self.keyboard = True                    # the main window routes Up / Down / Home / End / Enter / Space / Delete here
        self.hide()

    # ---- content ----
    def set_items(self, items: list[MenuItem], title: str | None = None, footer: str | None = None) -> None:
        if title is not None:
            self._title = title
        if footer is not None:
            self._footer = footer
        self._items = list(items)
        self._build()

    def items(self) -> list[MenuItem]:
        return list(self._items)

    def natural_height(self) -> int:
        """Height of the box with every row visible (no height limit)."""
        keep, self._max_h = self._max_h, 10 ** 6
        self._build()
        h = self._box_h
        self._max_h = keep
        self._build()
        return h

    def set_max_height(self, h: int | None) -> None:
        """Limit the box height; rows marked `scroll=True` then scroll inside a shorter viewport (13.15, 640x360)."""
        if h != self._max_h:
            self._max_h = h
            self._build()

    def _sep_margins(self) -> tuple[int, int]:
        if self.variant == "track":
            return theme.MENU_SEP_MARGIN_X_TRACK, theme.MENU_SEP_MARGIN_Y_TRACK
        return theme.MENU_SEP_MARGIN_X_HEADER, theme.MENU_SEP_MARGIN_Y_HEADER

    def _build(self) -> None:
        """Lay rows out top to bottom. Row rects are relative to the menu box (not the shadow margin)."""
        m = self.m
        w = m["width"]
        pad = m["pad"] + theme.MENU_BORDER    # border-box: the 1 px border sits outside the padding
        y = pad
        gap = m["gap"]
        rows: list[tuple[MenuItem, QRect]] = []
        first = True

        def add(it: MenuItem, h: int, x0: int, x1: int) -> None:
            nonlocal y, first
            if not first:
                y += gap
            first = False
            rows.append((it, QRect(x0, y, x1 - x0, h)))
            y += h

        if self._title:
            h = m["head_t"] + theme.MENU_HEADER_LINE + m["head_b"]
            add(MenuItem(text=self._title, kind="header"), h, pad, w - pad)
        for it in self._items:
            if it.kind == "separator":
                mx, my = self._sep_margins()
                add(it, 1 + 2 * my, pad, w - pad)
            elif it.kind == "header":
                h = m["head_t"] + theme.MENU_HEADER_LINE + m["head_b"]
                add(it, h, pad, w - pad)
            elif it.kind == "footer":
                fl, ft, fb = theme.MENU_FOOTER_PAD
                add(it, ft + theme.MENU_HEADER_LINE + fb, pad, w - pad)
            else:
                add(it, self._row_h(it), pad, w - pad)
        if self._footer:
            mx, my = self._sep_margins()
            add(MenuItem(kind="separator"), 1 + 2 * my, pad, w - pad)
            fl, ft, fb = theme.MENU_FOOTER_PAD
            add(MenuItem(text=self._footer, kind="footer"), ft + theme.MENU_HEADER_LINE + fb, pad, w - pad)
        # a long list scrolls inside a viewport of MENU_ROWS_MAX rows; what follows it moves up
        self._vp = None
        self._scroll_max = 0
        idx = [i for i, (it, _) in enumerate(rows) if it.scroll]
        vis_n = theme.MENU_ROWS_MAX
        if self._max_h is not None and idx:
            vis_n = len(idx)
            last = rows[idx[-1]][1].bottom() + 1
            while vis_n > 1 and y + pad - (last - (rows[idx[vis_n - 1]][1].bottom() + 1)) > self._max_h:
                vis_n -= 1
        if len(idx) > vis_n:
            top = rows[idx[0]][1].y()
            vp_bottom = rows[idx[vis_n - 1]][1].bottom() + 1
            excess = rows[idx[-1]][1].bottom() + 1 - vp_bottom
            for k in range(idx[-1] + 1, len(rows)):
                rows[k] = (rows[k][0], rows[k][1].translated(0, -excess))
            y -= excess
            self._vp = QRect(pad, top, w - 2 * pad, vp_bottom - top)
            self._scroll_max = excess
        self._scroll = max(0, min(self._scroll, self._scroll_max))
        self._rows = rows
        self._hov = [motion.Tween(0.0, self._row_repainter(i)) for i in range(len(rows))]
        self._rmv = [motion.Tween(0.0, self._row_repainter(i)) for i in range(len(rows))]
        self._rmw = [motion.Tween(0.0, self._row_repainter(i)) for i in range(len(rows))]
        self._rm_hot = -1
        self._box_h = y + pad
        self.resize(w + 2 * SHADOW_MARGIN, self._box_h + 2 * SHADOW_MARGIN + theme.MENU_SHADOW_DY)
        self.update()

    def _row_h(self, it: MenuItem) -> int:
        return self.m["item_h"]

    def _row_repainter(self, i: int):
        def cb() -> None:
            if i < len(self._rows):
                r = self._disp(i).translated(SHADOW_MARGIN, SHADOW_MARGIN)
                self.update(r.adjusted(-2, -2, 2, 2))
        return cb

    def _disp(self, i: int) -> QRect:
        """Rect of row i as drawn now (scrolled rows move with the list)."""
        it, r = self._rows[i]
        return r.translated(0, -self._scroll) if (it.scroll and self._vp is not None) else QRect(r)

    def _rm_rect(self, r: QRect) -> QRect:
        """The 24x24 remove slot of a row rect (6 px from the row's right edge)."""
        return QRect(r.right() + 1 - 6 - theme.REMOVE_SLOT, r.y() + (r.height() - theme.REMOVE_SLOT) // 2,
                     theme.REMOVE_SLOT, theme.REMOVE_SLOT)

    def _on_anim_done(self) -> None:
        if not self._open and self._tw.value <= 0.0:
            self.hide()

    def box_size(self) -> tuple[int, int]:
        return self.m["width"], self._box_h

    def row_rect(self, index_in_items: int) -> QRect:
        """Rect (menu-box coords) of the n-th real item (counting only item rows)."""
        n = -1
        for it, r in self._rows:
            if it.kind == "item":
                n += 1
                if n == index_in_items:
                    return QRect(r)
        raise IndexError(index_in_items)

    # ---- placement (all coordinates in the parent widget's coordinate system) ----
    def _place(self, box_x: int, box_y: int) -> None:
        self.move(box_x - SHADOW_MARGIN, box_y - SHADOW_MARGIN)
        self._show()

    def popup_above(self, right_edge: int, bottom_edge: int) -> None:
        """Right-aligned to `right_edge`, bottom at `bottom_edge` (overlay menus)."""
        w, h = self.box_size()
        self._origin = "br"
        self._place(right_edge - w, bottom_edge - h)

    def popup_below(self, left_edge: int, top_edge: int) -> None:
        """Left-aligned to `left_edge`, top at `top_edge` (header menus)."""
        self._origin = "tl"
        self._place(left_edge, top_edge)

    def popup_beside(self, parent_menu: "PopupMenu", item_rect: QRect) -> None:
        """Open to the right of `parent_menu`, top-aligned with the item row."""
        self._parent_menu = parent_menu
        bx = parent_menu.x() + SHADOW_MARGIN + parent_menu.m["width"] + theme.MENU_SUBMENU_GAP
        pw = self.parentWidget()
        if pw is not None and bx + self.m["width"] > pw.width():       # no room on the right: open to the left
            bx = parent_menu.x() + SHADOW_MARGIN - self.m["width"] - theme.MENU_SUBMENU_GAP
        by = parent_menu.y() + SHADOW_MARGIN + item_rect.y()
        self._place(bx, by)

    def _reveal(self, i: int, center: bool = False) -> None:
        """Scroll the list so row `i` is inside the viewport (centred when `center` and the list allows)."""
        if self._vp is None or self._scroll_max <= 0 or not (0 <= i < len(self._rows)):
            return
        it, r = self._rows[i]
        if not it.scroll:
            return
        vp = self._vp
        if center:
            tgt = r.center().y() - vp.center().y()
        elif r.top() - self._scroll < vp.top():
            tgt = r.top() - vp.top()
        elif r.bottom() - self._scroll > vp.bottom():
            tgt = r.bottom() - vp.bottom()
        else:
            return
        self._scroll = max(0, min(self._scroll_max, int(tgt)))
        self._thumb.set(1.0)
        self._thumb.go(0.0, theme.MOTION_SCROLLBAR_MS, motion.LINEAR)
        self.update()

    def _show(self) -> None:
        was = self._open
        if not was:                              # a fresh opening: the list starts at the selected row, not where it was left
            self._scroll = 0
            sel = next((n for n, (it, _r) in enumerate(self._rows) if it.scroll and it.checked), -1)
            self._reveal(sel, center=True)
        self._open = True
        self._set_hover(-1)
        for t in self._hov + self._rmv + self._rmw:
            t.set(0.0)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.show()
        self.raise_()
        if self.variant == "submenu":
            self._tw.go(1.0, theme.MOTION_SUBMENU_IN_MS, motion.ENTER)
        else:
            self._tw.go(1.0, theme.MOTION_MENU_IN_MS, motion.ENTER)
        if not was:
            self.opened.emit()

    def close_menu(self) -> None:
        if self._submenu_open is not None:
            self._submenu_open.close_menu()
            self._submenu_open = None
        if self._open:
            # state changes now; the widget fades out and is hidden when the animation ends
            self._open = False
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self._tw.go(0.0, theme.MOTION_SUBMENU_OUT_MS if self.variant == "submenu"
                        else theme.MOTION_MENU_OUT_MS, motion.EXIT)
            self.closed.emit()

    def is_open(self) -> bool:
        return self._open

    def contains_global(self, gp: QPoint) -> bool:
        """True if the global point is inside this menu's box (or an open submenu's)."""
        if self._open:
            lp = self.mapFromGlobal(gp)
            w, h = self.box_size()
            if QRect(SHADOW_MARGIN, SHADOW_MARGIN, w, h).contains(lp):
                return True
        return self._submenu_open is not None and self._submenu_open.contains_global(gp)

    def _set_hover(self, i: int) -> None:
        if i == self._hover:
            return
        old, self._hover = self._hover, i
        if 0 <= old < len(self._hov):
            self._hov[old].go(0.0, theme.MOTION_ROW_HOVER_MS, motion.OUT)
            self._rmv[old].go(0.0, theme.MOTION_REMOVE_MS, motion.OUT)
        if 0 <= i < len(self._hov):
            self._hov[i].go(1.0, theme.MOTION_ROW_HOVER_MS, motion.OUT)
            if self._rows[i][0].removable:
                self._rmv[i].go(1.0, theme.MOTION_REMOVE_MS, motion.OUT)
        self._set_rm_hot(-1)

    def _set_rm_hot(self, i: int) -> None:
        if i == self._rm_hot:
            return
        old, self._rm_hot = self._rm_hot, i
        if 0 <= old < len(self._rmw):
            self._rmw[old].go(0.0, theme.MOTION_REMOVE_MS, motion.OUT)
        if 0 <= i < len(self._rmw):
            self._rmw[i].go(1.0, theme.MOTION_REMOVE_MS, motion.OUT)

    # ---- painting ----
    def _paint_shadow(self, p: QPainter, box: QRectF) -> None:
        """0 18px 48px rgba(0,0,0,.5): stacked rounded rects approximating a gaussian blur."""
        blur = theme.MENU_SHADOW_BLUR
        sigma = blur / 2.0
        steps = 24
        base = QRectF(box).translated(0, theme.MENU_SHADOW_DY)
        p.setPen(Qt.PenStyle.NoPen)
        # Each layer is a rounded rect expanded by e in [-sigma, +sigma]; alpha follows the gaussian CDF slope.
        import math
        for i in range(steps):
            t = i / (steps - 1)                      # 0 outer .. 1 inner
            e = sigma * (1 - 2 * t) * 1.0            # +sigma .. -sigma
            # alpha added by this layer so the cumulative alpha at distance d matches 0.5 * Phi(-d/sigma)
            a = theme.MENU_SHADOW_ALPHA / steps * 1.0
            c = QColor(0, 0, 0)
            c.setAlphaF(min(1.0, a * 1.35))
            p.setBrush(c)
            r = base.adjusted(-e, -e, e, e)
            rad = max(0.0, theme.RADIUS_MENU + e)
            p.drawRoundedRect(r, rad, rad)

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        w, h = self.box_size()
        box = QRectF(SHADOW_MARGIN, SHADOW_MARGIN, w, h)
        v = self._tw.value
        if v <= 0.0:
            return
        p.setOpacity(min(1.0, v))
        if self.variant == "submenu":
            p.translate(theme.MOTION_SUBMENU_DX * (1.0 - v), 0)
        else:
            sc = theme.MOTION_MENU_SCALE + (1.0 - theme.MOTION_MENU_SCALE) * v
            ox, oy = (box.right(), box.bottom()) if self._origin == "br" else (box.left(), box.top())
            p.translate(0, theme.MOTION_MENU_DY * (1.0 - v))
            p.translate(ox, oy)
            p.scale(sc, sc)
            p.translate(-ox, -oy)
        self._paint_shadow(p, box)
        # body
        p.setPen(QPen(theme.BORDER, 1))
        p.setBrush(theme.SURFACE)
        p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), theme.RADIUS_MENU, theme.RADIUS_MENU)
        m = self.m
        off = QPoint(SHADOW_MARGIN, SHADOW_MARGIN)
        for idx, (it, r0) in enumerate(self._rows):
            r = r0.translated(off)
            if it.kind == "separator":
                mx, my = self._sep_margins()
                p.fillRect(QRect(r.x() + mx, r.y() + my, r.width() - 2 * mx, 1), theme.BORDER)
            elif it.kind == "header":
                shift = self._header_shift() if idx == 0 and self._title else 0
                p.setFont(self._f_head)
                p.setPen(theme.MUTED)
                p.drawText(QRect(r.x() + m["head_l"] + shift, r.y() + m["head_t"], r.width() - m["head_l"] - shift,
                                 theme.MENU_HEADER_LINE),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, it.text.upper())
                if shift:
                    self._paint_header_extra(p, r)
            elif it.kind == "footer":
                fl, ft, fb = theme.MENU_FOOTER_PAD
                p.setFont(self._f_foot)
                p.setPen(theme.MUTED)
                txt = QFontMetrics(self._f_foot).elidedText(it.text, Qt.TextElideMode.ElideRight, r.width() - fl)
                p.drawText(QRect(r.x() + fl, r.y() + ft, r.width() - fl, theme.MENU_HEADER_LINE),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, txt)
            elif it.kind == "note":
                p.setFont(self._f_note)
                p.setPen(theme.MUTED)
                p.drawText(QRect(r.x() + theme.NOTE_PAD_X, r.y(), r.width() - theme.NOTE_PAD_X, r.height()),
                           Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, it.text)
            elif it.kind == "item":
                if it.scroll and self._vp is not None:
                    p.save()
                    p.setClipRect(self._vp.translated(off))
                    self._paint_item(p, it, r.translated(0, -self._scroll), self._hov[idx].value, idx)
                    p.restore()
                else:
                    self._paint_item(p, it, r, self._hov[idx].value if idx < len(self._hov) else 0.0, idx)
            else:
                self._paint_custom(p, it, r, idx)
        if self._vp is not None and self._thumb.value > 0.0 and self._scroll_max > 0:
            vp = self._vp.translated(off)
            th = max(24, round(vp.height() * vp.height() / (vp.height() + self._scroll_max)))
            ty = vp.y() + round((vp.height() - th) * self._scroll / self._scroll_max)
            c = QColor(theme.TRACK)
            c.setAlphaF(self._thumb.value)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            x = box.right() - 1 - theme.SCROLL_EDGE - theme.SCROLL_W
            p.drawRoundedRect(QRectF(x, ty, theme.SCROLL_W, th), theme.SCROLL_W / 2, theme.SCROLL_W / 2)

    def _header_shift(self) -> int:
        """Pixels the title text moves right (a subclass draws something before it). Default: none."""
        return 0

    def _paint_header_extra(self, p: QPainter, r: QRect) -> None:
        """Paint what sits before the title (only called when _header_shift() > 0); r is the header row."""

    def _paint_custom(self, p: QPainter, it: MenuItem, r: QRect, idx: int) -> None:
        """Rows of subclasses (the Adjust popup)."""

    def _paint_item(self, p: QPainter, it: MenuItem, r: QRect, hovered: float, idx: int = -1) -> None:
        m = self.m
        selected = it.checked and self.variant in ("speed", "track")
        p.save()
        base = p.opacity()
        if it.disabled:
            p.setOpacity(base * 0.45)
        if selected or (hovered > 0.0 and not it.disabled):
            p.setPen(Qt.PenStyle.NoPen)
            if selected or hovered >= 1.0:
                p.setBrush(theme.SURFACE_2)
            else:                                    # background-color 80 ms: alpha ramp of surface-2
                self._hov_col.setAlphaF(hovered)
                p.setBrush(self._hov_col)
            p.drawRoundedRect(QRectF(r), m["radius"], m["radius"])
        color = theme.ACCENT if selected else theme.TEXT
        x = r.x() + m["pad_x"]
        right = r.right() + 1 - m["pad_x"]
        has_slot = self.variant in ("speed", "track") or it.checkable
        if has_slot:
            cs = m["check"]
            if it.checked:
                paint_icon(p, "check", QRectF(x, r.center().y() + 0.5 - cs / 2, cs, cs), color)
            elif it.icon:
                paint_icon(p, it.icon, QRectF(x, r.center().y() + 0.5 - cs / 2, cs, cs), theme.MUTED)
            x += m["check"] + m["check_gap"]
        ext_detail = ""
        if it.removable:
            rm = self._rm_rect(r)
            rv = self._rmv[idx].value if 0 <= idx < len(self._rmv) else 0.0
            if rv > 0.0:
                wv = self._rmw[idx].value if 0 <= idx < len(self._rmw) else 0.0
                if wv > 0.0:
                    c = QColor(theme.REMOVE_HOVER_BG)
                    c.setAlphaF(c.alphaF() * wv)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(c)
                    p.drawRoundedRect(QRectF(rm), theme.REMOVE_RADIUS, theme.REMOVE_RADIUS)
                ic = QColor(theme.TEXT if wv >= 0.5 else theme.MUTED)
                sz = theme.REMOVE_ICON
                p.setOpacity(base * rv)
                paint_icon(p, "x", QRectF(rm.center().x() + 0.5 - sz / 2, rm.center().y() + 0.5 - sz / 2, sz, sz), ic)
                p.setOpacity(base * (0.45 if it.disabled else 1.0))
            right = rm.x() - theme.TAG_GAP
        if it.tag:
            warn = it.tag_kind == "missing"
            f = self._f_tag
            tw = QFontMetrics(f).horizontalAdvance(it.tag)
            wbox = tw + 2 * theme.TAG_PAD_X + 2
            tr = QRectF(right - wbox + 0.5, r.center().y() + 0.5 - theme.TAG_H / 2 + 0.5, wbox - 1, theme.TAG_H - 1)
            bc = theme.TAG_WARN_BORDER if warn else (theme.TAG_ACCENT_BORDER if selected else theme.BORDER)
            tc = theme.WARN if warn else (theme.ACCENT if selected else theme.MUTED)
            p.setPen(QPen(bc, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(tr, theme.TAG_RADIUS, theme.TAG_RADIUS)
            p.setFont(f)
            p.setPen(tc)
            p.drawText(tr, Qt.AlignmentFlag.AlignCenter, it.tag)
            right -= wbox + 8
        if it.removable and it.detail:
            ext_detail, it = it.detail, replace(it, detail="")
        # right side: chevron / shortcut / detail
        if it.value_text:
            p.setFont(font(theme.ACTION_VALUE_PX, 400))
            tw = QFontMetrics(p.font()).horizontalAdvance(it.value_text)
            p.setPen(theme.ACCENT)
            p.drawText(QRect(right - tw, r.y(), tw + 1, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, it.value_text)
            right -= tw + 12
        elif it.chevron:
            paint_icon(p, "chevron", QRectF(right - 14, r.center().y() + 0.5 - 7, 14, 14), theme.MUTED)
            right -= 14 + 12
        elif it.submenu is not None:
            paint_icon(p, "chevron", QRectF(right - 14, r.center().y() + 0.5 - 7, 14, 14), color)
            right -= 14 + 16
        elif it.shortcut or it.detail:
            txt = it.shortcut or it.detail
            p.setFont(self._f_small)
            tw = QFontMetrics(self._f_small).horizontalAdvance(txt)
            p.setPen(theme.MUTED)
            p.drawText(QRect(right - tw, r.y(), tw + 1, r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, txt)
            right -= tw + 16
        p.setFont(self._f_item)
        p.setPen(color)
        fm = QFontMetrics(self._f_item)
        avail = max(0, right - x)
        dw = 0
        if ext_detail:
            dw = QFontMetrics(self._f_small).horizontalAdvance(ext_detail) + 8
            dw = min(dw, max(0, avail // 2))
        label = fm.elidedText(it.text, Qt.TextElideMode.ElideRight, max(0, avail - dw))
        p.drawText(QRect(x, r.y(), max(0, avail - dw), r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
        if ext_detail and dw > 8:
            p.setFont(self._f_small)
            p.setPen(theme.MUTED)
            lx = x + fm.horizontalAdvance(label) + 8
            dtxt = QFontMetrics(self._f_small).elidedText(ext_detail, Qt.TextElideMode.ElideRight, max(0, right - lx))
            p.drawText(QRect(lx, r.y(), max(0, right - lx), r.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, dtxt)
        p.restore()

    # ---- keyboard (the menu never takes focus: the main window forwards the keys of the open menu) ----
    def highlighted_item(self) -> "MenuItem | None":
        return self._rows[self._hover][0] if 0 <= self._hover < len(self._rows) else None

    def _selectable(self, i: int) -> bool:
        it = self._rows[i][0]
        return it.kind == "item" and not it.disabled

    def _move_highlight(self, step: int, to_edge: bool = False) -> None:
        n = len(self._rows)
        sel = [i for i in range(n) if self._selectable(i)]
        if not sel:
            return
        if to_edge:
            j = sel[0] if step > 0 else sel[-1]
        elif self._hover not in sel:
            j = sel[0] if step > 0 else sel[-1]
        else:
            j = sel[(sel.index(self._hover) + step) % len(sel)]
        self._set_hover(j)
        self._reveal(j)

    def _activate(self, i: int) -> None:
        it = self._rows[i][0]
        if it.submenu is not None:
            if self._submenu_open is None:
                self._open_sub(it, self._rows[i][1])
            sub = self._submenu_open
            if sub is not None:
                sub._move_highlight(1, to_edge=True)
        else:
            self.choose(it)

    def handle_key(self, key, mods=Qt.KeyboardModifier.NoModifier) -> bool:
        """Up / Down move the highlight (separators and disabled rows are skipped, the ends wrap), Home / End jump,
        Enter / Space activate, Right opens a submenu, Left closes one, Delete removes a highlighted removable row.
        True when the key was consumed. An open submenu gets the key first."""
        if not self._open or not self.keyboard or mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            return False
        sub = self._submenu_open
        if sub is not None and sub.is_open():
            if sub.handle_key(key, mods):
                return True
            if key == Qt.Key.Key_Left:
                sub.close_menu()
                self._submenu_open = None
                return True
        K = Qt.Key
        if key in (K.Key_Down, K.Key_Up):
            self._move_highlight(1 if key == K.Key_Down else -1)
        elif key in (K.Key_Home, K.Key_End):
            self._move_highlight(1 if key == K.Key_Home else -1, to_edge=True)
        elif key in (K.Key_Return, K.Key_Enter, K.Key_Space):
            if 0 <= self._hover < len(self._rows) and self._selectable(self._hover):
                self._activate(self._hover)
        elif key == K.Key_Right:
            i = self._hover
            if 0 <= i < len(self._rows) and self._selectable(i) and self._rows[i][0].submenu is not None:
                self._activate(i)
        elif key == K.Key_Delete:
            i = self._hover
            if 0 <= i < len(self._rows) and self._rows[i][0].removable and not self._rows[i][0].submenu:
                self.remove_requested.emit(self._rows[i][0].value)
                if self._open and self._rows:           # the list was rebuilt: keep a highlight near where it was
                    n = len(self._rows)
                    near = sorted((j for j in range(n) if self._selectable(j)), key=lambda j: (abs(j - i), j))
                    if near:
                        self._set_hover(near[0])
                        self._reveal(near[0])
        else:
            return False
        return True

    # ---- mouse ----
    def _row_at(self, pos: QPoint) -> int:
        lp = pos - QPoint(SHADOW_MARGIN, SHADOW_MARGIN)
        for i, (it, _r) in enumerate(self._rows):
            if it.kind != "item":
                continue
            if it.scroll and self._vp is not None and not self._vp.contains(lp):
                continue
            if self._disp(i).contains(lp):
                return i
        return -1

    def _on_remove(self, i: int, pos: QPoint) -> bool:
        if i < 0 or not self._rows[i][0].removable:
            return False
        return self._rm_rect(self._disp(i)).contains(pos - QPoint(SHADOW_MARGIN, SHADOW_MARGIN))

    def wheelEvent(self, e) -> None:
        if self._vp is not None and self._scroll_max > 0:
            step = -(e.angleDelta().y() // 120) * self.m["item_h"]
            if step:
                self._scroll = max(0, min(self._scroll_max, self._scroll + step))
                self._thumb.set(1.0)
                self._thumb.go(0.0, theme.MOTION_SCROLLBAR_MS, motion.LINEAR)
                self.update()
        e.accept()

    def scroll_to(self, px: int) -> None:
        self._scroll = max(0, min(self._scroll_max, int(px)))
        self.update()

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.ToolTip:
            pos = e.pos()
            i = self._row_at(pos)
            if i >= 0:
                if self._on_remove(i, pos):
                    QToolTip.showText(e.globalPos(), "Remove from this video", self)
                    return True
                tip = self._rows[i][0].tooltip
                if tip:
                    QToolTip.showText(e.globalPos(), QFontMetrics(QToolTip.font()).elidedText(
                        tip, Qt.TextElideMode.ElideMiddle, 420), self)
                    return True
            QToolTip.hideText()
            return True
        return super().event(e)

    def mouseMoveEvent(self, e) -> None:
        pos = e.position().toPoint()
        i = self._row_at(pos)
        if i != self._hover:
            self._set_hover(i)
            it = self._rows[i][0] if i >= 0 else None
            if self._submenu_open is not None and (it is None or it.submenu is not self._submenu_open):
                if it is not None:
                    self._submenu_open.close_menu()
                    self._submenu_open = None
            if it is not None and it.submenu is not None and not it.disabled and self._submenu_open is None:
                self._open_sub(it, self._rows[i][1])
        self._set_rm_hot(i if self._on_remove(i, pos) else -1)
        e.accept()

    def _open_sub(self, it: MenuItem, rect: QRect) -> None:
        sub = it.submenu
        assert sub is not None
        sub.popup_beside(self, rect)
        self._submenu_open = sub

    def leaveEvent(self, e) -> None:
        self._set_hover(-1)

    def mousePressEvent(self, e) -> None:
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            e.accept()
            return
        pos = e.position().toPoint()
        i = self._row_at(pos)
        if self._on_remove(i, pos):
            self.remove_requested.emit(self._rows[i][0].value)
            e.accept()
            return
        if i >= 0:
            it = self._rows[i][0]
            if it.disabled:
                e.accept()
                return
            if it.submenu is not None:
                if self._submenu_open is None:
                    self._open_sub(it, self._rows[i][1])
            else:
                self.choose(it)
        e.accept()

    def choose(self, it: MenuItem) -> None:
        """Pick an item: emit chosen on the root menu and close the whole menu chain."""
        root = self
        while root._parent_menu is not None:
            root = root._parent_menu
        value = it.value
        self.chosen.emit(value)
        if root is not self:
            root.chosen.emit(value)
        root.close_menu()
