"""Compare header text bounding boxes: mockup render (y offset 24) vs capture."""
import sys
from pathlib import Path
from PySide6.QtGui import QImage
R = Path(__file__).resolve().parent.parent / "design"
def bbox(img, x0, x1, y0, y1, thr=60):
    xs, ys = [], []
    bg = img.pixel(x0, y0) & 0xffffff
    for y in range(y0, y1):
        for x in range(x0, x1):
            c = img.pixel(x, y) & 0xffffff
            if sum(abs(((c >> s) & 255) - ((bg >> s) & 255)) for s in (0, 8, 16)) > thr:
                xs.append(x); ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None
name = sys.argv[1] if len(sys.argv) > 1 else "player-overlay"
ref = QImage(str(R / "renders_sora" / f"{name}.png")).copy(0, 24, 1280, 800)
cap = QImage(str(R / "captures" / f"{name}.png"))
for label, box in (("logo", (20, 90, 8, 44)), ("File", (100, 135, 8, 44)), ("Playback", (150, 210, 8, 44)),
                   ("filename", (1050, 1260, 8, 44))):
    print(f"{label:9s} ref {bbox(ref, *box)}  cap {bbox(cap, *box)}")
