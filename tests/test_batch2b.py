"""QA batch 2b regressions (#14, #16, #17, #18, #19)."""
from __future__ import annotations

import os

import pytest

from hplayer.core.store import ResumeEntry
from hplayer.core.types import FileKey
from tests.test_ui_mainwindow import Env


@pytest.fixture
def env(qtbot, tmp_path):
    return Env(qtbot, tmp_path)


# ---------------- #14 stale Continue-watching card ----------------
def test_card_goes_stale_when_the_file_changes(env):
    p = env.tmp / "a.mkv"
    p.write_bytes(b"x" * 10)
    st = os.stat(p)
    env.store.put(ResumeEntry(FileKey(str(p), st.st_size, st.st_mtime), 120.0, 3600.0, False, None, None, False, 900.0))
    env.win._refresh_start()
    sc = env.win.start_widget
    assert [e.key.path for e in sc.card_entries()] == [str(p)]
    p.write_bytes(b"y" * 25)                       # the file was replaced: size / mtime differ
    env.win._refresh_start()
    assert sc.card_entries() == []                  # no "1 min left" with the old position
    assert [e.key.path for e in sc.recent_entries()] == [str(p)]
    assert sc.recent_entries()[0].position == 0.0


# ---------------- #17 start-screen drop hint for a subtitle-only drag ----------------
def _drag_mime(paths):
    from PySide6.QtCore import QMimeData, QUrl
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return mime


def _enter(env, paths):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtGui import QDragEnterEvent
    mime = _drag_mime(paths)
    env.win.dragEnterEvent(QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                                           Qt.KeyboardModifier.NoModifier))
    return mime


def test_start_screen_hint_for_a_subtitle_only_drag(env):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QDragLeaveEvent, QDropEvent
    from hplayer.ui import motion, theme
    f = env.tmp / "x.srt"
    f.write_text("1\n")
    v = env.tmp / "v.mkv"
    v.write_bytes(b"x")
    assert env.win._start_visible
    hint = env.win._start_hint
    _enter(env, [f])
    motion.driver().finish_all()
    assert hint.is_showing() and hint.text() == theme.DROP_START_HINT == "Open a video first"
    assert hint.geometry() == env.win.start_widget.geo().drop.toRect()       # the dashed border sits on the drop zone
    env.win.dragLeaveEvent(QDragLeaveEvent())
    motion.driver().finish_all()
    assert not hint.isVisible()
    _enter(env, [f])
    motion.driver().finish_all()
    mime = _drag_mime([f])
    env.win.dropEvent(QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                                 Qt.KeyboardModifier.NoModifier))
    motion.driver().finish_all()
    assert not hint.isVisible()
    _enter(env, [f, v])                                                      # a video in the drag: no hint
    motion.driver().finish_all()
    assert not hint.isVisible()


# ---------------- #18 a long menu opens scrolled to the selected row ----------------
from hplayer.ui.menus import MenuItem  # noqa: E402


def _long_menu(qtbot, n=12, checked=9):
    from PySide6.QtWidgets import QWidget
    from hplayer.ui.menus import MenuItem, PopupMenu
    host = QWidget()
    host.resize(1248, 716)
    qtbot.addWidget(host)
    host.show()
    m = PopupMenu("track", host, title="Subtitles")
    m.set_items([MenuItem(f"Track {i}", i, checked=i == checked, scroll=True) for i in range(n)])
    return host, m


def _row_in_view(m, i):
    r = m._disp(i)
    return m._vp.top() <= r.top() and r.bottom() <= m._vp.bottom()


def test_menu_opens_scrolled_to_the_selected_row(qtbot):
    host, m = _long_menu(qtbot, 12, 9)
    m.popup_above(600, 600)
    i = next(n for n, (it, _r) in enumerate(m._rows) if it.checked)
    assert m._scroll_max > 0 and _row_in_view(m, i)
    assert m._scroll == m._scroll_max                                    # near the end: clamped at the bottom
    m.close_menu()
    m.set_items([MenuItem(f"Track {i}", i, checked=i == 5, scroll=True) for i in range(12)])
    m.popup_above(600, 600)
    i = next(n for n, (it, _r) in enumerate(m._rows) if it.checked)
    assert abs(m._disp(i).center().y() - m._vp.center().y()) <= 1       # in the middle: centred
    m.close_menu()
    m.set_items([MenuItem(f"Track {i}", i, checked=i == 0, scroll=True) for i in range(12)])
    m.popup_above(600, 600)
    assert m._scroll == 0                                                # a selected first row: top of the list
    m.close_menu()
    m.set_items([MenuItem(f"Track {i}", i, checked=i == 11, scroll=True) for i in range(12)])
    m.popup_above(600, 600)
    assert m._scroll == m._scroll_max and _row_in_view(m, 11 + 1)        # the last row (+ header): bottom of the list


# ---------------- #16 popup-menu keyboard ----------------
def _keys(win, *keys):
    from PySide6.QtTest import QTest
    for k in keys:
        QTest.keyClick(win, k)


def _video_with_subs(env, codes=("ar", "en")):
    from tests.test_ui_subs import open_video, put
    for c in codes:
        put(env, f"lesson1.{c}.srt")
    open_video(env)
    env.win.open_overlay_menu("cc")
    return env.win._sub_menu


def _hl_text(m):
    it = m.highlighted_item()
    return it.text if it is not None else None


def test_menu_keys_move_activate_and_close(env):
    from PySide6.QtCore import Qt
    K = Qt.Key
    m = _video_with_subs(env)
    vol = env.store.volume
    assert _hl_text(m) is None
    _keys(env.win, K.Key_Down)
    assert _hl_text(m) == "Off"                                           # the first selectable row
    _keys(env.win, K.Key_Down)
    assert m.highlighted_item().tag == "External"
    _keys(env.win, K.Key_Down, K.Key_Down)                                # past the 2nd external: the separator is skipped
    assert _hl_text(m) == "Add subtitle file\u2026"
    _keys(env.win, K.Key_Up, K.Key_Up, K.Key_Up, K.Key_Up)               # wraps from the first row to the last
    assert _hl_text(m).startswith("Adjust timing")
    _keys(env.win, K.Key_Home)
    assert _hl_text(m) == "Off"
    _keys(env.win, K.Key_End)
    assert _hl_text(m).startswith("Adjust timing")
    assert env.store.volume == vol                                        # Up / Down did not change the volume
    got = []
    m.chosen.connect(got.append)
    _keys(env.win, K.Key_Home, K.Key_Down, K.Key_Return)                 # Enter activates the highlighted External row
    assert len(got) == 1 and got[0][0] == "ext" and not m.is_open()


def test_menu_space_activates_and_does_not_pause(env):
    from PySide6.QtCore import Qt
    m = _video_with_subs(env)
    env.eng.clear_calls()
    got = []
    m.chosen.connect(got.append)
    _keys(env.win, Qt.Key.Key_Down, Qt.Key.Key_Down, Qt.Key.Key_Space)
    assert len(got) == 1 and got[0][0] == "ext" and not m.is_open()
    assert "pause" not in env.eng.names() and "set_pause" not in env.eng.names()


def test_menu_escape_closes(env):
    from PySide6.QtCore import Qt
    m = _video_with_subs(env)
    _keys(env.win, Qt.Key.Key_Down, Qt.Key.Key_Escape)
    assert not m.is_open()


def test_menu_skips_disabled_rows(env):
    from PySide6.QtCore import Qt
    from tests.test_ui_subs import put
    m = _video_with_subs(env, ("ar",))
    gone = put(env, "gone.srt")
    env.ctrl.add_subtitle_file(str(gone))
    gone.unlink()                                                         # now a Missing (disabled) row
    env.win.open_overlay_menu("cc")
    assert any(i.disabled for i in m.items())
    seen = []
    for _ in range(6):
        _keys(env.win, Qt.Key.Key_Down)
        seen.append(m.highlighted_item())
    assert all(not it.disabled and it.kind == "item" for it in seen)


def test_delete_removes_the_highlighted_external_row(env):
    from PySide6.QtCore import Qt
    K = Qt.Key
    m = _video_with_subs(env, ("ar", "en"))
    n = len([i for i in m.items() if i.removable])
    assert n == 2
    _keys(env.win, K.Key_Down, K.Key_Delete)                              # on "Off": nothing to remove
    assert len([i for i in m.items() if i.removable]) == 2
    _keys(env.win, K.Key_Down, K.Key_Delete)
    assert m.is_open() and len([i for i in m.items() if i.removable]) == 1
    assert m.highlighted_item() is not None                               # the highlight stays in the list


def test_long_menu_keys_scroll_the_highlight_into_view(qtbot):
    from PySide6.QtCore import Qt
    host, m = _long_menu(qtbot, 12, 0)
    m.popup_above(600, 600)
    m.handle_key(Qt.Key.Key_End)
    last = next(n for n in range(len(m._rows) - 1, -1, -1) if m._rows[n][0].kind == "item")
    assert m.highlighted_item().text == "Track 11" and _row_in_view(m, last)
    m.handle_key(Qt.Key.Key_Home)
    assert m._scroll == 0 and m.highlighted_item().text == "Track 0"
    for _ in range(9):
        m.handle_key(Qt.Key.Key_Down)
    assert m.highlighted_item().text == "Track 9"
    assert _row_in_view(m, next(n for n, (it, _r) in enumerate(m._rows) if it.text == "Track 9"))
