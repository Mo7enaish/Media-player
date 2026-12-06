"""Widget-level UI tests: tokens, icons, Timeline, ControlBar, PopupMenu, HeaderBar."""
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget

from hplayer.ui import icons, motion, theme
from hplayer.ui.control_bar import ControlBar
from hplayer.ui.header import HeaderBar
from hplayer.ui.menus import MenuItem, PopupMenu
from hplayer.ui.timeline import Timeline, format_time


def send(widget, kind, pos, button=Qt.MouseButton.LeftButton):
    buttons = button if kind != QEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton
    ev = QMouseEvent(kind, QPointF(pos), QPointF(widget.mapToGlobal(pos)), button, buttons,
                     Qt.KeyboardModifier.NoModifier)
    widget.window()  # keep ref
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(widget, ev)


def click(widget, pos):
    send(widget, QEvent.Type.MouseButtonPress, pos)
    send(widget, QEvent.Type.MouseButtonRelease, pos)


def move(widget, pos):
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(widget.mapToGlobal(pos)),
                     Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(widget, ev)


# ---------------- tokens / icons ----------------
def test_theme_tokens_match_spec():
    assert theme.BG.name().upper() == "#0E0F16"
    assert theme.SURFACE.name().upper() == "#191B25"
    assert theme.SURFACE_2.name().upper() == "#22253A"
    assert theme.BORDER.name().upper() == "#262939"
    assert theme.TRACK.name().upper() == "#2C2F42"
    assert theme.TEXT.name().upper() == "#EEF0F6"
    assert theme.MUTED.name().upper() == "#9A9FB2"
    assert theme.ACCENT.name().upper() == "#2DD4BF"
    assert theme.WARN.name().upper() == "#F2A65A"
    assert (theme.RADIUS_BUTTON, theme.RADIUS_MENU, theme.RADIUS_DIALOG, theme.RADIUS_VIDEO,
            theme.RADIUS_CARD) == (10, 14, 20, 18, 14)
    assert (theme.MOTION_OVERLAY_IN_MS, theme.MOTION_OVERLAY_OUT_MS, theme.MOTION_MENU_IN_MS) == (150, 250, 160)


@pytest.mark.parametrize("name", [
    "play", "pause", "back-30", "fwd-30", "volume", "volume-x", "captions", "settings", "maximize",
    "minimize", "audio-waveform", "plus", "x", "check", "warning", "chevron", "upload", "file-video"])
def test_icons_render(name):
    pm = icons.pixmap(name, 24, theme.TEXT)
    img = pm.toImage()
    assert any(img.pixelColor(x, y).alpha() > 0 for x in range(24) for y in range(24)), name


def test_icon_stroke_widths_copied_from_mockups():
    import re
    expect = {"back-30": "1.6", "fwd-30": "1.6", "upload": "1.6", "volume": "1.8", "captions": "1.8",
              "settings": "1.8", "maximize": "1.8", "audio-waveform": "1.8", "file-video": "1.8",
              "volume-x": "1.8", "minimize": "1.8", "plus": "2", "x": "2", "check": "2.2",
              "warning": "2", "chevron": "2"}
    for n, w in expect.items():
        svg = (icons.ICON_DIR / f"{n}.svg").read_text(encoding="utf-8")
        assert re.search(rf'stroke-width="{re.escape(w)}"', svg), n


def test_format_time():
    assert format_time(42 * 60 + 10) == "42:10"
    assert format_time(6512) == "1:48:32"
    assert format_time(5, hours=True) == "0:00:05"
    assert format_time(None) == "0:00"


# ---------------- Timeline ----------------
@pytest.fixture
def timeline(qtbot):
    host = QWidget()
    host.resize(1000, 60)
    tl = Timeline(host)
    tl.setGeometry(0, 20, 1000, Timeline.HEIGHT)
    qtbot.addWidget(host)
    host.show()
    tl.set_progress(100.0, 1000.0)
    tl._host = host
    return tl


def test_timeline_click_seeks(qtbot, timeline):
    got = []
    timeline.seek_requested.connect(got.append)
    x = 16 + (1000 - 32) * 0.5
    click(timeline, QPoint(int(x), 8))
    assert len(got) == 1 and got[0] == pytest.approx(500.0, abs=2)


def test_timeline_drag_signals(qtbot, timeline):
    ev = []
    timeline.drag_started.connect(lambda: ev.append("start"))
    timeline.drag_moved.connect(lambda t: ev.append(("move", round(t))))
    timeline.drag_finished.connect(lambda t: ev.append(("end", round(t))))
    seek = []
    timeline.seek_requested.connect(seek.append)
    send(timeline, QEvent.Type.MouseButtonPress, QPoint(116, 8))
    ev_move = QMouseEvent(QEvent.Type.MouseMove, QPointF(300, 8), QPointF(timeline.mapToGlobal(QPoint(300, 8))),
                          Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    from PySide6.QtWidgets import QApplication
    QApplication.sendEvent(timeline, ev_move)
    send(timeline, QEvent.Type.MouseButtonRelease, QPoint(300, 8))
    assert ev[0] == "start" and ev[1][0] == "move" and ev[-1][0] == "end"
    assert not seek
    assert not timeline.dragging


def test_timeline_hover_and_tooltip(qtbot, timeline):
    hov = []
    timeline.hover_changed.connect(hov.append)
    move(timeline, QPoint(16 + int(968 * 0.5), 8))
    assert hov == [True]
    tip = timeline.tooltip_widget()
    assert tip.isVisible()
    assert tip._text == "8:20"       # 500 s
    QTest.qWait(10)
    timeline.leaveEvent(None)
    assert hov == [True, False] and not tip.isVisible()


def test_timeline_no_duration_ignores_clicks(qtbot, timeline):
    timeline.set_progress(0, None)
    got = []
    timeline.seek_requested.connect(got.append)
    click(timeline, QPoint(300, 8))
    assert got == []


# ---------------- ControlBar ----------------
@pytest.fixture
def bar(qtbot):
    b = ControlBar()
    b.resize(1248, 56)
    qtbot.addWidget(b)
    b.show()
    return b


def test_controlbar_layout_matches_mockup(bar):
    r = bar.button_rects()
    assert r["play"].x() == 12 and r["play"].width() == 44 and r["play"].y() == 6
    assert r["back"].x() == 12 + 46 and r["fwd"].x() == 12 + 92 and r["volume"].x() == 12 + 138
    assert r["fs"].right() + 1 == 1248 - 12
    assert r["settings"].right() + 1 == r["fs"].x() - 2
    assert r["cc"].right() + 1 == r["settings"].x() - 2
    assert "audio" not in r
    assert bar.slider_rect().width() == 64 and bar.slider_rect().height() == 3


def test_controlbar_audio_button_only_when_asked(bar):
    bar.set_audio_visible(True)
    r = bar.button_rects()
    assert r["audio"].right() + 1 == r["cc"].x() - 2


@pytest.mark.parametrize("name,sig", [("play", "play_pause"), ("back", "back30"), ("fwd", "fwd30"),
                                       ("volume", "mute_toggled"), ("settings", "speed_menu"),
                                       ("fs", "fullscreen"), ("cc", "sub_menu"), ("audio", "audio_menu")])
def test_controlbar_buttons_emit(bar, name, sig):
    bar.set_audio_visible(True)
    bar.set_subs(True, False)
    hits = []
    getattr(bar, sig).connect(lambda: hits.append(1))
    click(bar, bar.button_rects()[name].center())
    assert hits == [1]


def test_controlbar_cc_disabled_without_subs(bar):
    hits = []
    bar.sub_menu.connect(lambda: hits.append(1))
    bar.set_subs(False, False)
    click(bar, bar.button_rects()["cc"].center())
    assert hits == []


def test_controlbar_volume_slider(bar):
    vols = []
    bar.volume_changed.connect(vols.append)
    sr = bar.slider_rect()
    move(bar, bar.button_rects()["volume"].center())        # the slider opens on hover (spec 11)
    motion.driver().finish_all()
    click(bar, QPoint(sr.x() + 32, sr.center().y()))
    assert vols and vols[-1] == 50


def test_controlbar_tooltips_and_badge(bar):
    assert bar.tooltip_for("back") == "Back 5 s"
    assert bar.tooltip_for("fwd") == "Forward 5 s"
    assert bar.tooltip_for("play") == "Play (Space)"
    bar.set_playing(True)
    assert bar.tooltip_for("play") == "Pause (Space)"
    assert bar.tooltip_for("volume") == "Volume (M)"
    assert bar.tooltip_for("audio") == "Audio track (A)"
    assert bar.tooltip_for("cc") == "Subtitles (J)"
    assert bar.tooltip_for("fs") == "Fullscreen (F)"
    bar.set_speed(1.5)
    assert bar.tooltip_for("settings") == "Settings \u2014 speed 1.5\u00d7"
    bar.set_fullscreen_state(True)
    assert bar.tooltip_for("fs") == "Exit fullscreen (F)"


def test_controlbar_hover_signal(bar):
    hov = []
    bar.hover_changed.connect(hov.append)
    bar.enterEvent(None)
    bar.leaveEvent(None)
    assert hov == [True, False]


def test_controlbar_never_takes_focus(bar):
    assert bar.focusPolicy() == Qt.FocusPolicy.NoFocus


# ---------------- PopupMenu ----------------
@pytest.fixture
def host(qtbot):
    h = QWidget()
    h.resize(1248, 716)
    qtbot.addWidget(h)
    h.show()
    return h


def speed_items():
    return [MenuItem("Normal" if s == 1 else f"{s:g}\u00d7", s, checked=(s == 1.5))
            for s in (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0)]


def test_speed_menu_geometry_matches_mockup(host):
    m = PopupMenu("speed", host)
    m.set_items(speed_items(), title="Playback speed")
    assert m.box_size() == (190, 394)         # measured from the mockup render
    m.popup_above(1248 - 58, 716 - 80)
    from hplayer.ui.menus import SHADOW_MARGIN
    assert m.x() + SHADOW_MARGIN + 190 == 1248 - 58
    assert m.y() + SHADOW_MARGIN + 394 == 716 - 80


def test_track_menu_geometry(host):
    m = PopupMenu("track", host)
    from hplayer.ui.menus import MenuItem as MI
    m.set_items([MI("Off", None), MI("Arabic", 1, checked=True), MI("English", 2, detail="SDH"),
                 MI("French", 3)], title="Subtitles", footer="J next track \u00b7 V show/hide")
    w, h = m.box_size()
    assert w == 260 and abs(h - 254) <= 1


def test_menu_chosen_and_signals(host, qtbot):
    m = PopupMenu("speed", host)
    m.set_items(speed_items(), title="Playback speed")
    opened, closed, chosen = [], [], []
    m.opened.connect(lambda: opened.append(1))
    m.closed.connect(lambda: closed.append(1))
    m.chosen.connect(chosen.append)
    m.popup_above(1000, 600)
    assert opened == [1] and m.is_open()
    from hplayer.ui.menus import SHADOW_MARGIN
    r = m.row_rect(4)                         # 1.25x
    click(m, QPoint(SHADOW_MARGIN + r.center().x(), SHADOW_MARGIN + r.center().y()))
    assert chosen == [1.25] and closed == [1] and not m.is_open()


def test_disabled_item_not_chosen(host):
    m = PopupMenu("header", host)
    m.set_items([MenuItem("Stop", "stop", disabled=True)])
    got = []
    m.chosen.connect(got.append)
    m.popup_below(100, 46)
    from hplayer.ui.menus import SHADOW_MARGIN
    r = m.row_rect(0)
    click(m, QPoint(SHADOW_MARGIN + r.center().x(), SHADOW_MARGIN + r.center().y()))
    assert got == []


def test_header_menu_variant_and_submenu_alignment(host):
    sub = PopupMenu("submenu", host)
    sub.set_items([MenuItem("a.mkv", 1), MenuItem("b.mkv", 2)], title="Recent files")
    m = PopupMenu("header", host)
    m.set_items([MenuItem("Open\u2026", "open", shortcut="Ctrl+O"),
                 MenuItem("Recent files", None, submenu=sub),
                 MenuItem(kind="separator"),
                 MenuItem("Exit", "exit", shortcut="Alt+F4")])
    assert m.box_size()[0] == 240 and sub.box_size()[0] == 300
    m.popup_below(96, theme.HEADER_MENU_TOP)
    from hplayer.ui.menus import SHADOW_MARGIN
    r = m.row_rect(1)
    m._open_sub(m.items()[1], r)
    assert sub.isVisible()
    # opens to the right with a 4 px gap, top-aligned with its item
    assert sub.x() + SHADOW_MARGIN == m.x() + SHADOW_MARGIN + 240 + 4
    assert sub.y() + SHADOW_MARGIN == m.y() + SHADOW_MARGIN + r.y()
    picked = []
    m.chosen.connect(picked.append)
    sub.choose(sub.items()[1])
    assert picked == [2] and not sub.is_open() and not m.is_open()
    motion.driver().finish_all()
    assert not sub.isVisible() and not m.isVisible()


def test_menu_never_takes_focus(host):
    m = PopupMenu("speed", host)
    assert m.focusPolicy() == Qt.FocusPolicy.NoFocus


# ---------------- HeaderBar ----------------
def test_header_bar(qtbot):
    h = HeaderBar()
    h.resize(1280, 52)
    qtbot.addWidget(h)
    h.show()
    assert h.height() == 52
    got = []
    h.menu_requested.connect(got.append)
    for n in ("File", "Playback", "Settings"):
        click(h, h.button_rect(n).center())
    assert got == ["File", "Playback", "Settings"]
    assert h.button_rect("File").height() == 32
    h.set_active("File")
    h.set_file_name("x.mkv")
    assert h.file_name() == "x.mkv"


def test_sora_loaded_with_distinct_variable_weights():
    from PySide6.QtGui import QFontDatabase, QFontInfo, QFontMetricsF
    from hplayer.ui.fonts import font
    assert "Sora" in QFontDatabase.families() and "Noto Naskh Arabic" in QFontDatabase.families()
    widths = {}
    for w in (400, 500, 600):
        f = font(13, w)
        assert QFontInfo(f).family() == "Sora" and QFontInfo(f).weight() == w
        widths[w] = QFontMetricsF(f).horizontalAdvance("Continue watching")
    assert widths[400] < widths[500] < widths[600]


def test_skip_buttons_are_five_seconds():
    from hplayer.ui import theme
    assert theme.SKIP_BUTTON_S == 5


def test_click_time_toggles_elapsed_and_remaining(qtbot):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from hplayer.ui.control_bar import ControlBar
    bar = ControlBar()
    qtbot.addWidget(bar)
    bar.resize(1200, 56)
    bar.set_time(78.0, 6620.0)
    assert bar._cur_text() == "1:18"
    r = bar._time_rect()
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(r.x() + 5, r.center().y()))
    assert bar._cur_text() == "-1:49:02"
    QTest.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(bar._time_rect().x() + 5, r.center().y()))
    assert bar._cur_text() == "1:18"
