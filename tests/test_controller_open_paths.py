"""open_paths: one entry point for any mix of files and folders (dialog, drop, command line)."""
import os

import pytest

from tests.test_controller_playback import Env


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    e.pl, e.empty = [], []
    e.ctrl.playlist_changed.connect(e.pl.append)
    e.ctrl.playlist_empty.connect(e.empty.append)
    yield e
    e.store.close()


def loaded(env):
    return [os.path.basename(a[0]) for a, k in env.eng.of("load")]


def names(pl):
    return [it.name for it in pl.items]


def test_empty_selection_does_nothing(env):
    env.ctrl.open_paths([])
    assert env.eng.count("load") == 0 and env.empty == [] and env.missing == []


def test_single_file_is_plain_open_without_playlist(env):
    p = env.file("a.mp4")
    env.ctrl.open_paths([p])
    assert loaded(env) == ["a.mp4"] and env.ctrl.playlist is None
    assert env.titles[-1] == "a.mp4 \u2014 7enaish Player"


def test_single_missing_path_reports_missing_file(env):
    env.ctrl.open_paths([str(env.tmp / "nope.mp4")])
    assert len(env.missing) == 1 and env.eng.count("load") == 0


def test_single_folder_is_open_folder(env):
    env.file("1.mp4", sub="show")
    env.file("2.mp4", sub="show")
    env.ctrl.open_paths([str(env.tmp / "show")])
    assert env.ctrl.playlist is not None and env.ctrl.playlist.folder == str(env.tmp / "show")


def test_many_files_one_root_section_natural_order(env):
    ps = [env.file(n, sub="d") for n in ("10.mp4", "2.mp4", "1.mp4")]
    env.ctrl.open_paths(ps)
    pl = env.ctrl.playlist
    assert names(pl) == ["1.mp4", "2.mp4", "10.mp4"]
    assert len(pl.sections) == 1 and pl.sections[0].title is None
    assert loaded(env) == ["1.mp4"]
    assert env.titles[-1] == "1.mp4 (1/3) \u2014 7enaish Player"


def test_adhoc_playlist_has_no_store_entry_but_resume_works(env):
    ps = [env.file("1.mp4", sub="d"), env.file("2.mp4", sub="d")]
    env.ctrl.open_paths(ps)
    env.eng.fake_loaded(3600.0, [], [], None, None)
    env.play_to(500.0)
    env.ctrl.stop()
    assert env.store.recent_playlists() == []
    assert env.saved(ps[0]).position == 500.0
    env.ctrl.open_paths(ps)
    env.eng.fake_loaded(3600.0, [], [], None, None)
    assert env.prompts and env.prompts[-1][0] == 500.0       # normal resume prompt on the first item


def test_starts_at_first_unfinished_and_next_is_silent(env):
    ps = [env.file(n, sub="d") for n in ("1.mp4", "2.mp4", "3.mp4")]
    env.seed(ps[0], finished=True, position=0.0)
    env.seed(ps[1], position=300.0)
    env.ctrl.open_paths(ps)
    assert loaded(env) == ["2.mp4"] and env.ctrl.playlist_index == 1
    env.eng.fake_loaded(3600.0, [], [], None, None)
    assert env.prompts[-1][0] == 300.0
    env.ctrl.resume_answer(False)
    env.ctrl.next()
    assert loaded(env)[-1] == "3.mp4"


def test_files_from_different_folders_one_root_section(env):
    a = env.file("b.mp4", sub="x")
    b = env.file("a.mp4", sub="y")
    env.ctrl.open_paths([b, a])
    pl = env.ctrl.playlist
    assert [it.path for it in pl.items] == [a, b]            # sorted by full path, Explorer order
    assert len(pl.sections) == 1 and pl.sections[0].title is None


def test_mix_of_folder_and_files_expands_folder_in_place(env):
    f1 = env.file("1.mp4", sub="loose")
    f9 = env.file("9.mp4", sub="loose")
    env.file("w1.mp4", sub="show")
    env.file("e.mp4", sub="show/Week 2")
    env.file("deep.mp4", sub="show/Week 2/Extra")
    env.file("notes.txt", sub="show")
    env.ctrl.open_paths([f9, str(env.tmp / "show"), f1])
    pl = env.ctrl.playlist
    assert names(pl) == ["1.mp4", "9.mp4", "w1.mp4", "e.mp4"]
    assert [s.title for s in pl.sections] == [None, "show", "show\\Week 2"]
    assert pl.folder is None


def test_two_folders(env):
    env.file("a.mp4", sub="A")
    env.file("b.mp4", sub="B")
    env.ctrl.open_paths([str(env.tmp / "B"), str(env.tmp / "A")])
    assert names(env.ctrl.playlist) == ["a.mp4", "b.mp4"]
    assert [s.title for s in env.ctrl.playlist.sections] == ["A", "B"]


def test_missing_paths_ignored_and_duplicates_dropped(env):
    a = env.file("a.mp4")
    b = env.file("b.mp4")
    env.ctrl.open_paths([a, str(env.tmp / "gone.mp4"), b, a])
    assert names(env.ctrl.playlist) == ["a.mp4", "b.mp4"] and env.missing == []


def test_missing_ignored_leaves_one_file_plain_open(env):
    a = env.file("a.mp4")
    env.ctrl.open_paths([a, str(env.tmp / "gone.mp4")])
    assert loaded(env) == ["a.mp4"] and env.ctrl.playlist is None and env.missing == []


def test_non_media_files_skipped_in_a_multi_selection(env):
    a, b = env.file("a.mp4"), env.file("b.flac")
    t = env.file("subs.srt")
    env.ctrl.open_paths([a, t, b])
    assert names(env.ctrl.playlist) == ["a.mp4", "b.flac"]


def test_file_inside_selected_folder_not_duplicated(env):
    a = env.file("a.mp4", sub="show")
    b = env.file("b.mp4", sub="other")
    env.ctrl.open_paths([a, str(env.tmp / "show"), b])
    assert sorted(names(env.ctrl.playlist)) == ["a.mp4", "b.mp4"] and len(env.ctrl.playlist) == 2


def test_selection_without_media_reports_empty_and_keeps_playback(env):
    a = env.file("a.mp4")
    env.ctrl.open(a)
    d = env.tmp / "emptydir"
    d.mkdir()
    t1, t2 = env.file("x.txt"), env.file("y.txt")
    env.ctrl.open_paths([str(d), t1, t2])
    assert len(env.empty) == 1 and loaded(env) == ["a.mp4"]


def test_folder_with_media_only_in_subfolders_opens_with_sections(env):
    root = env.tmp / "Course"
    root.mkdir()
    env.file("a.mp4", sub="Course/Week 1")
    env.file("b.mp3", sub="Course/Week 2")
    env.ctrl.open_paths([str(root)])
    pl = env.ctrl.playlist
    assert [s.title for s in pl.sections] == ["Week 1", "Week 2"]


def test_empty_folder_emits_empty(env):
    d = env.tmp / "e"
    d.mkdir()
    (d / "sub").mkdir()
    env.ctrl.open_folder(str(d))
    assert env.empty == ["e"] and env.eng.count("load") == 0


def test_audio_extensions_in_scan(env):
    for n in ("a.mp3", "b.FLAC", "c.m4a", "d.aac", "e.ogg", "f.opus", "g.wav", "h.wma", "i.mka", "j.ac3",
              "k.dts", "l.alac", "m.ape", "n.mp4", "o.txt"):
        env.file(n, sub="mix")
    env.ctrl.open_folder(str(env.tmp / "mix"))
    assert len(env.ctrl.playlist) == 14


def test_media_ext_names():
    from hplayer.core import media_ext as m
    assert "mkv" in m.VIDEO_EXTS and "mp3" in m.AUDIO_EXTS
    assert set(m.MEDIA_EXTS) == set(m.VIDEO_EXTS) | set(m.AUDIO_EXTS)
    assert m.is_media("x.OPUS") and m.is_media("x.mkv") and not m.is_media("x.srt")


def test_folder_with_media_only_two_levels_deep_is_empty(env):
    env.file("deep.mp4", sub="Course/Week 1/Extra")
    env.ctrl.open_paths([str(env.tmp / "Course")])
    assert env.empty == ["Course"] and env.eng.count("load") == 0
    env.ctrl.open_paths([str(env.tmp / "Course"), env.file("x.txt")])
    assert len(env.empty) == 2


def test_selected_folder_in_mix_is_one_level(env):
    f = env.file("1.mp4", sub="loose")
    env.file("a.mp4", sub="show")
    env.file("b.mp4", sub="show/W1")
    env.file("c.mp4", sub="show/W1/Deep")
    env.ctrl.open_paths([f, str(env.tmp / "show")])
    assert names(env.ctrl.playlist) == ["1.mp4", "a.mp4", "b.mp4"]
