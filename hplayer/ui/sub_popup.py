"""The "SUBTITLE TIMING & SIZE" popup (UI spec 12.2): Delay and Size steppers, an Encoding row (only while an external
text subtitle is the shown track) and a Reset row. It is a PopupMenu (same look, tracking, Esc / outside click)
whose rows are painted here. Signals say what was asked; the window forwards them to the controller.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QToolTip, QWidget

from hplayer.core import sub_adjust as sa
from hplayer.core import sub_files as sf
from hplayer.ui import motion, theme
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon
from hplayer.ui.menus import SHADOW_MARGIN, MenuItem, PopupMenu, separator

TITLE = "Subtitle timing & size"
FOOTER = "Z/X delay · -/= size · Shift+Bksp reset"
RESET_TEXT = "Reset delay and size"


class AdjustPopup(PopupMenu):
    delay_step = Signal(int, bool)        # direction, coarse (Shift-click)
    scale_step = Signal(int)
    delay_reset = Signal()
    scale_reset = Signal()
    reset_all = Signal()
    back = Signal()                       # "‹" in the header: return to the subtitle menu

    def __init__(self, parent: QWidget) -> None:
        super().__init__("track", parent)
        self.keyboard = False                 # its own keys (Z / X, - / =) stay as they are
        self._delay = 0
        self._scale = sa.SCALE_DEFAULT
        self._enc_name = sf.ENC_AUTO
        self._show_enc = False
        self._anchor: tuple[int, int] | None = None
        self._tws: dict[str, motion.Tween] = {}
        self._old: dict[str, str] = {}
        self._pressed: str | None = None
        self._hot: str | None = None
        self._f_val = font(theme.ADJ_VALUE_PX, 600, tabular=True)
        self.enc_menu = PopupMenu("submenu", parent)
        self._rebuild()

    # ---- state ----
    def set_state(self, delay_ms: int, scale: int, enc_name: str, show_enc: bool) -> None:
        for key, old, new in (("delay", self._delay, delay_ms), ("scale", self._scale, scale)):
            if old != new:
                self._old[key] = self._value_text(key)
                t = self._tween("val:" + key)
                t.set(0.0)
                t.go(1.0, theme.MOTION_VALUE_MS, motion.OUT)
        changed = (show_enc != self._show_enc or enc_name != self._enc_name
                   or sa.is_default(delay_ms, scale) != sa.is_default(self._delay, self._scale))
        self._delay, self._scale, self._enc_name, self._show_enc = delay_ms, scale, enc_name, show_enc
        if changed:
            self._rebuild()
        self.update()

    def _value_text(self, key: str) -> str:
        return sa.format_delay(self._delay) if key == "delay" else sa.format_scale(self._scale)

    def _is_default(self, key: str) -> bool:
        return self._delay == 0 if key == "delay" else self._scale == sa.SCALE_DEFAULT

    def _rebuild(self) -> None:
        items = [MenuItem(kind="stepper", text="Delay", value="delay"),
                 MenuItem(kind="stepper", text="Size", value="scale")]
        if self._show_enc:
            items.append(MenuItem(kind="enc", text="Encoding", value=sf.encoding_label(self._enc_name),
                                  submenu=self.enc_menu))
        items += [separator(), MenuItem(RESET_TEXT, "reset", icon="reset",
                                        disabled=sa.is_default(self._delay, self._scale))]
        self.set_items(items, title=TITLE, footer=FOOTER)
        enc = [MenuItem(text="Encoding", kind="header")]
        enc += [MenuItem(label, name, checked=name == self._enc_name) for name, label in sf.ENCODINGS]
        self.enc_menu.set_items(enc)
        if self.is_open() and self._anchor is not None:
            w, h = self.box_size()
            self._place(self._anchor[0] - w, self._anchor[1] - h)

    def popup_above(self, right_edge: int, bottom_edge: int) -> None:
        self._anchor = (right_edge, bottom_edge)
        super().popup_above(right_edge, bottom_edge)

    def _row_h(self, it: MenuItem) -> int:
        return theme.ADJ_ROW_H if it.kind in ("stepper", "enc") else self.m["item_h"]

    def _tween(self, key: str) -> motion.Tween:
        t = self._tws.get(key)
        if t is None:
            t = self._tws[key] = motion.Tween(0.0, self.update)
        return t

    # ---- geometry (menu-box coordinates) ----
    def back_rect(self) -> QRect:
        """The "‹" button left of the title (menu-box coordinates)."""
        if not self._rows:
            return QRect()
        r = self._rows[0][1]
        b = theme.ADJ_BACK_BTN
        x = r.x() + self.m["head_l"] - (b - theme.ADJ_BACK_ICON) // 2 - 2
        y = r.y() + self.m["head_t"] + (theme.MENU_HEADER_LINE - b) // 2
        return QRect(x, y, b, b)

    def _header_shift(self) -> int:
        return theme.ADJ_BACK_ICON + theme.ADJ_BACK_GAP

    def _paint_header_extra(self, p: QPainter, r: QRect) -> None:
        br = self.back_rect().translated(SHADOW_MARGIN, SHADOW_MARGIN)
        hv = self._tween("h:back").value
        pv = self._tween("p:back").value
        p.save()
        c = QRectF(br).center()
        sc = 1.0 - (1.0 - theme.MOTION_BTN_PRESS_SCALE) * pv
        p.translate(c)
        p.scale(sc, sc)
        p.translate(-c)
        if hv > 0.0:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 255, 255, round(theme.MOTION_BTN_HOVER_ALPHA * 255 * hv)))
            p.drawRoundedRect(QRectF(br), theme.ADJ_STEP_RADIUS, theme.ADJ_STEP_RADIUS)
        sz = theme.ADJ_BACK_ICON
        col = theme.TEXT if hv > 0.0 else theme.MUTED
        p.translate(c)
        p.rotate(180)                          # chevron.svg points right; the back arrow points left
        paint_icon(p, "chevron", QRectF(-sz / 2, -sz / 2, sz, sz), col)
        p.restore()

    def _stepper_rects(self, r: QRect) -> dict[str, QRect]:
        b, g, vw = theme.ADJ_STEP_BTN, theme.ADJ_STEP_GAP, theme.ADJ_VALUE_W
        right = r.right() + 1 - 8
        y = r.y() + (r.height() - b) // 2
        plus = QRect(right - b, y, b, b)
        val = QRect(plus.x() - g - vw, y, vw, b)
        minus = QRect(val.x() - g - b, y, b, b)
        return {"-": minus, "v": val, "+": plus}

    def _enc_button(self, r: QRect) -> QRect:
        return QRect(r.x() + 8, r.y() + (r.height() - 32) // 2, r.width() - 16, 32)

    def _hit(self, pos: QPoint) -> str | None:
        lp = pos - QPoint(SHADOW_MARGIN, SHADOW_MARGIN)
        if self.back_rect().contains(lp):
            return "back"
        for i, (it, r) in enumerate(self._rows):
            if not r.contains(lp):
                continue
            if it.kind == "stepper":
                for part, rr in self._stepper_rects(r).items():
                    if rr.contains(lp):
                        if part == "v":
                            return f"v:{it.value}"
                        if self._at_limit(it.value, part):
                            return None
                        return f"{it.value}{part}"
                return None
            if it.kind == "enc":
                return "enc"
            if it.kind == "item" and not it.disabled:
                return "reset"
        return None

    def _at_limit(self, key: str, part: str) -> bool:
        d = 1 if part == "+" else -1
        return sa.at_delay_limit(self._delay, d) if key == "delay" else sa.at_scale_limit(self._scale, d)

    # ---- painting ----
    def _paint_custom(self, p: QPainter, it: MenuItem, r: QRect, idx: int) -> None:
        p.save()
        if it.kind == "enc":
            self._paint_enc(p, it, r)
            p.restore()
            return
        p.setFont(font(theme.MENU_ITEM_PX, 400))
        p.setPen(theme.TEXT)
        p.drawText(QRect(r.x() + 12, r.y(), 80, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, it.text)
        key = it.value
        rects = self._stepper_rects(r)
        for part, glyph in (("-", "minus"), ("+", "plus")):
            rr = rects[part]
            limit = self._at_limit(key, part)
            hk = f"{key}{part}"
            hv = self._tween("h:" + hk).value
            pv = self._tween("p:" + hk).value
            p.save()
            if limit:
                p.setOpacity(p.opacity() * theme.DISABLED_OPACITY)
            c = rr.center()
            sc = 1.0 - (1.0 - theme.MOTION_BTN_PRESS_SCALE) * pv
            p.translate(c.x() + 0.5, c.y() + 0.5)
            p.scale(sc, sc)
            p.translate(-(c.x() + 0.5), -(c.y() + 0.5))
            if hv > 0.0 and not limit:
                col = QColor(theme.BTN_ACTIVE_BG)
                col = QColor(255, 255, 255, round(theme.MOTION_BTN_HOVER_ALPHA * 255 * hv))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawRoundedRect(QRectF(rr), theme.ADJ_STEP_RADIUS, theme.ADJ_STEP_RADIUS)
            sz = theme.ADJ_STEP_ICON
            paint_icon(p, glyph, QRectF(c.x() + 0.5 - sz / 2, c.y() + 0.5 - sz / 2, sz, sz), theme.TEXT)
            p.restore()
        vr = rects["v"]
        vh = self._tween("h:v:" + key).value
        if vh > 0.0:
            col = QColor(theme.SURFACE_2)
            col.setAlphaF(vh)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(vr), theme.ADJ_STEP_RADIUS, theme.ADJ_STEP_RADIUS)
        p.setFont(self._f_val)
        color = theme.TEXT if self._is_default(key) else theme.ACCENT
        v = self._tween("val:" + key).value if ("val:" + key) in self._tws else 1.0
        new = self._value_text(key)
        if v < 1.0 and key in self._old:
            p.setOpacity(p.opacity() * (1.0 - v))
            p.setPen(color)
            p.drawText(vr, Qt.AlignmentFlag.AlignCenter, self._old[key])
            p.setOpacity(p.opacity() / max(1e-6, (1.0 - v)) * v)
        p.setPen(color)
        p.drawText(vr, Qt.AlignmentFlag.AlignCenter, new)
        p.restore()

    def _paint_enc(self, p: QPainter, it: MenuItem, r: QRect) -> None:
        p.setFont(font(theme.MENU_ITEM_PX, 400))
        p.setPen(theme.TEXT)
        p.drawText(QRect(r.x() + 12, r.y(), 90, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, it.text)
        btn = self._enc_button(r)
        hv = self._tween("h:enc").value
        if hv > 0.0:
            col = QColor(255, 255, 255, round(theme.MOTION_BTN_HOVER_ALPHA * 255 * hv))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(btn), theme.ADJ_STEP_RADIUS, theme.ADJ_STEP_RADIUS)
        paint_icon(p, "chevron", QRectF(btn.right() - 8 - 14, btn.center().y() + 0.5 - 7, 14, 14), theme.MUTED)
        f = font(theme.MENU_ITEM_PX, 400)
        p.setFont(f)
        p.setPen(theme.MUTED)
        tr = QRect(btn.x() + 100, btn.y(), btn.width() - 100 - 24, btn.height())
        txt = QFontMetrics(f).elidedText(str(it.value), Qt.TextElideMode.ElideRight, tr.width())
        p.drawText(tr, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, txt)

    # ---- mouse ----
    def _set_hot(self, hot: str | None) -> None:
        if hot == self._hot:
            return
        if self._hot is not None:
            self._tween("h:" + self._hot).go(0.0, theme.MOTION_BTN_HOVER_MS, motion.OUT)
        self._hot = hot
        if hot is not None and hot != "reset":
            self._tween("h:" + hot).go(1.0, theme.MOTION_BTN_HOVER_MS, motion.OUT)

    def mouseMoveEvent(self, e) -> None:
        pos = e.position().toPoint()
        hit = self._hit(pos)
        self._set_hot(hit)
        row = self._row_at(pos)               # the Reset row keeps the menu's own hover wash
        if row != self._hover:
            self._set_hover(row)
        if hit == "enc" and self._submenu_open is None:
            for it, r in self._rows:
                if it.kind == "enc":
                    self._open_sub(it, r)
        elif hit != "enc" and self._submenu_open is not None and not self._submenu_open.contains_global(
                self.mapToGlobal(pos)):
            if hit is not None or row >= 0:
                self._submenu_open.close_menu()
                self._submenu_open = None
        e.accept()

    def leaveEvent(self, e) -> None:
        self._set_hot(None)
        super().leaveEvent(e)

    def mousePressEvent(self, e) -> None:
        hit = self._hit(e.position().toPoint())
        if hit and e.button() == Qt.MouseButton.LeftButton and (hit == "back" or (hit[-1] in "+-" and ":" not in hit)):
            self._pressed = hit
            self._tween("p:" + hit).go(1.0, theme.MOTION_BTN_PRESS_MS, motion.OUT)
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if self._pressed is not None:
            self._tween("p:" + self._pressed).go(0.0, theme.MOTION_BTN_PRESS_MS, motion.OUT)
            self._pressed = None
        if e.button() != Qt.MouseButton.LeftButton:
            e.accept()
            return
        hit = self._hit(e.position().toPoint())
        coarse = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        if hit in ("delay-", "delay+"):
            self.delay_step.emit(1 if hit.endswith("+") else -1, coarse)
        elif hit in ("scale-", "scale+"):
            self.scale_step.emit(1 if hit.endswith("+") else -1)
        elif hit == "v:delay":
            self.delay_reset.emit()
        elif hit == "v:scale":
            self.scale_reset.emit()
        elif hit == "reset":
            self.reset_all.emit()
        elif hit == "back":
            self.back.emit()
        elif hit == "enc":
            for it, r in self._rows:
                if it.kind == "enc" and self._submenu_open is None:
                    self._open_sub(it, r)
        e.accept()

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.ToolTip:
            hit = self._hit(e.pos())
            if hit and hit.startswith("v:"):
                QToolTip.showText(e.globalPos(), theme.ADJ_TIP_CLICK_RESET, self)
            elif hit == "back":
                QToolTip.showText(e.globalPos(), "Back to subtitles", self)
            else:
                QToolTip.hideText()
            return True
        return super().event(e)
