import os

import pytest

from hplayer.core.store import PlaylistEntry
from hplayer.core.types import PlayState
from tests.test_controller_playback import Env


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    e.pl, e.idx, e.empty = [], [], []
    e.ctrl.playlist_changed.connect(e.pl.append)
    e.ctrl.playlist_index_changed.connect(e.idx.append)
    e.ctrl.playlist_empty.connect(e.empty.append)
    yield e
    e.store.close()


def folder(env, names=("1.mp4", "2.mp4", "10.mp4")):
    paths = [env.file(n, size=10 + i, sub="show") for i, n in enumerate(names)]
    return str(env.tmp / "show"), paths


def load(env, duration=3600.0):
    env.eng.fake_loaded(duration, [], [], None, None)


def loaded_paths(env):
    return [a[0] for a, k in env.eng.of("load")]


def test_open_folder_starts_at_first_when_nothing_watched(env):
    f, ps = folder(env)
    env.ctrl.open_folder(f)
    assert loaded_paths(env) == [ps[0]]
    assert env.ctrl.playlist is not None and len(env.ctrl.playlist) == 3
    assert env.idx[-1] == 0
    assert env.titles[-1] == "1.mp4 (1/3) \u2014 7enaish Player"


def test_open_folder_natural_order(env):
    f, ps = folder(env, ("10.mp4", "2.mp4", "1.mp4"))
    env.ctrl.open_folder(f)
    assert [i.name for i in env.ctrl.playlist.items] == ["1.mp4", "2.mp4", "10.mp4"]


def test_start_at_first_unfinished_with_normal_prompt(env):
    f, ps = folder(env)
    env.seed(ps[0], finished=True, position=0.0)
    env.seed(ps[1], position=120.0)
    env.ctrl.open_folder(f)
    assert loaded_paths(env) == [ps[1]] and env.idx[-1] == 1
    load(env)
    assert env.prompts == [(120.0, 3600.0, "2.mp4")]          # normal resume prompt
    assert env.state == PlayState.PAUSED


def test_all_finished_starts_at_first(env):
    f, ps = folder(env)
    for p in ps:
        env.seed(p, finished=True, position=0.0)
    env.ctrl.open_folder(f)
    assert loaded_paths(env) == [ps[0]]


def test_auto_advance_silent_resume_with_osd(env):
    f, ps = folder(env)
    env.seed(ps[1], position=750.0)                           # 12:30
    env.ctrl.open_folder(f)
    load(env)
    env.eng.clear_calls()
    env.play_to(3590.0)
    env.eng.fake_eof()
    assert env.saved(ps[0]).finished
    assert loaded_paths(env) == [ps[1]]
    assert env.idx[-1] == 1 and env.titles[-1] == "2.mp4 (2/3) \u2014 7enaish Player"
    env.eng.fake_loaded(3600.0, [], [], None, None)
    assert len(env.prompts) == 0
    assert env.eng.of("seek_absolute") == [((750.0,), {})]
    assert ("Resumed from 12:30 \u00b7 Home = start over", 1500) in [a for a, k in env.eng.of("show_osd")]
    assert env.state == PlayState.PLAYING and env.eng.count("play") >= 1


def test_osd_hours_format(env):
    f, ps = folder(env)
    env.seed(ps[1], position=3725.0, duration=9000.0)
    env.ctrl.open_folder(f)
    load(env, 9000.0)
    env.eng.fake_eof()
    load(env, 9000.0)
    assert any("Resumed from 1:02:05" in a[0] for a, k in env.eng.of("show_osd"))


def test_auto_advance_without_saved_position_starts_at_zero_no_osd(env):
    f, ps = folder(env)
    env.ctrl.open_folder(f)
    load(env)
    env.eng.fake_eof()
    env.eng.clear_calls()
    load(env)
    assert env.eng.of("seek_absolute") == [] and env.eng.of("show_osd") == []
    assert env.prompts == [] and env.state == PlayState.PLAYING


def test_finished_next_file_starts_at_zero(env):
    f, ps = folder(env)
    env.seed(ps[1], finished=True, position=0.0)
    env.ctrl.open_folder(f)
    load(env)
    env.eng.fake_eof()
    env.eng.clear_calls()
    load(env)
    assert env.eng.of("show_osd") == [] and env.eng.of("seek_absolute") == []


def test_last_file_eof_returns_to_start_screen(env):
    f, ps = folder(env, ("1.mp4", "2.mp4"))
    env.ctrl.open_folder(f)
    load(env)
    env.eng.fake_eof()
    load(env)
    env.eng.fake_eof()
    assert env.state == PlayState.IDLE and env.titles[-1] == "7enaish Player"
    assert env.ctrl.playlist is None and env.pl[-1] is None
    assert env.saved(ps[1]).finished


def test_next_previous_and_ends_are_noops(env):
    f, ps = folder(env)
    env.ctrl.open_folder(f)
    load(env)
    env.eng.clear_calls()
    env.ctrl.previous()
    assert env.eng.count("load") == 0 and env.ctrl.playlist_index == 0
    env.ctrl.next()
    assert loaded_paths(env) == [ps[1]] and env.titles[-1] == "2.mp4 (2/3) \u2014 7enaish Player"
    load(env)
    env.ctrl.next()
    load(env)
    env.eng.clear_calls()
    env.ctrl.next()
    assert env.eng.count("load") == 0 and env.ctrl.playlist_index == 2
    env.ctrl.previous()
    assert loaded_paths(env) == [ps[1]]


def test_next_saves_position_of_previous_file_and_resumes_silently(env):
    f, ps = folder(env)
    env.seed(ps[1], position=400.0)
    env.ctrl.open_folder(f)
    load(env)
    env.play_to(200.0)
    env.ctrl.next()
    assert env.saved(ps[0]).position == 200.0
    env.eng.clear_calls()
    load(env)
    assert env.prompts == [] and env.eng.of("seek_absolute") == [((400.0,), {})]


def test_jump_to(env):
    f, ps = folder(env)
    env.ctrl.open_folder(f)
    load(env)
    env.ctrl.jump_to(2)
    assert loaded_paths(env)[-1] == ps[2] and env.idx[-1] == 2
    env.ctrl.jump_to(7)
    env.ctrl.jump_to(-1)
    assert loaded_paths(env)[-1] == ps[2]


def test_home_restarts_from_zero_only_when_playing(env):
    f, ps = folder(env)
    env.ctrl.open_folder(f)
    env.eng.clear_calls()
    env.ctrl.restart_from_zero()                              # still loading
    assert env.eng.of("seek_absolute") == []
    load(env)
    env.play_to(100.0)
    env.ctrl.restart_from_zero()
    assert env.eng.of("seek_absolute") == [((0.0,), {})]


def test_home_ignored_with_prompt_open(env):
    f, ps = folder(env)
    env.seed(ps[0], position=100.0)
    env.ctrl.open_folder(f)
    load(env)
    assert env.ctrl._prompt_open
    env.eng.clear_calls()
    env.ctrl.restart_from_zero()
    assert env.eng.of("seek_absolute") == []


def test_single_file_open_leaves_playlist(env):
    f, ps = folder(env)
    env.ctrl.open_folder(f)
    other = env.file("solo.mp4")
    env.ctrl.open(other)
    assert env.ctrl.playlist is None and env.pl[-1] is None and env.idx[-1] == -1
    assert env.titles[-1] == "solo.mp4 \u2014 7enaish Player"
    load(env)
    env.eng.fake_eof()                                        # no auto-advance
    assert env.state == PlayState.ENDED


def test_empty_folder_and_missing_folder(env):
    d = env.tmp / "empty"
    d.mkdir()
    (d / "a.txt").write_text("x")
    env.ctrl.open_folder(str(d))
    assert env.empty == ["empty"] and env.eng.count("load") == 0 and env.ctrl.playlist is None
    env.ctrl.open_folder(str(env.tmp / "nope"))
    assert len(env.missing) == 1 and env.missing[0].key.path == str(env.tmp / "nope")


def test_empty_folder_keeps_current_playback(env):
    f, ps = folder(env)
    env.ctrl.open_folder(f)
    d = env.tmp / "empty"
    d.mkdir()
    env.ctrl.open_folder(str(d))
    assert env.ctrl.playlist is not None and len(env.ctrl.playlist) == 3


def test_playlist_entry_persisted(env):
    f, ps = folder(env)
    env.seed(ps[0], finished=True, position=0.0)
    env.ctrl.open_folder(f)
    e = env.store.get_playlist(f)
    assert e == PlaylistEntry(f, ps[1], 1000.0, 3, 1)
    load(env)
    env.clock.advance(50)
    env.eng.fake_eof()                                        # file 2 finished, file 3 starts
    e = env.store.get_playlist(f)
    assert e.last_path == ps[2] and e.finished == 2 and e.total == 3 and e.last_watched == 1050.0
    assert env.store.recent_playlists() == [e]


def test_stop_leaves_playlist_and_keeps_entry(env):
    f, ps = folder(env)
    env.ctrl.open_folder(f)
    load(env)
    env.ctrl.stop()
    assert env.ctrl.playlist is None
    assert env.store.get_playlist(f).last_path == ps[0]


def test_auto_advance_skips_vanished_file(env):
    f, ps = folder(env)
    env.ctrl.open_folder(f)
    load(env)
    os.remove(ps[1])
    env.eng.fake_eof()
    assert loaded_paths(env)[-1] == ps[2] and env.titles[-1].startswith("10.mp4 (3/3)")


def test_reopen_folder_starts_at_last_watched_file(env):
    f, ps = folder(env)
    env.seed(ps[0], position=200.0)                 # first file is unfinished too...
    env.seed(ps[2], position=300.0)
    env.store.put_playlist(PlaylistEntry(os.path.abspath(f), ps[2], 1.0, 3, 0))
    env.ctrl.open_folder(f)
    assert loaded_paths(env) == [ps[2]] and env.idx[-1] == 2      # ...but the last watched one opens


def test_reopen_folder_after_finished_last_file_opens_the_next(env):
    f, ps = folder(env)
    env.seed(ps[0], finished=True, position=0.0)
    env.store.put_playlist(PlaylistEntry(os.path.abspath(f), ps[0], 1.0, 3, 1))
    env.ctrl.open_folder(f)
    assert loaded_paths(env) == [ps[1]]


def test_reopen_folder_with_vanished_last_file_falls_back_to_first_unfinished(env):
    f, ps = folder(env)
    env.store.put_playlist(PlaylistEntry(os.path.abspath(f), os.path.join(f, "gone.mp4"), 1.0, 3, 0))
    env.ctrl.open_folder(f)
    assert loaded_paths(env) == [ps[0]]


# ---- N/P skip files that vanished (QA #2) ----
def osd_texts(env):
    return [a[0] for a, k in env.eng.of("show_osd")]


def test_next_skips_missing_files_with_osd(env):
    f, ps = folder(env, ("1.mp4", "2.mp4", "3.mp4", "4.mp4"))
    env.ctrl.open_folder(f)
    load(env)
    os.remove(ps[1])
    os.remove(ps[2])
    env.eng.clear_calls()
    env.ctrl.next()
    assert loaded_paths(env) == [ps[3]] and env.ctrl.playlist_index == 3
    assert env.missing == []
    load(env)
    assert "Skipped 2 missing files" in osd_texts(env)[0]


def test_previous_skips_missing_file_and_names_it(env):
    f, ps = folder(env, ("1.mp4", "2.mp4", "3.mp4"))
    env.ctrl.open_folder(f)
    load(env)
    env.ctrl.next()
    load(env)
    env.ctrl.next()
    load(env)
    os.remove(ps[1])
    env.eng.clear_calls()
    env.ctrl.previous()
    assert loaded_paths(env) == [ps[0]] and env.missing == []
    load(env)
    assert "Skipped missing file: 2.mp4" in osd_texts(env)[0]


def test_next_with_only_missing_files_left_shows_the_dialog_once(env):
    f, ps = folder(env, ("1.mp4", "2.mp4", "3.mp4"))
    env.ctrl.open_folder(f)
    load(env)
    os.remove(ps[1])
    os.remove(ps[2])
    env.eng.clear_calls()
    env.ctrl.next()
    assert env.eng.count("load") == 0 and env.ctrl.playlist_index == 0
    assert len(env.missing) == 1 and env.missing[0].key.path == ps[1]
