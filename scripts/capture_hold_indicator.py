r"""Real-engine capture of the hold-to-2x indicator ('2x >>' top-centre) at 1280x800 -> design/captures/.

Run: .venv\Scripts\python scripts\capture_hold_indicator.py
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


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def main() -> None:
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)
    from hplayer.ui.fonts import load_fonts
    load_fonts()
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"))
    win.resize(1280, 800)
    win.show()
    pump(app, 0.5)
    ctrl.open(str(ROOT / "test_media" / "h264.mp4"))
    pump(app, 1.5)
    pump(app, 0.5)
    eng.show_osd("Audio: Arabic \u2014 AC3 5.1", 20000)       # top-left OSD, to check for collisions
    print("begin:", ctrl.begin_hold_boost())
    pump(app, 0.6)
    win.grab().save(str(OUT / "hold-indicator.png"))
    ctrl.end_hold_boost()
    eng.show_osd("", 1)
    pump(app, 0.4)
    win.grab().save(str(OUT / "hold-indicator-cleared.png"))
    win.close()
    pump(app, 0.3)


if __name__ == "__main__":
    main()
