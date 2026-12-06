"""THROWAWAY render spike (phase 2). Not shipped; do not import from hplayer.

Proves: mpv render API -> QOpenGLWidget, with a translucent Qt child widget
(fading button) composited on top, and keyboard/mouse going straight to Qt.

Interactive:  .venv\\Scripts\\python spikes\\render_spike.py [file]
              Space = pause, F = fullscreen, Esc = leave fullscreen, double-click = fullscreen,
              mouse movement shows the button (fades out after 2.5 s idle).
Self-test:    .venv\\Scripts\\python spikes\\render_spike.py --selftest
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Property, QPropertyAnimation, QEasingCurve, QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QSurfaceFormat
from PySide6.QtOpenGL import QOpenGLWindow  # noqa: F401 (import check only)
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtGui import QOpenGLContext

from hplayer.engine.player import PlayerEngine  # also sets up the libmpv DLL path


class FadeButton(QWidget):
    """Translucent rounded button; opacity is a custom property painted in paintEvent
    (no QGraphicsOpacityEffect, which misbehaves over GL)."""
    clicked = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._opacity = 0.0
        self.setFixedSize(120, 48)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._anim = QPropertyAnimation(self, b"opacity", self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutQuad)

    def get_opacity(self) -> float:
        return self._opacity

    def set_opacity(self, v: float) -> None:
        self._opacity = v
        self.update()

    opacity = Property(float, get_opacity, set_opacity)

    def fade_to(self, target: float) -> None:
        if self._anim.endValue() == target and self._anim.state() == QPropertyAnimation.State.Running:
            return
        self._anim.stop()
        self._anim.setStartValue(self._opacity)
        self._anim.setEndValue(target)
        self._anim.start()

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._opacity)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1))
        p.setBrush(QColor(20, 22, 34, 170))
        p.drawRoundedRect(r, 14, 14)
        p.setPen(QColor(255, 255, 255))
        f = QFont("Segoe UI", 11)
        f.setBold(True)
        p.setFont(f)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, "Button")

    def mousePressEvent(self, e) -> None:
        self.clicked.emit()


class VideoSurface(QOpenGLWidget):
    key_seen = Signal(int)
    dbl_seen = Signal()
    move_seen = Signal(QPoint)

    def __init__(self, engine: PlayerEngine) -> None:
        super().__init__()
        self.engine = engine
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.resize_log: list[tuple[int, int]] = []
        engine.frame_ready.connect(self.update)  # queued by the engine already
        self.button = FadeButton(self)
        self.button.move(24, 24)
        self._idle = QTimer(self, singleShot=True, interval=2500)
        self._idle.timeout.connect(lambda: self.button.fade_to(0.0))
        self.button.fade_to(1.0)
        self._idle.start()

    def initializeGL(self) -> None:
        ctx = QOpenGLContext.currentContext()
        self.engine.attach_render(lambda name: int(ctx.getProcAddress(name)))

    def paintGL(self) -> None:
        dpr = self.devicePixelRatioF()
        self.engine.render(self.defaultFramebufferObject(), int(self.width() * dpr), int(self.height() * dpr))

    def resizeGL(self, w: int, h: int) -> None:
        self.resize_log.append((w, h))

    # --- input must arrive in Qt ---
    def keyPressEvent(self, e) -> None:
        self.key_seen.emit(e.key())
        if e.key() == Qt.Key.Key_Space:
            self.engine.pause() if not self.engine.mpv.pause else self.engine.play()
        elif e.key() == Qt.Key.Key_F:
            self.toggle_fs()
        elif e.key() == Qt.Key.Key_Escape and self.window().isFullScreen():
            self.window().showNormal()
        self.wake()

    def mouseDoubleClickEvent(self, e) -> None:
        self.dbl_seen.emit()
        self.toggle_fs()

    def mouseMoveEvent(self, e) -> None:
        self.move_seen.emit(e.position().toPoint())
        self.wake()

    def wake(self) -> None:
        self.button.fade_to(1.0)
        self._idle.start()

    def toggle_fs(self) -> None:
        w = self.window()
        w.showNormal() if w.isFullScreen() else w.showFullScreen()


def make_app() -> QApplication:
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseDesktopOpenGL)
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setSwapInterval(1)
    QSurfaceFormat.setDefaultFormat(fmt)
    return QApplication.instance() or QApplication(sys.argv)


def pump(app: QApplication, secs: float) -> None:
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def selftest() -> dict:
    from PySide6.QtTest import QTest

    app = make_app()
    eng = PlayerEngine(dict(ao="null"))  # real vo=libmpv + real GL; only audio device is nulled
    surf = VideoSurface(eng)
    surf.resize(960, 540)
    surf.show()
    pump(app, 0.5)
    R: dict = {}
    R["gl"] = {"renderer": None, "context_valid": surf.context().isValid()}

    # 1. 4K HEVC10 long-GOP, playing
    eng.load(str(ROOT / "test_media" / "hevc4k10_longgop.mkv"), paused=False)
    pump(app, 1.5)
    d0 = eng.info()["dropped"]
    t0 = eng.mpv.time_pos or 0
    pump(app, 6.0)
    info = eng.info()
    t1 = eng.mpv.time_pos or 0
    R["playback"] = {"hwdec-current": info["hwdec-current"], "size": info["size"], "codec": info["codec"],
                     "dropped_at_1.5s": d0, "dropped_after": info["dropped"],
                     "decoder_drops": eng.mpv.decoder_frame_drop_count,
                     "advanced_s": round(t1 - t0, 2), "wall_s": 6.0, "avsync_fps": eng.mpv.estimated_vf_fps}

    # grab a frame: orientation + non-black
    img = surf.grabFramebuffer()
    def px(x, y):  # fractions
        c = img.pixelColor(int(x * (img.width() - 1)), int(y * (img.height() - 1)))
        return (c.red(), c.green(), c.blue())
    # testsrc2: frame number box (white text on black) at bottom centre; top-left is the colour bars region.
    bottom = [px(0.5, 0.93 + i * 0.01) for i in range(6)]
    nonblack = sum(1 for x in range(0, img.width(), 8) for y in range(0, img.height(), 8)
                   if sum(img.pixelColor(x, y).getRgb()[:3]) > 60)
    R["frame"] = {"grab_size": (img.width(), img.height()), "nonblack_samples": nonblack,
                  "centre_bottom_samples": bottom[:3], "top_left": px(0.05, 0.05)}
    img.save(str(ROOT / "spikes" / "selftest_frame.png"))

    # 2. input reaches Qt
    keys, dbl, moves = [], [], []
    surf.key_seen.connect(keys.append)
    surf.dbl_seen.connect(lambda: dbl.append(1))
    surf.move_seen.connect(moves.append)
    surf.setFocus()
    app.processEvents()
    was_paused = bool(eng.mpv.pause)
    QTest.keyClick(surf, Qt.Key.Key_Space)
    pump(app, 0.2)
    paused_after_space = bool(eng.mpv.pause)
    QTest.keyClick(surf, Qt.Key.Key_Space)
    QTest.keyClick(surf, Qt.Key.Key_F)
    pump(app, 0.6)
    fs_after_f = surf.window().isFullScreen()
    QTest.keyClick(surf, Qt.Key.Key_Escape)
    pump(app, 0.6)
    fs_after_esc = surf.window().isFullScreen()
    QTest.mouseDClick(surf, Qt.MouseButton.LeftButton, pos=QPoint(300, 300))
    pump(app, 0.4)
    dbl_fs = surf.window().isFullScreen()
    QTest.mouseDClick(surf, Qt.MouseButton.LeftButton, pos=QPoint(300, 300))
    pump(app, 0.4)
    QTest.mouseMove(surf, QPoint(200, 200))
    QTest.mouseMove(surf, QPoint(220, 210))
    pump(app, 0.2)
    R["input"] = {"keys_seen": keys, "space_toggled_pause": (was_paused, paused_after_space),
                  "F_fullscreen": fs_after_f, "Esc_left_fullscreen": not fs_after_esc,
                  "dblclick_events": len(dbl), "dblclick_fullscreen": dbl_fs, "mouse_moves": len(moves)}

    # 3. button fade (200 ms) and compositing over video
    surf.button.fade_to(1.0)
    pump(app, 0.4)
    samples = []
    surf.button.fade_to(0.0)
    t = time.time()
    while time.time() - t < 0.4:
        app.processEvents()
        samples.append((round(time.time() - t, 3), round(surf.button.opacity, 2)))
        time.sleep(0.01)
    fade_end = next((s[0] for s in samples if s[1] <= 0.01), None)
    surf.button.fade_to(1.0)
    pump(app, 0.4)
    shot = surf.grab().toImage()  # composites children over GL content
    c_in = shot.pixelColor(24 + 60, 24 + 24)
    c_out = shot.pixelColor(24 + 60, 24 + 90)
    R["button"] = {"fade_out_complete_s": fade_end, "opacity_samples": samples[::6],
                   "pixel_on_button": c_in.getRgb()[:3], "pixel_below_button": c_out.getRgb()[:3]}
    shot.save(str(ROOT / "spikes" / "selftest_composite.png"))

    # 4. OSD + Arabic subtitles in frame
    eng.load(str(ROOT / "test_media" / "multi.mkv"), start=2.0, paused=True)
    pump(app, 1.0)
    eng.set_sub_track(1)
    eng.mpv.sub_visibility = True
    eng.show_osd("OSD TEST 7enaish", 6000)
    pump(app, 0.6)
    fr = surf.grabFramebuffer()
    fr.save(str(ROOT / "spikes" / "selftest_osd_sub.png"))
    def count_white(img, x0, y0, x1, y1):
        n = 0
        for x in range(int(x0 * img.width()), int(x1 * img.width()), 2):
            for y in range(int(y0 * img.height()), int(y1 * img.height()), 2):
                c = img.pixelColor(x, y)
                if c.red() > 235 and c.green() > 235 and c.blue() > 235:
                    n += 1
        return n
    # fresh frame without sub/osd for comparison is not available; use regions: OSD top-left, sub bottom
    R["osd_sub"] = {"osd_region_white_px": count_white(fr, 0.0, 0.0, 0.5, 0.15),
                    "sub_region_white_px": count_white(fr, 0.2, 0.75, 0.8, 0.95),
                    "image": "spikes/selftest_osd_sub.png (inspect visually)"}

    # 5. resize
    surf.resize(640, 360); pump(app, 0.4)
    surf.resize(1100, 620); pump(app, 0.4)
    r3 = surf.grabFramebuffer()
    R["resize"] = {"resizeGL_calls": surf.resize_log[-3:], "grab_size_after": (r3.width(), r3.height()),
                   "non_black": sum(1 for x in range(0, r3.width(), 16) for y in range(0, r3.height(), 16)
                                    if sum(r3.pixelColor(x, y).getRgb()[:3]) > 60) > 50}

    surf.makeCurrent()
    eng.shutdown()
    surf.doneCurrent()
    return R


def main() -> None:
    if "--selftest" in sys.argv:
        print(json.dumps(selftest(), indent=1, default=str))
        return
    app = make_app()
    path = next((a for a in sys.argv[1:] if not a.startswith("-")), str(ROOT / "test_media" / "hevc4k10_longgop.mkv"))
    eng = PlayerEngine()
    surf = VideoSurface(eng)
    surf.resize(1280, 720)
    surf.setWindowTitle("render spike (throwaway)")
    surf.show()
    eng.load(path, paused=False)
    app.exec()
    surf.makeCurrent()
    eng.shutdown()


if __name__ == "__main__":
    main()
