"""QA #1: a damaged / locked / old-layout database never stops the app starting."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from hplayer.core import store as store_mod
from hplayer.core.store import (FolderSettings, PlaylistEntry, ResumeEntry, Store, FileSubs,
                                NOTICE_LOCKED, NOTICE_RESET)
from hplayer.core.types import FileKey

KEY = FileKey("D:\\m\\a.mkv", 10, 1.0)


@pytest.fixture(autouse=True)
def _fast_lock(monkeypatch):
    monkeypatch.setattr(store_mod, "LOCK_RETRY_S", 0.3)


def _good_db(p: Path) -> bytes:
    s = Store(p)
    s.put(ResumeEntry(KEY, 5.0))
    s.close()
    return p.read_bytes()


def _corrupt_files(p: Path) -> list[Path]:
    return sorted(p.parent.glob(p.name + ".corrupt-*"))


def _assert_fresh_and_usable(s: Store):
    assert s.get(KEY) is None
    s.put(ResumeEntry(KEY, 7.0))
    assert s.get(KEY).position == 7.0
    s.volume = 33
    assert s.volume == 33


def test_garbage_db_is_renamed_and_reset(tmp_path):
    p = tmp_path / "7enaish.db"
    raw = b"this is not sqlite" * 100
    p.write_bytes(raw)
    s = Store(p)
    assert s.startup_notice == NOTICE_RESET == "Saved positions were reset (database was damaged)"
    bak = _corrupt_files(p)
    assert len(bak) == 1 and bak[0].read_bytes() == raw
    _assert_fresh_and_usable(s)
    s.close()


def test_truncated_db_is_renamed_and_reset(tmp_path):
    p = tmp_path / "7enaish.db"
    b = _good_db(p)
    cut = b[:len(b) // 2 + 100]
    p.write_bytes(cut)
    s = Store(p)
    assert s.startup_notice == NOTICE_RESET
    assert [x.read_bytes() for x in _corrupt_files(p)] == [cut]
    _assert_fresh_and_usable(s)
    s.close()


def test_corrupt_moves_wal_and_shm_siblings(tmp_path, monkeypatch):
    p = tmp_path / "7enaish.db"
    p.write_bytes(b"garbage" * 50)
    real = Store._open_rw
    calls = []

    def flaky(target):                       # damaged on the first open, without sqlite touching the siblings
        calls.append(target)
        if len(calls) == 1:
            raise sqlite3.DatabaseError("database disk image is malformed")
        return real(target)
    monkeypatch.setattr(Store, "_open_rw", staticmethod(flaky))
    (tmp_path / "7enaish.db-wal").write_bytes(b"w")
    (tmp_path / "7enaish.db-shm").write_bytes(b"s")
    s = Store(p)
    s.close()
    names = sorted(x.name for x in tmp_path.iterdir() if ".corrupt-" in x.name)
    assert len(names) == 3
    assert any(n.endswith("-wal") for n in names) and any(n.endswith("-shm") for n in names)
    assert not (tmp_path / "7enaish.db-wal").exists()


def test_zero_byte_db_just_works(tmp_path):
    p = tmp_path / "7enaish.db"
    p.write_bytes(b"")
    s = Store(p)
    assert s.startup_notice is None and not s.read_only
    _assert_fresh_and_usable(s)
    s.close()


@pytest.mark.parametrize("variant", ["files_min", "files_no_position", "files_only_path"])
def test_old_files_layout_is_migrated(tmp_path, variant):
    p = tmp_path / "7enaish.db"
    cx = sqlite3.connect(p)
    if variant == "files_min":
        cx.execute("create table files(path text primary key, size int, mtime real)")
    elif variant == "files_no_position":
        cx.execute("create table files(path text primary key, size integer not null, mtime real not null, "
                   "duration real, finished integer not null default 0)")
    else:
        cx.execute("create table files(path text primary key)")
    if variant == "files_no_position":
        cx.execute("insert into files(path, size, mtime) values('D:\\\\m\\\\old.mkv', 1, 2.0)")
    else:
        cx.execute("insert into files(path) values('D:\\\\m\\\\old.mkv')")
    cx.commit()
    cx.close()
    s = Store(p)
    assert s.startup_notice is None and not s.read_only
    _assert_fresh_and_usable(s)
    assert s.recent()                       # the old row is still listed, no 'no such column'
    s.close()


def test_old_layout_other_tables_get_missing_columns(tmp_path):
    p = tmp_path / "7enaish.db"
    cx = sqlite3.connect(p)
    cx.execute("create table playlists(folder text primary key)")
    cx.execute("create table folder_settings(folder text primary key, speed real)")
    cx.execute("create table file_subs(path text primary key)")
    cx.execute("create table settings(name text primary key, value text not null)")
    cx.commit()
    cx.close()
    s = Store(p)
    s.put_playlist(PlaylistEntry("D:\\c", "D:\\c\\1.mkv", 5.0, 3, 1))
    assert s.get_playlist("D:\\c").total == 3
    s.put_folder_settings(FolderSettings("D:\\c", speed=1.5, sub_delay_ms=100, sub_scale=120, updated=1.0))
    assert s.get_folder_settings("D:\\c").sub_scale == 120
    s.put_file_subs(KEY, FileSubs(delay_ms=50))
    assert s.get_file_subs(KEY).delay_ms == 50
    s.close()


def test_migration_is_versioned_and_idempotent(tmp_path):
    p = tmp_path / "7enaish.db"
    s = Store(p)
    s.put(ResumeEntry(KEY, 5.0))
    s.close()
    cx = sqlite3.connect(p)
    v = cx.execute("pragma user_version").fetchone()[0]
    cx.close()
    assert v >= 1
    s = Store(p)                              # second open: nothing changes
    assert s.get(KEY).position == 5.0 and s.startup_notice is None
    s.close()


def _lock(p: Path) -> sqlite3.Connection:
    cx = sqlite3.connect(p, isolation_level=None, check_same_thread=False)
    cx.execute("create table if not exists t(a)")
    cx.execute("begin exclusive")
    return cx


def test_locked_db_opens_read_only_with_notice(tmp_path):
    p = tmp_path / "7enaish.db"
    _good_db(p)
    cx = _lock(p)
    try:
        s = Store(p)
        assert s.read_only
        assert s.startup_notice == NOTICE_LOCKED
        assert "changes won't be saved" in NOTICE_LOCKED
        # every write path is a safe no-op, every read is safe
        s.put(ResumeEntry(KEY, 9.0))
        s.add_recent(KEY)
        s.clear_recent()
        s.remove(KEY)
        s.put_playlist(PlaylistEntry("D:\\c", None, 1.0))
        s.remove_playlist("D:\\c")
        s.put_folder_settings(FolderSettings("D:\\c", speed=2.0, updated=1.0))
        s.delete_folder_settings("D:\\c")
        s.put_file_subs(KEY, FileSubs(delay_ms=5))
        s.clear_file_subs_under("D:\\c")
        s.set_setting("x", 1)
        s.volume = 40
        s.muted = True
        s.force_software = True
        assert s.get(KEY) is None or s.get(KEY).position == 5.0
        s.recent(); s.recent_playlists(); s.get_playlist("D:\\c"); s.get_folder_settings("D:\\c")
        s.get_file_subs(KEY); s.has_file_subs_state_under("D:\\c")
        s.close()
    finally:
        cx.rollback()
        cx.close()
    s = Store(p)                              # nothing was written while read-only
    assert s.get(KEY).position == 5.0 and s.volume == 100 and not s.read_only
    s.close()


def test_lock_released_during_retry_opens_normally(tmp_path, monkeypatch):
    import threading
    import time
    monkeypatch.setattr(store_mod, "LOCK_RETRY_S", 2.0)
    p = tmp_path / "7enaish.db"
    _good_db(p)
    cx = _lock(p)
    threading.Timer(0.3, lambda: (cx.rollback(), cx.close())).start()
    t0 = time.monotonic()
    s = Store(p)
    try:
        assert not s.read_only and s.startup_notice is None
        assert time.monotonic() - t0 < 2.0
    finally:
        s.close()


def test_locked_garbage_is_not_confused(tmp_path):
    """Locked is retried then read-only; the file is never renamed."""
    p = tmp_path / "7enaish.db"
    _good_db(p)
    cx = _lock(p)
    try:
        s = Store(p)
        s.close()
    finally:
        cx.rollback(); cx.close()
    assert p.exists() and not _corrupt_files(p)


def test_build_with_garbage_db_creates_window(qtbot, tmp_path):
    import main as app_main
    p = tmp_path / "db.sqlite"
    p.write_bytes(b"not a database" * 200)
    try:
        win, ctrl, eng, store = app_main.build(str(p), dict(ao="null"))
    except OSError as e:                      # no libmpv DLL
        pytest.skip(f"engine unavailable: {e}")
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    toast = win.start_widget.toast
    qtbot.waitUntil(toast.is_showing, timeout=3000)
    assert toast._prefix == NOTICE_RESET
    win.close()
    store.close()


def test_notice_shown_once_on_start_screen(qtbot, tmp_path):
    from tests.test_ui_mainwindow import Env
    env = Env(qtbot, tmp_path)
    env.win.hide()
    env.store.startup_notice = NOTICE_RESET
    env.win.show()
    qtbot.waitExposed(env.win)
    toast = env.win.start_widget.toast
    qtbot.waitUntil(toast.is_showing, timeout=3000)
    assert toast._prefix == NOTICE_RESET
    assert env.store.startup_notice is None   # consumed: shown once
    toast.dismiss()
    env.win.hide(); env.win.show()
    qtbot.wait(100)
    assert not toast.is_showing()
