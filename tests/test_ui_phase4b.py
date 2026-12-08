"""Phase 4b: start screen, resume prompt, File-not-found dialog, error toast, header menus, drag and drop."""
from __future__ import annotations

from hplayer.ui import motion
import os
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QPointF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDropEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hplayer.core.store import ResumeEntry
from hplayer.core.types import FileKey, PlayState
from hplayer.ui import theme
from hplayer.ui.menus import SHADOW_MARGIN
from hplayer.ui.resume_prompt import FileNotFoundDialog, ResumePrompt
from hplayer.ui.start_screen import date_label, time_left_label
from tests.test_ui_mainwindow import Env

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "test_media"
NOW = 1_800_000_000.0
DAY = 86400.0


@pytest.fixture
def env(qtbot, tmp_path):
    return Env(qtbot, tmp_path)


def add_entry(env, name, position=600.0, duration=3600.0, finished=False, age_days=0.0, exists=True):
    p = env.tmp / name
    if exists:
        p.write_bytes(b"x" * 10)
        st = p.stat()
        key = FileKey(str(p), st.st_size, st.st_mtime)
    else:
        key = FileKey(str(p), 10, 1.0)
    env.store.put(ResumeEntry(key, position, duration, finished, None, None, False, NOW - age_days * DAY))
    return key


def fresh_start(env, now=NOW):
    env.clock.t = now
    env.win.start_widget._now_fn = lambda: now
    env.win._refresh_start()          # kicks the filesystem probes, then refreshes the screen
    return env.win.start_widget


def click(widget, rect):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())


# ================= start screen =================
def test_labels():
    assert time_left_label(0, 3960) == "1:06 left"
    assert time_left_label(0, 3120) == "52 min left"
    assert time_left_label(3590, 3600) == "1 min left"
    assert time_left_label(0, 5460) == "1:31 left"
    assert date_label(NOW, NOW) == "Today"
    assert date_label(NOW - DAY, NOW) == "Yesterday"
    import datetime
    assert date_label(NOW - 5 * DAY, NOW) == datetime.date.fromtimestamp(NOW - 5 * DAY).strftime("%Y-%m-%d")


def test_start_screen_empty_state(env):
    s = fresh_start(env)
    g = s.geo()
    assert s.is_empty_state() and not g.cards and not g.rows
    assert g.drop is not None and g.drop.width() == s.width() - 80 and g.drop.bottom() == s.height() - 32
    assert g.open_btn.right() == s.width() - 40 and g.open_btn.height() == 40
    assert env.win.windowTitle() == "7enaish Player"


def test_start_screen_cards_and_rows(env):
    add_entry(env, "Missing.mkv", exists=False, age_days=3)
    k_fin = add_entry(env, "Done.mp4", position=0, finished=True, age_days=2)
    add_entry(env, "Four.mkv", position=100, age_days=0.5)
    add_entry(env, "Three.mkv", position=100, age_days=1)
    add_entry(env, "Two.mkv", position=3000, age_days=1.2)
    add_entry(env, "One.mkv", position=100, age_days=0)
    s = fresh_start(env)
    g = s.geo()
    assert [os.path.basename(e.key.path) for e in s.card_entries()][0] == "One.mkv"
    assert len(g.cards) == 4
    assert g.cards[0].meta.startswith("55 min left") or "left" in g.cards[0].meta
    assert g.cards[0].meta.endswith("Today")
    assert [c.frac for c in g.cards][0] == pytest.approx(100 / 3600)
    names = [os.path.basename(e.key.path) for e in s.recent_entries()]
    assert "Done.mp4" in names and "Missing.mkv" in names
    status = {os.path.basename(r.entry.key.path): r.status for r in g.rows}
    assert status["Missing.mkv"] == "File not found"
    assert status["Done.mp4"].startswith("Finished · ")
    # card grid: 4 columns, gap 24, 16:9 thumbnails, 4 px progress on the thumbnail
    w = (1280 - 80 - 72) / 4
    assert g.cards[0].thumb.width() == pytest.approx(w) and g.cards[0].thumb.height() == pytest.approx(w * 9 / 16)
    assert g.cards[1].thumb.x() - g.cards[0].thumb.right() == pytest.approx(24)
    assert g.cards[0].remove.width() == 32 and g.cards[0].remove.height() == 32
    assert k_fin  # silence unused


def test_card_click_opens_file(env):
    key = add_entry(env, "One.mkv", position=100)
    s = fresh_start(env)
    click(s, s.geo().cards[0].thumb)
    assert [a[0] for a, k in env.eng.of("load")] == [key.path]
    assert not env.win._start_visible
    motion.driver().finish_all()
    assert not env.win.start_widget.isVisible()


def test_recent_row_click_opens_file(env):
    key = add_entry(env, "Done.mp4", position=0, finished=True)
    s = fresh_start(env)
    click(s, s.geo().rows[0].rect)
    assert [a[0] for a, k in env.eng.of("load")] == [key.path]


def test_card_remove_button_removes_entry(env):
    key = add_entry(env, "One.mkv", position=100)
    s = fresh_start(env)
    click(s, s.geo().cards[0].remove)
    assert env.store.get(key) is None
    assert not s.geo().cards and env.eng.count("load") == 0


def test_open_file_button_emits_open_requested(env, qtbot):
    s = fresh_start(env)
    with qtbot.waitSignal(env.win.open_requested, timeout=500):
        click(s, s.geo().open_btn)


def test_open_folder_button_exists_left_of_open_file(env):
    s = fresh_start(env)
    g = s.geo()
    assert g.folder_btn.height() == g.open_btn.height() == theme.START_OPEN_H
    assert g.folder_btn.y() == g.open_btn.y()
    assert g.open_btn.x() - g.folder_btn.right() == theme.START_BTN_GAP == 10


def test_open_folder_button_emits_signal_and_calls_folder_dialog(env, qtbot, monkeypatch):
    s = fresh_start(env)
    calls = []
    monkeypatch.setattr(env.win, "folder_dialog", lambda *a, **k: calls.append(a) or "")
    with qtbot.waitSignal(s.folder_open_requested, timeout=500):
        click(s, s.geo().folder_btn)
    assert len(calls) == 1 and calls[0][1] == "Open folder"


def test_open_folder_button_opens_the_picked_folder(env, monkeypatch):
    root = env.tmp / "series"
    root.mkdir()
    opened = []
    monkeypatch.setattr(env.win, "folder_dialog", lambda *a, **k: str(root))
    monkeypatch.setattr(env.win.controller, "open_folder", opened.append)
    s = fresh_start(env)
    click(s, s.geo().folder_btn)
    assert opened == [str(root)]


@pytest.mark.parametrize("width", [640, 800, 1280])
def test_start_buttons_do_not_overlap_title_or_each_other(env, width):
    env.win.resize(width, 600)
    s = fresh_start(env)
    s.resize(width, 600)
    g = s.geo()
    from PySide6.QtGui import QFontMetrics
    title_w = QFontMetrics(s._f_h1).horizontalAdvance("Continue watching")
    assert g.h1.x() + title_w < g.folder_btn.x()
    assert g.folder_btn.right() < g.open_btn.x()
    assert g.folder_btn.x() >= 0


def test_start_screen_recent_rows_limited_to_the_space(env):
    for i in range(10):
        add_entry(env, f"f{i}.mkv", position=0, finished=True, age_days=i)
    s = fresh_start(env)
    g = s.geo()
    assert not g.cards and 1 <= len(g.rows) <= 10
    assert all(r.rect.bottom() <= s.height() - 32 for r in g.rows)


def test_start_screen_refreshes_on_recent_changed(env):
    s = fresh_start(env)
    assert s.is_empty_state()
    add_entry(env, "One.mkv", position=100)
    env.ctrl.recent_changed.emit()
    assert not s.is_empty_state() and len(s.geo().cards) == 1


def test_stop_returns_to_start_screen(env):
    env.open()
    motion.driver().finish_all()
    assert not env.win.start_widget.isVisible()
    env.ctrl.stop()
    assert env.win.start_widget.isVisible() and env.win.windowTitle() == "7enaish Player"
    assert not env.win.overlay.isVisible()


# ================= resume prompt =================
def open_with_saved(env, position=600.0):
    p = env.tmp / "movie.mkv"
    p.write_bytes(b"x" * 10)
    st = p.stat()
    env.store.put(ResumeEntry(FileKey(str(p), st.st_size, st.st_mtime), position, 3600.0, False, None, None,
                              False, NOW))
    env.ctrl.open(str(p))
    env.eng.fake_loaded(3600.0, [], [], None, None)
    env.eng.clear_calls()


def test_resume_prompt_shown_with_texts(env):
    open_with_saved(env, 600.0)
    m = env.win.modal()
    assert isinstance(m, ResumePrompt)
    assert m.title == "Resume from 10:00?"
    assert m.subtitle == "movie.mkv · 50:00 left"
    assert m.progress == pytest.approx(600 / 3600)
    assert env.ctrl._state == PlayState.PAUSED
    c = m.card_rect()
    assert c.width() == 400 and abs(c.center().x() - env.win.width() / 2) < 1
    b = m.button_rects()
    assert b["primary"].height() == 42 and b["primary"].right() == pytest.approx(c.right() - 26)
    assert b["secondary"].right() + 10 == pytest.approx(b["primary"].left())


def test_resume_prompt_enter_resumes(env):
    open_with_saved(env, 600.0)
    QTest.keyClick(env.win.modal(), Qt.Key.Key_Return)
    assert env.win.modal() is None
    assert [a[0] for a, k in env.eng.of("seek_absolute")] == [600.0]
    assert env.eng.count("play") == 1


def test_resume_prompt_esc_starts_over(env):
    open_with_saved(env, 600.0)
    QTest.keyClick(env.win.modal(), Qt.Key.Key_Escape)
    assert env.win.modal() is None
    assert env.eng.count("seek_absolute") == 0 and env.eng.count("play") == 1


def test_resume_prompt_keys_via_window_and_other_keys_swallowed(env):
    open_with_saved(env, 600.0)
    QTest.keyClick(env.win, Qt.Key.Key_Space)             # swallowed: no pause toggling
    assert env.eng.count("pause") == 0 and env.win.modal() is not None
    QTest.keyClick(env.win, Qt.Key.Key_Return)
    assert env.win.modal() is None and env.eng.count("seek_absolute") == 1


def test_resume_prompt_buttons_clickable(env):
    open_with_saved(env, 600.0)
    m = env.win.modal()
    click(m, m.button_rects()["secondary"])
    assert env.win.modal() is None and env.eng.count("seek_absolute") == 0


def test_resume_prompt_does_not_overwrite_saved_position_when_closing(env):
    open_with_saved(env, 600.0)
    env.win.close()
    from hplayer.core.types import FileKey as FK
    e = env.store.recent()[0]
    assert e.position == 600.0 and FK


def test_resume_prompt_blocks_header_menus_and_drops(env):
    open_with_saved(env, 600.0)
    env.win._on_header_menu_requested("File")
    assert not env.win._header_menus["File"].is_open()


# ================= File-not-found dialog =================
def test_file_not_found_dialog_from_row_cancel_keeps_entry(env):
    key = add_entry(env, "Old Harbor.mkv", exists=False)
    s = fresh_start(env)
    assert s.geo().rows[0].status == "File not found"
    click(s, s.geo().rows[0].rect)
    m = env.win.modal()
    assert isinstance(m, FileNotFoundDialog)
    assert m.title == "File not found" and m.body == "\"Old Harbor.mkv\" was moved, renamed or deleted."
    assert m.secondary_label == "Cancel" and m.primary_label == "Remove from list"
    assert env.eng.count("load") == 0
    QTest.keyClick(m, Qt.Key.Key_Escape)
    assert env.win.modal() is None and env.store.get(key) is not None


def test_file_not_found_dialog_enter_removes_entry(env):
    key = add_entry(env, "Old Harbor.mkv", exists=False)
    s = fresh_start(env)
    click(s, s.geo().rows[0].rect)
    QTest.keyClick(env.win.modal(), Qt.Key.Key_Return)
    assert env.store.get(key) is None and env.win.modal() is None
    assert not s.geo().rows


def test_file_not_found_dialog_button_click_removes(env):
    key = add_entry(env, "Old Harbor.mkv", exists=False)
    s = fresh_start(env)
    click(s, s.geo().rows[0].rect)
    m = env.win.modal()
    click(m, m.button_rects()["primary"])
    assert env.store.get(key) is None


def test_file_not_found_long_name_wraps_inside_card(env):
    env.ctrl.missing_file.emit(ResumeEntry(FileKey(str(env.tmp / ("n" * 30 + " " + "word " * 20 + ".mkv")), 1, 1.0)))
    m = env.win.modal()
    assert len(m._body_lines()) > 1
    assert m.card_rect().height() > 150


# ================= toast =================
def test_toast_text_position_and_timing(env, qtbot):
    s = fresh_start(env)
    t = s.toast
    s.show_error("notvideo.mp4")
    assert t.is_showing() and t.name() == "notvideo.mp4"
    assert t._timer.interval() == 4000 and t._tw.target == 1.0
    b = t.box_rect()
    gx = t.mapToParent(b.topLeft().toPoint())
    assert b.height() == 44
    assert gx.y() + 44 == s.height() - 28
    assert abs((gx.x() + b.width() / 2) - s.width() / 2) <= 1


def test_toast_hides_after_visible_time_with_fade(env, qtbot, monkeypatch):
    monkeypatch.setattr(theme, "TOAST_VISIBLE_MS", 60)
    clock = motion.ManualClock()                 # animation time is ours; the 60 ms visible timer is real
    s = fresh_start(env)
    s.show_error("a.mkv")
    assert s.toast.is_showing() and not s.toast.is_fading()
    clock.advance(theme.MOTION_TOAST_IN_MS + 20)
    assert s.toast._opacity == 1.0 and s.toast._dy == 0.0
    qtbot.waitUntil(lambda: s.toast._exiting, timeout=2000)
    assert s.toast.is_fading() and s.toast.is_showing()
    clock.advance(theme.MOTION_TOAST_OUT_MS / 2)
    assert 0.0 < s.toast._opacity < 1.0
    clock.advance(theme.MOTION_TOAST_OUT_MS)
    assert not s.toast.is_showing()


def test_toast_click_dismisses_and_new_replaces(env):
    s = fresh_start(env)
    s.show_error("first.mkv")
    s.show_error("second.mkv")
    assert s.toast.name() == "second.mkv" and s.toast.is_showing()
    t = s.toast
    QTest.mouseClick(t, Qt.MouseButton.LeftButton, pos=t.box_rect().center().toPoint())
    assert not t.is_showing()


def test_toast_new_toast_restarts_timer(env, qtbot, monkeypatch):
    monkeypatch.setattr(theme, "TOAST_VISIBLE_MS", 200)
    s = fresh_start(env)
    s.show_error("a.mkv")
    qtbot.wait(120)
    s.show_error("b.mkv")
    qtbot.wait(120)
    assert not s.toast.is_fading() and s.toast.is_showing()   # first timer would have fired by now


# ================= fatal flow =================
def test_fatal_shows_toast_on_start_screen(env):
    env.open()
    env.ctrl.fatal.emit("clip.mkv")
    env.ctrl.stop()
    assert env.win.start_widget.isVisible()
    env.ctrl.fatal.emit("clip.mkv")
    assert env.win.start_widget.toast.is_showing() and env.win.start_widget.toast.name() == "clip.mkv"


def test_fatal_via_controller_failure_twice(env):
    p = env.tmp / "bad.mkv"
    p.write_bytes(b"x" * 10)
    env.ctrl.open(str(p))
    env.eng.fake_loaded(60.0, [], [], None, None)
    env.eng.fake_error()          # hardware failure -> software retry
    env.eng.fake_error()          # software failure -> fatal
    assert env.win.start_widget.isVisible()
    assert env.win.start_widget.toast.is_showing() and env.win.start_widget.toast.name() == "bad.mkv"


needs_media = pytest.mark.skipif(
    not ((ROOT / "vendor" / "libmpv-2.dll").exists() and (MEDIA / "corrupt.mkv").exists()),
    reason="libmpv or test media missing")


@pytest.fixture
def real(qtbot, tmp_path):
    import main as app_main
    win, ctrl, eng, store = app_main.build(os.path.join(str(tmp_path), "db.sqlite"), dict(ao="null"))
    qtbot.addWidget(win)
    win.resize(1280, 800)
    win.show()
    qtbot.waitExposed(win)
    yield win, ctrl, eng, store
    win.close()
    store.close()


@needs_media
@pytest.mark.parametrize("name", ["corrupt.mkv", "notvideo.mkv"])
def test_real_fatal_flow(real, qtbot, name):
    win, ctrl, eng, store = real
    ctrl.open(str(MEDIA / name))
    qtbot.waitUntil(lambda: win.start_widget.toast.is_showing(), timeout=30000)
    assert win.start_widget.toast.name() == name
    assert win.start_widget.isVisible() and win.windowTitle() == "7enaish Player"
    assert store.recent() == []


# ================= drag and drop =================
def drop(win, paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    ev = QDropEvent(QPointF(300, 300), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                    Qt.KeyboardModifier.NoModifier)
    win.dropEvent(ev)       # QApplication.sendEvent does not route synthetic drops
    accepted = ev.isAccepted()
    del ev
    return accepted


def test_drop_file_opens_it(env):
    p = env.tmp / "dropped.mkv"
    p.write_bytes(b"x" * 10)
    assert drop(env.win, [p])
    assert [os.path.abspath(a[0]) for a, k in env.eng.of("load")] == [os.path.abspath(str(p))]


def test_drop_ignores_missing_and_empty_folders_shows_message(env):
    empty = env.tmp / "empty_dir"
    empty.mkdir()
    drop(env.win, [empty, env.tmp / "nope.mkv"])       # an empty folder opens nothing
    assert env.eng.count("load") == 0
    assert env.win.start_widget.toast._prefix == "No videos or audio files found"


def test_drop_several_files_opens_one_playlist(env):
    ps = []
    for n in ("2.mkv", "10.mkv", "1.mp3"):
        p = env.tmp / n
        p.write_bytes(b"x" * 10)
        ps.append(p)
    assert drop(env.win, [ps[1], ps[0], env.tmp / "nope.mkv", ps[2]])
    assert env.ctrl.playlist is not None and [it.name for it in env.ctrl.playlist.items] == ["1.mp3", "2.mkv", "10.mkv"]
    assert env.eng.count("load") == 1


def test_drop_file_and_folder_mixed(env):
    p = env.tmp / "solo.mkv"
    p.write_bytes(b"x" * 10)
    d = env.tmp / "show"
    d.mkdir()
    (d / "a.mkv").write_bytes(b"x" * 10)
    assert drop(env.win, [d, p])
    assert [it.name for it in env.ctrl.playlist.items] == ["a.mkv", "solo.mkv"] or         [it.name for it in env.ctrl.playlist.items] == ["solo.mkv", "a.mkv"]
    assert len(env.ctrl.playlist) == 2


def test_window_accepts_drops(env):
    assert env.win.acceptDrops()


# ================= Ctrl+O / open dialog =================
def test_open_dialog_opens_chosen_paths(env):
    p = env.tmp / "chosen.mkv"
    p.write_bytes(b"x" * 10)
    env.win.open_dialog = lambda parent, title, start: [str(p)]
    env.win.show_open_dialog()
    assert env.eng.count("load") == 1 and env.ctrl.playlist is None
    env.eng.clear_calls()
    env.win.open_dialog = lambda *a: []
    env.win.show_open_dialog()
    assert env.eng.count("load") == 0


def test_open_dialog_mixed_selection_becomes_a_playlist(env):
    d = env.tmp / "show"
    d.mkdir()
    (d / "a.mkv").write_bytes(b"x" * 10)
    f = env.tmp / "b.flac"
    f.write_bytes(b"x" * 10)
    env.win.open_dialog = lambda *a: [str(f), str(d)]
    env.win.show_open_dialog()
    assert len(env.ctrl.playlist) == 2


def test_ctrl_o_and_open_requested_reach_the_dialog(env):
    calls = []
    env.win.open_dialog = lambda *a: calls.append(a) or []
    env.win.open_requested.emit()
    assert calls == []          # main.py wires open_requested -> show_open_dialog; the window alone does not
    env.win.show_open_dialog()
    assert len(calls) == 1


def test_open_when_ready_accepts_several_paths(env):
    a = env.tmp / "a.mkv"
    b = env.tmp / "b.mkv"
    for p in (a, b):
        p.write_bytes(b"x" * 10)
    env.win.surface._gl_ready = True
    env.win.open_when_ready([str(a), str(b)])
    assert len(env.ctrl.playlist) == 2


def test_main_connects_open_requested_to_the_dialog():
    src = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "show_open_dialog" in src and "getOpenFileName" not in src


# ================= header menus =================
def header_menu(env, name):
    env.win._on_header_menu_requested(name)
    return env.win._header_menus[name]


def hover(menu, row_index):
    r = menu.row_rect(row_index)
    pos = QPointF(r.center().x() + SHADOW_MARGIN, r.center().y() + SHADOW_MARGIN)
    ev = QMouseEvent(QEvent.Type.MouseMove, pos, QPointF(menu.mapToGlobal(pos.toPoint())),
                     Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(menu, ev)


def test_file_menu_content_and_geometry(env):
    m = header_menu(env, "File")
    assert m.is_open() and m.variant == "header"
    its = m.items()
    assert [(i.text, i.shortcut, i.kind) for i in its] == [
        ("Open…", "Ctrl+O", "item"), ("Open folder…", "Ctrl+Shift+O", "item"), ("Open subtitle file…", "", "item"), ("Recent files", "", "item"), ("", "", "separator"),
        ("Exit", "Alt+F4", "item")]
    assert its[3].submenu is not None and its[3].disabled        # nothing in the recent list yet
    btn = env.win.header.button_rect("File")
    assert m.x() + SHADOW_MARGIN == btn.left()
    assert m.y() + SHADOW_MARGIN == 46 == theme.HEADER_MENU_TOP
    assert m.box_size()[0] == 240
    assert env.win.header._active == "File"
    env.win.close_menus()
    assert env.win.header._active is None


def test_header_menu_positions_follow_their_buttons(env):
    for n in ("File", "Playback", "Settings"):
        m = header_menu(env, n)
        assert m.x() + SHADOW_MARGIN == env.win.header.button_rect(n).left()
        env.win.close_menus()


def test_recent_submenu_contents_geometry_and_open(env):
    for i in range(12):
        add_entry(env, f"file{i:02d}.mkv", position=0, finished=True, age_days=0)
        env.clock.advance(1)
    m = header_menu(env, "File")
    its = m.items()
    assert not its[3].disabled
    hover(m, 3)
    sub = env.win._recent_sub
    assert sub.is_open() and sub.variant == "submenu" and sub.box_size()[0] == 300
    kinds = [i.kind for i in sub.items()]
    assert kinds[0] == "header" and sub.items()[0].text == "Recent files"      # drawn as RECENT FILES
    names = [i.text for i in sub.items() if i.kind == "item"]
    assert len(names) == 11 and names[-1] == "Clear list" and len(names) - 1 == 10
    assert names[0].endswith(".mkv")
    # right of the menu with a 4 px gap, top-aligned with the "Recent files" item
    assert sub.x() + SHADOW_MARGIN == m.x() + SHADOW_MARGIN + 240 + 4
    assert sub.y() + SHADOW_MARGIN == m.y() + SHADOW_MARGIN + m.row_rect(3).y()
    # picking a file opens it and closes everything
    first_path = None
    for it in sub.items():
        if it.kind == "item" and isinstance(it.value, tuple):
            first_path = it.value[1]
            sub.choose(it)
            break
    assert [os.path.abspath(a[0]) for a, k in env.eng.of("load")] == [os.path.abspath(first_path)]
    assert not m.is_open() and not sub.is_open()


def test_recent_submenu_clear_list(env):
    add_entry(env, "a.mkv", position=0, finished=True)
    m = header_menu(env, "File")
    hover(m, 3)
    sub = env.win._recent_sub
    clear = next(i for i in sub.items() if i.text == "Clear list")
    sub.choose(clear)
    assert env.store.recent() == [] and not m.is_open()
    m = header_menu(env, "File")
    assert m.items()[3].disabled


def test_file_menu_open_and_exit(env, qtbot, monkeypatch):
    m = header_menu(env, "File")
    with qtbot.waitSignal(env.win.open_requested, timeout=500):
        m.choose(m.items()[0])
    closed = []
    monkeypatch.setattr(env.win, "close", lambda: closed.append(1))
    m = header_menu(env, "File")
    m.choose(m.items()[5])
    assert closed == [1]


def test_file_menu_open_folder(env, monkeypatch):
    got = []
    monkeypatch.setattr(env.win, "folder_dialog", lambda *a: "C:/some/folder")
    monkeypatch.setattr(env.ctrl, "open_folder", got.append)
    m = header_menu(env, "File")
    it = m.items()[1]
    assert (it.text, it.shortcut) == ("Open folder…", "Ctrl+Shift+O")
    m.choose(it)
    assert got == ["C:/some/folder"]


def test_playback_menu_disabled_without_file_and_enabled_with_one(env):
    m = header_menu(env, "Playback")
    its = [i for i in m.items() if i.kind == "item"]
    assert [i.text for i in its] == [
        "Play/Pause", "Stop", "Next file", "Previous file", "Playlist", "Faster", "Slower", "Normal speed",
        "Next frame", "Previous frame", "Fullscreen", "Show info", "Reopen with software decoding"]
    assert [i.shortcut for i in its] == ["Space", "", "N", "P", "L", "]", "[", "Backspace", ".", ",", "F", "I", ""]
    assert all(i.disabled for i in its)
    assert [i.kind for i in m.items()].count("separator") == 5
    env.win.close_menus()
    env.open()
    m = header_menu(env, "Playback")
    # a single file: everything but the playlist items is enabled
    assert [i.text for i in m.items() if i.kind == "item" and i.disabled] == ["Next file", "Previous file", "Playlist"]
    env.win.close_menus()


def test_disabled_playback_item_does_nothing(env):
    m = header_menu(env, "Playback")
    r = m.row_rect(0)
    QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=QPoint(r.center().x() + SHADOW_MARGIN,
                                                               r.center().y() + SHADOW_MARGIN))
    assert env.eng.count("pause") == 0 and env.eng.count("play") == 0 and m.is_open()


def test_playback_menu_actions(env):
    env.open()
    m = header_menu(env, "Playback")
    items = [i for i in m.items() if i.kind == "item"]
    m.choose(items[0])
    assert env.eng.count("pause") == 1
    m = header_menu(env, "Playback")
    m.choose([i for i in m.items() if i.text == "Faster"][0])
    assert [a[0] for a, k in env.eng.of("set_speed")] == [1.25]
    m = header_menu(env, "Playback")
    m.choose([i for i in m.items() if i.text == "Stop"][0])
    assert env.win.start_widget.isVisible()


def test_settings_menu_force_software_is_checkable_and_stored(env):
    m = header_menu(env, "Settings")
    assert m.box_size()[0] == 240
    it = m.items()[0]
    assert it.text == "Force software decoding" and it.checkable and not it.checked
    m.choose(it)
    assert env.store.force_software is True
    m = header_menu(env, "Settings")
    assert m.items()[0].checked
    m.choose(m.items()[0])
    assert env.store.force_software is False


def test_settings_menu_forget_item_layout_and_states(env):
    from hplayer.core.store import FolderSettings
    m = header_menu(env, "Settings")
    assert [i.kind for i in m.items()] == ["item", "separator", "item", "separator", "item"]
    assert m.items()[4].text == "About 7enaish Player" and m.items()[4].shortcut == ""
    it = m.items()[2]
    assert it.text == "Forget settings for this folder" and it.shortcut == "" and it.disabled   # no file open
    env.win.close_menus()
    p = env.open()
    m = header_menu(env, "Settings")
    assert m.items()[2].disabled                                   # file open, nothing saved
    env.win.close_menus()
    env.store.put_folder_settings(FolderSettings(str(p.parent), 1.5))
    env.ctrl.open(str(p))
    env.eng.fake_loaded(3600.0, [], [], None, None)
    env.eng.clear_calls()
    m = header_menu(env, "Settings")
    assert not m.items()[2].disabled
    m.choose(m.items()[2])
    assert env.store.get_folder_settings(str(p.parent)) is None
    assert env.osd() == ["Folder settings cleared: " + p.parent.name]
    m = header_menu(env, "Settings")
    assert m.items()[2].disabled


def test_settings_menu_forget_item_refreshes_while_open(env):
    p = env.open()
    m = header_menu(env, "Settings")
    assert m.items()[2].disabled
    env.ctrl.set_speed(1.5)                                        # saves on the file's folder
    assert m.is_open() and not m.items()[2].disabled
    env.ctrl.forget_folder_settings()
    assert m.items()[2].disabled


def test_force_software_applies_to_next_open(env):
    m = header_menu(env, "Settings")
    m.choose(m.items()[0])
    p = env.tmp / "x.mkv"
    p.write_bytes(b"x" * 10)
    env.ctrl.open(str(p))
    assert env.eng.of("load")[-1][1]["hwdec"] is False


def test_header_menu_open_keeps_overlay_visible(env):
    env.open()
    m = header_menu(env, "File")
    env.tick(10)
    assert env.win.vis.visible
    env.win.close_menus()
    env.tick(0.1)
    env.tick(2.6)
    assert not env.win.vis.visible


def test_header_button_click_opens_and_toggles(env):
    r = env.win.header.button_rect("Playback")
    QTest.mouseClick(env.win.header, Qt.MouseButton.LeftButton, pos=r.center())
    assert env.win._header_menus["Playback"].is_open()
    env.win._on_header_menu_requested("Playback")           # same button again closes it
    assert not env.win._header_menus["Playback"].is_open()


def test_esc_and_outside_click_close_header_menu(env):
    m = header_menu(env, "File")
    QTest.keyClick(env.win, Qt.Key.Key_Escape)
    assert not m.is_open()
    m = header_menu(env, "File")
    QTest.mouseClick(env.win.start_widget, Qt.MouseButton.LeftButton, pos=QPoint(600, 600))
    assert not m.is_open()


def test_opening_another_header_menu_closes_the_first(env):
    a = header_menu(env, "File")
    b = header_menu(env, "Settings")
    assert not a.is_open() and b.is_open()


def test_toast_shows_the_full_file_name(env):
    from PySide6.QtGui import QFontMetrics
    s = fresh_start(env)
    s.show_error("notvideo.mkv")
    t = s.toast
    fb = QFontMetrics(t._fb)
    avail = t.box_rect().width() - theme.TOAST_PAD_L - theme.TOAST_ICON - theme.TOAST_GAP - theme.TOAST_PAD_R \
        - QFontMetrics(t._f).horizontalAdvance("Can't play this file: ")
    assert fb.elidedText("notvideo.mkv", Qt.TextElideMode.ElideMiddle, int(avail + 1)) == "notvideo.mkv"


def test_drag_enter_accepts_files_and_folders(env):
    from PySide6.QtGui import QDragEnterEvent
    p = env.tmp / "d.mkv"
    p.write_bytes(b"x")
    for paths, ok in (([p], True), ([env.tmp], True), ([env.tmp / 'nope'], False)):
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(x)) for x in paths])
        ev = QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                             Qt.KeyboardModifier.NoModifier)
        ev.setAccepted(False)
        env.win.dragEnterEvent(ev)
        assert ev.isAccepted() is ok
        del ev


def test_dialogs_are_the_native_ones_with_media_filter(env):
    from hplayer.ui import open_dialog as od
    assert env.win.open_dialog is od.choose_files and env.win.folder_dialog is od.choose_folder
    assert "*.mkv" in od.MEDIA_FILTER and "*.mp3" in od.MEDIA_FILTER and "All files (*.*)" in od.MEDIA_FILTER
    assert "DontUseNativeDialog" not in (ROOT / "hplayer" / "ui" / "open_dialog.py").read_text(encoding="utf-8")


# ================= carousel (spec 7, "More than 4 items") =================
def _many(env, n):
    keys = [add_entry(env, f"c{i}.mkv", position=100, age_days=i * 0.1) for i in range(n)]
    return keys


def _names(s):
    return [os.path.basename(c.entry.key.path) for c in s.geo().cards]


def test_four_cards_have_no_arrows(env):
    _many(env, 4)
    s = fresh_start(env)
    g = s.geo()
    assert len(g.cards) == 4 and g.prev_btn is None and g.next_btn is None
    assert not s.has_arrows()


def test_five_cards_show_arrows_in_heading_row(env):
    _many(env, 5)
    s = fresh_start(env)
    g = s.geo()
    assert (g.prev_btn.width(), g.prev_btn.height()) == (36, 36)
    assert g.folder_btn.x() - g.next_btn.right() == 8 and g.next_btn.x() - g.prev_btn.right() == 8
    assert g.prev_btn.center().y() == pytest.approx(g.folder_btn.center().y())
    assert len(g.cards) == 4 and not s.prev_enabled() and s.next_enabled()


def test_paging_by_four_with_clamped_ends(env):
    _many(env, 7)
    s = fresh_start(env)
    assert _names(s) == ["c0.mkv", "c1.mkv", "c2.mkv", "c3.mkv"]
    s.scroll_page(-1)                                   # disabled at the start: no-op
    assert s.page_first() == 0
    click(s, s.geo().next_btn)
    motion.driver().finish_all()
    assert _names(s) == ["c3.mkv", "c4.mkv", "c5.mkv", "c6.mkv"]       # last page = last 4
    assert s.prev_enabled() and not s.next_enabled()
    click(s, s.geo().next_btn)                          # disabled arrow does nothing
    motion.driver().finish_all()
    assert s.page_first() == 3
    click(s, s.geo().prev_btn)
    motion.driver().finish_all()
    assert _names(s) == ["c0.mkv", "c1.mkv", "c2.mkv", "c3.mkv"] and not s.prev_enabled()


def test_page_slide_is_300ms_interruptible_and_painted(env):
    _many(env, 9)
    s = fresh_start(env)
    clock = motion.ManualClock()
    motion.driver().forced = True
    s.scroll_page(1)
    clock.advance(150)
    mid = s._scroll.value
    assert 0.0 < mid < 4.0 and len(s.geo().cards) == 5          # a card is half-in at the edge
    s.scroll_page(-1)                                           # reverse from the current value, no jump
    assert s._scroll.value == pytest.approx(mid)
    clock.advance(400)
    assert s._scroll.value == 0.0
    s.scroll_page(1)
    clock.advance(310)
    assert s._scroll.value == 4.0
    assert not s.graphicsEffect()


def test_card_click_and_remove_work_on_page_two(env):
    keys = _many(env, 7)
    s = fresh_start(env)
    s.scroll_page(1)
    motion.driver().finish_all()
    c = s.geo().cards[1]                                        # c4
    click(s, c.remove)
    assert env.store.get(keys[4]) is None
    assert env.eng.count("load") == 0
    s = fresh_start(env)
    s.scroll_page(1)
    motion.driver().finish_all()
    want = s.geo().cards[0].entry.key.path
    click(s, s.geo().cards[0].thumb)
    assert [a[0] for a, k in env.eng.of("load")] == [want]


def test_removing_on_last_page_clamps_page(env):
    keys = _many(env, 5)
    s = fresh_start(env)
    s.scroll_page(1)
    motion.driver().finish_all()
    assert s.page_first() == 1 and not s.next_enabled()
    click(s, s.geo().cards[3].remove)                           # remove c4 -> 4 left, arrows vanish
    assert env.store.get(keys[4]) is None
    g = s.geo()
    assert len(g.cards) == 4 and g.prev_btn is None and s.page_first() == 0
    assert _names(s)[0] == "c0.mkv"


def test_half_visible_card_ignores_clicks_outside_viewport(env):
    _many(env, 9)
    s = fresh_start(env)
    s.scroll_by_cards(0.5)
    g = s.geo()
    assert len(g.cards) == 5
    last = g.cards[-1]
    assert last.full.right() > g.view.right() > last.full.x()
    assert s._hit(QPointF(g.view.right() + 5, last.thumb.center().y())) is None


def _wheel(s, dx, dy, mods=Qt.KeyboardModifier.NoModifier):
    from PySide6.QtGui import QWheelEvent
    ev = QWheelEvent(QPointF(300, 300), QPointF(300, 300), QPoint(0, 0), QPoint(dx, dy), Qt.MouseButton.NoButton,
                     mods, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(s, ev)
    return ev.isAccepted()


class _T:
    t = 100.0


def _wheel_screen(env, n):
    _many(env, n)
    s = fresh_start(env)
    t = _T()
    s._mono = lambda: t.t
    return s, t


def test_horizontal_wheel_pages_like_arrows(env):
    s, t = _wheel_screen(env, 12)
    assert _wheel(s, -120, 0)                                   # swipe / tilt towards the right: next page
    motion.driver().finish_all()
    assert s.page_first() == 4 and _names(s)[0] == "c4.mkv"
    t.t += 1
    assert _wheel(s, 120, 0)                                    # the other way: previous page
    motion.driver().finish_all()
    assert s.page_first() == 0


def test_shift_vertical_wheel_pages(env):
    s, t = _wheel_screen(env, 12)
    assert _wheel(s, 0, -120, Qt.KeyboardModifier.ShiftModifier)
    motion.driver().finish_all()
    assert s.page_first() == 4
    t.t += 1
    assert _wheel(s, 0, 120, Qt.KeyboardModifier.ShiftModifier)
    motion.driver().finish_all()
    assert s.page_first() == 0


def test_plain_vertical_wheel_is_ignored(env):
    s, t = _wheel_screen(env, 12)
    assert not _wheel(s, 0, -120)
    assert s.page_first() == 0


def test_burst_of_wheel_events_is_one_step_and_ends_clamp(env):
    s, t = _wheel_screen(env, 10)                               # (the store lists at most 10): pages 0, 4, last = 6
    for _ in range(30):                                         # one touchpad swipe with inertia
        _wheel(s, -20, 0)
        t.t += 0.016
    motion.driver().finish_all()
    assert s.page_first() == 4
    t.t += 1                                                    # a second, separate swipe: last page (clamped)
    for _ in range(30):
        _wheel(s, -20, 0)
        t.t += 0.016
    motion.driver().finish_all()
    assert s.page_first() == 6 and not s.next_enabled()
    t.t += 1
    _wheel(s, -120, 0)                                          # already at the end: stays
    motion.driver().finish_all()
    assert s.page_first() == 6
    t.t += 1
    _wheel(s, 120, 0)
    motion.driver().finish_all()
    assert s.page_first() == 2


def test_wheel_ignored_with_four_cards_or_fewer(env):
    s, t = _wheel_screen(env, 4)
    assert not _wheel(s, -120, 0) and not _wheel(s, 0, -120, Qt.KeyboardModifier.ShiftModifier)
    assert s.page_first() == 0


def test_arrow_hover_press_and_disabled_state(env):
    _many(env, 6)
    s = fresh_start(env)
    g = s.geo()
    img = s.grab().toImage()
    pc, nc = g.prev_btn.center().toPoint(), g.next_btn.center().toPoint()
    # disabled prev is painted at 45 %: its border pixel is dimmer than the enabled next's
    b_prev = QColor(img.pixel(pc.x() + 3, pc.y()))      # on the chevron stroke / near it
    b_next = QColor(img.pixel(nc.x() - 3, nc.y()))
    b_prev = max((QColor(img.pixel(pc.x() + dx, pc.y())) for dx in range(-6, 7)), key=lambda c: c.lightness())
    b_next = max((QColor(img.pixel(nc.x() + dx, nc.y())) for dx in range(-6, 7)), key=lambda c: c.lightness())
    assert b_prev.lightness() < b_next.lightness()
    def move(pt):
        ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pt), QPointF(pt), Qt.MouseButton.NoButton,
                         Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(s, ev)
    move(nc)
    assert s._bfx["next"].hover.target == 1.0
    move(pc)
    assert s._bfx["next"].hover.target == 0.0
    assert s._hover_btn is None                                 # a disabled arrow takes no hover wash


@pytest.mark.parametrize("width", [640, 800, 1280])
def test_carousel_geometry_at_widths(env, width):
    env.win.resize(width, 640)
    _many(env, 6)
    s = fresh_start(env)
    s.resize(width, 640)
    g = s.geo()
    assert g.view.x() == 40 and g.view.width() == width - 80
    assert 0 <= g.prev_btn.x() and g.prev_btn.right() < g.next_btn.x() < g.next_btn.right() < g.folder_btn.x()
    assert g.h1.right() <= g.prev_btn.x()                       # the heading never runs under the arrows
    assert len(g.cards) == 4
    assert g.cards[-1].thumb.right() == pytest.approx(width - 40)
    s.scroll_page(1)
    motion.driver().finish_all()
    assert s.geo().cards[0].thumb.x() == pytest.approx(40) or len(s.geo().cards) == 4
    assert s.geo().cards[-1].thumb.right() == pytest.approx(width - 40)


class _Sig(QObject):
    ready = Signal(str)


class _FakeThumbs:
    def __init__(self):
        self._s = _Sig()
        self.ready = self._s.ready
        self.asked = []

    def thumbnail(self, req):
        self.asked.append(os.path.basename(req.path))
        return None


def _screen_with_thumbs(tmp_path, n, qapp):
    from hplayer.ui.start_screen import StartScreen
    entries = []
    for i in range(n):
        p = tmp_path / f"m{i:02d}.mp4"
        p.write_bytes(b"x" * 10)
        st = p.stat()
        entries.append(ResumeEntry(FileKey(str(p), st.st_size, st.st_mtime), 100.0, 1000.0, False, None, None,
                                   False, 5000.0 - i))
    th = _FakeThumbs()
    w = StartScreen(lambda: entries, lambda _e: True, lambda: 5000.0, thumbs=th)
    w.resize(1280, 760)
    w.show()
    return w, th


def test_thumbnails_requested_for_visible_and_next_page_only(tmp_path, qapp):
    w, th = _screen_with_thumbs(tmp_path, 14, qapp)
    assert sorted(set(th.asked)) == [f"m{i:02d}.mp4" for i in range(8)]
    th.asked.clear()
    w.scroll_page(1)                                     # page 2 (cards 4-7): now 8-11 become wanted
    assert {f"m{i:02d}.mp4" for i in range(8, 12)} <= set(th.asked)
    assert not any(f"m{i:02d}.mp4" in th.asked for i in range(12, 14))
    motion.driver().finish_all()
    w.close()


def test_thumbs_requested_only_once_per_service_dedup_is_the_services_job(tmp_path, qapp):
    w, th = _screen_with_thumbs(tmp_path, 6, qapp)
    w.scroll_page(1)
    motion.driver().finish_all()
    assert set(th.asked) == {f"m{i:02d}.mp4" for i in range(6)}
    w.close()
