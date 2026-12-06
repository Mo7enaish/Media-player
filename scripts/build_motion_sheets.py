"""Contact sheets: design/motion/compare-<name>.png = reference row (prototype) over app row, matching times.
Scenarios without a prototype equivalent get an app-only sheet. Run after capture_motion[_ref].py."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from motion_regions import REGIONS  # noqa: E402

OUT = ROOT / "design" / "motion"
MAX_COLS = 6
MAX_W = 2300


def frames(d: Path) -> dict[int, Path]:
    return {int(p.stem.split("_")[1]): p for p in sorted(d.glob("frame_*.png"))}


def main() -> None:
    for name, (region, scale) in REGIONS.items():
        app = frames(OUT / name)
        if not app:
            continue
        ref = frames(OUT / f"{name}-ref")
        times = sorted(app)
        step = max(1, -(-len(times) // MAX_COLS))
        times = times[::step]
        x, y, w, h = region
        scale = min(scale, (MAX_W / MAX_COLS - 4) / w)
        cw, ch = int(w * scale), int(h * scale)
        rows = [("app", app)] + ([("ref", ref)] if ref else [])
        rows = rows[::-1]            # reference on top
        sheet = Image.new("RGB", (len(times) * (cw + 4) + 40, len(rows) * (ch + 18) + 4), (60, 60, 60))
        dr = ImageDraw.Draw(sheet)
        for ri, (label, fr) in enumerate(rows):
            dr.text((2, ri * (ch + 18) + 20), label, fill=(255, 255, 0))
            for ci, t in enumerate(times):
                p = fr.get(t)
                if p is None:
                    continue
                im = Image.open(p).convert("RGB")
                if label == "ref":
                    im = im.crop((x + 24, y + 24, x + 24 + w, y + 24 + h))
                im = im.resize((cw, ch), Image.LANCZOS) if scale != 1 else im
                ox = 40 + ci * (cw + 4)
                sheet.paste(im, (ox, ri * (ch + 18) + 16))
                dr.text((ox, ri * (ch + 18) + 2), f"{t} ms", fill=(255, 255, 255))
        sheet.save(OUT / f"compare-{name}.png")
        print("sheet", name, sheet.size)


if __name__ == "__main__":
    main()
