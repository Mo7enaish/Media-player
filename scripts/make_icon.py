"""Render the 7enaish Player app icon (accent "7" in Sora on a rounded dark square).

Usage:  .venv\Scripts\python scripts\make_icon.py
Writes hplayer/assets/icons/app/7enaish-<size>.png, 7enaish.ico and app.svg.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter,  # noqa: E402
                           QPainterPath)

from hplayer.ui.theme import ACCENT, BG  # noqa: E402

SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
OUT = ROOT / "hplayer" / "assets" / "icons" / "app"
RADIUS = 0.22
GLYPH_H = 0.62          # cap height of the 7, fraction of the icon height
WEIGHT = 700


def _font() -> QFont:
    fid = QFontDatabase.addApplicationFont(str(ROOT / "hplayer" / "assets" / "fonts" / "Sora[wght].ttf"))
    fam = QFontDatabase.applicationFontFamilies(fid)[0]
    f = QFont(fam)
    f.setWeight(QFont.Weight(WEIGHT))
    f.setVariableAxis(QFont.Tag("wght"), float(WEIGHT)) if hasattr(f, "setVariableAxis") else None
    return f


def glyph_path(size: float) -> QPainterPath:
    """Outline of the 7 scaled to GLYPH_H*size tall, centred in a size x size box."""
    f = _font()
    f.setPixelSize(1000)
    p = QPainterPath()
    p.addText(0, 0, f, "7")
    b = p.boundingRect()
    s = GLYPH_H * size / b.height()
    out = QPainterPath()
    out.setFillRule(Qt.FillRule.WindingFill)   # variable-font glyphs have overlapping contours
    out.addPath(p)
    from PySide6.QtGui import QTransform
    t = QTransform()
    t.translate(size / 2 - b.center().x() * s, size / 2 - b.center().y() * s)
    t.scale(s, s)
    return t.map(out)


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(BG)
    p.drawRoundedRect(QRectF(0, 0, size, size), RADIUS * size, RADIUS * size)
    p.setBrush(ACCENT)
    p.drawPath(glyph_path(size))
    p.end()
    return img


def svg_text() -> str:
    s = 256
    path = glyph_path(s)
    d = []
    for i in range(path.elementCount()):
        e = path.elementAt(i)
        if e.type == QPainterPath.ElementType.MoveToElement:
            d.append(f"M{e.x:.2f} {e.y:.2f}")
        elif e.type == QPainterPath.ElementType.LineToElement:
            d.append(f"L{e.x:.2f} {e.y:.2f}")
        elif e.type == QPainterPath.ElementType.CurveToElement:
            c1, c2 = e, path.elementAt(i + 1)
            c3 = path.elementAt(i + 2)
            d.append(f"C{c1.x:.2f} {c1.y:.2f} {c2.x:.2f} {c2.y:.2f} {c3.x:.2f} {c3.y:.2f}")
    d.append("Z")
    r = RADIUS * s
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {s} {s}" width="{s}" height="{s}">'
            f'<rect width="{s}" height="{s}" rx="{r:.1f}" fill="{BG.name().upper()}"/>'
            f'<path fill="{ACCENT.name().upper()}" fill-rule="nonzero" d="{" ".join(d)}"/></svg>\n')


def main() -> None:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    OUT.mkdir(parents=True, exist_ok=True)
    for sz in SIZES:
        render(sz).save(str(OUT / f"7enaish-{sz}.png"))
    (OUT / "app.svg").write_text(svg_text(), encoding="utf-8")
    from PIL import Image
    ico_sizes = (16, 24, 32, 48, 64, 128, 256)
    imgs = [Image.open(OUT / f"7enaish-{s}.png").convert("RGBA") for s in ico_sizes]
    imgs[-1].save(OUT / "7enaish.ico", format="ICO", sizes=[(s, s) for s in ico_sizes], append_images=imgs[:-1])
    print("wrote", OUT)


if __name__ == "__main__":
    main()
