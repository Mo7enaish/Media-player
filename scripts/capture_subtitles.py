r"""Real-engine captures of the external-subtitle UI at 1280x800 -> design/captures/subtitles-*.png.

Run: .venv\Scripts\python scripts\capture_subtitles.py
Scenes: subtitle menu (embedded + external + missing, x hover), the same with 9 rows (scroll), the empty state, the Adjust
popup (default / changed / with the Encoding submenu), OSD texts, the drop hint, and an Arabic subtitle over video (cp1256 source).
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "design" / "captures"
OUT.mkdir(parents=True, exist_ok=True)
MEDIA = ROOT / "test_media"

os.environ.setdefault("HPLAYER_THUMBS", "off")
import main as app_main  # noqa: E402
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hplayer.ui import motion  # noqa: E402
from hplayer.ui.menus import SHADOW_MARGIN  # noqa: E402
from tests.arabic import AR_SENTENCE, srt  # noqa: E402


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def hover(menu, row_index, dx=0):
    r = menu.row_rect(row_index)
    pos = QPointF(r.center().x() + SHADOW_MARGIN + dx, r.center().y() + SHADOW_MARGIN)
    QApplication.sendEvent(menu, QMouseEvent(QEvent.Type.MouseMove, pos, QPointF(menu.mapToGlobal(pos.toPoint())),
                                             Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                             Qt.KeyboardModifier.NoModifier))


def snap(win, name):
    motion.driver().finish_all()
    win.grab().save(str(OUT / f"subtitles-{name}.png"))
    print("saved", f"subtitles-{name}.png")


def main() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    from hplayer.ui.fonts import load_fonts
    load_fonts()
    tmp = Path(tempfile.mkdtemp())
    win, ctrl, eng, store = app_main.build(str(tmp / "db.sqlite"), dict(ao="null"))
    ctrl.sub_cache_dir = str(tmp / "cache")
    win.resize(1280, 800)
    win.show()
    pump(app, 0.5)

    # ---- 1. menu: embedded (multi.mkv has 3) + two sidecars + one missing manual file ----
    d = tmp / "course"
    d.mkdir()
    v = d / "lesson.mkv"
    shutil.copy(MEDIA / "multi.mkv", v)
    (d / "lesson.ar.srt").write_bytes(srt(AR_SENTENCE).encode("cp1256"))
    (d / "lesson.en.sdh.srt").write_bytes(srt("Hello world").encode("utf-8"))
    gone = tmp / "usb" / "an old and rather long subtitle file name.srt"
    gone.parent.mkdir()
    gone.write_bytes(srt("x").encode("utf-8"))
    ctrl.open(str(v))
    pump(app, 1.5)
    ctrl.add_subtitle_file(str(gone))
    gone.unlink()
    ctrl.select_external(str(d / "lesson.en.sdh.srt"))
    win.vis.key_pressed()
    win.open_overlay_menu("cc")
    pump(app, 0.3)
    m = win._sub_menu
    idx = [i for i, x in enumerate(it for it, _ in m._rows if it.kind == "item") if True]
    ext_rows = [n for n, it in enumerate([x for x in m.items() if x.kind == "item"]) if it.removable]
    hover(m, ext_rows[0], dx=100)
    pump(app, 0.3)
    snap(win, "menu")
    hover(m, ext_rows[0], dx=m.row_rect(ext_rows[0]).width() // 2 - 6 - 12)     # the x itself, hovered
    pump(app, 0.3)
    snap(win, "menu-x-hover")
    win.close_menus()

    # ---- 2. adjust popup: default, changed + Encoding row + submenu ----
    win.open_adjust_popup()
    pump(app, 0.3)
    snap(win, "adjust-default")
    for _ in range(3):
        ctrl.adjust_sub_delay(1, osd=False)
    ctrl.adjust_sub_scale(1, osd=False)
    ctrl.select_external(str(d / "lesson.ar.srt"))
    win.open_adjust_popup()
    pump(app, 0.3)
    p = win._adj_popup
    enc = next(n for n, (it, _r) in enumerate(p._rows) if it.kind == "enc")
    p._open_sub(*p._rows[enc])
    pump(app, 0.3)
    snap(win, "adjust-changed-encoding")
    win.close_menus()
    ctrl.reset_sub_adjust(osd=False)

    # ---- 3. menu with 9 rows (scroll) ----
    for i in range(7):
        (d / f"lesson.v{i}.srt").write_bytes(srt("x").encode("utf-8"))
    ctrl.open(str(v))
    pump(app, 1.2)
    win.open_overlay_menu("cc")
    pump(app, 0.3)
    win._sub_menu.wheelEvent(type("W", (), {"angleDelta": lambda s: QPoint(0, -120), "accept": lambda s: None})())
    pump(app, 0.1)
    snap(win, "menu-scroll")
    win.close_menus()

    # ---- 4. empty state ----
    ctrl.open(str(MEDIA / "noaudio_nosubs.mp4"))
    pump(app, 1.2)
    win.open_overlay_menu("cc")
    pump(app, 0.3)
    snap(win, "menu-empty")
    win.close_menus()

    # ---- 5. OSD texts (top-left, drawn by mpv) ----
    ctrl.open(str(v))
    pump(app, 1.2)
    ctrl.adjust_sub_delay(1)
    ctrl.adjust_sub_delay(1)
    ctrl.adjust_sub_delay(1)
    pump(app, 0.4)
    snap(win, "osd-delay")
    for _ in range(25):
        ctrl.adjust_sub_scale(1)
    pump(app, 0.4)
    snap(win, "osd-size-max")
    ctrl.reset_sub_adjust()
    pump(app, 0.4)
    snap(win, "osd-reset")
    ctrl.cycle_sub()
    win._osd_sub()
    pump(app, 0.4)
    snap(win, "osd-track-external")
    pk = tmp / "pack"
    pk.mkdir()
    shutil.copy(MEDIA / "subs" / "pack.mp4", pk / "pack.mp4")
    (pk / "pack.en.srt").write_bytes(b"1\n00:00:01,000 --> 00:00:04,000\nHello\n")
    (pk / "pack.fr.srt").write_bytes(b"1\n00:00:01,000 --> 00:00:04,000\nBonjour\n")
    ctrl.open(str(pk / "pack.mp4"))
    pump(app, 1.5)
    snap(win, "osd-files-found")

    # ---- 6. drop hint ----
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(pk / "pack.en.srt"))])
    win.dragEnterEvent(QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                                       Qt.KeyboardModifier.NoModifier))
    pump(app, 0.4)
    snap(win, "drop-hint")
    win.dragLeaveEvent(QDragLeaveEvent())

    # ---- 7. Arabic subtitle over video, cp1256 source: 90 %, 100 %, 150 % ----
    for pct, name in ((100, "arabic-cp1256"), (90, "arabic-90"), (150, "arabic-150")):
        ctrl.open(str(MEDIA / "subs" / "sidecar.mp4"))
        pump(app, 1.2)
        ctrl.toggle_pause()
        ctrl.reset_sub_adjust(osd=False)
        while ctrl.sub_scale < pct:
            ctrl.adjust_sub_scale(1, osd=False)
        while ctrl.sub_scale > pct:
            ctrl.adjust_sub_scale(-1, osd=False)
        ctrl.seek_to(2.0)
        pump(app, 0.8)
        win.overlay.hide()
        win.vis.mouse_left_video()
        pump(app, 0.4)
        print(name, "sub-text ok:", (eng.mpv.sub_text or "") == AR_SENTENCE)
        snap(win, name)
    ctrl.reset_sub_adjust(osd=False)
    win.close()
    pump(app, 0.3)
    store.close()


if __name__ == "__main__":
    main()
