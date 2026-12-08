"""MainWindow tests with FakeEngine / FakeClock: wiring, OverlayVisibility, shortcuts, title, fullscreen."""
from pathlib import Path

from hplayer.ui import motion
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hplayer.controller.playback import PlaybackController
from hplayer.core.store import Store
from hplayer.core.types import PlayState
from hplayer.ui import theme
from hplayer.ui.main_window import MainWindow
from tests.fakes import A1, A2, S1, S2, S3, FakeClock, FakeEngine

from tests.arabic import AR_DIR, AR_FILE, AR_TITLE  # noqa: E402
ROOT = Path(__file__).resolve().parent.parent


class Env:
    def __init__(self, qtbot, tmp_path):
        self.tmp = tmp_path
        self.clock = FakeClock(1000.0)
        self.eng = FakeEngine()
        self.store = Store(":memory:")
        self.ctrl = PlaybackController(self.eng, self.store, self.clock)
        self.win = MainWindow(self.ctrl, self.eng, self.clock)
        qtbot.addWidget(self.win)
        self.win.resize(1280, 800)
        self.win.show()
        qtbot.waitExposed(self.win)

    def open(self, name="a.mkv", sub=None, audio=(A1, A2), subs=(S1, S2, S3), aid=1, sid=1):
        d = self.tmp if sub is None else self.tmp / sub
        d.mkdir(parents=True, exist_ok=True)
        p = d / name
        p.write_bytes(b"x" * 10)
        self.ctrl.open(str(p))
        self.eng.fake_loaded(3600.0, list(audio), list(subs), aid, sid)
        self.eng.clear_calls()
        return p

    def tick(self, secs=0.0):
        self.clock.advance(secs)
        self.win._tick_ui()

    def margin_calls(self):
        return [a[0] for a, k in self.eng.of("set_sub_margin")]

    def osd(self):
        return [a[0] for a, k in self.eng.of("show_osd")]


@pytest.fixture
def env(qtbot, tmp_path):
    return Env(qtbot, tmp_path)


def surf_rect(win):
    from PySide6.QtCore import QRect
    return QRect(win.surface.mapTo(win, QPoint(0, 0)), win.surface.size())


def move_over_video(env, pos=QPoint(300, 200)):
    s = env.win.surface
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(s.mapToGlobal(pos)),
                     Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(s, ev)


# ---------------- construction / render ----------------
def test_constructs_and_attaches_render(env, qtbot):
    assert env.win.surface.isValid()
    assert "attach_render" in env.eng.names()
    assert env.win.windowTitle() == "7enaish Player"
    assert env.win.header.height() == 52
    # video: margin 0 16 16 below the 52 px header
    g = surf_rect(env.win)
    assert (g.x(), g.y()) == (16, 52) and g.width() == 1280 - 32 and g.bottom() + 1 == 800 - 16
    assert env.win.surface.mask.radius == theme.RADIUS_VIDEO


def test_start_screen_placeholder_until_file_opens(env):
    assert env.win.start_widget.isVisible()
    env.open()
    motion.driver().finish_all()
    assert not env.win.start_widget.isVisible()
    env.ctrl.stop()
    assert env.win.start_widget.isVisible()


# ---------------- window title (Arabic) ----------------
def test_window_title_arabic_file(env):
    env.open(AR_FILE, sub=AR_DIR)
    assert env.win.windowTitle() == AR_TITLE
    assert env.win.header.file_name() == AR_FILE
    env.ctrl.stop()
    assert env.win.windowTitle() == "7enaish Player"


def test_window_title_real_arabic_media_path(env):
    p = ROOT / "test_media" / AR_DIR / AR_FILE
    if not p.exists():
        pytest.skip("test media missing")
    env.ctrl.open(str(p))
    assert env.win.windowTitle() == AR_TITLE


# ---------------- tracks -> buttons ----------------
def test_audio_button_hidden_and_cc_enabled_without_tracks(env):
    env.open(audio=(A1,), subs=(), aid=1, sid=None)
    c = env.win.overlay.controls
    assert "audio" not in c.button_rects()
    assert c._subs_enabled and not c._subs_on         # CC is enabled whenever a video is open (spec 12.1 / 3.2)


def test_audio_button_shown_with_two_tracks_and_cc_underline(env):
    env.open()
    c = env.win.overlay.controls
    assert "audio" in c.button_rects() and c._subs_enabled and c._subs_on
    env.ctrl.select_sub(None)
    assert not c._subs_on
    env.ctrl.select_sub(2)
    assert c._subs_on


# ---------------- OverlayVisibility wiring ----------------
def test_overlay_hides_after_2_5_s_and_shows_on_mouse(env, qtbot):
    env.open()
    assert env.win.vis.visible
    env.tick(2.4)
    assert env.win.vis.visible
    env.tick(0.2)
    assert not env.win.vis.visible and not env.win.vis.cursor_visible
    assert env.win.surface.cursor().shape() == Qt.CursorShape.BlankCursor
    assert env.win.overlay.target == 0.0
    move_over_video(env)
    assert env.win.vis.visible and env.win.vis.cursor_visible
    assert env.win.overlay.target == 1.0
    assert env.win.surface.cursor().shape() != Qt.CursorShape.BlankCursor


def test_overlay_never_hides_while_paused(env):
    env.open()
    env.ctrl.toggle_pause()
    assert env.ctrl._state == PlayState.PAUSED
    env.tick(10)
    assert env.win.vis.visible


def test_overlay_never_hides_while_menu_open_or_hover_or_drag(env):
    env.open()
    env.win.open_overlay_menu("settings")
    env.tick(10)
    assert env.win.vis.visible
    env.win.close_menus()
    env.tick(0.1)
    env.tick(2.6)
    assert not env.win.vis.visible
    move_over_video(env)
    env.win.overlay.controls.hover_changed.emit(True)
    env.tick(10)
    assert env.win.vis.visible
    env.win.overlay.controls.hover_changed.emit(False)
    env.win.overlay.timeline.drag_started.emit()
    env.tick(10)
    assert env.win.vis.visible
    env.win.overlay.timeline.drag_finished.emit(5.0)
    env.tick(2.6)
    assert not env.win.vis.visible


def test_mouse_leaving_video_hides_immediately(env):
    env.open()
    env.win.vis.mouse_left_video()
    assert not env.win.vis.visible


def test_subtitle_margin_follows_overlay(env):
    env.open()
    env.win.surface.resize(env.win.surface.size())   # no-op
    env.tick(2.6)
    assert env.margin_calls()[-1] == 22
    n = len(env.margin_calls())
    env.tick(0.1)                                     # no repeat when nothing changes
    assert len(env.margin_calls()) == n
    move_over_video(env)
    assert env.margin_calls()[-1] > 22
    # resize while visible recalculates
    before = env.margin_calls()[-1]
    env.win.resize(1280, 1000)
    QTest.qWait(50)
    assert env.margin_calls()[-1] != before


def test_key_press_shows_overlay(env):
    env.open()
    env.tick(2.6)
    assert not env.win.vis.visible
    QTest.keyClick(env.win, Qt.Key.Key_Right)
    assert env.win.vis.visible


# ---------------- shortcuts ----------------
def test_space_toggles_pause(env):
    env.open()
    QTest.keyClick(env.win, Qt.Key.Key_Space)
    assert env.eng.count("pause") == 1
    QTest.keyClick(env.win, Qt.Key.Key_Space)
    assert env.eng.count("play") == 1


def test_seek_keys_and_osd(env):
    env.open()
    QTest.keyClick(env.win, Qt.Key.Key_Right)
    QTest.keyClick(env.win, Qt.Key.Key_Left)
    QTest.keyClick(env.win, Qt.Key.Key_Right, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(env.win, Qt.Key.Key_Left, Qt.KeyboardModifier.ShiftModifier)
    assert [a[0] for a, k in env.eng.of("seek_relative")] == [5, -5, 30, -30]
    assert env.osd() == ["+5 s", "\u22125 s", "+30 s", "\u221230 s"]


def test_volume_mute_speed_keys(env):
    env.open()
    env.store.volume = 50
    QTest.keyClick(env.win, Qt.Key.Key_Up)
    assert env.store.volume == 55
    QTest.keyClick(env.win, Qt.Key.Key_Down)
    QTest.keyClick(env.win, Qt.Key.Key_Down)
    assert env.store.volume == 45
    QTest.keyClick(env.win, Qt.Key.Key_M)
    assert env.store.muted
    QTest.keyClick(env.win, Qt.Key.Key_BracketRight)
    assert [a[0] for a, k in env.eng.of("set_speed")] == [1.25]
    QTest.keyClick(env.win, Qt.Key.Key_BracketLeft)
    QTest.keyClick(env.win, Qt.Key.Key_BracketLeft)
    QTest.keyClick(env.win, Qt.Key.Key_Backspace)
    assert [a[0] for a, k in env.eng.of("set_speed")] == [1.25, 1.0, 0.75, 1.0]


def test_frame_step_keys(env):
    env.open()
    QTest.keyClick(env.win, Qt.Key.Key_Period)
    assert env.eng.count("frame_step") == 1
    QTest.keyClick(env.win, Qt.Key.Key_Comma)
    assert env.eng.count("frame_back_step") == 1


def test_track_keys_and_osd(env):
    env.open()
    QTest.keyClick(env.win, Qt.Key.Key_A)
    assert [a[0] for a, k in env.eng.of("set_audio_track")] == [2]
    assert env.osd()[-1] == "Audio: Arabic \u2014 AAC stereo"
    QTest.keyClick(env.win, Qt.Key.Key_J)
    assert [a[0] for a, k in env.eng.of("set_sub_track")] == [2]
    assert env.osd()[-1] == "Subtitles: Arabic"
    QTest.keyClick(env.win, Qt.Key.Key_V)
    assert [a[0] for a, k in env.eng.of("set_sub_visible")] == [False]
    assert env.osd()[-1] == "Subtitles: Off"


def test_audio_and_sub_keys_do_nothing_without_tracks(env):
    env.open(audio=(), subs=(), aid=None, sid=None)
    for k in (Qt.Key.Key_A, Qt.Key.Key_J, Qt.Key.Key_V):
        QTest.keyClick(env.win, k)
    assert env.eng.count("set_audio_track") == 0 and env.eng.count("set_sub_track") == 0
    assert env.osd() == []


def test_info_key_shows_osd(env):
    env.open()
    QTest.keyClick(env.win, Qt.Key.Key_I)
    assert env.osd() and env.osd()[-1].startswith("Decoder:")


def test_ctrl_o_emits_open_requested(env, qtbot):
    with qtbot.waitSignal(env.win.open_requested, timeout=500):
        QTest.keyClick(env.win, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)


def test_fullscreen_key_and_esc(env, qtbot):
    env.open()
    QTest.keyClick(env.win, Qt.Key.Key_F)
    assert env.win.isFullScreen()
    assert not env.win.header.isVisible()
    g = surf_rect(env.win)
    assert g.x() == 0 and g.y() == 0 and g.width() == env.win.width() and g.height() == env.win.height()
    assert env.win.surface.mask.radius == 0
    assert env.win.overlay.controls._fullscreen
    QTest.keyClick(env.win, Qt.Key.Key_Escape)
    assert not env.win.isFullScreen()
    assert env.win.header.isVisible()
    assert env.win.surface.mask.radius == theme.RADIUS_VIDEO
    assert surf_rect(env.win).x() == 16


def test_esc_outside_fullscreen_does_nothing(env):
    env.open()
    QTest.keyClick(env.win, Qt.Key.Key_Escape)
    assert not env.win.isFullScreen() and env.win.isVisible()


def test_esc_closes_menu_before_leaving_fullscreen(env):
    env.open()
    QTest.keyClick(env.win, Qt.Key.Key_F)
    env.win.open_overlay_menu("settings")
    assert env.win._speed_menu.is_open()
    QTest.keyClick(env.win, Qt.Key.Key_Escape)
    assert not env.win._speed_menu.is_open() and env.win.isFullScreen()
    QTest.keyClick(env.win, Qt.Key.Key_Escape)
    assert not env.win.isFullScreen()


def test_double_click_is_fullscreen_and_play_state_unchanged(env, qtbot):
    env.open()
    s = env.win.surface
    QTest.mousePress(s, Qt.MouseButton.LeftButton, pos=QPoint(300, 200))     # the press toggles at once ...
    assert env.eng.count("pause") == 1
    QTest.mouseRelease(s, Qt.MouseButton.LeftButton, pos=QPoint(300, 200))
    s.double_clicked.emit()                                                  # ... the double-click puts it back
    assert env.win.isFullScreen()
    qtbot.wait(120)
    assert env.eng.count("pause") == 1 and env.eng.count("play") == 1


def test_video_click_toggles_pause_on_press_without_waiting(env):
    env.open()
    QTest.mousePress(env.win.surface, Qt.MouseButton.LeftButton, pos=QPoint(300, 200))
    assert env.eng.count("pause") == 1
    QTest.mouseRelease(env.win.surface, Qt.MouseButton.LeftButton, pos=QPoint(300, 200))


# ---------------- menus ----------------
def test_speed_menu_choice_sets_speed(env):
    env.open()
    env.win.open_overlay_menu("settings")
    m = env.win._speed_menu
    assert m.is_open() and env.win.vis.visible
    items = m.items()
    assert [i.text for i in items][:5] == ["0.25\u00d7", "0.5\u00d7", "0.75\u00d7", "Normal", "1.25\u00d7"]
    assert [i.checked for i in items].count(True) == 1 and items[3].checked
    m.choose(items[5])
    assert [a[0] for a, k in env.eng.of("set_speed")] == [1.5]
    assert not m.is_open()


def test_sub_menu_content_and_off(env):
    env.open()
    env.win.open_overlay_menu("cc")
    m = env.win._sub_menu
    texts = [i.text for i in m.items()]
    assert texts == ["Off", "English", "Arabic", "French", "", "Add subtitle file…", "Adjust timing and size…"]
    assert m.items()[1].detail == "SDH"
    assert m.items()[1].checked
    m.choose(m.items()[0])
    assert [a[0] for a, k in env.eng.of("set_sub_track")] == [None]


def test_audio_menu_selects_track(env):
    env.open()
    env.win.open_overlay_menu("audio")
    m = env.win._audio_menu
    assert [i.text for i in m.items()] == ["English \u2014 AC3 5.1", "Arabic \u2014 AAC stereo"]
    m.choose(m.items()[1])
    assert [a[0] for a, k in env.eng.of("set_audio_track")] == [2]


def test_menu_is_right_aligned_to_its_button(env):
    env.open()
    from hplayer.ui.menus import SHADOW_MARGIN
    env.win.open_overlay_menu("settings")
    m = env.win._speed_menu
    btn = env.win.overlay.controls.button_rects()["settings"]
    right = env.win.overlay.controls.mapTo(env.win.surface, QPoint(btn.right() + 1, 0)).x()
    assert m.x() + SHADOW_MARGIN + 190 == right
    assert m.y() + SHADOW_MARGIN + m.box_size()[1] == env.win.surface.height() - 80


def test_outside_click_closes_menu(env, qtbot):
    env.open()
    env.win.open_overlay_menu("settings")
    assert env.win._speed_menu.is_open()
    QTest.mouseClick(env.win.header, Qt.MouseButton.LeftButton, pos=QPoint(900, 20))
    assert not env.win._speed_menu.is_open()
    assert env.eng.count("pause") == 0


def test_cc_button_active_while_menu_open(env):
    env.open()
    env.win.open_overlay_menu("cc")
    assert env.win.overlay.controls._active == "cc"
    env.win.close_menus()
    assert env.win.overlay.controls._active is None


# ---------------- state / timeline ----------------
def test_state_updates_are_throttled_to_the_tick(env):
    env.open()
    for p in (1.0, 2.0, 3.0):
        env.eng.fake_position(p)
    assert env.win.overlay.controls._pos != 3.0
    env.tick()
    assert env.win.overlay.controls._pos == 3.0
    assert env.win.overlay.timeline._pos == 3.0


def test_timeline_click_seeks_through_controller(env):
    env.open()
    env.win.overlay.timeline.seek_requested.emit(120.0)
    assert [a[0] for a, k in env.eng.of("seek_absolute")] == [120.0]


def test_play_button_icon_follows_pause_state(env):
    env.open()
    assert env.win.overlay.controls._playing
    env.ctrl.toggle_pause()
    assert not env.win.overlay.controls._playing


def test_control_buttons_call_controller(env):
    env.open()
    c = env.win.overlay.controls
    c.back30.emit()
    c.fwd30.emit()
    assert [a[0] for a, k in env.eng.of("seek_relative")] == [-5, 5]
    assert env.osd()[-2:] == ["\u22125 s", "+5 s"]
    c.volume_changed.emit(30)
    assert env.store.volume == 30
    c.mute_toggled.emit()
    assert env.store.muted
    c.play_pause.emit()
    assert env.eng.count("pause") == 1


def test_scrub_drag_seeks(env):
    env.open()
    t = env.win.overlay.timeline
    t.drag_started.emit()
    t.drag_moved.emit(50.0)
    t.drag_finished.emit(60.0)
    seeks = [a[0] for a, k in env.eng.of("seek_absolute")]
    assert seeks[-1] == 60.0


# ---------------- resume hook ----------------
def test_resume_prompt_default_is_the_real_modal(env):
    env.open()
    env.ctrl._prompt_open = True
    env.ctrl._pending_resume = 60.0
    env.ctrl.resume_prompt.emit(60.0, 3600.0, "a.mkv")
    from hplayer.ui.resume_prompt import ResumePrompt
    assert isinstance(env.win.modal(), ResumePrompt)
    QTest.keyClick(env.win.modal(), Qt.Key.Key_Return)
    assert env.win.modal() is None
    assert [a[0] for a, k in env.eng.of("seek_absolute")] == [60.0]


def test_resume_prompt_custom_handler(env):
    got = []
    env.win.resume_prompt_handler = lambda p, d, t: got.append((p, d, t))
    env.ctrl.resume_prompt.emit(42.0, 100.0, "x")
    assert got == [(42.0, 100.0, "x")] and env.win.modal() is None


# ---------------- misc ----------------
def test_buttons_never_take_focus(env):
    for w in (env.win.overlay.controls, env.win.overlay.timeline, env.win.header, env.win._speed_menu):
        assert w.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_close_saves_and_releases_render(qtbot, tmp_path):
    e = Env(qtbot, tmp_path)
    e.win.close()
    assert "detach_render" in e.eng.names() and "stop" in e.eng.names()


# ---- folder playlist plumbing (keys, folder drop) ----
def test_playlist_keys_n_p_home(env):
    from PySide6.QtCore import QMimeData, QPointF, QUrl
    from PySide6.QtGui import QDropEvent
    d = env.tmp / "show"
    d.mkdir()
    for n in ("1.mkv", "2.mkv"):
        (d / n).write_bytes(b"x" * 10)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(d))])
    ev = QDropEvent(QPointF(300, 300), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier)
    env.win.dropEvent(ev)
    assert env.ctrl.playlist is not None and env.win.windowTitle() == "1.mkv (1/2) \u2014 7enaish Player"
    env.eng.fake_loaded(3600.0, [], [], None, None)
    QTest.keyClick(env.win, Qt.Key.Key_N)
    assert env.win.windowTitle() == "2.mkv (2/2) \u2014 7enaish Player"
    env.eng.fake_loaded(3600.0, [], [], None, None)
    env.eng.clear_calls()
    QTest.keyClick(env.win, Qt.Key.Key_Home)
    assert env.eng.of("seek_absolute") == [((0.0,), {})]
    QTest.keyClick(env.win, Qt.Key.Key_P)
    assert env.win.windowTitle() == "1.mkv (1/2) \u2014 7enaish Player"
