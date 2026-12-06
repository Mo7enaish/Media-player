"""Bundled fonts: Sora (400/500/600/700) and Noto Naskh Arabic."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

from hplayer.paths import assets_dir
from hplayer.ui import theme

FONTS_DIR = assets_dir() / "fonts"
_loaded = False
_WEIGHTS = {400: QFont.Weight.Normal, 500: QFont.Weight.Medium, 600: QFont.Weight.DemiBold,
            700: QFont.Weight.Bold}


def load_fonts() -> None:
    """Register the bundled fonts with Qt. Call once, after QApplication exists."""
    global _loaded
    if _loaded:
        return
    for f in sorted(FONTS_DIR.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(f))
    _loaded = True


def font(px: float, weight: int = 400, tabular: bool = False, family: str | None = None,
         spacing: float = 0.0) -> QFont:
    f = QFont(family or theme.FONT_FAMILY)
    f.setPixelSize(int(round(px)))
    f.setWeight(_WEIGHTS.get(weight, QFont.Weight.Normal))
    try:
        # Variable fonts: Qt only exposes the named instances (no Medium 500 for Sora), so set the axis.
        f.setVariableAxis(QFont.Tag("wght"), float(weight))
    except Exception:
        pass
    f.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    if tabular:
        try:
            f.setFeature(QFont.Tag("tnum"), 1)
        except Exception:  # older Qt: tabular digits unavailable
            pass
    if spacing:
        f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return f
