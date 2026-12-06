"""HiDPI: mpv must render at the framebuffer's real pixel size (logical x devicePixelRatio), also after the
window moves to a screen with another ratio. Sub margins stay in logical px (the controls are logical px)."""
import pytest

from hplayer.core.sub_layout import CONTROLS_PX, DEFAULT_SUB_MARGIN, sub_margin
from hplayer.ui.video_surface import fbo_size
from tests.test_ui_mainwindow import Env


@pytest.mark.parametrize("w,h,dpr,exp", [
    (1280, 800, 1.0, (1280, 800)),
    (1280, 800, 1.25, (1600, 1000)),
    (1280, 800, 1.5, (1920, 1200)),
    (1280, 800, 2.0, (2560, 1600)),
    (1280, 800, 2.5, (3200, 2000)),
    (1280, 800, 3.0, (3840, 2400)),
    (1001, 563, 1.25, (1251, 704)),      # 1251.25 -> 1251, 703.75 -> 704
    (1001, 563, 1.5, (1502, 845)),       # 1501.5 -> 1502 (half rounds up, like qRound), 844.5 -> 845
    (999, 561, 2.0, (1998, 1122)),
    (333, 187, 2.5, (833, 468)),         # 832.5 -> 833, 467.5 -> 468
    (321, 181, 3.0, (963, 543)),
    (1, 1, 1.25, (1, 1)),
    (0, 0, 2.0, (1, 1)),                 # never a zero-size render
])
def test_fbo_size(w, h, dpr, exp):
    assert fbo_size(w, h, dpr) == exp


def test_fbo_size_bad_dpr_falls_back_to_1():
    assert fbo_size(640, 360, 0) == (640, 360)


@pytest.fixture
def env(qtbot, tmp_path):
    return Env(qtbot, tmp_path)


def renders(env):
    return [a for a, k in env.eng.of("render")]


def paint(env):
    env.eng.clear_calls()
    env.win.surface.grabFramebuffer()      # runs paintGL with the GL context current
    return renders(env)


def test_paint_renders_at_logical_times_dpr(env, monkeypatch):
    s = env.win.surface
    monkeypatch.setattr(s, "devicePixelRatioF", lambda: 2.0)
    calls = paint(env)
    assert calls, "paintGL did not call engine.render"
    fbo, w, h = calls[-1]
    assert (w, h) == (s.width() * 2, s.height() * 2)
    assert s.last_render_size == (w, h)


def test_paint_fractional_dpr_rounds(env, monkeypatch):
    s = env.win.surface
    monkeypatch.setattr(s, "devicePixelRatioF", lambda: 1.5)
    _, w, h = paint(env)[-1]
    assert (w, h) == fbo_size(s.width(), s.height(), 1.5)


def test_dpr_change_rerenders_at_new_size_and_clears_caches(env, monkeypatch, qtbot):
    s = env.win.surface
    monkeypatch.setattr(s, "devicePixelRatioF", lambda: 2.0)
    _, w2, h2 = paint(env)[-1]
    assert (w2, h2) == (s.width() * 2, s.height() * 2) and s.last_render_size == (w2, h2)

    seen = []
    s.dpr_changed.connect(seen.append)
    monkeypatch.setattr(s, "devicePixelRatioF", lambda: 1.0)     # the window moved to the 100 % monitor
    s.on_screen_changed()
    assert s.last_render_size is None and s._dpr_seen is None    # caches dropped
    assert seen == [1.0]
    _, w1, h1 = paint(env)[-1]
    assert (w1, h1) == (s.width(), s.height()) and s.last_render_size == (w1, h1)


def test_screen_change_event_calls_handler(env, monkeypatch):
    from PySide6.QtCore import QEvent
    from PySide6.QtWidgets import QApplication
    s = env.win.surface
    hits = []
    monkeypatch.setattr(s, "on_screen_changed", lambda: hits.append(1))
    QApplication.sendEvent(s, QEvent(QEvent.Type.ScreenChangeInternal))
    QApplication.sendEvent(s, QEvent(QEvent.Type.DevicePixelRatioChange))
    assert len(hits) == 2


def test_sub_margin_uses_logical_px_independent_of_dpr():
    # CONTROLS_PX (56+14+30) and the video height are both logical px, so the ratio is the same at any DPR:
    # a 200 % screen reports the same logical height (800) as a 100 % one, hence the same margin.
    assert sub_margin(True, 800) == round(CONTROLS_PX * 720 / 800) == 90
    assert sub_margin(False, 800) == DEFAULT_SUB_MARGIN
    # feeding physical px by mistake would halve the margin: guard the unit used by the window
    assert sub_margin(True, 1600) != sub_margin(True, 800)


def test_window_feeds_logical_height_to_controller(env):
    env.eng.clear_calls()
    env.win.surface.resized.emit(1000, 640)
    assert env.ctrl._last_margin == sub_margin(env.win.vis.visible, 640)
