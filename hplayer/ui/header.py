"""Header bar (UI spec 3 / plan): logo, File / Playback / Settings pills, file name on the right.

The dropdown CONTENTS are Phase 4b. This widget only reports clicks:
    menu_requested(name)   name in ("File", "Playback", "Settings")
and offers button_rect(name) (in this widget's coordinates) and set_active(name | None).
"""
from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QWidget

from hplayer.ui import motion, theme
from hplayer.ui.fonts import font

NAV_NAMES = ("File", "Playback", "Settings")


class HeaderBar(QWidget):
    menu_requested = Signal(str)
    logo_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(theme.HEADER_H)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._active: str | None = None
        self._file_name = ""
        self._press: str | None = None
        self._f_logo = font(theme.LOGO_PX, 600)
        self._f_logo2 = font(theme.LOGO_PX, 400)         # " Player" part of the logo
        self._f_nav = font(theme.NAV_PX, 400)
        self.setMouseTracking(True)
        self._bg = QColor(255, 255, 255)
        self._fx = {n: motion.ButtonFx(self._repaint(n)) for n in (*NAV_NAMES, "logo")}
        self._hover_name: str | None = None

    def set_file_name(self, name: str) -> None:
        self._file_name = name
        self.update()

    def file_name(self) -> str:
        return self._file_name

    def set_active(self, name: str | None) -> None:
        self._active = name
        for n in NAV_NAMES:
            self._fx[n].set_active(n == name)
        self.update()

    def _repaint(self, name: str):
        def cb() -> None:
            self.update(self._rect_of(name).adjusted(-3, -3, 3, 3))
        return cb

    def logo_rect(self) -> QRect:
        """Clickable area of the logo: it acts as a button (hover like the nav pills)."""
        return QRect(theme.HEADER_PAD_X - 8, (self.height() - theme.NAV_H) // 2,
                     self._logo_width() + 16, theme.NAV_H)

    def _rect_of(self, name: str) -> QRect:
        return self.logo_rect() if name == "logo" else self.button_rect(name)

    # ---- geometry ----
    def _logo_w1(self) -> int:
        """Width of "7enaish " (Sora 600, with the trailing space)."""
        return QFontMetrics(self._f_logo).horizontalAdvance("7enaish ")

    def _logo_width(self) -> int:
        """Whole logo: "7enaish " (600) + "Player" (400, muted). The clickable area covers both parts."""
        return self._logo_w1() + QFontMetrics(self._f_logo2).horizontalAdvance("Player")

    def button_rect(self, name: str) -> QRect:
        fm = QFontMetrics(self._f_nav)
        x = theme.HEADER_PAD_X + self._logo_width() + theme.HEADER_GAP
        y = (self.height() - theme.NAV_H) // 2
        for n in NAV_NAMES:
            w = fm.horizontalAdvance(n) + 2 * theme.NAV_PAD_X
            if n == name:
                return QRect(x, y, w, theme.NAV_H)
            x += w + theme.NAV_GAP
        raise KeyError(name)

    def _hit(self, pos) -> str | None:
        if self.logo_rect().contains(pos):
            return "logo"
        for n in NAV_NAMES:
            if self.button_rect(n).contains(pos):
                return n
        return None

    # ---- paint ----
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.fillRect(self.rect(), theme.BG)
        h = self.height()
        ty = 1      # Qt's vertical centring puts Sora ~1 px higher than the browser's line box
        # logo: "7" accent + "enaish" text (Sora 600), " Player" muted (Sora 400) (a button: hover bg + press scale behind it)
        p.save()
        lfx = self._fx["logo"]
        lr = self.logo_rect()
        self._apply_fx(p, lfx, lr, theme.RADIUS_BUTTON, None)
        p.setFont(self._f_logo)
        fm = QFontMetrics(self._f_logo)
        x = theme.HEADER_PAD_X
        w7 = fm.horizontalAdvance("7")
        p.setPen(theme.ACCENT)
        p.drawText(QRect(x, ty, w7 + 2, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "7")
        w1 = self._logo_w1()
        p.setPen(theme.TEXT)
        p.drawText(QRect(x + w7, ty, w1 - w7 + 2, h),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "enaish")
        p.setFont(self._f_logo2)
        p.setPen(theme.MUTED)
        p.drawText(QRect(x + w1, ty, self._logo_width() - w1 + 2, h),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "Player")
        p.restore()
        # nav pills: hover 100 ms, active (menu open) surface-2, press scale
        p.setFont(self._f_nav)
        for n in NAV_NAMES:
            r = self.button_rect(n)
            fx = self._fx[n]
            active = n == self._active
            p.save()
            self._apply_fx(p, fx, r, theme.NAV_RADIUS, theme.SURFACE_2)
            p.setPen(theme.TEXT if active else theme.MUTED)
            p.drawText(r.translated(0, ty), Qt.AlignmentFlag.AlignCenter, n)
            p.restore()
        # file name on the right
        if self._file_name:
            fm2 = QFontMetrics(self._f_nav)
            left = self.button_rect("Settings").right() + theme.HEADER_GAP
            avail = self.width() - theme.HEADER_PAD_X - left
            txt = fm2.elidedText(self._file_name, Qt.TextElideMode.ElideMiddle, max(0, avail))
            p.setPen(theme.MUTED)
            p.drawText(QRect(left, ty, avail, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, txt)

    def _apply_fx(self, p: QPainter, fx: "motion.ButtonFx", r: QRect, radius: int, active_col) -> None:
        """Press scale (about the button centre) and the hover / active background of one button."""
        sc = fx.scale()
        if sc != 1.0:
            cx, cy = r.x() + r.width() / 2, r.y() + r.height() / 2
            p.translate(cx, cy)
            p.scale(sc, sc)
            p.translate(-cx, -cy)
        p.setPen(Qt.PenStyle.NoPen)
        if fx.hover.value > 0.004:
            self._bg.setAlpha(int(theme.MOTION_BTN_HOVER_ALPHA * fx.hover.value * 255 + 0.5))
            p.setBrush(self._bg)
            p.drawRoundedRect(QRectF(r), radius, radius)
        if active_col is not None and fx.act.value > 0.004:
            c = QColor(active_col)
            c.setAlphaF(fx.act.value)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(r), radius, radius)

    def mouseMoveEvent(self, e) -> None:
        name = self._hit(e.position().toPoint())
        if name != self._hover_name:
            self._hover_name = name
            for n, fx in self._fx.items():
                fx.set_hover(n == name)
            self.setCursor(Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)
        e.accept()

    def leaveEvent(self, e) -> None:
        if self._hover_name is not None:
            self._hover_name = None
            for fx in self._fx.values():
                fx.set_hover(False)
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, e) -> None:
        self._press = self._hit(e.position().toPoint()) if e.button() == Qt.MouseButton.LeftButton else None
        if self._press:
            self._fx[self._press].set_press(True)

    def mouseReleaseEvent(self, e) -> None:
        if self._press:
            self._fx[self._press].set_press(False)
            if self._hit(e.position().toPoint()) == self._press:
                if self._press == "logo":
                    self.logo_clicked.emit()
                else:
                    self.menu_requested.emit(self._press)
        self._press = None
