"""Audio mode control row (spec 13.15): no bottom overlay, the fixed control row and time row under the waveform, their
actions, speed pill, volume slider, fullscreen button, motion and the playlist panel rules."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hplayer.core.types import PlayState
from hplayer.ui import audio_layout as AL
from hplayer.ui import motion, theme
from tests.fakes import A1, A2
from tests.test_audio_stage import DUR, INFO, PEAKS, VIDEO, AEnv, mv, playlist_env

pytestmark = pytest.mark.usefixtures("qapp")


@pytest.fixture
def env(qtbot, tmp_path):
    return AEnv(qtbot, tmp_path)


def row(env):
    return env.stage.row


def btn(env, name):
    return row(env).b[name]


def click(w, pos=None):
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=pos or w.rect().center())


def idle():
    assert motion.driver().running() == 0, "something is still animating"


def calls(env):
    return [n for n in env.eng.names() if not n.endswith("level_meter")]


def apply(env):
    env.win._dirty = True
    env.win._apply_state()


def settle(env):
    env.clk.advance(1000)
    QApplication.processEvents()


# ======================================================================= no overlay in audio mode
def test_no_bottom_overlay_in_audio_mode_and_it_returns_for_video(env):
    env.open("a.mp3")
    env.ready()
    ov = env.win.overlay
    assert not ov.isVisible() and ov.target == 0.0
    env.win.vis._set(True, True)                     # activity: for video this would show it
    env.win.vis.key_pressed()
    QApplication.processEvents()
    assert not ov.isVisible()
    env.open("b.mp4", VIDEO)                         # a video file: the overlay is back, the row is gone
    env.win.vis.key_pressed()
    QApplication.processEvents()
    assert ov.isVisible() and ov.target == 1.0
    assert not env.stage.isVisible() and not any(w.isVisible() for w in row(env).widgets())
    env.open("c.mp3")                                # and gone again for the next audio file
    env.win.vis.key_pressed()
    QApplication.processEvents()
    assert not ov.isVisible()
    assert env.stage.isVisible() and btn(env, "play").isVisible()


def test_control_row_never_hides_after_the_idle_delay_and_the_cursor_stays(env):
    env.open("a.mp3")
    env.ready()
    env.play()
    env.win.vis.key_pressed()
    env.clock.advance(60)                            # far past the 2.5 s idle delay
    env.win._tick_ui()
    assert not env.win.vis.visible and not env.win.vis.cursor_visible
    QApplication.processEvents()
    for n in ("back", "play", "fwd", "gear", "fs"):
        assert btn(env, n).isVisible(), n
    assert row(env).volume.isVisible() and row(env).elapsed.isVisible() and row(env).total.isVisible()
    assert env.win.surface.cursor().shape() != Qt.CursorShape.BlankCursor
    assert env.wave.cursor().shape() == Qt.CursorShape.PointingHandCursor
    env.open("b.mp4", VIDEO)                         # video: the cursor hides again with the overlay
    env.win.vis._set(False, False)
    assert env.win.surface.cursor().shape() == Qt.CursorShape.BlankCursor


def test_no_cc_button_and_playlist_buttons_only_in_a_playlist(env):
    env.open("a.mp3")
    r = row(env)
    assert not hasattr(r, "cc") and "cc" not in r.b
    assert not r.b["prev"].isVisible() and not r.b["next"].isVisible() and not r.b["playlist"].isVisible()
    assert not r.b["audio"].isVisible()
    env.eng.fake_loaded(DUR, [A1, A2], [], 1, None)  # two audio tracks: the Audio track button appears at the top-right
    assert r.b["audio"].isVisible() and r.b["audio"].geometry().y() == 12


# ======================================================================= geometry
def check_geometry(env, playlist=False):
    st = env.stage
    lay = st.layout_now(wave=True)
    g = AL.row_geometry(lay, lay.stage_w, playlist, row(env)._audio_visible)
    for n, (x, y, w, h) in g.rects.items():
        if n == "volume":
            assert row(env).volume.geometry().topLeft() == QPoint(x, y)
            assert row(env).volume.height() == h
        else:
            assert btn(env, n).geometry().getRect() == (x, y, w, h), n
    assert env.wave.box() == (lay.box_x, lay.box_y, lay.box_w, lay.box_h)
    left, right = AL.time_row_span(lay, env.wave.dpr())
    el, tot = row(env).elapsed, row(env).total
    assert el.x() + theme.AUDIO_TIME_PAD == round(left) and tot.x() + tot.width() - theme.AUDIO_TIME_PAD == round(right)
    assert el.y() + theme.AUDIO_TIME_PAD == lay.times_y == tot.y() + theme.AUDIO_TIME_PAD


def test_widgets_follow_the_layout_regular_compact_fullscreen(env):
    env.open("a.mp3")
    env.ready()
    check_geometry(env)
    assert btn(env, "play").size().width() == 72 and btn(env, "back").size().width() == 52
    env.win.resize(640, 360)
    QApplication.processEvents()
    check_geometry(env)
    assert btn(env, "play").size().width() == 56 and btn(env, "back").size().width() == 44
    assert btn(env, "fs").geometry().right() + 1 == env.stage.width() - 6
    env.win.resize(1280, 800)
    env.win.toggle_fullscreen()
    QApplication.processEvents()
    try:
        assert env.stage.fullscreen
        check_geometry(env)
        assert btn(env, "play").size().width() == 72                       # never scaled up
        assert btn(env, "fs")._fullscreen
    finally:
        env.win.toggle_fullscreen()


def test_playlist_buttons_flank_and_panel_reflow(env):
    playlist_env(env)
    env.ready()
    r = row(env)
    assert r.b["prev"].isVisible() and r.b["next"].isVisible() and r.b["playlist"].isVisible()
    check_geometry(env, playlist=True)
    assert r.b["prev"].geometry().right() + 1 + 12 == r.b["back"].x()
    env.win.panel.open_panel()
    QApplication.processEvents()
    full = env.stage.width()
    assert env.stage.layout_now(wave=True).stage_w == full - theme.PANEL_W
    check_geometry(env, playlist=True)
    play = btn(env, "play")
    assert play.x() + play.width() / 2 == pytest.approx((full - theme.PANEL_W) / 2, abs=1)
    assert btn(env, "playlist").geometry().right() + 1 == full - theme.PANEL_W - 12
    assert env.win.panel.geometry().bottom() + 1 == env.win.surface.height() - 64        # docks 64 px above the bottom
    assert btn(env, "playlist")._fx.act.value == 1.0                                     # active background while open
    env.win.panel.close_panel()
    QApplication.processEvents()
    check_geometry(env, playlist=True)


def test_panel_overlaps_at_640_and_keeps_the_row(env):
    playlist_env(env)
    env.win.resize(640, 360)
    QApplication.processEvents()
    before = btn(env, "play").geometry()
    env.win.panel.open_panel()
    QApplication.processEvents()
    assert btn(env, "play").geometry() == before and env.stage.layout_now(wave=True).stage_w == 608
    assert env.win.panel.geometry().bottom() + 1 == env.win.surface.height() - 64


def test_panel_bottom_is_84_for_video_and_64_for_audio(env):
    env.open("b.mp4", VIDEO)
    assert env.win.panel.height() == env.win.surface.height() - theme.PANEL_BOTTOM
    env.open("a.mp3")
    assert env.win.panel.height() == env.win.surface.height() - 64
    env.open("c.mp4", VIDEO)
    assert env.win.panel.height() == env.win.surface.height() - theme.PANEL_BOTTOM


# ======================================================================= actions
def test_play_pause_button_and_icon(env):
    env.open("a.mp3")
    env.play()
    env.eng.clear_calls()
    click(btn(env, "play"))
    assert calls(env) == ["pause"]
    env.eng.fake_paused(True)
    env.eng.clear_calls()
    click(btn(env, "play"))
    assert calls(env) == ["play"]
    # icon state: pause icon while playing, play icon when paused, tooltips with the shortcut
    env.eng.fake_paused(False)
    settle(env)
    assert btn(env, "play")._pp.value == 1.0 and row(env).b["play"].tip_fn() == "Pause (Space)"
    env.eng.fake_paused(True)
    settle(env)
    assert btn(env, "play")._pp.value == 0.0 and btn(env, "play").tip_fn() == "Play (Space)"


def test_skip_buttons_seek_5s_osd_and_no_bubbles(env):
    env.open("a.mp3")
    env.eng.clear_calls()
    click(btn(env, "back"))
    click(btn(env, "fwd"))
    assert [a[0] for a, k in env.eng.of("seek_relative")] == [-5, 5]
    assert [a[0] for a, k in env.eng.of("show_osd")] == ["\u22125 s", "+5 s"]
    assert env.win.bubbles.back._v.value == 0.0 and env.win.bubbles.fwd._v.value == 0.0
    assert not env.win.bubbles.back.isVisible() and not env.win.bubbles.fwd.isVisible()
    env.open("b.mp4", VIDEO)
    env.win.seek_by(5)
    assert env.win.bubbles.fwd.isVisible()                                     # video keeps its bubbles


def test_gear_and_pill_open_the_speed_menu_and_rotate(env):
    env.open("a.mp3")
    menu = env.win._speed_menu
    click(btn(env, "gear"))
    assert menu.is_open() and menu.isVisible()
    settle(env)
    g = btn(env, "gear")
    assert g.gear_value() == 1.0 and g._fx.act.value == 1.0                    # rotated 45 degrees, active wash
    gr = row(env).gear_rect()
    w, h = menu.box_size()
    from hplayer.ui.menus import SHADOW_MARGIN
    assert menu.x() + SHADOW_MARGIN + w == gr.right() + 1                        # right-aligned to the gear
    assert menu.y() + SHADOW_MARGIN + h == gr.y() - 8                            # 8 px above it
    assert [i.text for i in menu.items()][:4] == ["0.25\u00d7", "0.5\u00d7", "0.75\u00d7", "Normal"]
    env.win.close_menus()
    settle(env)
    assert g.gear_value() == 0.0 and not menu.is_open()
    # the pill opens the same menu
    env.ctrl.set_speed(1.5)
    apply(env)
    settle(env)
    click(row(env).pill)
    assert menu.is_open()
    env.win.close_menus()


def test_speed_menu_choice_sets_speed(env):
    env.open("a.mp3")
    click(btn(env, "gear"))
    env.win._speed_menu.chosen.emit(2.0)
    assert env.eng.of("set_speed")[-1][0] == (2.0,)


def test_pill_hidden_at_1x_shown_at_1_5x_and_does_not_move_the_gear(env):
    env.open("a.mp3")
    pill = row(env).pill
    gear = btn(env, "gear").geometry()
    apply(env)
    settle(env)
    assert not pill.isVisible() and not pill.shown()
    env.ctrl.set_speed(1.5)
    apply(env)
    assert pill.shown() and pill.isVisible() and pill.text() == "1.5\u00d7"
    settle(env)
    assert pill.opacity() == 1.0 and btn(env, "gear").geometry() == gear
    assert pill.geometry().right() + 1 == gear.x() - theme.AUDIO_PILL_GAP        # 2 px left of the gear
    assert btn(env, "gear").tip_fn() == "Settings \u2014 speed 1.5\u00d7"
    env.ctrl.set_speed(0.75)
    apply(env)
    settle(env)
    assert pill.text() == "0.75\u00d7" and btn(env, "gear").geometry() == gear
    env.ctrl.set_speed(1.0)
    apply(env)
    settle(env)
    assert not pill.shown() and not pill.isVisible() and btn(env, "gear").geometry() == gear


def test_pill_size_and_colour(env):
    env.open("a.mp3")
    env.ctrl.set_speed(1.5)
    apply(env)
    settle(env)
    pill = row(env).pill
    assert pill.height() == 32 and pill._ph == 26 and pill._pad == 10
    env.win.resize(640, 360)
    QApplication.processEvents()
    assert pill._ph == 24 and pill._pad == 8


def test_volume_button_mutes_and_slider_opens_on_hover_and_drags(env):
    env.open("a.mp3")
    v = row(env).volume
    env.eng.clear_calls()
    click(v, QPoint(24, 24))
    assert env.eng.names().count("set_mute") == 1
    assert v.openness() == 0.0
    mv(v, QPoint(24, 24))
    settle(env)
    assert v.openness() == 1.0                                                 # hover opens the slider (160 ms)
    sr = v.slider_rect()
    assert sr.width() == 64 and sr.height() == 3 and sr.x() == 48
    env.eng.clear_calls()
    QTest.mousePress(v, Qt.MouseButton.LeftButton, pos=QPoint(sr.x() + 32, sr.y() + 1))
    assert env.eng.of("set_volume")[-1][0] == (50,)
    QTest.mouseMove(v, QPoint(sr.x() + 64 + 40, sr.y() + 1))
    assert env.eng.of("set_volume")[-1][0] == (100,)
    QTest.mouseRelease(v, Qt.MouseButton.LeftButton, pos=QPoint(sr.x() + 64 + 40, sr.y() + 1))
    mv(v, QPoint(24, 24))
    assert v.volume() == 100
    assert v.tip_fn() == "Volume (M)"


def test_volume_follows_the_engine_state_and_muted_icon(env):
    env.open("a.mp3")
    env.ctrl.set_volume(40)
    env.ctrl.toggle_mute()
    apply(env)
    assert row(env).volume.volume() == 40 and row(env).volume._muted


def test_fullscreen_button_toggles_and_icon(env):
    env.open("a.mp3")
    assert not env.win.isFullScreen()
    click(btn(env, "fs"))
    try:
        assert env.win.isFullScreen() and btn(env, "fs")._fullscreen
        assert btn(env, "fs").tip_fn() == "Exit fullscreen (F)"
    finally:
        env.win.toggle_fullscreen()
    assert not env.win.isFullScreen() and not btn(env, "fs")._fullscreen and btn(env, "fs").tip_fn() == "Fullscreen (F)"


def test_prev_next_and_playlist_buttons(env):
    playlist_env(env)
    r = row(env)
    assert not r.b["prev"]._enabled and r.b["next"]._enabled                   # first file: Previous disabled
    env.eng.clear_calls()
    click(r.b["prev"])
    assert not env.eng.of("load")
    click(r.b["next"])
    assert env.ctrl.playlist_index == 1
    env.eng.fake_loaded(DUR, [A1], [], 1, None)
    assert r.b["prev"]._enabled and r.b["next"]._enabled
    click(r.b["playlist"])
    assert env.win.panel.is_open()
    click(r.b["playlist"])
    assert not env.win.panel.is_open()


def test_audio_track_button_opens_the_audio_menu_below_it(env):
    env.open("a.mp3")
    env.eng.fake_loaded(DUR, [A1, A2], [], 1, None)
    click(btn(env, "audio"))
    m = env.win._audio_menu
    assert m.is_open()
    from hplayer.ui.menus import SHADOW_MARGIN
    b = row(env).rect_of("audio")
    assert m.y() + SHADOW_MARGIN == b.bottom() + 1 + 8 and m.x() + SHADOW_MARGIN + m.box_size()[0] == b.right() + 1
    assert btn(env, "audio")._fx.act.value == 1.0
    env.win.close_menus()


def test_speed_menu_in_the_compact_stage_scrolls_and_stays_inside(env):
    env.win.resize(640, 360)
    env.open("a.mp3")
    click(btn(env, "gear"))
    m = env.win._speed_menu
    from hplayer.ui.menus import SHADOW_MARGIN
    w, h = m.box_size()
    gr = row(env).gear_rect()
    top = m.y() + SHADOW_MARGIN
    assert top >= 8 and top + h <= gr.y() - 8 and h <= env.stage.height() - 16
    assert m._vp is not None and m._scroll_max > 0                              # the list scrolls inside
    env.win.close_menus()
    env.win.resize(1280, 800)
    QApplication.processEvents()
    click(btn(env, "gear"))
    assert m._vp is None and m.box_size()[1] == m.natural_height() and m.box_size()[1] > 300
    env.win.close_menus()


# ======================================================================= click conflicts
def test_clicks_on_controls_never_pause_or_fullscreen(env):
    env.open("a.mp3")
    env.ready()
    env.play()
    env.ctrl.set_speed(1.5)
    apply(env)
    settle(env)
    env.eng.clear_calls()
    for n in ("back", "fwd", "gear", "fs"):
        click(btn(env, n))
        env.win.close_menus()
        if env.win.isFullScreen():
            env.win.toggle_fullscreen()
    click(row(env).pill)
    env.win.close_menus()
    click(row(env).elapsed)
    click(row(env).total)
    click(row(env).volume, QPoint(24, 24))
    QApplication.processEvents()
    QTest.qWait(30)
    assert "pause" not in env.eng.names() and "play" not in env.eng.names()
    QTest.mouseDClick(btn(env, "back"), Qt.MouseButton.LeftButton)
    assert not env.win.isFullScreen()


def test_empty_stage_beside_the_controls_still_pauses(env):
    env.open("a.mp3")
    env.play()
    env.eng.clear_calls()
    surf = env.win.surface
    gap = QPoint(btn(env, "back").x() - 100, btn(env, "play").y() + 36)       # between the volume column and the centre group
    QTest.mouseClick(surf, Qt.MouseButton.LeftButton, pos=gap)
    QTest.qWait(30)
    QApplication.processEvents()
    assert env.eng.names().count("pause") == 1


def test_press_in_the_invisible_slider_area_passes_to_the_stage(env):
    env.open("a.mp3")
    env.play()
    env.eng.clear_calls()
    v = row(env).volume
    pos = QPoint(v.x() + 48 + 30, v.y() + 24)                                   # right of the button, slider closed
    QTest.mouseClick(env.win.surface, Qt.MouseButton.LeftButton, pos=pos)
    QTest.qWait(30)
    assert env.eng.names().count("pause") == 1 and "set_mute" not in env.eng.names()


def test_shortcuts_are_unchanged_in_audio_mode(env):
    env.open("a.mp3")
    env.win.activateWindow()
    env.win.surface.setFocus()
    env.eng.clear_calls()
    QTest.keyClick(env.win, Qt.Key.Key_Left)
    QTest.keyClick(env.win, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(env.win, Qt.Key.Key_M)
    QTest.keyClick(env.win, Qt.Key.Key_BracketRight)
    QTest.keyClick(env.win, Qt.Key.Key_Up)
    assert [a[0] for a, k in env.eng.of("seek_relative")] == [-5, 30]
    assert env.eng.count("set_mute") == 1 and env.eng.of("set_speed")[-1][0] == (1.25,)
    assert env.eng.of("set_volume")
    QTest.keyClick(env.win, Qt.Key.Key_Space)
    QTest.qWait(10)
    assert env.eng.count("pause") + env.eng.count("play") == 1
    # no button takes keyboard focus
    for w in row(env).widgets():
        assert w.focusPolicy() == Qt.FocusPolicy.NoFocus


# ======================================================================= time row
def test_time_row_texts_and_remaining_toggle_shared_with_the_player(env):
    env.open("a.mp3")
    env.eng.fake_position(15.0)
    apply(env)
    env.stage.set_progress(15.0, DUR, False, 1.0, False, jump=True)
    r = row(env)
    assert r.elapsed.text() == "0:15" and r.total.text() == "1:00:00"
    assert env.win.overlay.controls.remaining() is False
    click(r.elapsed)
    assert r.elapsed.text() == "-0:59:45"
    assert env.win.overlay.controls.remaining() is True                          # one shared state
    env.win.overlay.controls.set_remaining(False)
    assert r.elapsed.text() == "0:15" and not r.remaining()
    env.win.overlay.controls.set_remaining(True)
    assert r.remaining()
    assert r.elapsed.cursor().shape() == Qt.CursorShape.PointingHandCursor
    assert r.elapsed.tip_fn()


def test_elapsed_follows_the_pointer_while_scrubbing_and_ended_shows_total(env):
    env.open("a.mp3")
    env.ready()
    w = env.wave
    QTest.mousePress(w, Qt.MouseButton.LeftButton, pos=env.pos(0.2))
    QTest.mouseMove(w, env.pos(0.3))
    QTest.mouseMove(w, env.pos(0.5))
    assert row(env).elapsed.text() == "30:00"
    QTest.mouseRelease(w, Qt.MouseButton.LeftButton, pos=env.pos(0.5))
    env.eng.fake_eof()
    apply(env)
    assert env.ctrl._state == PlayState.ENDED
    assert row(env).elapsed.text() == "1:00:00"
    assert btn(env, "play")._pp.value == 0.0                                      # play icon at the end


def test_total_hidden_without_duration(env):
    env.open("a.mp3")
    assert row(env).total.isVisible()
    env.stage.set_progress(0.0, None, False)
    row(env).set_time(0.0, None)
    assert row(env).total.text() == ""


# ======================================================================= motion
def test_motion_off_everything_is_instant_and_nothing_keeps_running(env):
    motion.driver().forced = False
    env.open("a.mp3")
    env.ready()
    r = row(env)
    assert r._enter == 1.0 and r.b["play"]._alpha == 1.0 and r.b["play"]._dy == 0.0
    btn(env, "back").enterEvent(None)
    assert btn(env, "back").hover_value() == 1.0
    QTest.mousePress(btn(env, "back"), Qt.MouseButton.LeftButton)
    assert btn(env, "back").press_value() == 1.0 and btn(env, "back")._fx.scale() == pytest.approx(theme.MOTION_BTN_PRESS_SCALE)
    QTest.mouseRelease(btn(env, "back"), Qt.MouseButton.LeftButton)
    env.ctrl.set_speed(1.5)
    apply(env)
    assert r.pill.opacity() == 1.0 and r.pill._s.value == 1.0
    click(btn(env, "gear"))
    assert btn(env, "gear").gear_value() == 1.0
    env.win.close_menus()
    mv(r.volume, QPoint(24, 24))
    assert r.volume.openness() == 1.0
    env.play()
    assert btn(env, "play")._pp.value == 1.0
    idle()


def test_enter_motion_when_a_file_opens(env):
    motion.driver().forced = None
    env.clk = motion.ManualClock()
    env.open("a.mp3")
    r = row(env)
    assert r._enter == 0.0 and r.b["play"]._alpha == 0.0 and r.b["play"]._dy == theme.AUDIO_BLOCK_DY
    env.clk.advance(110)
    assert 0.0 < r._enter < 1.0 and 0.0 < r.b["play"]._dy < theme.AUDIO_BLOCK_DY
    env.clk.advance(200)
    assert r._enter == 1.0 and r.b["play"]._dy == 0.0
    env.open("b.mp4", VIDEO)                                                      # leaving: fades out in 100 ms
    env.clk.advance(300)
    assert not r.b["play"].isVisible()
    motion.driver().forced = False


def test_hover_press_use_the_player_button_motion(env):
    motion.driver().forced = None
    env.clk = motion.ManualClock()
    env.open("a.mp3")
    env.clk.advance(400)
    b = btn(env, "back")
    b.enterEvent(None)
    env.clk.advance(50)
    assert 0.0 < b.hover_value() < 1.0
    env.clk.advance(100)
    assert b.hover_value() == 1.0
    p = btn(env, "play")
    p.enterEvent(None)
    env.clk.advance(200)
    assert p.hover_value() == 1.0
    QTest.mousePress(p, Qt.MouseButton.LeftButton)
    env.clk.advance(100)
    assert p._fx.scale() == pytest.approx(0.92)
    QTest.mouseRelease(p, Qt.MouseButton.LeftButton)
    motion.driver().forced = False


def test_play_circle_and_pill_hover_colour(env):
    from PySide6.QtGui import QColor
    env.open("a.mp3")
    p = btn(env, "play")
    img = p.grab().toImage()
    c = QColor(img.pixel(36, 8))
    assert c.name().upper() == theme.ACCENT.name().upper()
    p.enterEvent(None)
    img = p.grab().toImage()
    assert QColor(img.pixel(36, 8)).name().upper() == theme.ACCENT_HOVER.name().upper()
    # the pause icon is drawn in the on-accent colour
    env.play()
    settle(env)
    img = p.grab().toImage()
    assert QColor(img.pixel(36 - 5, 36)).name().upper() == theme.ON_ACCENT.name().upper()


def test_row_never_mirrors_for_rtl_titles(env):
    from tests.arabic import AR_TITLE_TAG
    env.open("a.mp3", dict(INFO, title=AR_TITLE_TAG))
    assert env.stage.rtl
    assert btn(env, "back").x() < btn(env, "play").x() < btn(env, "fwd").x()
    assert row(env).volume.x() < btn(env, "play").x() < btn(env, "gear").x()
    assert row(env).elapsed.x() < row(env).total.x()


def test_speed_pill_never_shows_in_video_mode(env):
    """Regression: changing speed while a VIDEO plays made the audio-mode pill appear above the timeline."""
    env.open("b.mp4", VIDEO)
    pill = row(env).pill
    for s in (1.25, 1.5, 2.0):
        env.ctrl.set_speed(s)
        apply(env)
        QApplication.processEvents()
        assert not pill.isVisible(), f"pill visible in video mode at {s}x"
    env.open("c.mp3")                                # back in audio mode the pill shows the current speed
    env.ready()
    apply(env)
    QApplication.processEvents()
    assert pill.isVisible() and pill.text() == "2\u00d7"
    env.open("d.mp4", VIDEO)                         # and leaves with the row
    QApplication.processEvents()
    assert not pill.isVisible()


def test_no_audio_row_widget_shows_in_video_mode_on_any_state_change(env):
    env.open("b.mp4", VIDEO)
    r = row(env)
    env.ctrl.set_speed(1.5)
    env.ctrl.set_volume(40)
    env.ctrl.toggle_mute()
    env.ctrl.toggle_pause()
    apply(env)
    settle(env)
    QApplication.processEvents()
    assert not [type(w).__name__ for w in r.widgets() if w.isVisible()]
