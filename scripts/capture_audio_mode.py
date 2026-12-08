"""Audio mode captures (spec 13 / 13.15): design/captures/audio-mode-*.png + compare-audio-mode-*.png (mockup | app | diff).

The REAL MainWindow and engine open a real file from test_media/audio (so the title bar and window are the real ones);
the waveform peaks are the mockup's synthetic 2000 peaks, injected through the stage, so the render is comparable with
design/mockups/audio-mode.html. Tags / cover are set through the stage for the Arabic / no-cover states; the demo track
of the mockup is 0:22 and playing at 68 %, which the capture shows by feeding the stage and the control row the same
numbers just before the grab. States: ready, computing (flat), nocover, arabic, 640 (narrow, pill 1.5x), speed (1.5x with
the menu open), fullscreen (1920x1080 layout), plus extra captures without a mockup twin (panel, panel-640, hover).

Run: .venv\\Scripts\\python scripts\\capture_audio_mode.py [--no-mockups]
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"          # pixel-exact: 1 logical px = 1 real px, like the mockup renders
os.environ["HPLAYER_WAVEFORMS"] = "off"                # peaks are injected below

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "design" / "captures"
OUT.mkdir(parents=True, exist_ok=True)
REF = ROOT / "design" / "renders_sora"
AUDIO = ROOT / "test_media" / "audio"

import main as app_main  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QMouseEvent, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from hplayer.ui import motion  # noqa: E402

AR_TITLE = ("\u0631\u062d\u0644\u0629 \u0627\u0644\u063a\u0631\u0648\u0628 \u0639\u0644\u0649 \u0636\u0641\u0627\u0641 "
            "\u0627\u0644\u0646\u064a\u0644 \u2014 \u0627\u0644\u062c\u0632\u0621 \u0627\u0644\u062b\u0627\u0646\u064a \u0645\u0646 "
            "\u0627\u0644\u0623\u0644\u0628\u0648\u0645 \u0627\u0644\u0643\u0627\u0645\u0644 \u0644\u0644\u0641\u0646\u0627\u0646\u0629")
AR_SUB = "\u0641\u064a\u0631\u0648\u0632 \u00b7 \u0623\u062c\u0645\u0644 \u0645\u0627 \u063a\u0646\u0651\u062a"


def mockup_peaks() -> list[float]:
    """The 2000 synthetic peaks of the mockup (same LCG, same envelope)."""
    import math
    s = 7
    out = []
    base = [.35, .55, .72, .6, .85, .78, .5, .9, .95, .7, .55, .3]
    for i in range(2000):
        s = (s * 16807) % 2147483647
        r = s / 2147483647
        x = i / 2000
        v = base[int(x * 12)] * (.55 + .45 * r) * (.8 + .2 * math.sin(i * .35))
        if x < .012:
            v *= x / .012
        if x > .985:
            v *= (1 - x) / .015
        out.append(v)
    m = max(out)
    return [v / m for v in out]


def pump(app, secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def send_move(widget, pos):
    gp = QPointF(widget.mapToGlobal(pos))
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), gp, Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


def hover_at(win, frac):
    from PySide6.QtCore import QPoint
    w = win.stage.wave
    bl = w.bar_layout()
    x_dev = bl.x0 + frac * bl.row_w
    send_move(w, QPoint(int(round(w._ox + x_dev / bl.dpr)), w.height() // 2))


MOCK_DUR = 22.0              # the mockup's demo track
MOCK_POS = 0.68 * MOCK_DUR + 0.04


def session(app, name, *, file="cover.mp3", size=(1280, 800), info=None, ready=True, hover=0.62, panel=False,
            fullscreen=False, fake_fs=False, pos=0.68, speed=None, menu=False, playing=True, mock_time=True):
    motion.driver().forced = False                      # no animation: the final state at once
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"), waveforms_dir_override=Path(tmp) / "wf")
    wf = win.waveforms
    for sig, slot in ((wf.ready, win.stage.set_peaks), (wf.failed, win.stage.set_failed), (wf.cover_ready, win.stage.set_cover)):
        sig.disconnect(slot)                            # the capture feeds the stage by hand
    win.resize(*size)
    win.show()
    pump(app, 0.5)
    if fake_fs:                                         # the 1920x1080 fullscreen layout of the mockup on any screen
        win.resize(1920, 1080)
        win.isFullScreen = lambda: True
        win._apply_fs_layout()
        pump(app, 0.3)
    ctrl.open_folder(str(AUDIO)) if panel else ctrl.open(str(AUDIO / file))
    pump(app, 1.2)
    if panel:
        ctrl.jump_to(0) if hasattr(ctrl, "jump_to") else None
        pump(app, 0.8)
    if fullscreen:
        win.showFullScreen()
        pump(app, 0.8)
    ctrl.set_volume(70)
    dur = eng.mpv.duration or 20
    ctrl.toggle_pause() if ctrl._state.name == "PLAYING" else None
    ctrl.seek_to(dur * pos)
    pump(app, 0.5)
    st = win.stage
    if info is not None:
        st.show_file(st.path, info, st.key)
        if info.get("_cover"):
            st.set_cover(st.key, (AUDIO / "cover.png").read_bytes())
    if ready:
        st.set_peaks(st.key, mockup_peaks())
    st.set_progress(dur * pos, dur, False, 1.0, False, jump=True)
    win.vis.key_pressed()
    if speed:
        ctrl.set_speed(speed)
        pump(app, 0.3)
        win._dirty = True
        win._apply_state()
    if panel:
        win.panel.open_panel()
    pump(app, 0.3)
    if hover is not None and ready:
        hover_at(win, hover)
    elif hover is not None:
        hover_at(win, hover)
    pump(app, 0.2)
    if menu:
        win.open_overlay_menu("settings")
        pump(app, 0.3)
    if playing:
        st.row.set_playing(True)                        # the mockup is playing: pause icon
    if mock_time:
        st.set_progress(MOCK_POS, MOCK_DUR, False, 1.0, False, jump=True)
    pump(app, 0.1)
    win.grab().save(str(OUT / f"audio-mode-{name}.png"))
    print(name, win.size().width(), win.size().height(), "stage", st.active, "mode", st.wave.mode, "bars", st.wave.bar_layout().n)
    win.close()
    pump(app, 0.3)
    store.close()


def render_mockups() -> None:
    edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    fonts = (ROOT / "hplayer" / "assets" / "fonts").as_uri() + "/"
    css = (f"<style>@font-face{{font-family:Sora;src:url('{fonts}Sora%5Bwght%5D.ttf');font-weight:100 800}}"
           f"@font-face{{font-family:'Noto Naskh Arabic';src:url('{fonts}NotoNaskhArabic%5Bwght%5D.ttf');font-weight:400 700}}</style>")
    tmp = Path(tempfile.mkdtemp())
    src = re.sub(r'<link href="https://fonts.googleapis[^>]*>', css, (ROOT / "design" / "mockups" / "audio-mode.html").read_text(encoding="utf-8"))
    page = tmp / "audio-mode.html"
    page.write_text(src, encoding="utf-8")
    sizes = {"fullscreen": "1920,1128"}
    for state in ("ready", "flat", "nocover", "arabic", "narrow", "speed", "fullscreen"):
        subprocess.run([edge, "--headless", "--disable-gpu", "--allow-file-access-from-files", "--hide-scrollbars",
                        "--virtual-time-budget=4000", f"--screenshot={REF / ('audio-mode-' + state + '.png')}",
                        f"--window-size={sizes.get(state, '1280,848')}", page.as_uri() + "#" + state], check=True,
                       capture_output=True)
        print("mockup", state)


def compare(pairs) -> None:
    """mockup (frame crop) | capture | amplified difference."""
    for ref_name, cap_name, size in pairs:
        ref = QImage(str(REF / f"audio-mode-{ref_name}.png"))
        w, h = size
        x = (1280 - w) // 2 if w < 1280 else 0
        ref = ref.copy(x, 48, w, h)
        cap = QImage(str(OUT / f"audio-mode-{cap_name}.png")).convertToFormat(QImage.Format.Format_RGB32)
        ref = ref.convertToFormat(QImage.Format.Format_RGB32)
        diff = QImage(w, h, QImage.Format.Format_RGB32)
        for yy in range(h):
            for xx in range(w):
                a, b = ref.pixel(xx, yy), cap.pixel(xx, yy)
                d = max(abs(((a >> s) & 255) - ((b >> s) & 255)) for s in (0, 8, 16))
                v = min(255, d * 4)
                diff.setPixel(xx, yy, 0xFF000000 | (v << 16) | (v << 8) | v)
        out = QImage(w * 3 + 20, h, QImage.Format.Format_RGB32)
        out.fill(0xFF808080)
        p = QPainter(out)
        p.drawImage(0, 0, ref)
        p.drawImage(w + 10, 0, cap)
        p.drawImage(2 * w + 20, 0, diff)
        p.end()
        out.save(str(OUT / f"compare-audio-mode-{cap_name}.png"))


def main() -> None:
    if "--no-mockups" not in sys.argv:
        render_mockups()
    app = app_main.make_app()
    base = {"audio_only": True, "title": "Midnight Drive", "artist": "Neon Harbour", "album": "After Hours", "has_cover": True,
            "_cover": True}
    session(app, "ready", info=base)
    session(app, "computing", info=base, ready=False, hover=None)
    session(app, "nocover", info=dict(base, has_cover=False, _cover=False))
    session(app, "arabic", info=dict(base, title=AR_TITLE, artist="فيروز", album="أجمل ما غنّت"))
    session(app, "640", info=base, size=(640, 360), speed=1.5)
    session(app, "speed", info=base, speed=1.5, menu=True)
    session(app, "fullscreen", info=base, fake_fs=True, size=(1920, 1080))
    session(app, "panel", info=base, panel=True, hover=None)
    session(app, "panel-640", info=base, size=(640, 360), panel=True, hover=None)
    session(app, "hover", info=base, hover=0.31)
    compare([("ready", "ready", (1280, 800)), ("flat", "computing", (1280, 800)), ("nocover", "nocover", (1280, 800)),
             ("arabic", "arabic", (1280, 800)), ("narrow", "640", (640, 360)), ("speed", "speed", (1280, 800)),
             ("fullscreen", "fullscreen", (1920, 1080))])
    print("done")


if __name__ == "__main__":
    main()
