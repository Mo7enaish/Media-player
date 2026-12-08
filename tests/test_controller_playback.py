import os

import pytest

from hplayer.controller.playback import PlaybackController
from hplayer.core.store import SUB_OFF, ResumeEntry, Store
from hplayer.core.types import FileKey, PlayState
from tests.fakes import A1, A2, S1, S2, S3, FakeClock, FakeEngine

from tests.arabic import AR_DIR, AR_FILE  # noqa: E402


class Env:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.db = tmp_path / "db.sqlite"
        self.store = Store(self.db)
        self.clock = FakeClock(1000.0)
        self.eng = FakeEngine()
        self.make_ctrl()

    def make_ctrl(self):
        self.ctrl = PlaybackController(self.eng, self.store, self.clock)
        c = self.ctrl
        self.prompts, self.fatals, self.missing, self.titles, self.states = [], [], [], [], []
        self.tracks, self.recent_n = [], [0]
        c.resume_prompt.connect(lambda p, d, t: self.prompts.append((p, d, t)))
        c.fatal.connect(self.fatals.append)
        c.missing_file.connect(self.missing.append)
        c.title_changed.connect(self.titles.append)
        c.state_changed.connect(self.states.append)
        c.tracks_changed.connect(lambda *a: self.tracks.append(a))
        c.recent_changed.connect(lambda: self.recent_n.__setitem__(0, self.recent_n[0] + 1))

    def file(self, name="a.mp4", size=10, sub=None):
        d = self.tmp if sub is None else self.tmp / sub
        d.mkdir(parents=True, exist_ok=True)
        p = d / name
        p.write_bytes(b"x" * size)
        return str(p)

    def key(self, path):
        st = os.stat(path)
        return FileKey(os.path.abspath(path), st.st_size, st.st_mtime)

    def saved(self, path):
        return self.store.get(self.key(path))

    def seed(self, path, **kw):
        d = dict(position=100.0, duration=3600.0)
        d.update(kw)
        self.store.put(ResumeEntry(self.key(path), **d))

    def start(self, path, duration=3600.0, audio=(A1, A2), subs=(S1, S2, S3), aid=1, sid=1):
        self.ctrl.open(path)
        self.eng.fake_loaded(duration, audio, subs, aid, sid)

    def play_to(self, pos):
        self.eng.fake_position(pos)

    @property
    def state(self):
        return self.states[-1].state


@pytest.fixture
def env(tmp_path):
    e = Env(tmp_path)
    yield e
    e.store.close()


# ---- resume prompt flow ----

def test_open_loads_paused_and_plays_without_saved_position(env):
    p = env.file()
    env.start(p)
    (args, kw), = env.eng.of("load")
    assert args == (os.path.abspath(p),) and kw == dict(start=0.0, paused=True, hwdec=True)
    assert env.eng.count("play") == 1 and not env.prompts
    assert env.state == PlayState.PLAYING


def test_resume_prompt_then_resume_seeks_and_plays(env):
    p = env.file()
    env.seed(p, position=2530.0)
    env.start(p)
    assert env.prompts == [(2530.0, 3600.0, "a.mp4")]
    assert env.eng.count("play") == 0 and env.state == PlayState.PAUSED
    env.ctrl.resume_answer(True)
    names = env.eng.names()
    assert names.index("seek_absolute") < names.index("play")
    assert env.eng.of("seek_absolute")[0][0] == (2530.0,)
    assert env.state == PlayState.PLAYING


def test_start_over_plays_from_zero_without_seek(env):
    p = env.file()
    env.seed(p)
    env.start(p)
    env.ctrl.resume_answer(False)
    assert env.eng.count("seek_absolute") == 0 and env.eng.count("play") == 1


def test_finished_file_and_changed_file_do_not_prompt(env):
    p = env.file()
    env.seed(p, position=0.0, finished=True)
    env.start(p)
    assert not env.prompts
    q = env.file("b.mp4")
    env.seed(q)
    open(q, "ab").write(b"more")  # size changes: different file
    os.utime(q, (1, 1))
    env.start(q)
    assert not env.prompts


def test_transport_ignored_while_prompt_open(env):
    p = env.file()
    env.seed(p)
    env.start(p)
    env.ctrl.toggle_pause()
    env.ctrl.seek_by(30)
    assert env.eng.count("play") == 0 and env.eng.count("pause") == 0
    assert env.eng.count("seek_relative") == 0


def test_closing_while_prompt_open_keeps_saved_position(env):
    p = env.file()
    env.seed(p, position=2530.0)
    env.start(p)
    env.ctrl.shutdown()
    assert env.saved(p).position == 2530.0
    env.start(p)
    env.ctrl.stop()
    assert env.saved(p).position == 2530.0
    env.start(p)
    env.ctrl.open(env.file("other.mp4"))
    assert env.saved(p).position == 2530.0


# ---- saving ----

def test_saves_every_5s_with_fake_clock(env):
    p = env.file()
    env.start(p)

    def advance(dt, pos):  # playback keeps reporting positions (no stall)
        env.clock.advance(dt)
        env.play_to(pos)
        env.ctrl.tick()

    advance(2.0, 100.0)
    advance(2.9, 102.9)
    assert env.saved(p) is None or env.saved(p).position == 0
    advance(0.2, 103.1)
    assert env.saved(p).position == 103.1
    advance(3.0, 106.1)
    assert env.saved(p).position == 103.1
    advance(2.0, 108.1)
    assert env.saved(p).position == 108.1
    assert env.eng.count("load") == 1


def test_saves_on_pause_stop_switch_shutdown(env):
    p, q = env.file(), env.file("b.mp4")
    env.start(p)
    env.play_to(100.0)
    env.ctrl.toggle_pause()
    assert env.saved(p).position == 100.0
    env.ctrl.toggle_pause()
    env.play_to(200.0)
    env.eng.fake_paused(True)  # pause from the engine side also saves
    assert env.saved(p).position == 200.0
    env.ctrl.toggle_pause()
    env.play_to(300.0)
    env.ctrl.stop()
    assert env.saved(p).position == 300.0
    assert env.state == PlayState.IDLE and env.titles[-1] == "7enaish Player"
    env.start(p)
    env.ctrl.resume_answer(True)
    env.play_to(400.0)
    env.start(q)  # switching
    assert env.saved(p).position == 400.0
    env.play_to(500.0)
    env.ctrl.shutdown()
    assert env.saved(q).position == 500.0
    assert env.eng.count("stop") >= 1


def test_nothing_saved_under_30s_unknown_or_zero_duration(env):
    p, q, r = env.file(), env.file("b.mp4"), env.file("c.mp4")
    env.start(p, duration=20.0)
    env.play_to(10.0)
    env.ctrl.stop()
    env.start(q, duration=None)
    env.play_to(500.0)
    env.ctrl.stop()
    env.start(r, duration=0)
    env.play_to(500.0)
    env.ctrl.stop()
    for f in (p, q, r):
        e = env.saved(f)
        assert e is None or e.position == 0
        assert any(x.key.path == os.path.abspath(f) for x in env.store.recent())  # still recent


def test_position_over_95_percent_is_finished(env):
    p = env.file()
    env.start(p, duration=1000.0)
    env.play_to(960.0)
    env.ctrl.stop()
    e = env.saved(p)
    assert e.finished and e.position == 0
    env.start(p)
    assert not env.prompts


def test_eof_marks_finished(env):
    p = env.file()
    env.start(p, duration=1000.0)
    env.play_to(900.0)
    env.eng.fake_eof()
    assert env.state == PlayState.ENDED
    assert env.saved(p).finished


# ---- hardware fallback ----

def test_error_reloads_once_in_software_at_last_position(env):
    p = env.file()
    env.start(p)
    env.play_to(777.0)
    env.eng.clear_calls()
    env.eng.fake_error("gpu died")
    loads = env.eng.of("load")
    assert len(loads) == 1  # error + ended("error") handled once
    assert loads[0][1] == dict(start=777.0, paused=True, hwdec=False)
    assert any("software" in a[0].lower() for a, _ in env.eng.of("show_osd"))
    assert not env.fatals
    env.eng.fake_loaded(3600.0, [A1], [S1], 1, 1)
    assert env.eng.count("play") == 1  # was playing: keeps playing
    assert env.saved(p).needs_software
    assert env.store.recent()[0].key == env.key(p)
    assert len(env.prompts) == 0


def test_second_failure_is_fatal_with_name_and_not_recent(env):
    p = env.file("bad.mkv")
    env.start(p)
    env.eng.fake_error("nope")           # first: retried in software
    assert env.eng.count("load") == 2 and not env.fatals
    env.eng.fake_error("nope again")     # second: fatal, once
    assert env.fatals == ["bad.mkv"]
    assert env.eng.count("load") == 2
    assert env.state == PlayState.IDLE and env.titles[-1] == "7enaish Player"


def test_failure_after_playing_second_failure_fatal(env):
    p = env.file()
    env.start(p)
    env.eng.fake_error()
    env.eng.fake_loaded()
    env.eng.fake_error()
    assert env.fatals == ["a.mp4"]
    assert env.eng.count("load") == 2


def test_only_ended_error_signal_also_handled_once(env):
    p = env.file()
    env.start(p)
    env.eng.ended.emit("error")
    assert env.eng.count("load") == 2


def test_stall_triggers_one_software_retry(env):
    p = env.file()
    env.start(p)
    env.play_to(50.0)
    env.clock.advance(4.0)
    env.ctrl.tick()
    assert env.eng.count("load") == 1
    env.clock.advance(1.5)
    env.ctrl.tick()
    loads = env.eng.of("load")
    assert len(loads) == 2 and loads[1][1]["hwdec"] is False and loads[1][1]["start"] == 50.0


def test_no_stall_while_paused_or_moving(env):
    p = env.file()
    env.start(p)
    for i in range(10):
        env.clock.advance(2)
        env.play_to(float(i))
        env.ctrl.tick()
    assert env.eng.count("load") == 1
    env.ctrl.toggle_pause()
    env.clock.advance(30)
    env.ctrl.tick()
    assert env.eng.count("load") == 1


def test_software_flag_opens_in_software_directly(env):
    p = env.file()
    env.seed(p, needs_software=True, position=0.0)
    env.start(p)
    assert env.eng.of("load")[0][1]["hwdec"] is False
    # a failure there is fatal immediately (no hw to fall back from)
    env.eng.fake_error()
    assert env.fatals == ["a.mp4"] and env.eng.count("load") == 1


def test_flag_is_per_file(env):
    p, q = env.file(), env.file("b.mp4")
    env.seed(p, needs_software=True, position=0.0)
    env.start(q)
    assert env.eng.of("load")[0][1]["hwdec"] is True


def test_manual_reopen_software(env):
    p = env.file()
    env.start(p)
    env.play_to(60.0)
    env.ctrl.reopen_software()
    assert env.eng.of("load")[1][1] == dict(start=60.0, paused=True, hwdec=False)
    env.eng.fake_loaded()
    env.ctrl.reopen_software()  # already software: no-op
    assert env.eng.count("load") == 2


def test_force_software_setting_persists(env):
    env.ctrl.set_force_software(True)
    env.make_ctrl()
    env.store.close()
    env.store = Store(env.db)   # "restart"
    env.ctrl = None
    env.make_ctrl()
    p = env.file()
    env.ctrl.open(p)
    assert env.eng.of("load")[-1][1]["hwdec"] is False
    env.ctrl.set_force_software(False)
    env.ctrl.open(env.file("b.mp4"))
    assert env.eng.of("load")[-1][1]["hwdec"] is True


# ---- tracks ----

def test_audio_sub_choice_restored_per_file_including_off(env):
    p, q = env.file(), env.file("b.mp4")
    env.start(p)
    env.ctrl.select_audio(2)
    env.ctrl.select_sub(None)
    env.start(q)
    env.ctrl.select_sub(3)
    env.eng.clear_calls()
    env.start(p)   # p: audio 2, subs Off
    assert env.eng.of("set_audio_track") == [((2,), {})]
    assert env.eng.of("set_sub_track") == [((None,), {})]
    assert env.tracks[-1][2:4] == (2, None)
    assert env.saved(p).sub_id == SUB_OFF
    env.eng.clear_calls()
    env.start(q)
    assert env.eng.of("set_sub_track") == [((3,), {})]
    assert env.tracks[-1][3] == 3


def test_defaults_used_when_no_choice(env):
    env.start(env.file(), aid=2, sid=3)
    assert env.eng.count("set_audio_track") == 0 and env.eng.count("set_sub_track") == 0
    assert env.tracks[-1][2:4] == (2, 3)


def test_cycling(env):
    env.start(env.file(), aid=1, sid=1)
    env.ctrl.cycle_audio()
    assert env.eng.of("set_audio_track")[-1][0] == (2,)
    env.ctrl.cycle_audio()
    assert env.eng.of("set_audio_track")[-1][0] == (1,)
    env.ctrl.select_sub(3)
    env.ctrl.cycle_sub()           # last -> Off
    assert env.eng.of("set_sub_track")[-1][0] == (None,)
    env.ctrl.cycle_sub()           # Off -> first
    assert env.eng.of("set_sub_track")[-1][0] == (1,)


def test_no_tracks_does_nothing(env):
    env.start(env.file(), audio=(), subs=(), aid=None, sid=None)
    env.eng.clear_calls()
    env.ctrl.cycle_audio()
    env.ctrl.cycle_sub()
    env.ctrl.toggle_subs()
    assert env.eng.calls == []
    assert env.tracks[-1][:2] == ([], [])


def test_toggle_subs_visibility(env):
    env.start(env.file())
    env.ctrl.toggle_subs()
    assert env.eng.of("set_sub_visible")[-1][0] == (False,)
    assert env.tracks[-1][4] is False
    env.ctrl.toggle_subs()
    assert env.tracks[-1][4] is True


# ---- subtitle margin ----

def test_subtitle_margin_rules(env):
    c, e = env.ctrl, env.eng
    c.on_overlay_changed(True, 800)
    assert e.of("set_sub_margin") == [((90,), {})]
    c.on_overlay_changed(True, 800)
    assert e.count("set_sub_margin") == 1          # no repeat
    c.on_overlay_changed(True, 1080)               # resize while visible
    assert e.of("set_sub_margin")[-1][0] == (67,)
    c.on_overlay_changed(False, 1080)
    assert e.of("set_sub_margin")[-1][0] == (22,)
    c.on_overlay_changed(False, 600)
    assert e.count("set_sub_margin") == 3


# ---- recent / missing ----

def test_recent_max_10_newest_first_and_clear(env):
    paths = []
    for i in range(12):
        env.clock.advance(1)
        p = env.file(f"f{i}.mp4")
        paths.append(p)
        env.start(p)
    r = env.store.recent()
    assert len(r) == 10
    assert r[0].key.path == os.path.abspath(paths[-1]) and r[-1].key.path == os.path.abspath(paths[2])
    n = env.recent_n[0]
    env.ctrl.clear_recent()
    assert env.store.recent() == [] and env.recent_n[0] == n + 1


def test_missing_file_emits_entry_and_loads_nothing(env):
    p = env.file()
    env.start(p)
    env.ctrl.stop()
    os.remove(p)
    env.eng.clear_calls()
    env.ctrl.open(p)
    assert len(env.missing) == 1 and env.missing[0].key.path == os.path.abspath(p)
    assert env.eng.count("load") == 0
    assert env.ctrl.file_exists(env.missing[0]) is False
    env.ctrl.remove_entry(env.missing[0].key)
    assert env.store.recent() == []


def test_missing_file_not_in_store_still_emits(env):
    env.ctrl.open(str(env.tmp / "nope.mkv"))
    assert len(env.missing) == 1 and env.eng.count("load") == 0


def test_missing_file_keeps_current_playback(env):
    p = env.file()
    env.start(p)
    env.ctrl.open(str(env.tmp / "nope.mkv"))
    assert env.state == PlayState.PLAYING and env.eng.count("stop") == 0


# ---- title / unicode ----

def test_arabic_path_title_store_and_recent(env):
    p = env.file(AR_FILE, sub=AR_DIR)
    env.start(p)
    assert env.titles[-1] == "\u0641\u064a\u0644\u0645 1.mkv \u2014 7enaish Player"
    assert env.store.recent()[0].key.path == os.path.abspath(p)
    env.play_to(300.0)
    env.ctrl.stop()
    assert env.titles[-1] == "7enaish Player"
    assert env.saved(p).position == 300.0
    env.start(p)
    assert env.prompts[-1][2] == AR_FILE


def test_fatal_carries_only_file_name(env):
    p = env.file(AR_FILE, sub=AR_DIR)
    env.start(p)
    env.eng.fake_error()
    env.eng.fake_error()
    assert env.fatals == [AR_FILE]


# ---- misc controls ----

def test_speed_volume_mute(env):
    c, e = env.ctrl, env.eng
    c.speed_up()
    assert e.of("set_speed")[-1][0] == (1.25,)
    c.speed_down(); c.speed_down()
    assert e.of("set_speed")[-1][0] == (0.75,)
    c.speed_reset()
    assert e.of("set_speed")[-1][0] == (1.0,)
    c.set_speed(2.0)
    assert env.states[-1].speed == 2.0
    c.volume_by(5)
    assert env.store.volume == 100          # clamped
    c.volume_by(-30)
    assert env.store.volume == 70 and e.of("set_volume")[-1][0] == (70,)
    c.toggle_mute()
    assert env.store.muted and e.of("set_mute")[-1][0] == (True,)


def test_osd_texts_match_ui_spec(env):
    c, e = env.ctrl, env.eng
    osd = lambda: [a[0] for a, _ in e.of("show_osd")]
    c.set_speed(1.5)
    c.volume_by(-5)
    c.toggle_mute()
    assert osd() == ["Speed 1.5×", f"Volume {env.store.volume} %", "Muted"]
    assert "Volume 95 %" in osd()


def test_volume_and_mute_applied_at_startup(tmp_path):
    s = Store(tmp_path / "x.db")
    s.volume, s.muted = 40, True
    eng = FakeEngine()
    PlaybackController(eng, s, FakeClock())
    assert eng.of("set_volume") == [((40,), {})] and eng.of("set_mute") == [((True,), {})]
    s.close()


def test_seek_and_step_forwarded(env):
    env.start(env.file())
    c, e = env.ctrl, env.eng
    c.seek_by(30); c.seek_to(12.5); c.frame_step(); c.frame_back_step()
    assert e.of("seek_relative")[-1][0] == (30,)
    assert e.of("seek_absolute")[-1][0] == (12.5,)
    assert e.count("frame_step") == 1 and e.count("frame_back_step") == 1
    assert env.state == PlayState.PAUSED


def test_toggle_pause_roundtrip(env):
    env.start(env.file())
    env.ctrl.toggle_pause()
    assert env.state == PlayState.PAUSED and env.eng.count("pause") == 1
    env.ctrl.toggle_pause()
    assert env.state == PlayState.PLAYING and env.eng.count("play") == 2


def test_position_updates_are_throttled_but_jumps_are_not(env):
    env.start(env.file())
    env.states.clear()
    for i in range(1, 11):                  # 10 frames at 60 fps = 0.17 s
        env.play_to(i / 60)
    assert len(env.states) == 0
    env.play_to(0.5)                        # crossed the 0.2 s step
    assert len(env.states) == 1 and env.states[-1].position == 0.5
    env.play_to(0.0)                        # backwards jump (seek)
    assert len(env.states) == 2 and env.states[-1].position == 0.0


def test_load_failure_is_fatal_at_once_without_software_retry(env):
    """QA #6/#9: a file that never loaded (not media / corrupt / no demuxer) is not a hardware problem."""
    p = env.file("notvideo.mkv")
    env.ctrl.open(p)
    env.eng.clear_calls()
    env.eng.fake_error("Can't play this file")
    assert env.fatals == ["notvideo.mkv"]
    assert env.eng.count("load") == 0
    assert not any("software" in a[0].lower() for a, _ in env.eng.of("show_osd"))
    assert env.state == PlayState.IDLE and env.store.recent() == []


def test_audio_only_failure_is_fatal_without_software_retry(env):
    p = env.file("song.mp3")
    env.eng.media_info = lambda: {"audio_only": True}
    env.start(p)
    env.eng.clear_calls()
    env.eng.fake_error("decode")
    assert env.fatals == ["song.mp3"] and env.eng.count("load") == 0
    assert not any("software" in a[0].lower() for a, _ in env.eng.of("show_osd"))


def test_start_over_forgets_the_saved_position_at_once(env):
    """QA #10: Esc on the resume prompt, then quit before 30 s: the next open must not offer the old position again."""
    p = env.file()
    env.seed(p, position=2530.0)
    env.start(p)
    env.ctrl.resume_answer(False)
    assert env.saved(p).position == 0.0
    env.ctrl.stop()
    assert env.saved(p).position == 0.0
    env.prompts.clear()
    env.start(p)
    assert env.prompts == []


def test_home_start_over_after_silent_resume_forgets_the_position(env):
    p = env.file()
    env.seed(p, position=2530.0)
    env.ctrl.open(p)
    env.ctrl._silent = True
    env.eng.fake_loaded(3600.0, [], [], None, None)
    assert env.saved(p).position == 2530.0
    env.ctrl.restart_from_zero()
    env.ctrl.stop()
    assert env.saved(p).position == 0.0


# ---- ENDED stays observable (QA #11) ----
def test_ended_survives_the_keep_open_pause(env):
    """mpv's keep-open pauses right after eof: that pause must not turn ENDED into PAUSED."""
    p = env.file()
    env.start(p)
    env.play_to(3590.0)
    env.eng.fake_eof()
    assert env.state == PlayState.ENDED
    env.eng.fake_paused(True)
    assert env.state == PlayState.ENDED


def test_ended_ends_on_seek_or_play(env):
    p = env.file()
    env.start(p)
    env.eng.fake_eof()
    env.eng.fake_paused(True)
    env.ctrl.seek_to(100.0)
    assert env.state == PlayState.PAUSED
    env.eng.fake_eof()
    env.eng.fake_paused(True)
    env.ctrl.toggle_pause()
    assert env.state == PlayState.PLAYING
    env.eng.fake_eof()
    env.eng.fake_paused(True)
    env.ctrl.restart_from_zero()
    assert env.state == PlayState.PAUSED
