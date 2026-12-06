"""Record motion frame sequences of the REAL app (real mpv + GL playing) into design/motion/<name>/frame_XXX.png.

Time is a ManualClock: each frame advances the animation clock by 16 ms, then widget.grab() runs, so the
sequence is exactly what the animation looks like at t = 0, 16, 32 ... ms.

Run: .venv\\Scripts\\python scripts\\capture_motion.py [scenario ...]
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
OUT = ROOT / "design" / "motion"
MEDIA = ROOT / "test_media"

import main as app_main  # noqa: E402
from motion_regions import REGIONS  # noqa: E402
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hplayer.ui import motion  # noqa: E402


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def move(widget, pos):
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(widget.mapToGlobal(pos)),
                     Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


class Rig:
    def __init__(self, app):
        self.app = app
        tmp = tempfile.mkdtemp()
        self.win, self.ctrl, self.eng, self.store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"))
        self.win.resize(1280, 800)
        self.win.show()
        pump(app, 0.5)
        self.clk = motion.ManualClock()
        self.ctrl.open_folder(str(MEDIA / "playlist_demo"))
        pump(app, 1.5)
        self.ctrl.set_volume(70)
        self.ctrl.toggle_pause() if not self.win._paused_flag else None
        pump(app, 0.4)
        self.win._timer_ui.stop()            # no real-time auto hide while we step the animation clock
        self.win.vis.set_paused(True)
        self.settle()

    def settle(self, ms=600):
        self.clk.advance(ms)
        self.app.processEvents()

    def record(self, name, steps, action, scale_dir=None):
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        for f in d.glob("frame_*.png"):
            f.unlink()
        region = REGIONS[name][0]
        action()
        for i in range(steps + 1):
            self.app.processEvents()
            img = self.win.grab().toImage().copy(QRect(*region))
            img.save(str(d / f"frame_{i * 16:03d}.png"))
            self.clk.advance(16)
        self.settle()

    def video_move(self, pos):
        move(self.win.surface, pos)


def main() -> None:
    app = app_main.make_app()
    r = Rig(app)
    w, ctrl = r.win, r.ctrl
    c = w.overlay.controls
    names = sys.argv[1:]

    def want(n):
        return not names or n in names

    def settings_open():
        w.open_overlay_menu("settings")

    if want("menu-open"):
        r.record("menu-open", 12, settings_open)
    if want("gear"):
        w.close_menus(); r.settle()
        r.record("gear", 16, settings_open)
    if want("menu-close"):
        r.record("menu-close", 8, w.close_menus)
    if want("panel-open"):
        r.record("panel-open", 16, w.panel.open_panel)
    if want("panel-close"):
        r.record("panel-close", 12, w.panel.close_panel)
    if want("overlay-hide"):
        r.record("overlay-hide", 17, lambda: w.vis._set(False, False))
    if want("overlay-show"):
        r.record("overlay-show", 11, lambda: w.vis._set(True, True))
    if want("playpause"):
        c.set_playing(True); r.settle()
        r.record("playpause", 10, lambda: c.set_playing(False))
        c.set_playing(False); r.settle()
    if want("badge-in"):
        r.record("badge-in", 14, lambda: c.set_speed(1.5))
    if want("badge-out"):
        r.record("badge-out", 9, lambda: c.set_speed(1.0))
    if want("volume-open"):
        r.record("volume-open", 11, lambda: move(c, c.button_rects()["volume"].center()))
    if want("volume-close"):
        r.record("volume-close", 11, lambda: c.leaveEvent(None))
    if want("bubble-in"):
        r.record("bubble-in", 12, lambda: w.bubbles.flash(30, "+30 s"))
    if want("bubble-out"):
        r.record("bubble-out", 12, w.bubbles.fwd.fade_out)
    if want("timeline-hover"):
        tl = w.overlay.timeline
        r.record("timeline-hover", 8, lambda: move(tl, QPoint(int(tl.width() * 0.62), 8)))
        tl.leaveEvent(None); r.settle()
    if want("file-menu"):
        r.record("file-menu", 12, lambda: w._on_header_menu_requested("File"))
    if want("recent-submenu"):
        m = w._header_menus["File"]
        from hplayer.ui.menus import SHADOW_MARGIN
        rr = m.row_rect(2)           # Recent files
        r.record("recent-submenu", 10, lambda: move(m, QPoint(SHADOW_MARGIN + 40, SHADOW_MARGIN + rr.center().y())))
        w.close_menus(); r.settle()
    if want("dialog"):
        ctrl.resume_prompt.emit(1200.0, 2400.0, "ML Course lecture 33")
        r.record("dialog", 14, lambda: None)
        w.modal().trigger("secondary") if w.modal() else None
        r.settle()
    if want("player-to-start"):
        r.record("player-to-start", 14, ctrl.stop)
    if want("toast"):
        r.record("toast", 18, lambda: w.start_widget.show_error("notvideo.mp4"))
        w.start_widget.toast.dismiss(); r.settle()
    if want("card-hover"):
        from hplayer.core.types import FileKey
        ctrl.open(str(MEDIA / "hevc8.mkv")); pump(app, 1.2)
        ctrl.seek_to(1.0); pump(app, 0.3); ctrl.stop(); pump(app, 0.3); r.settle()
        sw = w.start_widget
        sw.refresh()
        cards = sw.geo().cards
        if cards:
            r.record("card-hover", 12, lambda: move(sw, cards[0].thumb.center().toPoint()))
    if want("start-to-player"):
        r.record("start-to-player", 14, lambda: ctrl.open(str(MEDIA / "hevc8.mkv")))
    w.close()
    pump(app, 0.3)
    r.store.close()
    print("done")


if __name__ == "__main__":
    main()
