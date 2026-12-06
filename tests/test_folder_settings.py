"""Per-folder settings: store table, ancestor walk, matching, controller rules, Settings menu item."""
import os
import sqlite3

import pytest

from hplayer.core import folder_settings as fset
from hplayer.core.store import FolderSettings, Store, TrackPref
from hplayer.core.types import Track
from tests.fakes import A1, A2, S1, S2, S3
from tests.test_controller_playback import AR_DIR, AR_FILE, Env


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.store.close()


def osd(env):
    return [a[0] for a, k in env.eng.of("show_osd")]


def speeds(env):
    return [a[0] for a, k in env.eng.of("set_speed")]


def course(env, root="course"):
    """root: 1.mp4, 2.mp4 ; root\\Section 2: 33.mp4, 34.mp4"""
    r = env.tmp / root
    ps = [env.file(n, size=10 + i, sub=root) for i, n in enumerate(("1.mp4", "2.mp4"))]
    ps += [env.file(n, size=20 + i, sub=root + "/Section 2") for i, n in enumerate(("33.mp4", "34.mp4"))]
    return str(r), ps


def load(env, audio=(A1, A2), subs=(S1, S2, S3), aid=1, sid=1):
    env.eng.fake_loaded(3600.0, list(audio), list(subs), aid, sid)


# ---------------- store ----------------
def test_store_roundtrip_nocase_and_partial_none(tmp_path):
    st = Store(tmp_path / "a.db")
    fs = FolderSettings("D:\\Courses\\\u0627\u0644\u062f\u0648\u0631\u0629 One", 1.5, TrackPref("ara", "\u0639\u0631\u0628\u064a"),
                        TrackPref(off=True), 5.0)
    st.put_folder_settings(fs)
    assert st.get_folder_settings("d:\\courses\\\u0627\u0644\u062f\u0648\u0631\u0629 one") == fs
    st.put_folder_settings(FolderSettings(fs.folder, 2.0, None, None, 6.0))
    got = st.get_folder_settings(fs.folder)
    assert got.speed == 2.0 and got.audio is None and got.sub is None
    st.put_folder_settings(FolderSettings(fs.folder))          # all empty -> row removed
    assert st.get_folder_settings(fs.folder) is None
    st.close()


def test_store_migrates_old_db_without_the_table(tmp_path):
    p = tmp_path / "old.db"
    db = sqlite3.connect(p)
    db.executescript("CREATE TABLE settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);"
                     "INSERT INTO settings VALUES('volume','40');")
    db.commit()
    db.close()
    st = Store(p)
    assert st.volume == 40 and st.get_folder_settings("C:\\x") is None
    st.put_folder_settings(FolderSettings("C:\\x", 1.25))
    st.close()
    assert Store(p).get_folder_settings("c:\\X").speed == 1.25


def test_store_delete(tmp_path):
    st = Store(":memory:")
    st.put_folder_settings(FolderSettings("C:\\a", 1.5))
    st.delete_folder_settings("c:\\A")
    assert st.get_folder_settings("C:\\a") is None


# ---------------- ancestor walk ----------------
def test_ancestors_order_and_root():
    a = fset.ancestors("C:\\a\\b\\c\\f.mp4")
    assert a == ["C:\\a\\b\\c", "C:\\a\\b", "C:\\a", "C:\\"]
    assert fset.ancestors("C:\\f.mp4") == ["C:\\"]
    assert fset.ancestors("C:\\") == []


def test_ancestors_depth_cap():
    deep = "C:\\" + "\\".join(f"d{i}" for i in range(60)) + "\\f.mp4"
    assert len(fset.ancestors(deep)) == fset.MAX_DEPTH


def test_nearest_picks_closest_case_insensitive_arabic_spaces():
    st = Store(":memory:")
    far = "C:\\Courses\\\u0623\u0641\u0644\u0627\u0645 \u0639\u0631\u0628\u064a"
    st.put_folder_settings(FolderSettings(far, 1.5))
    f = far + "\\My Section 2\\33 \u0641\u064a\u0644\u0645.mkv"
    assert fset.nearest(st, f).folder == far
    assert fset.nearest(st, f.upper().replace("\u0623\u0641\u0644\u0627\u0645", "\u0623\u0641\u0644\u0627\u0645")).speed == 1.5
    st.put_folder_settings(FolderSettings(far + "\\My Section 2", 2.0))
    assert fset.nearest(st, f).speed == 2.0
    assert fset.nearest(st, "C:\\Other\\x.mp4") is None


def test_nearest_finds_drive_root_and_none():
    st = Store(":memory:")
    assert fset.nearest(st, "C:\\a\\b\\f.mp4") is None
    st.put_folder_settings(FolderSettings("C:\\", 3.0))
    assert fset.nearest(st, "C:\\a\\b\\f.mp4").speed == 3.0


# ---------------- track matching ----------------
def test_match_language_title_and_fallbacks():
    tr = [Track(1, "eng", None), Track(2, "ara", "Full"), Track(3, "ara", "Forced only", forced=True),
          Track(4, "ara", "SDH", default=True)]
    assert fset.match_pref(tr, TrackPref("ara", "Full")) == 2          # title wins
    assert fset.match_pref(tr, TrackPref("ara", "Gone")) == 4          # title missing: any of the language, default first
    assert fset.match_pref(tr, TrackPref("ara")) == 4
    assert fset.match_pref(tr, TrackPref("ar")) == 4                   # 639-1 vs 639-2
    assert fset.match_pref(tr, TrackPref("fre")) is None               # no match -> file default
    assert fset.match_pref(tr, TrackPref(off=True)) is None
    assert fset.match_pref([Track(1, "ara", "F", forced=True), Track(2, "ara", "N")], TrackPref("ara"), subs=True) == 2
    assert fset.match_pref([Track(1, None, "Commentary")], TrackPref(None, "commentary")) == 1
    assert fset.match_pref([Track(1, None, "x")], TrackPref(None, "y")) is None


# ---------------- controller ----------------
def test_speed_saved_on_playlist_root_and_applies_across_sections_and_restart(env):
    root, ps = course(env)
    env.ctrl.open_folder(root)
    load(env)
    env.ctrl.set_speed(1.5)
    fs = env.store.get_folder_settings(root)
    assert fs.speed == 1.5 and fs.audio is None and fs.sub is None
    assert env.store.get_folder_settings(str(env.tmp / "course" / "Section 2")) is None   # sections have none
    env.ctrl.jump_to(2)                                   # section 2
    assert speeds(env)[-1] == 1.5 and env.ctrl._speed == 1.5
    load(env)
    env.ctrl.set_speed(2.0)
    assert env.store.get_folder_settings(root).speed == 2.0
    assert env.store.get_folder_settings(os.path.dirname(ps[2])) is None
    # restart: new store + controller, section-2 file opened directly
    env.store.close()
    env.store = Store(env.db)
    env.eng.clear_calls()
    env.make_ctrl()
    env.ctrl.open(ps[3])
    assert speeds(env) == [2.0] and env.ctrl._speed == 2.0


def test_direct_open_uses_ancestor_and_updates_it(env):
    root, ps = course(env)
    env.store.put_folder_settings(FolderSettings(root, 1.25))
    env.ctrl.open(ps[2])                                  # Section 2\33.mp4
    assert speeds(env) == [1.25]
    load(env)
    env.ctrl.set_speed(1.75)
    assert env.store.get_folder_settings(root).speed == 1.75
    assert env.store.get_folder_settings(os.path.dirname(ps[2])) is None


def test_direct_open_without_ancestor_saves_on_parent(env):
    p = env.file("m.mp4", sub="loose")
    env.ctrl.open(p)
    assert speeds(env) == []
    load(env)
    env.ctrl.set_speed(1.5)
    assert env.store.get_folder_settings(str(env.tmp / "loose")).speed == 1.5
    assert osd(env) == ["Speed 1.5\u00d7"]


def test_no_folder_setting_keeps_session_speed_carry(env):
    p1, p2 = env.file("a.mp4", sub="x"), env.file("b.mp4", sub="y")
    env.ctrl.open(p1)
    load(env)
    env.ctrl.set_speed(1.5)
    env.eng.clear_calls()
    env.ctrl.open(p2)                                     # other folder: nothing saved there
    assert speeds(env) == [] and env.ctrl._speed == 1.5


def test_multi_folder_selection_neither_saves_nor_applies(env):
    r1, ps1 = course(env, "c1")
    r2, ps2 = course(env, "c2")
    env.store.put_folder_settings(FolderSettings(r1, 3.0))
    env.ctrl.open_paths([r1, r2])
    assert env.ctrl.playlist.folder is None
    assert speeds(env) == []
    load(env)
    env.ctrl.set_speed(1.5)
    env.ctrl.select_audio(2)
    assert env.store.get_folder_settings(r1).speed == 3.0
    assert env.store.get_folder_settings(r2) is None and env.store.get_folder_settings(str(env.tmp)) is None
    assert not env.ctrl.has_folder_settings
    env.ctrl.forget_folder_settings()
    assert env.store.get_folder_settings(r1) is not None


def test_audio_and_sub_prefs_saved_and_partial_updates(env):
    root, ps = course(env)
    env.ctrl.open_folder(root)
    load(env)
    env.ctrl.select_audio(2)                              # A2
    env.ctrl.select_sub(2)
    fs = env.store.get_folder_settings(root)
    assert fs.audio.lang == A2.lang and fs.sub.lang == S2.lang and fs.speed is None
    env.ctrl.set_speed(1.5)
    fs = env.store.get_folder_settings(root)
    assert fs.speed == 1.5 and fs.audio is not None and fs.sub is not None     # speed did not clobber
    env.ctrl.select_sub(None)
    fs = env.store.get_folder_settings(root)
    assert fs.sub.off and fs.audio.lang == A2.lang and fs.speed == 1.5
    env.ctrl.toggle_subs()                                # hide
    env.ctrl.toggle_subs()                                # show again with sid None -> pref unchanged
    assert env.store.get_folder_settings(root).sub.off


def test_v_toggle_off_saves_off_pref(env):
    root, ps = course(env)
    env.ctrl.open_folder(root)
    load(env)
    env.ctrl.toggle_subs()
    assert env.store.get_folder_settings(root).sub.off


def test_prefs_applied_to_next_file_by_language_and_title(env):
    root, ps = course(env)
    env.store.put_folder_settings(FolderSettings(root, None, TrackPref(A2.lang, A2.title), TrackPref(S3.lang, S3.title)))
    env.ctrl.open_folder(root)
    env.eng.clear_calls()
    load(env, aid=1, sid=1)
    assert env.eng.of("set_audio_track")[-1][0] == (A2.id,)
    assert env.eng.of("set_sub_track")[-1][0] == (S3.id,)
    assert env.ctrl._aid == A2.id and env.ctrl._sid == S3.id
    assert osd(env) == ["Folder settings applied"]


def test_no_match_leaves_file_default_and_no_osd(env):
    root, ps = course(env)
    env.store.put_folder_settings(FolderSettings(root, None, TrackPref("jpn"), TrackPref("jpn")))
    env.ctrl.open_folder(root)
    env.eng.clear_calls()
    load(env)
    assert env.eng.of("set_audio_track") == [] and env.eng.of("set_sub_track") == []
    assert env.ctrl._aid == 1 and env.ctrl._sid == 1
    assert osd(env) == []


def test_sub_off_pref_turns_subtitles_off(env):
    root, ps = course(env)
    env.store.put_folder_settings(FolderSettings(root, None, None, TrackPref(off=True)))
    env.ctrl.open_folder(root)
    env.eng.clear_calls()
    load(env)
    assert env.eng.of("set_sub_track")[-1][0] == (None,) and env.ctrl._sid is None


def test_files_own_choice_wins_over_folder_pref(env):
    root, ps = course(env)
    env.seed(ps[0], position=0.0, audio_id=1, sub_id=-1)
    env.store.put_folder_settings(FolderSettings(root, None, TrackPref(A2.lang, A2.title), TrackPref(S2.lang, S2.title)))
    env.ctrl.open_folder(root)
    env.eng.clear_calls()
    load(env)
    assert env.ctrl._aid == 1 and env.ctrl._sid is None
    assert [a for a, k in env.eng.of("set_audio_track")] == [(1,)]
    assert osd(env) == []


def test_osd_once_with_speed_text_only(env):
    root, ps = course(env)
    env.store.put_folder_settings(FolderSettings(root, 1.5, TrackPref(A2.lang, A2.title)))
    env.ctrl.open_folder(root)
    load(env)
    assert osd(env) == ["Speed 1.5\u00d7 \u00b7 folder"]
    env.eng.fake_loaded(3600.0, [A1, A2], [], 1, None)    # a software reload of the same file: no repeat
    assert osd(env) == ["Speed 1.5\u00d7 \u00b7 folder"]


def test_osd_not_shown_for_1x_without_other_settings(env):
    root, ps = course(env)
    env.store.put_folder_settings(FolderSettings(root, 1.0))
    env.ctrl.open_folder(root)
    load(env)
    assert osd(env) == []


def test_osd_waits_for_the_resume_prompt_answer(env):
    root, ps = course(env)
    env.seed(ps[0], position=120.0)
    env.store.put_folder_settings(FolderSettings(root, 1.5))
    env.ctrl.open_folder(root)
    load(env)
    assert osd(env) == []
    env.ctrl.resume_answer(True)
    assert osd(env) == ["Speed 1.5\u00d7 \u00b7 folder"]


def test_arabic_folder_and_spaces(env):
    d = env.tmp / AR_DIR / "\u0627\u0644\u0642\u0633\u0645 \u0661"
    d.mkdir(parents=True)
    f = d / AR_FILE
    f.write_bytes(b"x" * 10)
    env.ctrl.open(str(f))
    load(env)
    env.ctrl.set_speed(1.5)
    assert env.store.get_folder_settings(str(d)).speed == 1.5
    assert env.ctrl.folder_settings_for(str(f)).speed == 1.5


def test_forget_clears_and_emits_and_keeps_playback(env):
    root, ps = course(env)
    flags = []
    env.ctrl.folder_settings_changed.connect(flags.append)
    env.ctrl.open_folder(root)
    assert flags[-1] is False and not env.ctrl.has_folder_settings
    load(env)
    env.ctrl.set_speed(1.5)
    assert flags[-1] is True and env.ctrl.has_folder_settings
    env.eng.clear_calls()
    env.ctrl.forget_folder_settings()
    assert env.store.get_folder_settings(root) is None
    assert flags[-1] is False and osd(env) == ["Folder settings cleared: " + os.path.basename(root)]
    assert speeds(env) == [] and env.ctrl._speed == 1.5        # playback unchanged
    env.ctrl.jump_to(1)                                         # nothing applied any more, speed carries
    assert speeds(env) == []
    env.ctrl.stop()
    assert flags[-1] is False


def test_forget_clears_every_folder_in_the_chain_with_one_click(env):
    from hplayer.core.store import FolderSettings
    deep = env.tmp / "Courses" / "ML" / "Section 2"
    deep.mkdir(parents=True)
    f = deep / "33.mp4"
    f.write_bytes(b"x" * 10)
    for folder, spd in ((env.tmp / "Courses", 1.25), (env.tmp / "Courses" / "ML", 1.5), (deep, 1.75)):
        env.store.put_folder_settings(FolderSettings(str(folder), spd))
    env.store.put_folder_settings(FolderSettings(str(env.tmp / "Other"), 2.0))      # unrelated folder stays
    flags = []
    env.ctrl.folder_settings_changed.connect(flags.append)
    env.ctrl.open(str(f))
    load(env)
    assert env.ctrl.folder_settings_for(str(f)).speed == 1.75           # nearest is in effect
    env.eng.clear_calls()
    env.ctrl.forget_folder_settings()                                  # ONE call
    for folder in ("Courses", "Courses\ML", "Courses\ML\Section 2"):
        assert env.store.get_folder_settings(str(env.tmp / folder)) is None
    assert env.store.get_folder_settings(str(env.tmp / "Other")) is not None
    assert osd(env) == ["Folder settings cleared: Section 2"]          # the folder that was in effect
    assert flags[-1] is False and not env.ctrl.has_folder_settings


def test_forget_in_playlist_clears_root_and_its_ancestors(env):
    from hplayer.core.store import FolderSettings
    root, ps = course(env)
    parent = os.path.dirname(root)
    env.store.put_folder_settings(FolderSettings(parent, 1.25))
    env.ctrl.open_folder(root)
    load(env)
    env.ctrl.set_speed(1.5)                                             # saved on the course root
    env.ctrl.forget_folder_settings()
    assert env.store.get_folder_settings(root) is None
    assert env.store.get_folder_settings(parent) is None
    assert not env.ctrl.has_folder_settings


def test_forget_without_settings_does_nothing(env):
    p = env.file()
    env.ctrl.open(p)
    load(env)
    env.eng.clear_calls()
    env.ctrl.forget_folder_settings()
    assert osd(env) == []
