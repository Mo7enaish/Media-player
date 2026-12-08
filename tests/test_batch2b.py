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
