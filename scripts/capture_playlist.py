"""Capture the playlist-phase states at 1280x800 into design/captures/ + compare images vs design/renders_sora.

States: start-folder (folder card start screen), playlist-panel (panel open over the player, mockup data),
playlist-real (real folder D:\Henaish\ML\Videos\06 Neural Network for Regression, if present),
playlist-controls-ends (first / last file: Previous / Next disabled).
Run: .venv\Scripts\python scripts\capture_playlist.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import capture_phase4b as c4  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hplayer.core.store import PlaylistEntry, ResumeEntry  # noqa: E402
from hplayer.core.types import FileKey  # noqa: E402

OUT, MEDIA, NOW, pump, ts = c4.OUT, c4.MEDIA, c4.NOW, c4.pump, c4.ts
REAL = Path(r"D:\Henaish\ML\Videos\06 Neural Network for Regression")
# (section, file, minutes:seconds duration, state) -- same data as playlist-motion.html
ITEMS = [("Section 1 - Foundations", "01 Intro to ML.mp4", 12 * 60 + 40, "done"),
         ("Section 1 - Foundations", "02 Linear Regression.mp4", 24 * 60 + 5, "done"),
         ("Section 1 - Foundations", "03 Gradient Descent.mp4", 31 * 60 + 22, "done"),
         ("Section 2 - Neural Networks", "31 Perceptron.mp4", 18 * 60 + 10, "done"),
         ("Section 2 - Neural Networks", "32 Activation Functions.mp4", 22 * 60 + 47, "done"),
         ("Section 2 - Neural Networks", "33 NN Backpropagation.mp4", 41 * 60 + 5, "39"),
         ("Section 2 - Neural Networks", "34 Training Tips.mp4", 27 * 60 + 30, ""),
         ("Section 2 - Neural Networks", "35 Regularization.mp4", 29 * 60 + 12, "")]


def make_course(tmp, real):
    root = Path(tmp) / "ML Course"
    keys = {}
    for sec, name, dur, state in ITEMS:
        d = root / sec
        d.mkdir(parents=True, exist_ok=True)
        p = d / name
        if real:
            shutil.copy(real, p)
        else:
            p.write_bytes(b"x" * 1000)
        st = p.stat()
        keys[name] = (FileKey(str(p), st.st_size, st.st_mtime), dur, state)
    return root, keys


def seed_course(store, root, keys, finished_only=True):
    for name, (key, dur, state) in keys.items():
        if state == "done":
            store.put(ResumeEntry(key, 0.0, float(dur), True, None, None, False, NOW - 86400))
    store.put_playlist(PlaylistEntry(str(root), None, NOW - 60, 8, 5))


def start_folder():
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = c4.new_win(tmp)
    root, keys = make_course(tmp, None)
    seed_course(store, root, keys)
    for n, d, f, last in c4.CARDS[1:]:
        c4.put(store, tmp, n, d * f, d, False, True, last)
    for n, ex, fin, last in c4.ROWS:
        c4.put(store, tmp, n, 0.0, 3600.0, fin, ex, last)
    win.start_widget.refresh()
    pump(0.4)
    c4.save(win, "start-folder")
    c4.finish(win, store)


def player_panel(name, root_fn, mock_info, speed=True, jump=None):
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = c4.new_win(tmp)
    root, keys = root_fn(tmp)
    if mock_info:
        seed_course(store, root, keys)
    ctrl.open_folder(str(root))
    pump(2.0)
    if win.modal() is not None:
        win.modal().close_card()
        ctrl.resume_answer(False)
    if jump is not None:
        ctrl.jump_to(jump)
        pump(1.5)
    if mock_info:
        table = {os.path.join(str(root), sec, n): (960.0 if st == "39" else 0.0, float(dur), st == "done")
                 for sec, n, dur, st in ITEMS}
        win.panel._info = lambda path, t=table: t.get(path)
        win.panel.refresh()
        ctrl.jump_to(5)
        pump(1.5)
    if speed:
        ctrl.set_speed(1.5)
    win.vis.key_pressed()
    win.panel.open_panel()
    pump(0.6)
    c4.save(win, name)
    c4.finish(win, store)


def compare(names):
    from PySide6.QtGui import QImage, QPainter
    for name in names:
        ref_f = ROOT / "design" / "renders_sora" / f"{name}.png"
        if not ref_f.exists():
            continue
        ref = QImage(str(ref_f)).copy(0, 24, 1280, 800)
        cap = QImage(str(OUT / f"{name}.png"))
        out = QImage(2560 + 10, 800, QImage.Format.Format_RGB32)
        out.fill(0xFF808080)
        p = QPainter(out)
        p.drawImage(0, 0, ref)
        p.drawImage(1290, 0, cap)
        p.end()
        out.save(str(OUT / f"compare-{name}.png"))


def main() -> None:
    c4.app_main.make_app()
    start_folder()
    clip = MEDIA / "short20s.mp4"
    player_panel("playlist-motion", lambda t: make_course(t, clip), True)
    if REAL.is_dir():
        player_panel("playlist-real", lambda t: (REAL, {}), False, speed=False)
    compare(["start-folder", "playlist-motion"])
    print("done")


if __name__ == "__main__":
    main()
