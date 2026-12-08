"""Hold Space / hold the left mouse button = temporary 2x (controller rules + MainWindow gestures).

Timing since 2026-12-08: the press toggles at once; still down after hold_ms = resume (if the press paused) + 2x;
the release restores the speed and never toggles. The instant-toggle gestures are in tests/test_instant_toggle.py."""
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hplayer.core.store import FolderSettings
from hplayer.ui import theme
from tests.fakes import A1, A2, S1
from tests.test_controller_playback import Env as CEnv
from tests.test_ui_mainwindow import env as wenv  # noqa: F401  (fixture)

HOLD_IND = "2\u00d7 \u25b8\u25b8"      # persistent top-centre indicator (user request 2026-12-06)


def ind(e):
    """show/clear indicator calls in order: "show" / "clear"."""
    e = getattr(e, "eng", e)
    return ["show" if n == "show_hold_indicator" else "clear" for n in e.names()
            if n in ("show_hold_indicator", "clear_hold_indicator")]


# ---------------- controller ----------------
@pytest.fixture
def cenv(tmp_path):
    e = CEnv(tmp_path)
    yield e
    e.store.close()


def speeds(e):
    return [a[0] for a, k in e.eng.of("set_speed")]


def playing(e, name="a.mp4", **kw):
    e.start(e.file(name, **kw))
    e.eng.clear_calls()
    return e


def test_boost_applies_2x_keeps_real_speed_and_restores(cenv):
    playing(cenv)
    cenv.ctrl.set_speed(1.5)
    cenv.eng.clear_calls()
    n_states = len(cenv.states)
    assert cenv.ctrl.begin_hold_boost() is True
    assert speeds(cenv) == [2.0] and cenv.ctrl.hold_boost_active
    assert cenv.eng.of("show_osd") == [] and cenv.eng.of("show_hold_indicator") == [((HOLD_IND,), {})]
    assert ind(cenv) == ["show"]
    assert len(cenv.states) == n_states                    # no state / badge update
    cenv.ctrl.end_hold_boost()
    assert ind(cenv) == ["show", "clear"]
    cenv.ctrl.end_hold_boost()
    assert ind(cenv) == ["show", "clear"]                  # a second release clears nothing again
    assert speeds(cenv) == [2.0, 1.5] and not cenv.ctrl.hold_boost_active
    cenv.ctrl.speed_up()                                   # works from the real speed (1.5 -> 1.75)
    assert speeds(cenv)[-1] == 1.75
    assert cenv.states[-1].speed == 1.75


def test_boost_does_not_touch_store_or_folder_settings(cenv, monkeypatch):
    playing(cenv)
    calls = []
    monkeypatch.setattr(cenv.ctrl, "_remember", lambda **kw: calls.append(kw))
    puts = []
    orig = cenv.store.put_folder_settings
    monkeypatch.setattr(cenv.store, "put_folder_settings", lambda fs: (puts.append(fs), orig(fs)))
    cenv.ctrl.begin_hold_boost()
    cenv.ctrl.end_hold_boost()
    assert calls == [] and puts == []
    assert cenv.store.get_folder_settings(str(cenv.tmp)) is None
    cenv.ctrl.begin_hold_boost()
    cenv.ctrl.shutdown()                                    # shutdown while boosted: saved data has no 2x
    assert cenv.store.get_folder_settings(str(cenv.tmp)) is None


@pytest.mark.parametrize("real", [2.0, 3.0, 4.0])
def test_boost_is_noop_at_2x_or_faster(cenv, real):
    playing(cenv)
    cenv.ctrl.set_speed(real)
    cenv.eng.clear_calls()
    assert cenv.ctrl.begin_hold_boost() is False
    assert cenv.eng.calls == []
    cenv.ctrl.end_hold_boost()
    assert cenv.eng.calls == []


def test_boost_noop_when_paused_loading_prompt_or_idle(cenv):
    assert cenv.ctrl.begin_hold_boost() is False                         # idle
    p = cenv.file()
    cenv.ctrl.open(p)
    assert cenv.ctrl.begin_hold_boost() is False                         # loading
    cenv.eng.fake_loaded(3600.0, [A1, A2], [S1], 1, 1)
    cenv.eng.clear_calls()
    cenv.ctrl.toggle_pause()
    assert cenv.ctrl.begin_hold_boost() is False                         # paused
    assert speeds(cenv) == []
    cenv.ctrl.stop()
    cenv.seed(p)
    cenv.ctrl.open(p)
    cenv.eng.fake_loaded(3600.0, [A1], [], 1, None)
    assert cenv.prompts and cenv.ctrl.begin_hold_boost() is False        # resume prompt open


def _boosted(cenv):
    playing(cenv)
    assert cenv.ctrl.begin_hold_boost()
    cenv.eng.clear_calls()


def test_restore_on_stop(cenv):
    _boosted(cenv)
    cenv.ctrl.stop()
    assert speeds(cenv)[:1] == [1.0] and not cenv.ctrl.hold_boost_active
    assert ind(cenv)[-1:] == ["clear"]


def test_restore_on_file_change(cenv):
    _boosted(cenv)
    cenv.ctrl.open(cenv.file("b.mp4"))
    assert speeds(cenv) == [1.0] and not cenv.ctrl.hold_boost_active
    assert ind(cenv)[-1:] == ["clear"]


def test_restore_on_eof(cenv):
    _boosted(cenv)
    cenv.eng.fake_eof()
    assert speeds(cenv) == [1.0] and ind(cenv)[-1:] == ["clear"]


def test_restore_on_pause_and_frame_step(cenv):
    _boosted(cenv)
    cenv.eng.fake_paused(True)
    assert speeds(cenv) == [1.0] and not cenv.ctrl.hold_boost_active
    playing(cenv, "c.mp4")
    cenv.ctrl.begin_hold_boost()
    cenv.eng.clear_calls()
    cenv.ctrl.frame_step()
    assert speeds(cenv) == [1.0]


def test_restore_on_shutdown_and_failure(cenv):
    _boosted(cenv)
    cenv.ctrl.shutdown()
    assert speeds(cenv) == [1.0] and ind(cenv)[-1:] == ["clear"]
    cenv2 = cenv
    playing(cenv2, "d.mp4")
    cenv2.ctrl.begin_hold_boost()
    cenv2.eng.clear_calls()
    cenv2.eng.fake_error()                                  # hw fallback reload
    assert speeds(cenv2)[:1] == [1.0] and ind(cenv2)[-1:] == ["clear"]


def test_explicit_speed_choice_during_hold_wins(cenv):
    _boosted(cenv)
    cenv.ctrl.set_speed(1.25)
    assert ind(cenv)[-1:] == ["clear"]                      # the explicit choice also removes the indicator
    cenv.ctrl.end_hold_boost()
    assert speeds(cenv) == [1.25]                           # the release does not overwrite the choice


def test_new_file_keeps_folder_speed_not_boost(cenv):
    p = cenv.file("a.mp4")
    cenv.store.put_folder_settings(FolderSettings(str(cenv.tmp).lower() if False else str(cenv.tmp), speed=1.5))
    cenv.ctrl.open(p)
    cenv.eng.fake_loaded(3600.0, [A1], [], 1, None)
    cenv.ctrl.begin_hold_boost()
    cenv.ctrl.open(cenv.file("b.mp4"))
    assert speeds(cenv)[-1] == 1.5


# ---------------- window ----------------
HOLD = 40            # hold_ms used by the window tests
WAIT = 160


@pytest.fixture
def env(wenv):
    wenv.win.hold_ms = HOLD
    return wenv


def pos(env):
    return QPoint(300, 200)


def key_ev(kind, key=Qt.Key.Key_Space, vk=0, auto=False, mods=Qt.KeyboardModifier.NoModifier):
    return QKeyEvent(kind, int(key), mods, 0, vk, 0, "", auto)


def kdown(env, **kw):
    QApplication.sendEvent(env.win, key_ev(QEvent.Type.KeyPress, **kw))


def kup(env, **kw):
    QApplication.sendEvent(env.win, key_ev(QEvent.Type.KeyRelease, **kw))


def spd(env):
    return [a[0] for a, k in env.eng.of("set_speed")]


def test_space_tap_toggles_pause_on_press(env, qtbot):
    env.open()
    kdown(env)
    assert env.eng.count("pause") == 1 and spd(env) == []
    kup(env)
    assert env.eng.count("pause") == 1 and spd(env) == []
    qtbot.wait(WAIT)
    assert spd(env) == []                                   # no stray boost after the tap


def test_space_hold_boosts_then_restores_without_toggle(env, qtbot):
    env.open()
    kdown(env)
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    assert ind(env.eng) == ["show"] and env.ctrl._speed == 1.0
    kup(env)
    assert spd(env) == [2.0, 1.0] and ind(env.eng) == ["show", "clear"]
    assert env.eng.count("pause") == 1 and env.eng.count("play") == 1      # press paused, the hold resumed; release: none
    assert env.ctrl._speed == 1.0


def test_space_autorepeat_is_ignored(env, qtbot):
    env.open()
    kdown(env)
    for _ in range(5):
        kdown(env, auto=True)
        kup(env, auto=True)
    kup(env)
    assert env.eng.count("pause") == 1                      # one tap, not one per repeat
    env.ctrl.toggle_pause()
    env.eng.clear_calls()
    kdown(env)
    assert env.eng.count("pause") == 1
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    kdown(env, auto=True)
    kup(env, auto=True)
    assert spd(env) == [2.0]                                # a repeat release does not end the hold
    kup(env)
    assert spd(env) == [2.0, 1.0] and env.eng.count("play") == 1 and env.eng.count("pause") == 1


def _set_mode(env, mode):
    env.open()
    if mode == "paused":
        env.ctrl.toggle_pause()
    elif mode != "1x":
        env.ctrl.set_speed(float(mode.rstrip("x")))
    env.eng.clear_calls()


def _counts(env):
    return env.eng.count("pause"), env.eng.count("play")


@pytest.mark.parametrize("mode", ["1x", "2x", "4x", "paused"])
def test_space_release_after_hold_never_toggles(env, qtbot, mode):
    """HOLD rule: the hold ensures playing; the release of a hold never pauses / plays, boost or not."""
    _set_mode(env, mode)
    kdown(env)
    qtbot.wait(WAIT)
    before = _counts(env)
    assert env.ctrl._state.name == "PLAYING"
    kup(env)
    assert _counts(env) == before


@pytest.mark.parametrize("mode", ["1x", "2x", "4x", "paused"])
def test_space_tap_still_toggles_in_every_mode(env, qtbot, mode):
    _set_mode(env, mode)
    kdown(env)
    assert env.eng.count("pause" if mode != "paused" else "play") == 1
    kup(env)
    assert env.eng.count("pause" if mode != "paused" else "play") == 1


def test_arabic_layout_physical_space(env, qtbot):
    env.open()
    # Arabic layout: key() unknown, text empty, but the virtual key is still VK_SPACE
    kdown(env, key=Qt.Key.Key_unknown, vk=0x20)
    kup(env, key=Qt.Key.Key_unknown, vk=0x20)
    assert env.eng.count("pause") == 1
    env.ctrl.toggle_pause()
    env.eng.clear_calls()
    kdown(env, key=Qt.Key.Key_unknown, vk=0x20)
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    kdown(env, key=Qt.Key.Key_unknown, vk=0x20, auto=True)
    kup(env, key=Qt.Key.Key_unknown, vk=0x20)
    assert spd(env) == [2.0, 1.0] and env.eng.count("play") == 1


def test_hold_counts_as_overlay_activity(env, qtbot):
    env.open()
    env.tick(10.0)
    kdown(env)
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    assert env.win.vis.visible
    kup(env)


def test_modifier_space_combos_unchanged(env):
    env.open()
    kdown(env, mods=Qt.KeyboardModifier.ControlModifier)
    kup(env, mods=Qt.KeyboardModifier.ControlModifier)
    assert env.eng.count("pause") == 0


# ---- mouse ----
def mdown(env, p=None):
    QTest.mousePress(env.win.surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p or pos(env))


def mup(env, p=None):
    QTest.mouseRelease(env.win.surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p or pos(env))


def test_mouse_hold_boosts_and_release_neither_pauses_nor_clicks(env, qtbot):
    env.open()
    env.win.surface.double_clicked.connect(lambda: env.__dict__.setdefault("dbl", True))
    mdown(env)
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    assert ind(env.eng) == ["show"]
    mup(env)
    assert spd(env) == [2.0, 1.0]
    qtbot.wait(WAIT)
    assert env.eng.count("pause") == 1 and env.eng.count("play") == 1       # press paused, hold resumed, release: none
    assert not env.win.isFullScreen()
    assert env.ctrl._speed == 1.0


def test_mouse_hold_then_quick_click_still_works(env, qtbot):
    env.open()
    mdown(env)
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    mup(env)
    env.eng.clear_calls()
    QTest.mouseClick(env.win.surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos(env))
    assert env.eng.count("pause") == 1


def test_tap_click_toggles_on_press(env, qtbot):
    env.open()
    mdown(env)
    assert env.eng.count("pause") == 1
    mup(env)
    qtbot.wait(WAIT)
    assert env.eng.count("pause") == 1 and spd(env) == []


def test_double_click_fullscreen_keeps_play_state(env, qtbot):
    env.open()
    mdown(env)
    mup(env)
    QTest.mouseDClick(env.win.surface, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos(env))
    assert env.win.isFullScreen()
    qtbot.wait(WAIT)
    assert env.eng.count("pause") == 1 and env.eng.count("play") == 1 and spd(env) == []


def test_drag_beyond_slop_cancels_hold(env, qtbot):
    env.open()
    mdown(env)
    env.win.surface.left_moved.emit(pos(env) + QPoint(theme.HOLD_SLOP_PX + 5, 0))
    qtbot.wait(WAIT)
    assert spd(env) == []
    mup(env)
    assert env.ctrl._state.name == "PLAYING"                # the press toggle was taken back


def test_small_movement_within_slop_keeps_hold(env, qtbot):
    env.open()
    mdown(env)
    env.win.surface.left_moved.emit(pos(env) + QPoint(2, 2))
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    mup(env)
    assert spd(env) == [2.0, 1.0]


@pytest.mark.parametrize("mode", ["1x", "2x", "4x", "paused"])
def test_mouse_release_after_hold_never_toggles(env, qtbot, mode):
    _set_mode(env, mode)
    mdown(env)
    qtbot.wait(WAIT)
    before = (env.eng.count("pause"), env.eng.count("play"))
    assert env.ctrl._state.name == "PLAYING"
    mup(env)
    qtbot.wait(WAIT)
    assert (env.eng.count("pause"), env.eng.count("play")) == before


@pytest.mark.parametrize("mode", ["1x", "2x", "4x", "paused"])
def test_mouse_tap_still_clicks_in_every_mode(env, qtbot, mode):
    _set_mode(env, mode)
    mdown(env)
    assert env.eng.count("pause" if mode != "paused" else "play") == 1
    mup(env)


def test_mouse_press_on_controls_does_not_start_hold(env, qtbot):
    env.open()
    c = env.win.overlay.controls
    QTest.mousePress(c.timeline if hasattr(c, "timeline") else env.win.overlay.timeline,
                     Qt.MouseButton.LeftButton)
    qtbot.wait(WAIT)
    assert spd(env) == []
    QTest.mouseRelease(env.win.overlay.timeline, Qt.MouseButton.LeftButton)


# ---- cancellation: always restore ----
def _hold_space(env, qtbot):
    env.open()
    kdown(env)
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)


def _assert_restored_and_release_inert(env):
    assert spd(env)[-1] == 1.0 and not env.ctrl.hold_boost_active
    assert ind(env.eng) == ["show", "clear"]                # indicator cleared by the cancel, not left behind
    before = (env.eng.count("pause"), env.eng.count("play"))
    kup(env)
    assert (env.eng.count("pause"), env.eng.count("play")) == before        # the release after a cancel does nothing
    assert spd(env).count(2.0) == 1


def test_focus_loss_restores(env, qtbot):
    _hold_space(env, qtbot)
    QApplication.sendEvent(env.win.surface, QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.OtherFocusReason))
    _assert_restored_and_release_inert(env)


def test_window_deactivate_restores(env, qtbot, monkeypatch):
    _hold_space(env, qtbot)
    monkeypatch.setattr(env.win, "isActiveWindow", lambda: False)
    QApplication.sendEvent(env.win, QEvent(QEvent.Type.ActivationChange))
    _assert_restored_and_release_inert(env)


def test_menu_open_restores(env, qtbot):
    _hold_space(env, qtbot)
    env.win.open_overlay_menu("settings")
    _assert_restored_and_release_inert(env)


def test_fullscreen_toggle_restores(env, qtbot):
    _hold_space(env, qtbot)
    env.win.toggle_fullscreen()
    _assert_restored_and_release_inert(env)


def test_stop_and_file_end_restore_then_release_inert(env, qtbot):
    _hold_space(env, qtbot)
    env.eng.fake_eof()
    assert spd(env)[-1] == 1.0
    before = (env.eng.count("pause"), env.eng.count("play"))
    kup(env)
    assert (env.eng.count("pause"), env.eng.count("play")) == before
    env.eng.clear_calls()
    env.open("b.mkv")
    kdown(env)
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    env.ctrl.stop()
    assert spd(env)[-1] == 1.0
    kup(env)


def test_mouse_hold_cancelled_release_is_inert(env, qtbot):
    env.open()
    mdown(env)
    qtbot.waitUntil(lambda: spd(env) == [2.0], timeout=1000)
    env.win.open_overlay_menu("settings")
    assert spd(env)[-1] == 1.0
    env.win.close_menus()
    before = (env.eng.count("pause"), env.eng.count("play"))
    mup(env)
    qtbot.wait(WAIT)
    assert (env.eng.count("pause"), env.eng.count("play")) == before


def test_close_while_holding_restores(env, qtbot):
    _hold_space(env, qtbot)
    env.win.close()
    assert spd(env)[-1] == 1.0


def test_hold_indicator_ass_is_top_centre_with_drawn_arrows():
    from hplayer.engine.player import hold_indicator_ass
    a = hold_indicator_ass(HOLD_IND)
    assert a.startswith("{" + chr(92) + "an8" + chr(92) + "pos(640,22)")        # top-centre, same margin as the OSD
    assert "Sora" in a and "2×" in a
    assert "▸" not in a and (chr(92) + "p1") in a                          # arrows are vector shapes
    assert a.count("m ") == 2                                                   # two triangles
