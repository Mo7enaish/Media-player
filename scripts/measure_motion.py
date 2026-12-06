"""Measure real frame times of animations with the REAL engine + GL video playing hevc8.mkv.

For every animation: driver tick intervals (the animation clock) and QOpenGLWidget.frameSwapped intervals (frames
actually composited to the window) over the animation's duration. A frame > 25 ms counts as dropped (60 Hz).
Run: .venv\Scripts\python scripts\measure_motion.py
"""
from __future__ import annotations

import os
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
MEDIA = ROOT / "test_media"

import main as app_main  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hplayer.ui import motion  # noqa: E402


def pump(app, secs):
    end = time.perf_counter() + secs
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.002)


def move(widget, pos):
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(widget.mapToGlobal(pos)),
                     Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


def main() -> None:
    app = app_main.make_app()
    tmp = tempfile.mkdtemp()
    folder = Path(tmp) / "folder"
    folder.mkdir()
    for i in range(1, 4):
        shutil.copy(MEDIA / "hevc8.mkv", folder / f"0{i} lecture.mkv")
    win, ctrl, eng, store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"))
    win.resize(1280, 800)
    win.show()
    pump(app, 0.5)
    ctrl.open_folder(str(folder))
    pump(app, 2.0)
    win._timer_ui.stop()
    win.vis.set_paused(False)
    c = win.overlay.controls
    swaps: list[float] = []
    win.surface.frameSwapped.connect(lambda: swaps.append(time.perf_counter() * 1000))
    d = motion.driver()
    print("playing:", win._latest.state if win._latest else None, " display refresh:",
          win.screen().refreshRate(), "Hz")
    rows = []

    def run(name, action, ms):
        swaps.clear()
        d.frame_log = []
        t0 = time.perf_counter() * 1000
        action()
        pump(app, ms / 1000 + 0.15)
        # only the animation window (the padding after it is plain 25 fps video)
        inside = [x for x in swaps if x <= t0 + ms + 20]
        ticks = [t for t in (d.frame_log or [])][: max(1, int(ms / 16) + 2)]
        d.frame_log = None
        iv = [b - a for a, b in zip(inside, inside[1:])]
        rows.append((name, ms, ticks, iv))
        pump(app, 0.3)

    run("overlay hide 250", lambda: win.vis._set(False, False), 250)
    run("overlay show 150", lambda: win.vis._set(True, True), 150)
    run("speed menu open 160", lambda: win.open_overlay_menu("settings"), 160)
    run("speed menu close 100", win.close_menus, 100)
    run("header File menu open 160", lambda: win._on_header_menu_requested("File"), 160)
    win.close_menus(); pump(app, 0.3)
    run("playlist panel open 240", win.panel.open_panel, 240)
    run("playlist panel close 160", win.panel.close_panel, 160)
    run("play/pause morph 140", lambda: c.set_playing(False), 140)
    c.set_playing(True); pump(app, 0.3)
    run("speed badge spring 200", lambda: c.set_speed(1.5), 200)
    run("volume slider open 160", lambda: move(c, c.button_rects()["volume"].center()), 160)
    run("+30 bubble in 180", lambda: win.bubbles.flash(30, "+30 s"), 180)
    run("player->start fade 200 (stop)", ctrl.stop, 200)
    run("start->player fade 200 (open)", lambda: ctrl.open_folder(str(folder)), 300)
    print(f"{'animation':34s} {'ticks n':>7s} {'tick avg':>8s} {'tick max':>8s} | {'swaps n':>7s} {'swap avg':>8s} "
          f"{'swap max':>8s} {'>25ms':>5s}")
    for name, ms, ticks, iv in rows:
        ta = statistics.mean(ticks) if ticks else 0
        sa = statistics.mean(iv) if iv else 0
        print(f"{name:34s} {len(ticks):7d} {ta:8.1f} {max(ticks, default=0):8.1f} | {len(iv):7d} {sa:8.1f} "
              f"{max(iv, default=0):8.1f} {sum(1 for x in iv if x > 25):5d}")
    win.close()
    pump(app, 0.3)
    store.close()


if __name__ == "__main__":
    main()
