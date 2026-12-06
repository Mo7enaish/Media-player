"""Captures for the "7enaish Player" rename: header logo at 1280 and at the 640 px minimum width (start screen and a long
file name in the header), and the About dialog. Writes design/captures/rename-*.png."""
from __future__ import annotations

import sys
import tempfile
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("HPLAYER_THUMBS", "off")
from scripts.capture_phase4b import OUT, new_win, pump, finish, save  # noqa: E402


def main() -> None:
    import main as app_main
    app_main.make_app()
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = new_win(tmp)
    win.resize(640, 480)
    pump(0.4)
    save(win, "rename-640-start")
    win._start_visible and None
    win.header.set_file_name("A really long course lecture file name — Part 12 (final cut, remastered).mkv")
    win.header.update()
    pump(0.2)
    win.header.grab().save(str(OUT / "rename-640-header-longname.png"))
    win.resize(1280, 800)
    pump(0.4)
    win.show_about()
    pump(0.6)
    save(win, "rename-about-1280")
    win.resize(640, 480)
    pump(0.4)
    save(win, "rename-about-640")
    finish(win, store)
    print("done")


main()
