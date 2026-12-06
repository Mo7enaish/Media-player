"""AboutDialog (UI spec 1): the resume-prompt card style, 360 px wide, with the 28 px logo, the version,
"Made by Henaish" and one OK button. Enter, Esc, a click on OK all close it (ModalCard key handling).
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QFontMetrics, QPainter
from PySide6.QtWidgets import QWidget

from hplayer import __version__
from hplayer.ui import theme
from hplayer.ui.fonts import font
from hplayer.ui.modal_card import AL, ModalCard

PUBLISHER = "Henaish"


class AboutDialog(ModalCard):
    card_w = theme.ABOUT_W

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent, "7enaish Player", secondary_label="", primary_label="OK", primary_hint="")
        self.version_text = f"Version {__version__}"
        self.made_by_text = f"Made by {PUBLISHER}"
        self._f_logo = font(theme.ABOUT_LOGO_PX, 600)
        self._f_logo2 = font(theme.ABOUT_LOGO_PX, 400)

    def card_height(self) -> float:
        fs = QFontMetrics(self._f_sub).height()
        return (theme.DIALOG_PAD_TOP + QFontMetrics(self._f_logo).height() + theme.DIALOG_TEXT_GAP + fs
                + theme.DIALOG_TEXT_GAP + fs + theme.DIALOG_GAP + theme.DIALOG_BTN_H + theme.DIALOG_PAD_BOTTOM)

    def button_rects(self) -> dict[str, QRectF]:
        c = self.card_rect()
        w = 2 * theme.DIALOG_BTN_PRIMARY_PAD_X + QFontMetrics(self._f_btn_pri).horizontalAdvance(self.primary_label)
        return {"primary": QRectF(c.right() - theme.DIALOG_PAD_X - w,
                                  c.bottom() - theme.DIALOG_PAD_BOTTOM - theme.DIALOG_BTN_H, w, theme.DIALOG_BTN_H)}

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        c = self._paint_frame(p)
        if c is None:
            return
        x, y = c.x() + theme.DIALOG_PAD_X, c.y() + theme.DIALOG_PAD_TOP
        fm = QFontMetrics(self._f_logo)
        lh = fm.height()
        w7, w1 = fm.horizontalAdvance("7"), fm.horizontalAdvance("7enaish ")
        left = int(AL.AlignVCenter | AL.AlignLeft)
        p.setFont(self._f_logo)
        p.setPen(theme.ACCENT)
        p.drawText(QRectF(x, y, w7 + 2, lh), left, "7")
        p.setPen(theme.TEXT)
        p.drawText(QRectF(x + w7, y, w1 - w7 + 2, lh), left, "enaish")
        p.setFont(self._f_logo2)
        p.setPen(theme.MUTED)
        p.drawText(QRectF(x + w1, y, self._inner_w() - w1, lh), left, "Player")
        y += lh + theme.DIALOG_TEXT_GAP
        fs = QFontMetrics(self._f_sub).height()
        p.setFont(self._f_sub)
        p.setPen(theme.MUTED)
        p.drawText(QRectF(x, y, self._inner_w(), fs), left, self.version_text)
        y += fs + theme.DIALOG_TEXT_GAP
        p.setPen(theme.TEXT)
        p.drawText(QRectF(x, y, self._inner_w(), fs), left, self.made_by_text)
        self._paint_button(p, self.button_rects()["primary"], self.primary_label, "", self._f_btn_pri, theme.ACCENT,
                           theme.ON_ACCENT, theme.ON_ACCENT, 1.0, theme.DIALOG_BTN_PRIMARY_PAD_X)
