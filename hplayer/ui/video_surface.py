"""VideoSurface: QOpenGLWidget that mpv renders into (render API). Children (overlay, menus) are
ordinary translucent widgets composited on top.

Pattern copied from spikes/render_spike.py. The rounded corners (radius 18 in the window, 0 in
fullscreen) are produced by a mouse-transparent CornerMask child that paints the outside of the
rounded rect in the window background colour.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, Signal
from PySide6.QtGui import QOpenGLContext, QPainter, QPainterPath
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget

from hplayer.engine.protocol import EngineProtocol
from hplayer.ui import theme

GL_COLOR_BUFFER_BIT = 0x4000


def _px(logical: int, dpr: float) -> int:
    """logical * dpr rounded half up (what Qt's QSize * qreal / qRound gives for the widget's FBO), at least 1."""
    return max(1, int(math.floor(logical * dpr + 0.5)))


def fbo_size(w: int, h: int, dpr: float) -> tuple[int, int]:
    """Size in real pixels of the framebuffer QOpenGLWidget allocates for a widget of w x h logical pixels at
    device pixel ratio `dpr` (1, 1.25, 1.5, 2 ...). mpv must render exactly this size to be sharp."""
    if dpr <= 0:
        dpr = 1.0
    return _px(w, dpr), _px(h, dpr)


class CornerMask(QWidget):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.radius = theme.RADIUS_VIDEO

    def set_radius(self, r: int) -> None:
        self.radius = r
        self.setVisible(r > 0)
        self.update()

    def paintEvent(self, _e) -> None:
        if self.radius <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        outer = QPainterPath()
        outer.addRect(QRectF(self.rect()))
        inner = QPainterPath()
        inner.addRoundedRect(QRectF(self.rect()), self.radius, self.radius)
        p.fillPath(outer.subtracted(inner), theme.BG)


class VideoSurface(QOpenGLWidget):
    clicked = Signal()            # single click (release) on the video
    double_clicked = Signal()
    resized = Signal(int, int)    # logical width, height
    left_pressed = Signal(QPoint)    # left button down on the video (local pos); not for the 2nd press of a double click
    left_moved = Signal(QPoint)      # mouse moved while the left button is down
    left_released = Signal()         # left button up; emitted before clicked / after a double click
    dpr_changed = Signal(float)      # the widget moved to a screen with another device pixel ratio

    def __init__(self, engine: EngineProtocol, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(320, 180)
        self.mask = CornerMask(self)
        self._gl_ready = False
        self._skip_release = False
        self._dpr_seen: float | None = None         # dpr of the last render / change notification
        self.last_render_size: tuple[int, int] | None = None   # (w, h) in real pixels handed to mpv last
        self._screen_hooked = None                  # QWindow whose screenChanged we listen to
        engine.frame_ready.connect(self.update)

    # ---- GL ----
    def initializeGL(self) -> None:
        ctx = QOpenGLContext.currentContext()
        self.engine.attach_render(lambda name: int(ctx.getProcAddress(name)))
        self._gl_ready = True

    def paintGL(self) -> None:
        f = self.context().functions()
        f.glClearColor(0.0, 0.0, 0.0, 1.0)
        f.glClear(GL_COLOR_BUFFER_BIT)
        dpr = self.devicePixelRatioF()
        self._dpr_seen = dpr
        w, h = fbo_size(self.width(), self.height(), dpr)
        self.last_render_size = (w, h)
        self.engine.render(self.defaultFramebufferObject(), w, h)

    def resizeGL(self, w: int, h: int) -> None:
        pass

    # ---- device pixel ratio changes (window dragged between a 200 % and a 100 % monitor, scale changed) ----
    def event(self, e) -> bool:
        t = e.type()
        if t == QEvent.Type.DevicePixelRatioChange or t == QEvent.Type.ScreenChangeInternal:
            r = super().event(e)            # QOpenGLWidget recreates its FBO at the new size here
            self.on_screen_changed()
            return r
        return super().event(e)

    def showEvent(self, e) -> None:
        super().showEvent(e)
        wh = self.window().windowHandle() if self.window() else None
        if wh is not None and wh is not self._screen_hooked:
            self._screen_hooked = wh
            wh.screenChanged.connect(lambda _s: self.on_screen_changed())

    def on_screen_changed(self) -> None:
        """Forget every cached pixel size and repaint at the current ratio. Painted UI (icons are vectors, the
        thumbnails are drawn straight from QImage, fonts are logical-size) keeps nothing in pixels, so what
        has to be dropped is our render size; the next paintGL recomputes it from devicePixelRatioF()."""
        dpr = self.devicePixelRatioF()
        changed = self._dpr_seen is None or abs(dpr - self._dpr_seen) > 1e-9
        self._dpr_seen = None
        self.last_render_size = None
        if changed:
            self.dpr_changed.emit(dpr)
        self.update()

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.mask.setGeometry(self.rect())
        self.mask.raise_()
        self.resized.emit(self.width(), self.height())

    def shutdown_render(self) -> None:
        """Release mpv's render context with the GL context current (call before closing)."""
        if self._gl_ready:
            self.makeCurrent()
            self.engine.detach_render()
            self.doneCurrent()
            self._gl_ready = False

    # ---- input: keys propagate to the main window; clicks are reported ----
    def keyPressEvent(self, e) -> None:
        e.ignore()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.left_released.emit()
            if self._skip_release:
                self._skip_release = False
            else:
                self.clicked.emit()
        e.accept()

    def mouseDoubleClickEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self._skip_release = True
            self.double_clicked.emit()
        e.accept()

    def mousePressEvent(self, e) -> None:
        if e.button() == Qt.MouseButton.LeftButton:
            self.left_pressed.emit(e.position().toPoint())
        e.accept()

    def mouseMoveEvent(self, e) -> None:
        if e.buttons() & Qt.MouseButton.LeftButton:
            self.left_moved.emit(e.position().toPoint())
        super().mouseMoveEvent(e)
