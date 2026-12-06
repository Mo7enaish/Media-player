"""Soft drop shadow ("0 dy blur rgba(0,0,0,alpha)") as stacked rounded rects (same look as the menus)."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter


def paint_shadow(p: QPainter, box: QRectF, radius: float, dy: float, blur: float, alpha: float) -> None:
    sigma = blur / 2.0
    steps = 24
    base = QRectF(box).translated(0, dy)
    p.save()
    p.setPen(Qt.PenStyle.NoPen)
    for i in range(steps):
        t = i / (steps - 1)
        e = sigma * (1 - 2 * t)
        c = QColor(0, 0, 0)
        c.setAlphaF(min(1.0, alpha / steps * 1.35))
        p.setBrush(c)
        r = base.adjusted(-e, -e, e, e)
        rad = max(0.0, radius + e)
        p.drawRoundedRect(r, rad, rad)
    p.restore()
