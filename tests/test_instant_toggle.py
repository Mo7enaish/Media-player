"""Instant play/pause (toggle on key / button PRESS, YouTube-style) + the centre play/pause flash.

User request 2026-12-08: Space toggles on press (hold > 0.3 s = resume + 2x, release restores, never toggles);
a left click toggles on press, a double-click is fullscreen + toggle back (net state unchanged);
a 96 px flash with the new state's icon on every user toggle (not on hold, not programmatic, not in audio mode).
"""
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QColor, QImage, QKeyEvent, QRegion
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from hplayer.core.types import PlayState
from hplayer.ui import motion, theme
from tests.test_audio_stage import AEnv
from tests.test_ui_mainwindow import env as wenv  # noqa: F401  (fixture)

HOLD = 40
WAIT = 160


@pytest.fixture
def env(wenv):
    wenv.win.hold_ms = HOLD
    return wenv


@pytest.fixture
def aenv(qtbot, tmp_path):
    e = AEnv(qtbot, tmp_path)
    e.win.hold_ms = HOLD
    return e


def kev(kind, key=Qt.Key.Key_Space, auto=False):
    return QKeyEvent(kind, int(key), Qt.KeyboardModifier.NoModifier, 0, 0, 0, "", auto)


def kdown(e, key=Qt.Key.Key_Space, auto=False):
    QApplication.sendEvent(e.win, kev(QEvent.Type.KeyPress, key, auto))


def kup(e, key=Qt.Key.Key_Space, auto=False):
    QApplication.sendEvent(e.win, kev(QEvent.Type.KeyRelease, key, auto))


def mdown(e, p=QPoint(300, 200)):
    QTest.mousePress(e.win.surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)


def mup(e, p=QPoint(300, 200)):
    QTest.mouseRelease(e.win.surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)


def spd(e):
    return [a[0] for a, k in e.eng.of("set_speed")]


def acts(e):
    return [n for n in e.eng.names() if n in ("pause", "play")]


# ---------------- Space ----------------
def test_space_press_toggles_immediately_release_does_nothing(env, qtbot):
    env.open()
    kdown(env)
    assert acts(env) == ["pause"]                       # on PRESS, no wait
    kup(env)
    assert acts(env) == ["pause"] and spd(env) == []
    qtbot.wait(WAIT)
    assert acts(env) == ["pause"] and spd(env) == []


def test_space_hold_while_playing_resumes_and_boosts_then_restores(env, qtbot):
    env.open()
    kdown(env)
    assert acts(env) == ["pause"]
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    assert acts(env) == ["pause", "play"] and env.ctrl._state == PlayState.PLAYING
    kup(env)
    assert spd(env) == [2.0, 1.0] and acts(env) == ["pause", "play"]      # release: speed back, no toggle


def test_space_hold_while_paused_press_resumes_then_boosts(env, qtbot):
    env.open()
    env.ctrl.toggle_pause()
    env.eng.clear_calls()
    kdown(env)
    assert acts(env) == ["play"]
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    assert acts(env) == ["play"]                        # already playing: the hold does not toggle again
    kup(env)
    assert spd(env) == [2.0, 1.0] and acts(env) == ["play"]


def test_space_autorepeat_ignored(env, qtbot):
    env.open()
    kdown(env)
    for _ in range(5):
        kdown(env, auto=True)
        kup(env, auto=True)
    assert acts(env) == ["pause"]
    kup(env)
    assert acts(env) == ["pause"]


@pytest.mark.parametrize("real", [2.0, 4.0])
def test_space_hold_at_2x_or_faster_no_boost_never_toggles_on_release(env, qtbot, real):
    env.open()
    env.ctrl.set_speed(real)
    env.eng.clear_calls()
    kdown(env)
    qtbot.wait(WAIT)
    assert acts(env) == ["pause", "play"] and spd(env) == []     # press paused, the hold resumed; no boost
    kup(env)
    assert acts(env) == ["pause", "play"] and spd(env) == []


# ---------------- mouse ----------------
def test_click_toggles_on_press_immediately(env, qtbot):
    env.open()
    mdown(env)
    assert acts(env) == ["pause"]
    mup(env)
    qtbot.wait(WAIT)
    assert acts(env) == ["pause"] and spd(env) == []


def test_double_click_fullscreen_and_net_play_state_unchanged_one_flash(env, qtbot):
    env.open()
    motion.driver().forced = False
    n0 = env.win.flash.count
    mdown(env)                  # what Windows sends: press, release, double-click (replaces the 2nd press), release
    mup(env)
    QTest.mouseDClick(env.win.surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(300, 200))
    assert env.win.isFullScreen()
    assert acts(env) == ["pause", "play"] and env.ctrl._state == PlayState.PLAYING
    assert env.win.flash.count == n0 + 1                # one flash only (the toggle back is silent)
    qtbot.wait(WAIT)
    assert acts(env) == ["pause", "play"]


def test_double_click_after_a_hold_does_not_toggle_back(env, qtbot):
    """press-hold-release then a quick second press inside the double-click interval arrives as a double-click:
    the hold already settled the play state, so no toggle back."""
    env.open()
    mdown(env)
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    mup(env)
    env.eng.clear_calls()
    env.win.surface.double_clicked.emit()
    assert env.win.isFullScreen() and acts(env) == []


def test_mouse_hold_resumes_and_boosts_release_restores(env, qtbot):
    env.open()
    mdown(env)
    assert acts(env) == ["pause"]
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    assert acts(env) == ["pause", "play"]
    mup(env)
    assert spd(env) == [2.0, 1.0] and acts(env) == ["pause", "play"]
    qtbot.wait(WAIT)
    assert acts(env) == ["pause", "play"] and not env.win.isFullScreen()


def test_mouse_hold_when_paused(env, qtbot):
    env.open()
    env.ctrl.toggle_pause()
    env.eng.clear_calls()
    mdown(env)
    assert acts(env) == ["play"]
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    mup(env)
    assert acts(env) == ["play"] and spd(env) == [2.0, 1.0]


def test_drag_beyond_slop_is_not_a_toggle(env, qtbot):
    env.open()
    mdown(env)
    assert acts(env) == ["pause"]
    env.win.surface.left_moved.emit(QPoint(300, 200) + QPoint(theme.HOLD_SLOP_PX + 5, 0))
    assert acts(env) == ["pause", "play"]               # the press toggle is taken back: net state unchanged
    qtbot.wait(WAIT)
    mup(env)
    assert acts(env) == ["pause", "play"] and spd(env) == []
    assert env.win.flash.isHidden()


def test_controls_never_toggle(env, qtbot):
    env.open()
    QTest.mousePress(env.win.overlay.timeline, Qt.MouseButton.LeftButton)
    QTest.mouseRelease(env.win.overlay.timeline, Qt.MouseButton.LeftButton)
    qtbot.wait(WAIT)
    assert acts(env) == []


# ---------------- flash: when ----------------
def test_flash_on_space_click_menu_and_media_key(env):
    env.open()
    f = env.win.flash
    kdown(env)
    kup(env)
    assert f.count == 1 and f.kind == "pause"
    mdown(env)
    mup(env)
    assert f.count == 2 and f.kind == "play"
    env.win._on_header_choice("playpause")
    assert f.count == 3 and f.kind == "pause"
    kdown(env, Qt.Key.Key_MediaTogglePlayPause)
    assert f.count == 4 and f.kind == "play" and acts(env)[-1] == "play"


def test_flash_icon_follows_new_state_and_restarts(env):
    env.open()
    f = env.win.flash
    kdown(env)
    kup(env)
    assert f.kind == "pause" and f.isVisible()
    kdown(env)
    kup(env)
    assert f.kind == "play" and f.count == 2 and f.isVisible()


def test_no_flash_on_hold_start_and_hold_cancels_running_flash(env, qtbot):
    env.open()
    f = env.win.flash
    kdown(env)
    assert f.count == 1 and f.isVisible()
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    assert f.count == 1 and f.isHidden()                # the hold took over: the pause flash is gone, no play flash
    kup(env)
    assert f.count == 1


def test_no_flash_for_programmatic_changes(env):
    env.open()
    f = env.win.flash
    env.eng.fake_paused(True)
    env.eng.fake_paused(False)
    env.ctrl.frame_step()
    env.ctrl.stop()
    assert f.count == 0 and f.isHidden()


def test_no_flash_when_nothing_to_toggle(env):
    kdown(env)
    kup(env)
    assert env.win.flash.count == 0


def test_no_flash_in_audio_mode(aenv):
    aenv.open()
    aenv.ready()
    aenv.play()
    assert aenv.ctrl.audio_mode
    aenv.eng.clear_calls()
    kdown(aenv)
    kup(aenv)
    assert "pause" in aenv.eng.names()
    assert aenv.win.flash.count == 0


def test_flash_does_not_show_controls_and_takes_no_mouse(env):
    env.open()
    f = env.win.flash
    assert f.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    before = env.win.vis.visible
    f.flash(False)
    assert env.win.vis.visible == before


def test_replay_from_ended_flashes_play(env):
    env.open()
    env.eng.fake_eof()
    assert env.ctrl._state == PlayState.ENDED
    kdown(env)
    kup(env)
    assert env.win.flash.kind == "play" and env.win.flash.count == 1


# ---------------- flash: motion ----------------
def test_flash_animation_timeline(env):
    clk = motion.ManualClock()
    motion.driver().forced = True
    env.open()
    f = env.win.flash
    f.flash(False)
    assert f.isVisible() and f.alpha() == 0.0 and f.scale() == pytest.approx(theme.FLASH_SCALE_FROM)
    clk.advance(theme.FLASH_IN_MS)
    assert f.alpha() == pytest.approx(1.0) and f.scale() == pytest.approx(1.0)
    clk.advance(theme.FLASH_OUT_MS / 2)
    assert 0.0 < f.alpha() < 1.0 and 1.0 < f.scale() < theme.FLASH_SCALE_TO
    clk.advance(theme.FLASH_OUT_MS)
    assert f.isHidden()


def test_flash_restart_mid_flight(env):
    clk = motion.ManualClock()
    motion.driver().forced = True
    env.open()
    f = env.win.flash
    f.flash(True)
    clk.advance(theme.FLASH_IN_MS + 100)
    f.flash(False)
    assert f.kind == "play" and f.alpha() == 0.0
    clk.advance(theme.FLASH_IN_MS)
    assert f.alpha() == pytest.approx(1.0)


def test_flash_motion_off_is_static_then_hides(env, qtbot):
    motion.driver().forced = False
    env.open()
    f = env.win.flash
    f.flash(False)
    assert f.isVisible() and f.alpha() == 1.0 and f.scale() == 1.0     # no motion, shown as the end state
    qtbot.wait(theme.FLASH_OUT_MS // 2)
    assert f.isVisible()
    qtbot.waitUntil(f.isHidden, timeout=1500)


# ---------------- flash: geometry ----------------
def _render(f, dpr):
    img = QImage(int(f.width() * dpr), int(f.height() * dpr), QImage.Format.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    img.fill(0)
    f.render(img, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)     # no window background
    return img


def _extent(img, pred):
    xs, ys = [], []
    for y in range(img.height()):
        for x in range(img.width()):
            if pred(img.pixelColor(x, y)):
                xs.append(x)
                ys.append(y)
    return (min(xs), max(xs), min(ys), max(ys)) if xs else None


@pytest.mark.parametrize("dpr", [1.0, 2.0])
@pytest.mark.parametrize("pause", [True, False])
def test_flash_geometry_circle_96_icon_40_centred(env, dpr, pause):
    motion.driver().forced = False
    env.open()
    f = env.win.flash
    f.flash(pause)
    f._static_timer.stop()                              # keep the end state on screen while measuring
    img = _render(f, dpr)
    cx, cy = img.width() / 2, img.height() / 2
    circ = _extent(img, lambda c: c.alpha() > 10)
    w = circ[1] - circ[0] + 1
    h = circ[3] - circ[2] + 1
    assert abs(w - 96 * dpr) <= 2 and abs(h - 96 * dpr) <= 2
    assert abs((circ[0] + circ[1] + 1) / 2 - cx) <= 2 and abs((circ[2] + circ[3] + 1) / 2 - cy) <= 2
    icon = _extent(img, lambda c: c.red() > 200 and c.alpha() > 200)
    assert abs((icon[3] - icon[2] + 1) - 40 * dpr) <= 2
    assert abs((icon[2] + icon[3] + 1) / 2 - cy) <= 2
    # dark circle: centre-left edge pixel of the disc is dark 45 % black (premultiplied -> alpha ~115)
    edge = img.pixelColor(int(cx - 44 * dpr), int(cy))
    assert 100 <= edge.alpha() <= 130


def test_flash_tokens_are_the_users_values():
    assert theme.FLASH_D == 96 and theme.FLASH_ICON_PX == 40
    assert theme.FLASH_BG == QColor(0, 0, 0, round(0.45 * 255))
    assert (theme.FLASH_IN_MS, theme.FLASH_OUT_MS) == (120, 350)
    assert (theme.FLASH_SCALE_FROM, theme.FLASH_SCALE_TO) == (0.8, 1.1)
