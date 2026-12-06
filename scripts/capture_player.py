"""Capture the 3 player-screen states at 1280x800 into design/captures/ (Phase 4a verification).

Run: .venv\Scripts\python scripts\capture_player.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "design" / "captures"
OUT.mkdir(parents=True, exist_ok=True)

import main as app_main  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def send_move(widget, pos):
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    gp = QPointF(widget.mapToGlobal(pos))
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), gp, Qt.MouseButton.NoButton,
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


def session(app, media: str, name_prefix: str, states: list[str]) -> None:
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"))
    win.resize(1280, 800)
    win.show()
    pump(app, 0.5)
    ctrl.open(str(ROOT / "test_media" / media))
    pump(app, 1.5)
    ctrl.set_volume(70)
    dur = eng.mpv.duration or 20
    ctrl.seek_to(dur * 0.30)
    pump(app, 0.3)
    if "overlay" in states:
        ctrl.set_speed(1.5)
        eng.show_osd("+5 s", 20000)
        eng.set_sub_track(1) if ctrl._subs else None
        ctrl.seek_to(dur * 0.39)
        pump(app, 0.15)
        win.grab().save(str(OUT / f"{name_prefix}player-overlay.png"))
    if "speed" in states:
        ctrl.seek_to(dur * 0.39)
        pump(app, 0.25)
        # hover the timeline at ~62 %, open the speed menu
        tl = win.overlay.timeline
        pos = QPoint(int(16 + (tl.width() - 32) * 0.62), 8)
        send_move(tl, pos)
        pump(app, 0.2)
        win.open_overlay_menu("settings")
        pump(app, 0.2)
        win.grab().save(str(OUT / f"{name_prefix}player-speed-menu.png"))
        win.close_menus()
    if "subs" in states:
        ara = next((t.id for t in ctrl._subs if t.lang == "ara"), None)
        ctrl.select_sub(ara)
        eng.show_osd("Subtitles: Arabic", 20000)
        pump(app, 0.5)
        win.open_overlay_menu("cc")
        pump(app, 0.8)
        win.grab().save(str(OUT / f"{name_prefix}subtitle-menu.png"))
    win.close()
    pump(app, 0.3)
    store.close()


def compare() -> None:
    """Side by side: mockup render (800 px window area: y 24..824) | capture."""
    from PySide6.QtGui import QImage, QPainter
    for name in ("player-overlay", "player-speed-menu", "subtitle-menu"):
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
    app = app_main.make_app()
    session(app, "hevc8.mkv", "", ["overlay", "speed"])
    session(app, "multi.mkv", "", ["subs"])
    compare()
    print("done")


if __name__ == "__main__":
    main()
