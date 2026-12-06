import sqlite3

from hplayer.core.store import FileSubs, FolderSettings, Store, TrackPref
from hplayer.core.types import FileKey

BS = "\\"
COURSE = "C:" + BS + "course"
OTHER = "C:" + BS + "other"

OLD_SCHEMA = """
CREATE TABLE files(path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL, position REAL NOT NULL DEFAULT 0,
  duration REAL, finished INTEGER NOT NULL DEFAULT 0, audio_id INTEGER, sub_id INTEGER,
  needs_software INTEGER NOT NULL DEFAULT 0, last_watched REAL NOT NULL DEFAULT 0, in_recent INTEGER NOT NULL DEFAULT 1);
CREATE TABLE settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE playlists(folder TEXT PRIMARY KEY COLLATE NOCASE, last_path TEXT, last_watched REAL NOT NULL DEFAULT 0,
  total INTEGER NOT NULL DEFAULT 0, finished INTEGER NOT NULL DEFAULT 0);
CREATE TABLE folder_settings(folder TEXT PRIMARY KEY COLLATE NOCASE, speed REAL, audio_pref TEXT, sub_pref TEXT,
  updated REAL NOT NULL DEFAULT 0);
"""


def cols(path):
    db = sqlite3.connect(path)
    c = [r[1] for r in db.execute("PRAGMA table_info(folder_settings)")]
    db.close()
    return c


def test_old_database_opens_and_migrates(tmp_path):
    p = tmp_path / "old.db"
    db = sqlite3.connect(p)
    db.executescript(OLD_SCHEMA)
    db.execute("INSERT INTO folder_settings VALUES(?,?,?,?,?)",
               (COURSE, 1.5, None, '{"lang":"ara","title":null,"off":false}', 7))
    db.commit()
    db.close()
    s = Store(p)
    fs = s.get_folder_settings(COURSE)
    assert fs.speed == 1.5 and fs.sub == TrackPref("ara") and fs.sub_delay_ms is None and fs.sub_scale is None
    s.put_folder_settings(FolderSettings(COURSE, 1.5, None, fs.sub, 8, 300, 120))
    s.close()
    s = Store(p)                     # opening again: ALTER TABLE must not run twice
    s.close()
    s = Store(p)
    fs = s.get_folder_settings(COURSE)
    assert (fs.sub_delay_ms, fs.sub_scale) == (300, 120)
    assert cols(p).count("sub_delay_ms") == 1 and cols(p).count("sub_scale") == 1
    assert s.get_file_subs(FileKey("x", 1, 1.0)) == FileSubs()
    s.close()


def test_folder_only_delay_is_not_empty():
    s = Store(":memory:")
    s.put_folder_settings(FolderSettings(COURSE, sub_delay_ms=-500))
    assert s.get_folder_settings(COURSE).sub_delay_ms == -500
    s.put_folder_settings(FolderSettings(COURSE))
    assert s.get_folder_settings(COURSE) is None


def test_file_subs_roundtrip_arabic_paths_and_purge():
    s = Store(":memory:")
    k = FileKey("C:" + BS + "أفلام" + BS + "فيلم.mkv", 10, 5.0)
    fs = FileSubs("C:" + BS + "s" + BS + "عربي.srt", "cp1256", ("a.srt", "b.srt"), ("h.srt",), -300)
    s.put_file_subs(k, fs)
    assert s.get_file_subs(k) == fs
    assert s.get_file_subs(FileKey(k.path, 11, 5.0)) == FileSubs()          # a replaced video forgets
    assert s.get_file_subs(k) == FileSubs()
    s.put_file_subs(k, fs)
    s.put_file_subs(k, FileSubs())
    assert s.get_file_subs(k) == FileSubs()


def test_clear_under_folder_keeps_choice_drops_delay_and_hidden():
    s = Store(":memory:")
    a, b = FileKey(COURSE + BS + "a.mkv", 1, 1.0), FileKey(OTHER + BS + "b.mkv", 1, 1.0)
    s.put_file_subs(a, FileSubs(COURSE + BS + "a.srt", None, (), ("h",), 200))
    s.put_file_subs(b, FileSubs(None, None, (), ("h",), 200))
    assert s.has_file_subs_state_under(COURSE) and not s.has_file_subs_state_under("C:" + BS + "cours")
    s.clear_file_subs_under(COURSE)
    got = s.get_file_subs(a)
    assert got.choice_path == COURSE + BS + "a.srt" and got.hidden == () and got.delay_ms is None
    assert s.get_file_subs(b).delay_ms == 200
    assert not s.has_file_subs_state_under(COURSE)
