"""7-card carousel, page 1 and page 2 -> design/captures/start-screen-carousel-p{1,2}.png.

Uses a TEMPORARY store DB and a TEMPORARY thumbs dir (the user's %APPDATA%\7enaish data is never touched).
Cards: test_media clips with resume positions, plus the folder card of D:\Henaish\ML\Videos\06 Neural Network
for Regression when it exists (next up = the first unfinished file).  Run: .venv\Scripts\python scripts\capture_thumbs.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["HPLAYER_THUMBS"] = "on"
OUT = ROOT / "design" / "captures"
OUT.mkdir(parents=True, exist_ok=True)
FOLDER = Path(r"D:\Henaish\ML\Videos\06 Neural Network for Regression")
MEDIA = ROOT / "test_media"

import main as app_main  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hplayer.core.store import PlaylistEntry, ResumeEntry  # noqa: E402
from hplayer.core.types import FileKey  # noqa: E402


def pump(secs):
    end = time.time() + secs
    while time.time() < end:
        QApplication.instance().processEvents()
        time.sleep(0.01)


def put(store, path: Path, pos, dur, finished, last):
    st = path.stat()
    store.put(ResumeEntry(FileKey(str(path), st.st_size, st.st_mtime), pos, dur, finished, None, None, False, last))


def main() -> None:
    app_main.make_app()
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"),
                                           thumbs_dir_override=os.path.join(tmp, "thumbs"))
    now = time.time()
    clips = ["h264.mp4", "hevc8.mkv", "hevc4k10_longgop.mkv", "h264.mp4", "hevc8.mkv", "hevc4k10_longgop.mkv", "h264.mp4"]
    for i, name in enumerate(clips):          # 7 in-progress cards: copies so each has its own key
        src = MEDIA / name
        dst = Path(tmp) / f"clip{i + 1} {src.stem}{src.suffix}"
        dst.write_bytes(src.read_bytes())
        put(store, dst, 2.0 + i * 0.5, 10.0, False, now - 3600 * (i + 1))
    win.resize(1280, 800)
    win.show()
    pump(0.3)
    win.start_widget.refresh()
    deadline = time.time() + 60
    svc = win.thumbs
    while time.time() < deadline:
        pump(0.1)
        cards = win.start_widget.geo().cards
        if cards and all(c.req is None or svc.thumbnail(c.req) is not None or svc.failed(c.req) for c in cards):
            break
    pump(0.6)
    sw = win.start_widget
    win.grab().save(str(OUT / "start-screen-carousel-p1.png"))
    sw.scroll_page(1)
    pump(0.5)
    deadline = time.time() + 60
    while time.time() < deadline:
        pump(0.1)
        if all(c.req is None or svc.thumbnail(c.req) is not None or svc.failed(c.req) for c in sw.geo().cards):
            break
    pump(0.6)
    win.grab().save(str(OUT / "start-screen-carousel-p2.png"))
    print("cards:", [(os.path.basename(c.req.path) if c.req else None) for c in win.start_widget.geo().cards],
          "generated:", svc.generated, "thumbs dir:", os.path.join(tmp, "thumbs"))
    win.close()
    pump(0.3)
    store.close()


if __name__ == "__main__":
    main()
