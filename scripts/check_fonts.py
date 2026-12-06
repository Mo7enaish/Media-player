"""Report whether Sora variable weights are really applied by Qt (Phase 5 check)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import main as app_main
from PySide6.QtGui import QFontDatabase, QFontInfo, QFontMetricsF, QFont
from hplayer.ui.fonts import font

app = app_main.make_app()
fams = QFontDatabase.families()
print("Sora in families:", "Sora" in fams, "| Noto Naskh Arabic:", "Noto Naskh Arabic" in fams)
print("styles:", QFontDatabase.styles("Sora"))
for w in (400, 500, 600, 700):
    f = font(13, w)
    fi = QFontInfo(f)
    fm = QFontMetricsF(f)
    print(w, "resolved family:", fi.family(), "weight:", fi.weight(), "width('Continue watching'):",
          round(fm.horizontalAdvance("Continue watching"), 2), "asc/desc", fm.ascent(), fm.descent())
print("--- variable axis")
for w in (400, 500, 600):
    f = font(13, w)
    f.setVariableAxis(QFont.Tag("wght"), float(w))
    fm = QFontMetricsF(f)
    print(w, round(fm.horizontalAdvance("Continue watching"), 2), QFontInfo(f).weight())
