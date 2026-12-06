r"""Real-screen HiDPI check: a window on each monitor playing test_media\h264.mp4 with the real engine.

Reports, per screen: DPR, widget logical size, expected render size (fbo_size), the size handed to mpv, and the
size of the real framebuffer (grabFramebuffer). Also drags one window from screen to screen and checks the
re-render. Frames go to design/captures/hidpi-*.png. Set QT_SCALE_FACTOR=1.5 to also exercise fractional ratios.

Run: .venv\Scripts\python scripts\check_hidpi.py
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
from hplayer.ui.video_surface import fbo_size  # noqa: E402


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def report(tag, win, surf) -> bool:
    img = surf.grabFramebuffer()
    dpr = surf.devicePixelRatioF()
    exp = fbo_size(surf.width(), surf.height(), dpr)
    got = surf.last_render_size
    real = (img.width(), img.height())
    ok = got == exp == real
    print(f"{tag}: screen={surf.screen().name()} dpr={dpr} logical={surf.width()}x{surf.height()} "
          f"expected={exp} mpv_render={got} real_fbo={real} -> {'OK' if ok else 'MISMATCH'}")
    return ok


def main() -> int:
    app = app_main.make_app()
    screens = app.screens()
    for s in screens:
        g = s.geometry()
        print("screen", s.name(), "dpr", s.devicePixelRatio(), "logical", g.x(), g.y(), g.width(), g.height())
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"))
    ctrl.open(str(ROOT / "test_media" / "h264.mp4"))
    all_ok = True
    for i, sc in enumerate(screens):
        g = sc.geometry()
        win.show()
        win.windowHandle().setScreen(sc)
        win.resize(1000, 640)
        win.move(g.x() + 80, g.y() + 80)
        pump(app, 1.2)
        pump(app, 0.8)
        surf = win.surface
        all_ok &= report(f"screen{i}", win, surf)
        win.grab().save(str(OUT / f"hidpi-screen{i}.png"))
    if len(screens) > 1:                      # drag between monitors: re-render at the new ratio
        for i in (0, 1, 0):
            g = screens[i].geometry()
            win.move(g.x() + 120, g.y() + 120)
            pump(app, 1.0)
            all_ok &= report(f"moved-to-screen{i}", win, win.surface)
    else:
        print("only one screen connected: the cross-monitor move was skipped")
    win.close()
    pump(app, 0.3)
    print("PASS" if all_ok else "FAIL")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
