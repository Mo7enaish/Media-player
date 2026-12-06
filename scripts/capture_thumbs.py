"""Start screen with real video thumbnails -> design/captures/start-screen-thumbs.png.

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
    put(store, MEDIA / "h264.mp4", 5.0, 10.0, False, now - 3600 * 30)
    put(store, MEDIA / "hevc8.mkv", 6.0, 15.0, False, now - 3600 * 5)
    put(store, MEDIA / "hevc4k10_longgop.mkv", 3.0, 20.0, False, now - 3600 * 50)
    if FOLDER.is_dir():
        vids = sorted(FOLDER.glob("*.mp4"))
        for v in vids[:2]:
            put(store, v, 0.0, 600.0, True, now - 7200)
        put(store, vids[2], 600.0, 1500.0, False, now - 60)
        store.put_playlist(PlaylistEntry(str(FOLDER), str(vids[2]), now - 60, len(vids), 2))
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
    win.grab().save(str(OUT / "start-screen-thumbs.png"))
    print("cards:", [(os.path.basename(c.req.path) if c.req else None) for c in win.start_widget.geo().cards],
          "generated:", svc.generated, "thumbs dir:", os.path.join(tmp, "thumbs"))
    win.close()
    pump(0.3)
    store.close()


if __name__ == "__main__":
    main()
