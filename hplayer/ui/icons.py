"""SVG icons from assets/icons (copied from the mockups), drawn in any colour."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from hplayer.paths import assets_dir

ICON_DIR = assets_dir() / "icons"
_cache: dict[tuple[str, str], QSvgRenderer] = {}


def _renderer(name: str, color: QColor) -> QSvgRenderer:
    key = (name, color.name())
    r = _cache.get(key)
    if r is None:
        svg = (ICON_DIR / f"{name}.svg").read_text(encoding="utf-8").replace("currentColor", color.name())
        r = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        _cache[key] = r
    return r


def paint_icon(p: QPainter, name: str, rect: QRectF, color: QColor) -> None:
    """Draw icon `name` scaled into `rect` (24x24 viewBox) in `color` (alpha respected)."""
    p.save()
    p.setOpacity(p.opacity() * color.alphaF())
    _renderer(name, color).render(p, QRectF(rect))
    p.restore()


def pixmap(name: str, size: int, color: QColor, dpr: float = 1.0) -> QPixmap:
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint_icon(p, name, QRectF(0, 0, size, size), color)
    p.end()
    return pm
