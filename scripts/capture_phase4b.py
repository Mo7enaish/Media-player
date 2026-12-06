"""Capture the 5 Phase 4b states at 1280x800 into design/captures/ and build side-by-side compare images.

States: start-screen, resume-prompt, header-menu (File + Recent files), error-toast (after notvideo.mkv),
file-not-found.  Run: .venv\\Scripts\\python scripts\\capture_phase4b.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "design" / "captures"
OUT.mkdir(parents=True, exist_ok=True)

os.environ.setdefault("HPLAYER_THUMBS", "off")   # the mockup comparison wants plain boxes; see capture_thumbs.py
import main as app_main  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hplayer.core.store import ResumeEntry  # noqa: E402
from hplayer.core.types import FileKey  # noqa: E402
from hplayer.ui.menus import SHADOW_MARGIN  # noqa: E402

MEDIA = ROOT / "test_media"


def ts(y, m, d, h=12):
    return datetime(y, m, d, h).timestamp()


NOW = ts(2026, 12, 4, 18)
# name, duration s, progress, last watched, finished, exists
CARDS = [("The Long Road — S01E03.mkv", 6512, 0.39, ts(2026, 12, 4, 9)),
         ("Night Market.mp4", 6933, 0.55, ts(2026, 12, 3, 20)),
         ("Deep Water — Lecture 4.mkv", 6000, 0.82, ts(2026, 12, 1)),
         ("City of Glass.mkv", 6205, 0.12, ts(2026, 11, 28))]
ROWS = [("Sunrise Run.mp4", True, True, ts(2026, 11, 25)),
        ("Deep Water — Lecture 3.mkv", True, True, ts(2026, 11, 24)),
        ("Old Harbor.mkv", False, False, ts(2026, 11, 20))]


def pump(secs):
    app = QApplication.instance()
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def put(store, folder, name, position, duration, finished, exists, last, real_media=None):
    p = Path(folder) / name
    if exists:
        if real_media and not p.exists():
            shutil.copy(real_media, p)
        elif not p.exists():
            p.write_bytes(b"x" * 1000)
        st = p.stat()
        key = FileKey(str(p), st.st_size, st.st_mtime)
    else:
        key = FileKey(str(p), 1000, 1.0)
    store.put(ResumeEntry(key, position, duration, finished, None, None, False, last))
    return key


def seed_start(store, folder):
    for n, dur, f, last in CARDS:
        put(store, folder, n, dur * f, dur, False, True, last)
    for n, ex, fin, last in ROWS:
        put(store, folder, n, 0.0, 3600.0, fin, ex, last)


def new_win(tmp):
    win, ctrl, eng, store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"))
    win.resize(1280, 800)
    win.show()
    pump(0.5)
    win.start_widget._now_fn = lambda: NOW
    return win, ctrl, eng, store


def finish(win, store):
    win.close()
    pump(0.3)
    store.close()


def move(widget, pos):
    gp = QPointF(widget.mapToGlobal(pos))
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), gp, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


def save(win, name):
    win.grab().save(str(OUT / f"{name}.png"))


def session_start_states():
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = new_win(tmp)
    seed_start(store, tmp)
    win.start_widget.refresh()
    pump(0.3)
    save(win, "start-screen")
    # file-not-found: click the Old Harbor row
    s = win.start_widget
    row = next(r for r in s.geo().rows if not r.exists)
    QTest.mouseClick(s, Qt.MouseButton.LeftButton, pos=row.rect.center().toPoint())
    pump(0.3)
    save(win, "file-not-found")
    win.modal().close_card()
    pump(0.1)
    # error toast after notvideo.mkv
    ctrl.open(str(MEDIA / "notvideo.mkv"))
    deadline = time.time() + 30
    while not s.toast.is_showing() and time.time() < deadline:
        pump(0.05)
    pump(0.3)
    save(win, "error-toast")
    finish(win, store)


def session_player_states():
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = new_win(tmp)
    media = MEDIA / "hevc8.mkv"
    # resume prompt: file with a saved position
    name = CARDS[0][0]
    key = put(store, tmp, name, 0.0, 0.0, False, True, NOW - 3600, real_media=media)
    dur = 6512.0
    pos = dur * 0.39
    # real file is short: save a position inside it so the prompt shows
    store.put(ResumeEntry(key, 10.0, 15.0, False, None, None, False, NOW))
    ctrl.open(key.path)
    deadline = time.time() + 20
    while win.modal() is None and time.time() < deadline:
        pump(0.05)
    pump(0.6)
    save(win, "resume-prompt")
    win.modal().close_card()           # = Start over
    ctrl.resume_answer(True)
    pump(0.3)
    finish(win, store)
    del dur, pos

    # header menu: playing file, File menu with the Recent files submenu
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = new_win(tmp)
    for n, d, f, last in CARDS[1:][::-1]:
        put(store, tmp, n, 0.0, d, False, True, last)
    key = put(store, tmp, name, 0.0, 0.0, False, True, NOW - 100, real_media=media)
    ctrl.open(key.path)
    pump(1.5)
    ctrl.set_volume(70)
    ctrl.seek_to((eng.mpv.duration or 15) * 0.39)
    pump(0.4)
    win._on_header_menu_requested("File")
    pump(0.1)
    m = win._header_menus["File"]
    r = m.row_rect(1)
    move(m, QPoint(r.center().x() + SHADOW_MARGIN, r.center().y() + SHADOW_MARGIN))
    pump(0.3)
    save(win, "header-menu")
    win.close_menus()
    finish(win, store)


def compare() -> None:
    from PySide6.QtGui import QImage, QPainter
    for name in ("start-screen", "resume-prompt", "header-menu", "error-toast", "file-not-found"):
        ref = QImage(str(ROOT / "design" / "renders_sora" / f"{name}.png")).copy(0, 24, 1280, 800)
        cap = QImage(str(OUT / f"{name}.png"))
        out = QImage(2560 + 10, 800, QImage.Format.Format_RGB32)
        out.fill(0xFF808080)
        p = QPainter(out)
        p.drawImage(0, 0, ref)
        p.drawImage(1290, 0, cap)
        p.end()
        out.save(str(OUT / f"compare-{name}.png"))


def main() -> None:
    app_main.make_app()
    session_start_states()
    session_player_states()
    compare()
    print("done")


if __name__ == "__main__":
    main()
