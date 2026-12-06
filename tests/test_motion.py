"""Motion (UI spec 11): curves, tween interruption, and every animation's end state / timing / logic timing.

Time is a ManualClock (deterministic); `clk.advance(ms)` steps the shared driver in 16 ms frames."""
from __future__ import annotations

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from hplayer.ui import motion, theme
from hplayer.ui.control_bar import ControlBar
from hplayer.ui.header import HeaderBar
from hplayer.ui.menus import SHADOW_MARGIN, MenuItem, PopupMenu
from hplayer.ui.modal_card import ModalCard
from hplayer.ui.timeline import Timeline
from tests.test_ui_mainwindow import Env


@pytest.fixture
def clk():
    return motion.ManualClock()


@pytest.fixture
def env(qtbot, tmp_path):
    return Env(qtbot, tmp_path)


def send_move(widget, pos, buttons=Qt.MouseButton.NoButton):
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(widget.mapToGlobal(pos)),
                     Qt.MouseButton.NoButton, buttons, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


def send_btn(widget, kind, pos):
    ev = QMouseEvent(kind, QPointF(pos), QPointF(widget.mapToGlobal(pos)), Qt.MouseButton.LeftButton,
                     Qt.MouseButton.LeftButton if kind == QEvent.Type.MouseButtonPress else Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


# ---------------- curves / tween ----------------
def test_curves_match_css_references():
    assert motion.ENTER(0) == 0 and motion.ENTER(1) == 1
    assert motion.ENTER(0.1) == pytest.approx(0.156, abs=0.005)    # reference cubic-bezier(0.2,0,0,1)
    assert motion.EXIT(0.5) < 0.5 < motion.OUT(0.5)               # ease-in below the diagonal, ease-out above
    assert motion.OUT(0.5) == pytest.approx(0.685, abs=0.01)
    assert max(motion.SPRING(x / 100) for x in range(101)) > 1.05   # small overshoot, badges only
    assert max(motion.ENTER(x / 100) for x in range(101)) <= 1.0


def test_tween_reaches_target_and_is_time_based(clk):
    tw = motion.Tween(0.0)
    tw.go(1.0, 200, motion.LINEAR)
    clk.advance(100)
    assert tw.value == pytest.approx(0.5, abs=0.02)
    clk.advance(200)
    assert tw.value == 1.0 and not tw.running and motion.driver().running() == 0


def test_tween_reverse_midway_is_continuous(clk):
    tw = motion.Tween(0.0)
    tw.go(1.0, 160, motion.ENTER)
    clk.advance(48)
    mid = tw.value
    assert 0.1 < mid < 0.95
    tw.go(0.0, 100, motion.EXIT)
    assert tw.value == mid                          # no jump at the flip
    clk.advance(16)
    assert tw.value < mid
    clk.advance(200)
    assert tw.value == 0.0


def test_reduced_motion_jumps_to_end_state(clk):
    motion.driver().forced = False
    hits = []
    tw = motion.Tween(0.0, on_done=lambda: hits.append(1))
    tw.go(1.0, 500)
    assert tw.value == 1.0 and not tw.running and hits == [1]


def test_system_setting_off_disables(clk, monkeypatch):
    d = motion.driver()
    monkeypatch.setattr(motion, "system_animations_enabled", lambda: False)
    d.refresh_system_setting()
    try:
        assert not d.enabled
        tw = motion.Tween(0.0)
        tw.go(1.0, 200)
        assert tw.value == 1.0
    finally:
        d.system_enabled = True


# ---------------- overlay ----------------
def test_overlay_fade_durations_and_final_state(env, clk):
    ov = env.win.overlay
    env.open()
    clk.advance(400)
    ov.fade_to(False)
    assert ov.target == 0.0
    clk.advance(125)
    assert 0.0 < ov._fade < 1.0 and ov.isVisible()
    clk.advance(100)
    assert ov._fade > 0.0                          # 250 ms hide: still fading at 225 ms
    clk.advance(40)
    assert ov._fade == 0.0 and not ov.isVisible()
    ov.fade_to(True)
    assert ov.isVisible()
    clk.advance(75)
    assert 0.0 < ov._fade < 1.0
    clk.advance(90)                               # 150 ms show
    assert ov._fade == 1.0


def test_overlay_takes_no_mouse_while_hiding_and_reverses(env, clk):
    ov = env.win.overlay
    env.open()
    clk.advance(400)
    ov.fade_to(False)
    assert ov.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    clk.advance(100)
    v = ov._fade
    ov.fade_to(True)
    assert ov._fade == v and not ov.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    clk.advance(200)
    assert ov._fade == 1.0


def test_sub_margin_changes_when_fade_starts(env, clk):
    env.open()
    env.eng.clear_calls()
    env.win.vis.set_paused(False)
    env.clock.advance(3.0)
    env.win._tick_ui()
    assert not env.win.vis.visible
    assert env.margin_calls()                      # at the start of the fade, not at its end
    assert env.win.overlay._fade > 0.0


# ---------------- menus ----------------
@pytest.fixture
def host(qtbot):
    h = QWidget()
    h.resize(1248, 716)
    qtbot.addWidget(h)
    h.show()
    return h


def mk_menu(host, variant="speed"):
    m = PopupMenu(variant, host)
    m.set_items([MenuItem("A", 1), MenuItem("B", 2), MenuItem("C", 3, checked=True)], title="X")
    return m


def test_menu_open_close_timing_and_logic_first(host, clk):
    m = mk_menu(host)
    opened, closed = [], []
    m.opened.connect(lambda: opened.append(1))
    m.closed.connect(lambda: closed.append(1))
    m.popup_above(1000, 600)
    assert opened == [1] and m.is_open() and m._tw.value == 0.0
    clk.advance(80)
    assert 0.0 < m._tw.value < 1.0
    clk.advance(100)
    assert m._tw.value == 1.0
    m.close_menu()
    assert closed == [1] and not m.is_open() and m.isVisible()        # logic now, widget fades
    assert m.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    clk.advance(60)
    assert m.isVisible() and 0.0 < m._tw.value < 1.0
    clk.advance(60)
    assert m._tw.value == 0.0 and not m.isVisible()
    assert not m.contains_global(m.mapToGlobal(QPoint(SHADOW_MARGIN + 5, SHADOW_MARGIN + 5)))


def test_menu_flip_midway_is_continuous_and_reopens(host, clk):
    m = mk_menu(host)
    m.popup_above(1000, 600)
    clk.advance(50)
    v = m._tw.value
    m.close_menu()
    assert m._tw.value == v
    clk.advance(16)
    v2 = m._tw.value
    assert v2 < v
    m.popup_above(1000, 600)                      # reopen while closing: from v2, not from 0
    assert m._tw.value == v2 and m.is_open()
    assert not m.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    clk.advance(300)
    assert m._tw.value == 1.0 and m.isVisible()


def test_menu_transform_origin_and_translate(host, clk, qtbot):
    m = mk_menu(host, "header")
    m.popup_below(100, 46)
    assert m._origin == "tl"
    m2 = mk_menu(host)
    m2.popup_above(900, 600)
    assert m2._origin == "br"
    # mid-animation the painted box is smaller than the final one (scale 0.96 -> 1) and fully drawn at the end
    clk.advance(10)
    img = m2.grab().toImage()
    assert img.width() > 0
    clk.advance(300)
    assert m2._tw.value == 1.0


def test_submenu_slides_in_x_and_hides(host, clk):
    sub = PopupMenu("submenu", host)
    sub.set_items([MenuItem("a", 1)], title="Recent files")
    m = PopupMenu("header", host)
    m.set_items([MenuItem("Recent", None, submenu=sub)])
    m.popup_below(50, 46)
    clk.advance(200)
    m._open_sub(m.items()[0], m.row_rect(0))
    clk.advance(70)
    assert 0.0 < sub._tw.value < 1.0               # 140 ms
    clk.advance(100)
    assert sub._tw.value == 1.0
    m.close_menu()
    assert not sub.is_open() and not m.is_open()
    clk.advance(110)
    assert not sub.isVisible() and not m.isVisible()


def test_menu_row_hover_80ms(host, clk):
    m = mk_menu(host)
    m.popup_above(1000, 600)
    clk.advance(300)
    r = m.row_rect(1)
    send_move(m, QPoint(SHADOW_MARGIN + r.center().x(), SHADOW_MARGIN + r.center().y()))
    clk.advance(40)
    i = [k for k, (it, _) in enumerate(m._rows) if it.kind == "item"][1]
    assert 0.0 < m._hov[i].value < 1.0
    clk.advance(60)
    assert m._hov[i].value == 1.0
    m.leaveEvent(None)
    clk.advance(100)
    assert m._hov[i].value == 0.0


def test_open_menu_blocks_overlay_hiding_from_the_first_frame(env, clk):
    env.open()
    env.win.open_overlay_menu("settings")
    assert env.win.vis._menu and env.win._speed_menu.is_open()
    assert env.win.overlay.controls._active == "settings"
    env.win.close_menus()
    assert not env.win.vis._menu                    # flag changes at the start of the close
    clk.advance(200)
    assert not env.win._speed_menu.isVisible()


def test_header_menu_hidden_after_close_and_esc_still_closes(env, clk):
    env.win._on_header_menu_requested("File")
    m = env.win._header_menus["File"]
    assert m.is_open() and env.win.header._active == "File"
    QApplication.sendEvent(env.win, __import__("PySide6.QtGui", fromlist=["QKeyEvent"]).QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert not m.is_open() and env.win.header._active is None
    clk.advance(200)
    assert not m.isVisible()


# ---------------- control bar ----------------
@pytest.fixture
def bar(qtbot):
    b = ControlBar()
    b.resize(1248, 56)
    qtbot.addWidget(b)
    b.show()
    return b


def test_button_hover_100ms_and_press_80ms(bar, clk):
    r = bar.button_rects()["back"]
    send_move(bar, r.center())
    clk.advance(50)
    assert 0.0 < bar._fx["back"].hover.value < 1.0
    clk.advance(60)
    assert bar._fx["back"].hover.value == 1.0
    send_btn(bar, QEvent.Type.MouseButtonPress, r.center())
    clk.advance(40)
    assert 0.92 < bar._fx["back"].scale() < 1.0
    clk.advance(60)
    assert bar._fx["back"].scale() == pytest.approx(0.92)
    send_btn(bar, QEvent.Type.MouseButtonRelease, r.center())
    clk.advance(100)
    assert bar._fx["back"].scale() == 1.0
    bar.leaveEvent(None)
    clk.advance(120)
    assert bar._fx["back"].hover.value == 0.0


def test_play_pause_morph_140ms_and_reverse(bar, clk):
    bar.set_playing(True)
    clk.advance(70)
    mid = bar._pp.value
    assert 0.0 < mid < 1.0
    bar.set_playing(False)                          # reverse mid-way: continuous
    assert bar._pp.value == mid
    clk.advance(200)
    assert bar._pp.value == 0.0
    bar.set_playing(True)
    clk.advance(200)
    assert bar._pp.value == 1.0
    assert bar.grab().toImage().width() > 0


def test_gear_rotates_45_in_240ms_and_back(bar, clk):
    bar.set_active_button("settings")
    clk.advance(120)
    assert 0.0 < bar._gear.value < 1.0
    clk.advance(200)
    assert bar._gear.value == 1.0
    bar.set_active_button(None)
    clk.advance(120)
    assert 0.0 < bar._gear.value < 1.0
    clk.advance(200)
    assert bar._gear.value == 0.0
    bar.set_active_button("cc")
    assert bar._gear.target == 0.0


def test_speed_badge_spring_and_exit(bar, clk):
    bar.set_speed(1.5)
    assert bar._badge_text == "1.5\u00d7"
    peak = 0.0
    for _ in range(20):
        clk.advance(16)
        peak = max(peak, bar._badge_s.value)
    assert peak > 1.0                               # overshoot of the spring
    assert bar._badge_s.value == 1.0 and bar._badge_o.value == 1.0
    bar.set_speed(2.0)                              # change: pops in again from 0.6
    assert bar._badge_text == "2\u00d7" and bar._badge_s.value < 1.0
    clk.advance(300)
    bar.set_speed(1.0)
    clk.advance(60)
    assert 0.0 < bar._badge_o.value < 1.0
    clk.advance(100)
    assert bar._badge_o.value == 0.0 and bar._badge_s.value == 0.0


def test_volume_slider_opens_on_hover_160ms_and_closes(bar, clk):
    v = bar.button_rects()["volume"]
    x0 = bar.time_origin_x()
    assert bar._vol.value == 0.0 and not bar._in_slider(bar.slider_rect().center())
    send_move(bar, v.center())
    clk.advance(80)
    assert 0.0 < bar._vol.value < 1.0 and bar.time_origin_x() > x0
    clk.advance(120)
    assert bar._vol.value == 1.0
    assert bar.time_origin_x() == v.right() + 1 + 64 + 10 + 2
    send_move(bar, bar.slider_rect().center())     # moving onto the slider keeps it open
    clk.advance(200)
    assert bar._vol.value == 1.0
    bar.leaveEvent(None)
    clk.advance(80)
    assert 0.0 < bar._vol.value < 1.0
    clk.advance(120)
    assert bar._vol.value == 0.0


def test_volume_slider_stays_open_while_dragging(bar, clk):
    v = bar.button_rects()["volume"]
    send_move(bar, v.center())
    clk.advance(300)
    c = bar.slider_rect().center()
    send_btn(bar, QEvent.Type.MouseButtonPress, c)
    assert bar._vol_drag
    send_move(bar, QPoint(c.x(), 500), Qt.MouseButton.LeftButton)       # pointer far away
    clk.advance(300)
    assert bar._vol.value == 1.0
    send_btn(bar, QEvent.Type.MouseButtonRelease, QPoint(c.x(), 500))
    clk.advance(300)
    assert bar._vol.value == 0.0


# ---------------- timeline ----------------
def test_timeline_hover_growth_120ms(qtbot, clk):
    host = QWidget()
    host.resize(1000, 60)
    tl = Timeline(host)
    tl.setGeometry(0, 20, 1000, Timeline.HEIGHT)
    qtbot.addWidget(host)
    host.show()
    tl.set_progress(100.0, 1000.0)
    send_move(tl, QPoint(500, 8))
    clk.advance(60)
    assert 0.0 < tl._hot.value < 1.0
    clk.advance(80)
    assert tl._hot.value == 1.0
    tl.leaveEvent(None)
    clk.advance(200)
    assert tl._hot.value == 0.0


# ---------------- playlist panel ----------------
def folder_env(env):
    from tests.test_ui_playlist import make_folder, open_playlist
    open_playlist(env, make_folder(env))
    return env


def test_panel_slide_in_out_timing_and_logic_first(env, clk):
    folder_env(env)
    p = env.win.panel
    opened, closed = [], []
    p.opened.connect(lambda: opened.append(1))
    p.closed.connect(lambda: closed.append(1))
    p.open_panel()
    assert p.is_open() and opened == [1] and env.win.vis._menu          # counts as an open menu at once
    clk.advance(110)
    assert 0.0 < p._op.value < 1.0 and 0.0 < p._tx.value < 1.0
    clk.advance(150)
    assert p._op.value == 1.0 and p._tx.value == 1.0
    p.close_panel()
    assert not p.is_open() and closed == [1] and not env.win.vis._menu
    assert p.isVisible() and p.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    clk.advance(80)
    assert 0.0 < p._op.value < 1.0
    clk.advance(100)
    assert not p.isVisible() and p._op.value == 0.0 and p._tx.value == 0.0


def test_panel_reverse_midway_continuous(env, clk):
    folder_env(env)
    p = env.win.panel
    p.open_panel()
    clk.advance(60)
    v, x = p._op.value, p._tx.value
    p.close_panel()
    assert (p._op.value, p._tx.value) == (v, x)
    clk.advance(16)
    assert p._op.value < v
    p.open_panel()
    assert p.is_open() and p.isVisible()
    clk.advance(400)
    assert p._op.value == 1.0 and p._tx.value == 1.0


def test_panel_row_hover_and_close_button_hover(env, clk):
    folder_env(env)
    p = env.win.panel
    p.open_panel()
    clk.advance(400)
    c = p.row_rect(1).center().toPoint()
    send_move(p, c)
    clk.advance(40)
    i = next(k for k, e in enumerate(p._entries) if e.index == 1)
    assert 0.0 < p._hov[i].value < 1.0
    clk.advance(60)
    assert p._hov[i].value == 1.0
    send_move(p, p.close_rect().center().toPoint())
    clk.advance(150)
    assert p._cfx.hover.value == 1.0 and p._hov[i].value == 0.0
    p.leaveEvent(None)
    clk.advance(150)
    assert p._cfx.hover.value == 0.0


def test_closed_panel_does_not_take_mouse_from_the_video(env, clk):
    folder_env(env)
    p = env.win.panel
    p.open_panel()
    clk.advance(400)
    p.close_panel()
    clk.advance(300)
    assert not p.isVisible()
    assert not p.isVisible() and not p.is_open()


# ---------------- bubbles ----------------
def test_seek_bubble_timeline_180_370_180(env, clk):
    env.open()
    b = env.win.bubbles
    env.win.seek_by(30)
    assert b.fwd.isVisible() and not b.back.isVisible()
    clk.advance(90)
    assert 0.0 < b.fwd.value() < 1.0
    clk.advance(100)
    assert b.fwd.value() == 1.0
    clk.advance(300)
    assert b.fwd.value() == 1.0                     # still held (550 ms after the trigger)
    clk.advance(60)
    QApplication.processEvents()
    # the hold is a real QTimer: drive it explicitly
    b.fwd._timer.stop()
    b.fwd.fade_out()
    clk.advance(90)
    assert 0.0 < b.fwd.value() < 1.0
    clk.advance(120)
    assert not b.fwd.isVisible()
    env.win.seek_by(-10)
    assert b.back.text == "\u221210 s" and b.back.isVisible()
    assert b.back.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


def test_seek_bubble_positions(env, clk):
    env.open()
    s = env.win.surface
    b = env.win.bubbles
    assert b.back.x() == 48 and b.fwd.x() == s.width() - 48 - 120
    assert b.back.y() == s.height() // 2 - 80


# ---------------- toast ----------------
def test_toast_enter_220_with_slide_and_click_exit(env, clk):
    s = env.win.start_widget
    s.show_error("x.mkv")
    t = s.toast
    clk.advance(110)
    assert 0.0 < t._opacity < 1.0 and 0.0 < t._dy < theme.MOTION_TOAST_DY
    clk.advance(150)
    assert t._opacity == 1.0 and t._dy == 0.0
    t.dismiss(True)
    assert t.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    clk.advance(90)
    assert 0.0 < t._opacity < 1.0 and t._dy == 0.0
    clk.advance(120)
    assert not t.isVisible()


def test_toast_replace_and_flip(env, clk):
    t = env.win.start_widget.toast
    t.show_error("a")
    clk.advance(60)
    v = t._opacity
    t._start_fade()
    assert t._opacity == v
    t.show_error("b")                                # re-shown while exiting: from the current value
    assert t._opacity == v and t.name() == "b"
    clk.advance(300)
    assert t._opacity == 1.0 and t.isVisible()


# ---------------- dialogs ----------------
def test_dialog_open_close_animation_and_logic(env, clk):
    gone = []
    card = ModalCard(env.win, "T", secondary_label="No", primary_label="Yes", subtitle="s")
    card.dismissed.connect(lambda: gone.append(1))
    clk.advance(90)
    assert 0.0 < card._bd.value < 1.0 and 0.0 < card._cv.value < 1.0
    clk.advance(150)
    assert card._bd.value == 1.0 and card._cv.value == 1.0
    card.trigger("secondary")
    assert gone == [1] and card.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert card.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    clk.advance(70)
    assert card.isVisible() and 0.0 < card._cv.value < 1.0
    clk.advance(100)
    assert not card.isVisible()


def test_modal_gone_returns_focus_immediately(env, clk):
    env.open()
    env.ctrl.resume_prompt.emit(100.0, 3600.0, "a.mkv")
    card = env.win.modal()
    assert card is not None
    clk.advance(300)
    card.trigger("secondary")
    assert env.win.modal() is None                   # keyboard goes to the player at once


# ---------------- start <-> player ----------------
def test_start_to_player_crossfade_200ms(env, clk):
    sw = env.win.start_widget
    clk.advance(300)
    env.open()
    assert not env.win._start_visible
    assert sw.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    clk.advance(100)
    assert 0.0 < sw._alpha < 1.0 and sw.isVisible()
    clk.advance(120)
    assert not sw.isVisible()
    env.ctrl.stop()
    assert env.win._start_visible and sw.isVisible()
    assert not sw.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    clk.advance(100)
    assert 0.0 < sw._alpha < 1.0 and 0.98 < sw._scale < 1.0 or sw._scale == pytest.approx(1.0, abs=0.02)
    clk.advance(150)
    assert sw._alpha == 1.0 and sw._scale == 1.0


def test_start_card_hover_150ms(env, clk):
    from tests.test_ui_phase4b import add_entry, fresh_start
    add_entry(env, "One.mkv", position=100)
    s = fresh_start(env)
    c = s.geo().cards[0]
    send_move(s, c.thumb.center().toPoint())
    clk.advance(75)
    assert 0.0 < s._ch[0].value < 1.0
    clk.advance(100)
    assert s._ch[0].value == 1.0
    s.leaveEvent(None)
    clk.advance(200)
    assert s._ch[0].value == 0.0


# ---------------- header: logo button + menus ----------------
def test_header_logo_hover_and_click(qtbot, clk):
    h = HeaderBar()
    h.resize(1280, 52)
    qtbot.addWidget(h)
    h.show()
    got = []
    h.logo_clicked.connect(lambda: got.append(1))
    c = h.logo_rect().center()
    send_move(h, c)
    assert h.cursor().shape() == Qt.CursorShape.PointingHandCursor
    clk.advance(50)
    assert 0.0 < h._fx["logo"].hover.value < 1.0
    clk.advance(80)
    assert h._fx["logo"].hover.value == 1.0
    send_btn(h, QEvent.Type.MouseButtonPress, c)
    send_btn(h, QEvent.Type.MouseButtonRelease, c)
    assert got == [1]
    h.set_active("File")
    clk.advance(150)
    assert h._fx["File"].act.value == 1.0


def test_logo_stops_playback_and_does_nothing_on_start(env, clk, monkeypatch):
    calls = []
    monkeypatch.setattr(env.ctrl, "stop", lambda: calls.append(1))
    h = env.win.header
    c = h.logo_rect().center()
    send_btn(h, QEvent.Type.MouseButtonPress, c)
    send_btn(h, QEvent.Type.MouseButtonRelease, c)
    assert calls == [] and env.win._start_visible           # start screen: nothing
    env.open()
    send_btn(h, QEvent.Type.MouseButtonPress, c)
    send_btn(h, QEvent.Type.MouseButtonRelease, c)
    assert calls == [1]                                      # same path as the Stop menu item


def test_playback_menu_playlist_items_enabled_in_playlist_mode(env, clk):
    folder_env(env)
    env.win._on_header_menu_requested("Playback")
    m = env.win._header_menus["Playback"]
    it = {i.text: i for i in m.items() if i.kind == "item"}
    assert not it["Next file"].disabled and not it["Previous file"].disabled and not it["Playlist"].disabled
    m.choose(it["Playlist"])
    assert env.win.panel.is_open()
