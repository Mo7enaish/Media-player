"""QA #3: paths are case-insensitive on Windows. Every stored key is os.path.normcase(os.path.realpath(p)); the original
path is kept for display; old databases are re-keyed and duplicate rows merged."""
from __future__ import annotations

import os
import sqlite3
import sys

import pytest

from hplayer.core.pathkey import norm_key
from hplayer.core.store import FolderSettings, FileSubs, PlaylistEntry, ResumeEntry, Store
from hplayer.core.types import FileKey
from tests.test_controller_playback import Env

win_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows path semantics")
AR = "D:\\\u0623\u0641\u0644\u0627\u0645\\\u0641\u064a\u0644\u0645.mkv"
CAFE_U = "D:\\Caf\u00c9"          # upper-case E acute
CAFE_L = "D:\\caf\u00e9"          # lower-case e acute


@win_only
def test_norm_key_helper():
    assert norm_key("D:\\X\\a.mkv") == norm_key("d:\\x\\A.MKV") == os.path.normcase(os.path.realpath("D:\\X\\a.mkv"))
    assert norm_key(CAFE_U + "\\a.mkv") == norm_key(CAFE_L + "\\A.mkv")      # NOCASE is ASCII-only, normcase is not
    assert norm_key("D:\\") == norm_key("d:\\")
    assert norm_key("\\\\Server\\Share\\Dir\\f.mkv") == norm_key("\\\\SERVER\\share\\dir\\F.MKV")
    assert norm_key(AR) == norm_key(AR.upper())
    assert norm_key("Z:\\vanished\\nothing.mkv")                              # never raises on a missing file
    assert norm_key("") == ""


@win_only
def test_store_files_are_case_insensitive_and_keep_display_path(tmp_path):
    s = Store(tmp_path / "a.db")
    k1 = FileKey("D:\\X\\Lesson.mkv", 5, 1.0)
    k2 = FileKey("d:\\x\\LESSON.MKV", 5, 1.0)
    s.put(ResumeEntry(k1, 500.0, 3600.0, last_watched=1.0))
    got = s.get(k2)
    assert got is not None and got.position == 500.0
    assert [e.key.path for e in s.recent()] == ["D:\\X\\Lesson.mkv"]          # display case kept
    s.add_recent(k2, now=2.0)
    assert len(s.recent()) == 1 and s.recent()[0].position == 500.0
    s.remove(k2)
    assert s.get(k1) is None
    s.close()


@win_only
def test_store_unicode_case(tmp_path):
    s = Store(tmp_path / "a.db")
    s.put(ResumeEntry(FileKey(CAFE_U + "\\a.mkv", 5, 1.0), 100.0, 3600.0))
    assert s.get(FileKey(CAFE_L + "\\A.MKV", 5, 1.0)).position == 100.0
    s.put_playlist(PlaylistEntry(CAFE_U, None, 1.0))
    assert s.get_playlist(CAFE_L) is not None
    s.close()


@win_only
def test_playlists_folder_settings_and_subs_are_case_insensitive(tmp_path):
    s = Store(tmp_path / "a.db")
    s.put_playlist(PlaylistEntry("D:\\Course", "D:\\Course\\1.mkv", 1.0, 3, 1))
    assert s.get_playlist("d:\\COURSE").last_path == "D:\\Course\\1.mkv"
    assert s.get_playlist("d:\\COURSE").folder == "D:\\Course"
    s.put_playlist(PlaylistEntry("d:\\course", None, 2.0, 3, 2))
    assert len(s.recent_playlists()) == 1
    s.remove_playlist("D:\\COURSE")
    assert s.recent_playlists() == []
    s.put_folder_settings(FolderSettings("D:\\Course", speed=1.5, updated=1.0))
    assert s.get_folder_settings("d:\\COURSE").speed == 1.5
    assert s.get_folder_settings("d:\\COURSE").folder == "D:\\Course"
    s.delete_folder_settings("d:\\course")
    assert s.get_folder_settings("D:\\Course") is None
    k = FileKey("D:\\Course\\1.mkv", 5, 1.0)
    s.put_file_subs(k, FileSubs(delay_ms=100))
    assert s.get_file_subs(FileKey("d:\\course\\1.MKV", 5, 1.0)).delay_ms == 100
    assert s.has_file_subs_state_under("d:\\COURSE")
    s.clear_file_subs_under("D:\\course")
    assert not s.has_file_subs_state_under("D:\\Course")
    s.close()


def test_playlist_index_of_ignores_case(tmp_path):
    from hplayer.core.playlist import Playlist, PlaylistItem, Section
    p = str(tmp_path / "Sh" / "A.mkv")
    pl = Playlist(str(tmp_path / "Sh"), [Section(None, (PlaylistItem(p, "A.mkv"),))])
    if sys.platform == "win32":
        assert pl.index_of(p.swapcase()) == 0
    assert pl.index_of(p) == 0


@win_only
def test_folder_settings_ancestors_ignore_case(tmp_path):
    from hplayer.core import folder_settings as fset
    s = Store(tmp_path / "a.db")
    (tmp_path / "Course").mkdir()
    f = tmp_path / "Course" / "1.mkv"
    f.write_bytes(b"x")
    s.put_folder_settings(FolderSettings(str(tmp_path / "Course"), speed=1.25, updated=1.0))
    hit = fset.nearest(s, str(f).upper())
    assert hit is not None and hit.speed == 1.25
    s.close()


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.store.close()


@win_only
def test_reopen_with_other_case_offers_resume_and_one_recent_entry(env):
    p = env.file("Lesson.mp4")
    env.ctrl.open(p)
    env.eng.fake_loaded(3600.0, [], [], None, None)
    env.eng.fake_position(1200.0)
    env.clock.advance(10)
    env.ctrl.stop()
    env.prompts.clear()
    env.ctrl.open(p.upper())
    env.eng.fake_loaded(3600.0, [], [], None, None)
    assert env.prompts == [(1200.0, 3600.0, "LESSON.MP4")]
    assert len(env.store.recent()) == 1


@win_only
def test_folder_reopened_with_other_case_starts_at_last_watched_file(env):
    names = ("1.mp4", "2.mp4", "3.mp4")
    ps = [env.file(n, size=10 + i, sub="Show") for i, n in enumerate(names)]
    f = str(env.tmp / "Show")
    env.ctrl.open_folder(f)
    env.eng.fake_loaded(3600.0, [], [], None, None)
    env.ctrl.jump_to(1)
    env.eng.fake_loaded(3600.0, [], [], None, None)
    env.ctrl.stop()
    env.eng.clear_calls()
    env.ctrl.open_folder(f.upper())
    assert env.eng.of("load")[0][0][0].lower() == ps[1].lower()


# ---- migration of existing databases -----------------------------------------------------------------------------
OLD_SCHEMA_V1 = """
CREATE TABLE files(path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL,
  position REAL NOT NULL DEFAULT 0, duration REAL, finished INTEGER NOT NULL DEFAULT 0, audio_id INTEGER, sub_id INTEGER,
  needs_software INTEGER NOT NULL DEFAULT 0, last_watched REAL NOT NULL DEFAULT 0, in_recent INTEGER NOT NULL DEFAULT 1);
CREATE TABLE settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE playlists(folder TEXT PRIMARY KEY COLLATE NOCASE, last_path TEXT, last_watched REAL NOT NULL DEFAULT 0,
  total INTEGER NOT NULL DEFAULT 0, finished INTEGER NOT NULL DEFAULT 0);
CREATE TABLE folder_settings(folder TEXT PRIMARY KEY COLLATE NOCASE, speed REAL, audio_pref TEXT, sub_pref TEXT,
  updated REAL NOT NULL DEFAULT 0, sub_delay_ms INTEGER, sub_scale INTEGER);
CREATE TABLE file_subs(path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL, choice_path TEXT, choice_enc TEXT,
  added TEXT, hidden TEXT, delay_ms INTEGER);
"""


def old_db(path, version):
    cx = sqlite3.connect(path)
    cx.executescript(OLD_SCHEMA_V1)
    ins = "INSERT INTO files(path,size,mtime,position,duration,last_watched) VALUES(?,?,?,?,?,?)"
    cx.execute(ins, ("D:\\X\\a.mkv", 5, 1.0, 100.0, 3600.0, 5.0))
    cx.execute(ins, ("d:\\x\\A.MKV", 5, 1.0, 200.0, 3600.0, 9.0))               # same file, newer position
    cx.execute(ins, (CAFE_U + "\\b.mkv", 7, 2.0, 300.0, 3600.0, 3.0))
    cx.execute(ins, (CAFE_L + "\\B.MKV", 7, 2.0, 150.0, 3600.0, 2.0))           # older: loses
    cx.execute(ins, ("D:\\only\\c.mkv", 1, 1.0, 40.0, 3600.0, 1.0))
    cx.execute("INSERT INTO playlists VALUES(?,?,5.0,3,1)", ("D:\\Course", "D:\\Course\\1.mkv"))
    cx.execute("INSERT INTO playlists VALUES(?,NULL,3.0,4,0)", (CAFE_L,))
    cx.execute("INSERT INTO playlists VALUES(?,NULL,9.0,4,2)", (CAFE_U,))        # NOCASE keeps both (non-ASCII)
    cx.execute("INSERT INTO folder_settings(folder,speed,updated) VALUES(?,1.5,5.0)", ("D:\\Course",))
    cx.execute("INSERT INTO folder_settings(folder,speed,updated) VALUES(?,1.0,2.0)", (CAFE_L,))
    cx.execute("INSERT INTO folder_settings(folder,speed,updated) VALUES(?,2.0,8.0)", (CAFE_U,))
    cx.execute("INSERT INTO file_subs(path,size,mtime,delay_ms) VALUES(?,5,1.0,100)", ("D:\\X\\a.mkv",))
    cx.execute(f"PRAGMA user_version={version}")
    cx.commit()
    cx.close()


@win_only
@pytest.mark.parametrize("version", [0, 1])
def test_migration_rekeys_and_merges_keeping_the_newest(tmp_path, version):
    p = tmp_path / "7enaish.db"
    old_db(p, version)
    s = Store(p)
    assert s.startup_notice is None
    assert s.get(FileKey("D:\\X\\a.mkv", 5, 1.0)).position == 200.0
    assert s.get(FileKey("d:\\x\\a.mkv", 5, 1.0)).position == 200.0
    assert s.get(FileKey(CAFE_L + "\\b.mkv", 7, 2.0)).position == 300.0
    assert len(s.recent()) == 3
    pls = s.recent_playlists()
    assert len(pls) == 2 and [x.last_watched for x in pls] == [9.0, 5.0]
    assert s.get_folder_settings(CAFE_L).speed == 2.0
    assert s.get_folder_settings("d:\\course").speed == 1.5
    assert s.get_file_subs(FileKey("d:\\X\\A.mkv", 5, 1.0)).delay_ms == 100
    s.close()
    s = Store(p)                                                                 # idempotent
    assert len(s.recent()) == 3 and s.get(FileKey("D:\\X\\a.mkv", 5, 1.0)).position == 200.0
    assert len(s.recent_playlists()) == 2
    s.close()
