import os
import sys

import pytest

from hplayer.core import natsort
from hplayer.core.playlist import scan_folder
from hplayer.core.store import PlaylistEntry, Store

AR1 = "\u0641\u064a\u0644\u0645 2.mkv"
AR2 = "\u0641\u064a\u0644\u0645 10.mkv"


def test_numbers_compare_numerically():
    assert natsort.natural_sorted(["10 x.mp4", "2 x.mp4", "1 x.mp4"]) == ["1 x.mp4", "2 x.mp4", "10 x.mp4"]


def test_case_insensitive_like_explorer():
    assert natsort.natural_sorted(["b.mkv", "A.mkv", "c.mkv"]) == ["A.mkv", "b.mkv", "c.mkv"]
    assert natsort.compare("abc.mkv", "ABC.mkv") == 0


def test_arabic_names_numeric():
    assert natsort.natural_sorted([AR2, AR1]) == [AR1, AR2]


@pytest.mark.skipif(sys.platform != "win32", reason="StrCmpLogicalW")
def test_uses_shlwapi_on_windows():
    assert natsort._cmp is not None


def test_fallback_key_orders_same():
    k = natsort._fallback_key
    names = ["10 x", "2 x", "B", "a", "1 x"]
    assert sorted(names, key=k) == ["1 x", "2 x", "10 x", "a", "B"]


def mk(root, rels):
    for r in rels:
        p = root / r
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")


def test_scan_sections_and_flat_mapping(tmp_path):
    mk(tmp_path, ["10 b.mp4", "2 a.mkv", "notes.txt", "Week 10/1.mp4", "Week 2/2.mp4", "Week 2/10.mp4",
                  "Week 2/Extra/x.mkv", "empty/readme.txt", "Week 2/sub.srt"])
    pl = scan_folder(str(tmp_path))
    assert [s.title for s in pl.sections] == [None, "Week 2", "Week 10"]
    assert [it.name for it in pl.items] == ["2 a.mkv", "10 b.mp4", "2.mp4", "10.mp4", "1.mp4"]
    assert len(pl) == 5
    assert pl.locate(3) == (1, 1) and pl.locate(0) == (0, 0) and pl.locate(4) == (2, 0)
    assert pl.flat_index(1, 1) == 3 and pl.flat_index(2, 0) == 4
    assert all(pl.flat_index(*pl.locate(i)) == i for i in range(len(pl)))
    assert pl.index_of(str(tmp_path / "Week 2" / "10.mp4")) == 3
    assert pl.name == tmp_path.name


def test_scan_empty_folder(tmp_path):
    mk(tmp_path, ["a.txt", "sub/b.txt"])
    assert len(scan_folder(str(tmp_path))) == 0


def test_scan_no_root_files_has_no_none_section(tmp_path):
    mk(tmp_path, ["A/1.mp4"])
    assert [s.title for s in scan_folder(str(tmp_path)).sections] == ["A"]


REAL = r"D:\Henaish\ML\Videos\06 Neural Network for Regression"


@pytest.mark.skipif(not os.path.isdir(REAL), reason="real folder not present")
def test_real_folder_numeric_order():
    pl = scan_folder(REAL)
    names = [it.name for it in pl.items]
    print(names)
    nums = [int(n.split()[0]) for n in names if n.split()[0].isdigit()]
    assert len(nums) == len(names) >= 2 and nums == sorted(nums)


# ---- store ----
def test_playlist_store_roundtrip_and_order(tmp_path):
    s = Store(tmp_path / "d.db")
    s.put_playlist(PlaylistEntry("D:\\A", "D:\\A\\1.mp4", 10.0, 5, 1))
    s.put_playlist(PlaylistEntry("D:\\B", None, 20.0, 3, 0))
    assert s.get_playlist("D:\\A") == PlaylistEntry("D:\\A", "D:\\A\\1.mp4", 10.0, 5, 1)
    assert s.get_playlist("d:\\a").total == 5            # Windows paths are case-insensitive
    assert [e.folder for e in s.recent_playlists()] == ["D:\\B", "D:\\A"]
    s.put_playlist(PlaylistEntry("D:\\A", "D:\\A\\2.mp4", 30.0, 5, 2))
    assert [e.folder for e in s.recent_playlists()] == ["D:\\A", "D:\\B"]
    s.remove_playlist("D:\\A")
    assert s.get_playlist("D:\\A") is None
    assert s.recent() == []                               # independent of the file recent list
    s.close()
    s2 = Store(tmp_path / "d.db")
    assert s2.get_playlist("D:\\B").total == 3
    s2.close()


def test_store_migrates_old_database(tmp_path):
    import sqlite3
    db = tmp_path / "old.db"
    c = sqlite3.connect(str(db))
    c.executescript("""
    CREATE TABLE files(path TEXT PRIMARY KEY, size INTEGER NOT NULL, mtime REAL NOT NULL,
      position REAL NOT NULL DEFAULT 0, duration REAL, finished INTEGER NOT NULL DEFAULT 0,
      audio_id INTEGER, sub_id INTEGER, needs_software INTEGER NOT NULL DEFAULT 0,
      last_watched REAL NOT NULL DEFAULT 0, in_recent INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
    INSERT INTO files(path,size,mtime,position,last_watched) VALUES('D:\\x.mp4',1,2.0,99,5);
    INSERT INTO settings VALUES('volume','40');
    """)
    c.commit()
    c.close()
    s = Store(db)
    assert s.volume == 40 and s.recent()[0].position == 99
    assert s.recent_playlists() == []
    s.put_playlist(PlaylistEntry("D:\\F", None, 1.0, 1, 0))
    assert s.get_playlist("D:\\F") is not None
    s.close()


def test_scan_is_one_level_deep(tmp_path):
    mk(tmp_path, ["a.mp4", "Week 1/b.mp4", "Week 1/Deep/c.mp4", "Week 1/Deep/Deeper/d.mp3"])
    pl = scan_folder(str(tmp_path))
    assert [s.title for s in pl.sections] == [None, "Week 1"]
    assert [it.name for it in pl.items] == ["a.mp4", "b.mp4"]


def test_scan_media_only_two_levels_deep_is_empty(tmp_path):
    mk(tmp_path, ["Week 1/Deep/c.mp4", "x.txt"])
    assert len(scan_folder(str(tmp_path))) == 0


def _tree(tmp_path):
    root = tmp_path / "course"
    (root / "week1").mkdir(parents=True)
    (root / "a.mp4").write_bytes(b"x")
    (root / "week1" / "b.mp4").write_bytes(b"x")
    return root


def _paths(pl):
    return [it.path for it in pl.items]


def test_selection_of_folder_and_its_subfolder_lists_files_once(tmp_path):
    """QA #13: the parent's section placement wins."""
    from hplayer.core.playlist import build_selection
    root = _tree(tmp_path)
    pl, any_folder = build_selection([str(root), str(root / "week1")])
    assert any_folder
    assert _paths(pl) == [str(root / "a.mp4"), str(root / "week1" / "b.mp4")]
    assert [s.title for s in pl.sections] == ["course", "course\week1"]


def test_selection_with_the_same_folder_twice_or_other_spelling(tmp_path):
    from hplayer.core.playlist import build_selection
    root = _tree(tmp_path)
    pl, _ = build_selection([str(root), str(root).upper(), str(root / "week1" / ".." )])
    assert len(pl) == 2
    pl, _ = build_selection([str(root / "week1"), str(root), str(root / "week1")])
    assert _paths(pl) == [str(root / "a.mp4"), str(root / "week1" / "b.mp4")]
