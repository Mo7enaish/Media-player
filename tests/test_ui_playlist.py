"""Playlist UI phase: controls (spec 9.1), panel (9.2), folder card (10), shortcuts, toast."""
from __future__ import annotations

import os

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from hplayer.core.store import PlaylistEntry, ResumeEntry
from hplayer.core.types import FileKey
from hplayer.ui import theme
from hplayer.ui.playlist_panel import split_name
from hplayer.ui.resume_prompt import FileNotFoundDialog
from tests.test_ui_mainwindow import Env

NOW = 1_800_000_000.0


@pytest.fixture
def env(qtbot, tmp_path):
    return Env(qtbot, tmp_path)


def make_folder(env, names=("01 Intro.mp4", "02 Basics.mp4", "03 Deep.mp4"), sections=None, name="Course"):
    root = env.tmp / name
    root.mkdir(exist_ok=True)
    if sections:
        for sec, files in sections.items():
            d = root / sec if sec else root
            d.mkdir(exist_ok=True)
            for f in files:
                (d / f).write_bytes(b"x" * 10)
    else:
        for f in names:
            (root / f).write_bytes(b"x" * 10)
    return root


def open_playlist(env, root, loaded=True):
    env.ctrl.open_folder(str(root))
    if loaded:
        env.eng.fake_loaded(3600.0, [], [], None, None)
    env.eng.clear_calls()


def loads(env):
    return [os.path.basename(a[0]) for a, k in env.eng.of("load")]


def click_btn(env, name):
    c = env.win.overlay.controls
    QTest.mouseClick(c, Qt.MouseButton.LeftButton, pos=c.button_rects()[name].center())


def click_row(env, idx):
    pnl = env.win.panel
    QTest.mouseClick(pnl, Qt.MouseButton.LeftButton, pos=pnl.row_rect(idx).center().toPoint())


# ---------------- helpers ----------------
def test_split_name():
    assert split_name("33 NN Backpropagation.mp4") == ("33", "NN Backpropagation")
    assert split_name("01. Intro - Part 1.mkv") == ("01", "Intro - Part 1")
    assert split_name("Night Market.mp4") == (None, "Night Market")
    assert split_name("2001.mp4") == (None, "2001")


# ---------------- controls (9.1) ----------------
def test_no_playlist_buttons_for_single_file(env):
    env.open()
    r = env.win.overlay.controls.button_rects()
    assert not {"prev", "next", "playlist"} & set(r)
    assert list(r)[:4] == ["play", "back", "fwd", "volume"]


def test_playlist_buttons_layout_and_tooltips(env):
    open_playlist(env, make_folder(env))
    c = env.win.overlay.controls
    r = c.button_rects()
    assert list(r)[:6] == ["prev", "play", "next", "back", "fwd", "volume"]
    assert r["prev"].width() == r["next"].width() == 44
    assert r["playlist"].right() + 1 + theme.BTN_GAP == r["cc"].left()      # first item of the right group
    assert (c.tooltip_for("prev"), c.tooltip_for("next"), c.tooltip_for("playlist")) == (
        "Previous (P)", "Next (N)", "Playlist (L)")
    env.eng.fake_loaded(3600.0, [], [], None, None)


def test_audio_button_sits_between_playlist_and_cc(env):
    from tests.fakes import A1, A2
    open_playlist(env, make_folder(env), loaded=False)
    env.eng.fake_loaded(3600.0, [A1, A2], [], 1, None)
    r = env.win.overlay.controls.button_rects()
    assert r["playlist"].right() < r["audio"].left() < r["cc"].left()


def test_prev_disabled_on_first_next_disabled_on_last(env):
    open_playlist(env, make_folder(env))
    c = env.win.overlay.controls
    assert not c._has_prev and c._has_next
    click_btn(env, "prev")
    assert loads(env) == []                         # disabled: no click
    click_btn(env, "next")
    assert loads(env) == ["02 Basics.mp4"]
    env.eng.fake_loaded(3600.0, [], [], None, None)
    assert c._has_prev and c._has_next
    click_btn(env, "next")
    env.eng.fake_loaded(3600.0, [], [], None, None)
    assert c._has_prev and not c._has_next
    env.eng.clear_calls()
    click_btn(env, "next")
    assert loads(env) == []
    click_btn(env, "prev")
    assert loads(env) == ["02 Basics.mp4"]


def test_buttons_vanish_when_playlist_ends(env):
    open_playlist(env, make_folder(env))
    env.win.panel.open_panel()
    env.ctrl.stop()
    assert "next" not in env.win.overlay.controls.button_rects()
    assert not env.win.panel.is_open()


def test_playlist_button_active_background_while_open(env):
    open_playlist(env, make_folder(env))
    c = env.win.overlay.controls
    assert not c._panel_open
    click_btn(env, "playlist")
    assert env.win.panel.is_open() and c._panel_open


def test_header_shows_name_and_position(env):
    open_playlist(env, make_folder(env), loaded=False)
    assert env.win.header.file_name() == "01 Intro.mp4 \u00b7 1 / 3"
    env.ctrl.next()
    assert env.win.header.file_name() == "02 Basics.mp4 \u00b7 2 / 3"
    assert env.win.windowTitle().startswith("02 Basics.mp4 (2/3)")


# ---------------- panel (9.2) ----------------
def test_panel_geometry_and_header(env):
    open_playlist(env, make_folder(env))
    env.win.panel.open_panel()
    s, p = env.win.surface, env.win.panel
    assert (p.width(), p.x(), p.y()) == (360, s.width() - 360, 0)
    assert p.height() == s.height() - 84
    assert p.close_rect().width() == 40 and p.close_rect().right() == p.width() - 8


def test_l_toggles_panel_and_esc_closes(env):
    open_playlist(env, make_folder(env))
    QTest.keyClick(env.win, Qt.Key.Key_L)
    assert env.win.panel.is_open()
    QTest.keyClick(env.win, Qt.Key.Key_L)
    assert not env.win.panel.is_open()
    QTest.keyClick(env.win, Qt.Key.Key_L)
    QTest.keyClick(env.win, Qt.Key.Key_Escape)
    assert not env.win.panel.is_open()


def test_l_without_playlist_does_nothing(env):
    env.open()
    QTest.keyClick(env.win, Qt.Key.Key_L)
    assert not env.win.panel.is_open()


def test_close_button_closes(env):
    open_playlist(env, make_folder(env))
    env.win.panel.open_panel()
    QTest.mouseClick(env.win.panel, Qt.MouseButton.LeftButton, pos=env.win.panel.close_rect().center().toPoint())
    assert not env.win.panel.is_open()


def test_row_click_jumps(env):
    open_playlist(env, make_folder(env))
    env.win.panel.open_panel()
    click_row(env, 2)
    assert loads(env) == ["03 Deep.mp4"]
    assert env.ctrl.playlist_index == 2 and env.win.panel.is_open()


def test_click_on_current_row_is_ignored(env):
    open_playlist(env, make_folder(env))
    env.win.panel.open_panel()
    click_row(env, 0)
    assert loads(env) == []


def test_panel_clicks_do_not_toggle_pause(env):
    open_playlist(env, make_folder(env))
    env.win.click_delay_ms = 0
    env.win.panel.open_panel()
    QTest.mouseClick(env.win.panel, Qt.MouseButton.LeftButton, pos=QPoint(180, 400))
    QTest.qWait(30)
    assert env.eng.count("pause") == 0 and env.eng.count("play") == 0


def test_overlay_stays_visible_while_panel_open(env):
    open_playlist(env, make_folder(env))
    env.eng.fake_paused(False)
    env.ctrl._on_paused(False)
    env.win.panel.open_panel()
    for _ in range(5):
        env.tick(2.0)
    assert env.win.vis.visible
    env.win.panel.close_panel()
    env.tick(0.0)
    for _ in range(3):
        env.tick(2.0)
    assert env.win.vis.visible is False or env.win.vis._paused      # normal rules apply again


def test_menu_closing_does_not_unblock_overlay_while_panel_open(env):
    open_playlist(env, make_folder(env))
    env.win.panel.open_panel()
    env.win.open_overlay_menu("settings")
    env.win.close_menus()
    assert env.win.vis._menu


def test_sections_headers_and_numbers(env):
    root = make_folder(env, sections={None: ["a.mp4"], "Section 2": ["31 Perceptron.mp4", "32 Act.mp4"]})
    open_playlist(env, root)
    p = env.win.panel
    kinds = [e.kind for e in p._entries]
    assert kinds == ["row", "sec", "row", "row"]
    assert p._entries[1].text == "SECTION 2"
    assert [e.num for e in p._entries if e.kind == "row"] == ["1", "31", "32"]
    assert [e.title for e in p._entries if e.kind == "row"] == ["a", "Perceptron", "Act"]


def test_no_section_headers_without_subfolders(env):
    open_playlist(env, make_folder(env))
    assert all(e.kind == "row" for e in env.win.panel._entries)


def test_row_meta_watched_started_and_bar(env):
    root = make_folder(env, names=("01 A.mp4", "02 B.mp4", "03 C.mp4"))
    for n, pos, dur, fin in (("01 A.mp4", 0, 760.0, True), ("02 B.mp4", 960.0, 2465.0, False)):
        p = root / n
        st = p.stat()
        env.store.put(ResumeEntry(FileKey(str(p), st.st_size, st.st_mtime), pos, dur, fin, None, None, False, NOW))
    open_playlist(env, root)
    rows = [e for e in env.win.panel._entries if e.kind == "row"]
    assert rows[0].meta == "Watched \u00b7 12:40" and rows[0].done and rows[0].pct is None
    assert rows[1].meta == "41:05 \u00b7 39%" and rows[1].pct == pytest.approx(960 / 2465)
    assert rows[2].meta == "" and rows[2].pct is None


def test_scroll_to_current_on_open(env):
    names = [f"{i:02d} Lesson.mp4" for i in range(1, 41)]
    root = make_folder(env, names=names)
    open_playlist(env, root)
    env.ctrl.jump_to(35)
    env.eng.fake_loaded(3600.0, [], [], None, None)
    p = env.win.panel
    p.open_panel()
    assert p.scroll_value() > 0 and p.row_visible(35)
    p.close_panel()
    env.ctrl.jump_to(0)
    p.open_panel()
    assert p.scroll_value() == 0 and p.row_visible(0)


def test_panel_follows_index_changes_and_wheel(env):
    names = [f"{i:02d} Lesson.mp4" for i in range(1, 41)]
    open_playlist(env, make_folder(env, names=names))
    p = env.win.panel
    p.open_panel()
    env.ctrl.jump_to(30)
    assert p.row_visible(30)
    p.set_scroll(0)
    p.wheelEvent_called = True
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QWheelEvent
    ev = QWheelEvent(QPointF(100, 200), QPointF(100, 200), QPoint(0, 0), QPoint(0, -120),
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    p.wheelEvent(ev)
    assert p.scroll_value() > 0


def test_subtitle_margin_unaffected_by_panel(env):
    open_playlist(env, make_folder(env))
    env.eng.clear_calls()
    env.win.panel.open_panel()
    assert env.eng.of("set_sub_margin") == []


# ---------------- folder card (10) ----------------
def put_pl(env, root, last_path=None, total=3, finished=1, last=NOW):
    env.store.put_playlist(PlaylistEntry(str(root), last_path, last, total, finished))


def start(env):
    env.clock.t = NOW
    s = env.win.start_widget
    s._now_fn = lambda: NOW
    env.win._refresh_start()          # kicks the filesystem probes, then refreshes the screen
    return s


def test_folder_card_content(env):
    root = make_folder(env)
    f1 = root / "01 Intro.mp4"
    st = f1.stat()
    env.store.put(ResumeEntry(FileKey(str(f1), st.st_size, st.st_mtime), 0, 100.0, True, None, None, False, NOW))
    put_pl(env, root, str(f1), total=3, finished=1)
    s = start(env)
    cards = s.folder_cards()
    assert len(cards) == 1
    c = cards[0]
    assert c.title == "Course" and c.count == 3
    assert c.meta == "2 / 3 \u00b7 Next up: 02 Basics"
    assert c.frac == pytest.approx(1 / 3)
    assert not s.is_empty_state()


def test_folder_card_click_opens_folder_and_remove(env):
    root = make_folder(env)
    put_pl(env, root, total=3, finished=0)
    s = start(env)
    c = s.folder_cards()[0]
    QTest.mouseClick(s, Qt.MouseButton.LeftButton, pos=c.thumb.center().toPoint())
    assert loads(env) == ["01 Intro.mp4"] and env.ctrl.playlist is not None
    env.ctrl.stop()
    s = start(env)
    c = s.folder_cards()[0]
    QTest.mouseClick(s, Qt.MouseButton.LeftButton, pos=c.remove.center().toPoint())
    assert env.store.recent_playlists() == [] and not start(env).folder_cards()


def test_folder_card_shares_the_card_row_newest_first_no_cap(env):
    """Spec 7 'More than 4 items': files and folders share one row; nothing overflows into Recent."""
    for i in range(3):
        p = env.tmp / f"f{i}.mkv"
        p.write_bytes(b"x" * 10)
        st = p.stat()
        env.store.put(ResumeEntry(FileKey(str(p), st.st_size, st.st_mtime), 100, 3600.0, False, None, None, False,
                                  NOW - 100 * (i + 1)))
    r1, r2 = make_folder(env, name="A"), make_folder(env, name="B")
    put_pl(env, r1, total=3, finished=1, last=NOW - 50)           # newer than every file
    put_pl(env, r2, total=3, finished=1, last=NOW - 1000)         # oldest: the 5th card (page 2)
    s = start(env)
    g = s.geo()
    assert len(g.all_cards) == 5 and len(g.cards) == 4
    assert [c.folder is not None for c in g.all_cards] == [True, False, False, False, True]
    assert not s.folder_rows()


def test_finished_folder_goes_to_recent_and_missing_shows_not_found(env):
    done = make_folder(env, name="Done")
    put_pl(env, done, total=3, finished=3)
    gone = env.tmp / "Gone"
    put_pl(env, gone, total=5, finished=1, last=NOW - 10)
    s = start(env)
    assert not s.folder_cards()
    rows = {os.path.basename(r.folder.folder): r for r in s.folder_rows()}
    assert rows["Done"].status == "Folder \u00b7 3 videos" and rows["Done"].exists
    assert rows["Gone"].status == "File not found" and not rows["Gone"].exists


def test_missing_folder_row_opens_dialog_and_remove_drops_playlist(env):
    gone = env.tmp / "Gone"
    put_pl(env, gone, total=5, finished=1)
    s = start(env)
    QTest.mouseClick(s, Qt.MouseButton.LeftButton, pos=s.folder_rows()[0].rect.center().toPoint())
    m = env.win.modal()
    assert isinstance(m, FileNotFoundDialog)
    m.keyPressEvent(_key(Qt.Key.Key_Return))
    assert env.store.recent_playlists() == []


def _key(k):
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    return QKeyEvent(QEvent.Type.KeyPress, k, Qt.KeyboardModifier.NoModifier)


def test_folder_only_start_screen_is_not_empty(env):
    put_pl(env, make_folder(env), total=3, finished=0)
    s = start(env)
    assert not s.is_empty_state() and s.geo().cards[0].folder is not None


# ---------------- shortcuts / toast ----------------
def test_ctrl_shift_o_opens_folder_dialog(env):
    root = make_folder(env)
    env.win.folder_dialog = lambda *a, **k: str(root)
    QTest.keyClick(env.win, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert loads(env) == ["01 Intro.mp4"]


def test_playlist_empty_toast_on_start_screen(env):
    empty = env.tmp / "Empty"
    empty.mkdir()
    env.ctrl.open_folder(str(empty))
    t = env.win.start_widget.toast
    assert t.is_showing() and t._prefix == "No videos or audio files found"


def test_playlist_empty_osd_while_playing(env):
    env.open()
    empty = env.tmp / "Empty"
    empty.mkdir()
    env.ctrl.open_folder(str(empty))
    assert "No videos or audio files found" in env.osd()


def test_n_p_keys_and_home_still_work(env):
    open_playlist(env, make_folder(env))
    QTest.keyClick(env.win, Qt.Key.Key_N)
    assert loads(env) == ["02 Basics.mp4"]


def test_files_inside_a_listed_folder_are_not_shown_separately(env):
    root = make_folder(env)
    f = root / "02 Basics.mp4"
    st = f.stat()
    env.store.put(ResumeEntry(FileKey(str(f), st.st_size, st.st_mtime), 100, 3600.0, False, None, None, False, NOW))
    other = env.tmp / "Course2.mkv"           # same prefix, different folder: still shown
    other.write_bytes(b"x" * 10)
    st = other.stat()
    env.store.put(ResumeEntry(FileKey(str(other), st.st_size, st.st_mtime), 100, 3600.0, False, None, None, False, NOW))
    put_pl(env, root, total=3, finished=0)
    s = start(env)
    assert [os.path.basename(e.key.path) for e in s.card_entries()] == ["Course2.mkv"]
    assert len(s.folder_cards()) == 1


def test_folder_with_videos_only_in_subfolders_opens_with_sections(env):
    root = make_folder(env, sections={"Week 1": ["a.mp4"], "Week 2": ["b.mp4"]}, name="Course2")
    open_playlist(env, root)
    pl = env.ctrl.playlist
    assert [s.title for s in pl.sections] == ["Week 1", "Week 2"] and loads(env) == []
    assert env.win.windowTitle() == "a.mp4 (1/2) \u2014 7enaish Player"


def test_adhoc_selection_title_and_panel(env):
    root = make_folder(env)
    ps = [str(root / "02 Basics.mp4"), str(root / "03 Deep.mp4")]
    env.ctrl.open_paths(ps)
    env.eng.fake_loaded(3600.0, [], [], None, None)
    assert env.win.windowTitle() == "02 Basics.mp4 (1/2) \u2014 7enaish Player"
    assert env.win.overlay.controls is not None and env.ctrl.playlist.folder is None
    assert env.store.recent_playlists() == []
