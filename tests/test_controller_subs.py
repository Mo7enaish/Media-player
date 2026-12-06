"""PlaybackController + external subtitles with the FakeEngine (no mpv)."""
from __future__ import annotations

import os

import pytest

from hplayer.controller import playback as pb
from hplayer.controller.playback import PlaybackController
from hplayer.core.store import FolderSettings, Store
from hplayer.core import sub_files as sf
from tests.arabic import AR_SENTENCE, AR_SENTENCE2, srt
from tests.fakes import FakeClock, FakeEngine, S1, S2

AR = srt(AR_SENTENCE, AR_SENTENCE2).encode("cp1256")
EN = srt("Hello world").encode("utf-8")


class Rig:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.eng = FakeEngine()
        self.store = Store(":memory:")
        self.clock = FakeClock(1000.0)
        self.ctrl = PlaybackController(self.eng, self.store, self.clock)
        self.ctrl.sub_cache_dir = str(tmp_path / "cache")

    def video(self, name="lesson1.mkv", folder=None):
        d = folder or self.tmp
        d.mkdir(parents=True, exist_ok=True)
        p = d / name
        p.write_bytes(b"x" * 10)
        return p

    def put(self, name, data, folder=None):
        d = folder or self.tmp
        d.mkdir(parents=True, exist_ok=True)
        (d / name).write_bytes(data)
        return d / name

    def open(self, path, subs=(), sid=None):
        self.ctrl.open(str(path))
        self.eng.fake_loaded(3600.0, [], list(subs), None, sid)

    def osd(self):
        return [a[0] for a, k in self.eng.of("show_osd")]

    def added(self):
        return [os.path.basename(a[0]) for a, k in self.eng.of("add_external_sub")]


@pytest.fixture
def rig(qtbot, tmp_path):
    return Rig(tmp_path)


# ---------------- auto-select rule ----------------
def test_single_arabic_file_without_embedded_subs_is_selected_and_converted(rig):
    v = rig.video()
    rig.put("lesson1.ar.srt", AR)
    rig.put("lesson1.en.srt", EN)
    rig.open(v)
    (args, kw), = rig.eng.of("add_external_sub")
    assert args[0].startswith(str(rig.tmp / "cache")) and kw["lang"] == "ar"      # cp1256 -> UTF-8 copy in the cache
    assert AR_SENTENCE in open(args[0], encoding="utf-8").read()
    assert (rig.tmp / "lesson1.ar.srt").read_bytes() == AR                         # original untouched
    rows = rig.ctrl.sub_rows()
    assert [(r.kind, r.name, r.checked) for r in rows] == [("off", "", False), ("ext", "Arabic", True), ("ext", "English", False)]
    assert rig.ctrl.sub_status_text() == "Subtitles: Arabic — External"


def test_two_arabic_files_stay_off_with_hint(rig):
    v = rig.video()
    rig.put("lesson1.ar.srt", AR)
    rig.put("lesson1.ara.sdh.srt", AR)
    rig.put("lesson1.en.srt", EN)
    rig.open(v)
    assert rig.eng.of("add_external_sub") == []
    assert "Subtitle files found: Arabic, English · J to choose" in rig.osd()[-1]


def test_english_only_stays_off_with_hint(rig):
    v = rig.video()
    rig.put("lesson1.en.srt", EN)
    rig.open(v)
    assert rig.eng.of("add_external_sub") == []
    assert any("Subtitle files found: English" in t for t in rig.osd())


def test_embedded_default_wins_over_external(rig):
    v = rig.video()
    rig.put("lesson1.ar.srt", AR)
    rig.open(v, subs=(S1, S2), sid=1)
    assert rig.eng.of("add_external_sub") == [] and rig.ctrl._sid == 1
    assert not any("Subtitle files found" in t for t in rig.osd())
    assert [r.kind for r in rig.ctrl.sub_rows()] == ["off", "emb", "emb", "ext"]


def test_other_episode_never_offered(rig):
    v = rig.video("lesson1.mkv")
    rig.put("lesson10.ar.srt", AR)
    rig.put("lesson2.ar.srt", AR)
    rig.open(v)
    assert [r.kind for r in rig.ctrl.sub_rows()] == ["off"] and rig.eng.of("add_external_sub") == []


def test_off_choice_suppresses_auto_select_and_hint(rig):
    v = rig.video()
    rig.put("lesson1.ar.srt", AR)
    rig.open(v)
    rig.ctrl.select_sub(None)
    rig.eng.clear_calls()
    rig.open(v)
    assert rig.eng.of("add_external_sub") == [] and not any("Subtitle files" in t for t in rig.osd())


# ---------------- per-file memory ----------------
def test_external_choice_is_remembered_per_file_and_restored(rig):
    v = rig.video()
    en = rig.put("lesson1.en.srt", EN)
    rig.put("lesson1.fr.srt", EN)
    rig.open(v)
    assert rig.ctrl.select_external(str(en))
    assert rig.store.get_file_subs(rig.ctrl._key).choice_path == str(en)
    rig.eng.clear_calls()
    rig.open(v)                                                   # reopen: the English file comes back by itself
    assert rig.added() == ["lesson1.en.srt"] and rig.ctrl.external_selected == str(en)
    rig.ctrl.select_sub(None)                                     # Off / embedded clears the external choice
    assert rig.store.get_file_subs(rig.ctrl._key).choice_path is None


def test_selected_file_vanished_reports_and_falls_back(rig):
    v = rig.video()
    en = rig.put("lesson1.en.srt", EN)
    rig.open(v)
    rig.ctrl.select_external(str(en))
    en.unlink()
    rig.eng.clear_calls()
    rig.open(v)
    assert "Subtitle file not found: lesson1.en.srt" in rig.osd() and rig.eng.of("add_external_sub") == []
    assert rig.ctrl.sub_rows()[0].checked


def test_missing_added_file_shows_missing_row(rig):
    v = rig.video()
    far = rig.put("elsewhere.srt", EN, folder=rig.tmp / "usb")
    rig.open(v)
    assert rig.ctrl.add_subtitle_file(str(far))
    far.unlink()
    rig.open(v)
    row = [r for r in rig.ctrl.sub_rows() if r.kind == "ext"][0]
    assert row.missing and row.removable and not row.checked


def test_add_file_selects_reports_and_lists_it(rig):
    v = rig.video()
    f = rig.put("whatever name.srt", EN)
    rig.open(v)
    assert rig.ctrl.add_subtitle_file(str(f))
    assert rig.osd()[-1] == "Subtitles loaded: whatever name.srt"
    assert [r.path for r in rig.ctrl.sub_rows() if r.kind == "ext"] == [str(f)]
    assert rig.ctrl.external_selected == str(f)
    rig.open(v)                                                    # added files belong to the video and come back
    assert [r.path for r in rig.ctrl.sub_rows() if r.kind == "ext"] == [str(f)]


def test_drop_several_first_selected_others_listed(rig):
    v = rig.video()
    a, b = rig.put("a.srt", EN), rig.put("b.srt", EN)
    rig.open(v)
    assert rig.ctrl.add_subtitle_files([str(a), str(b)])
    assert rig.ctrl.external_selected == str(a)
    assert [r.path for r in rig.ctrl.sub_rows() if r.kind == "ext"] == [str(a), str(b)]


@pytest.mark.parametrize("data,msg", [(b"", "Subtitle file is empty: bad.srt"),
                                      (bytes(range(256)) * 4, "Not a subtitle file: bad.srt")])
def test_bad_files_are_refused_with_osd(rig, data, msg):
    v = rig.video()
    f = rig.put("bad.srt", data)
    rig.open(v)
    rig.eng.clear_calls()
    assert not rig.ctrl.add_subtitle_file(str(f))
    assert rig.osd() == [msg] and rig.eng.of("add_external_sub") == []
    assert [r.kind for r in rig.ctrl.sub_rows()] == ["off"]


def test_too_large_and_mpv_rejection_and_vanished(rig, monkeypatch):
    v = rig.video()
    f = rig.put("a.srt", EN)
    rig.open(v)
    monkeypatch.setattr(sf, "MAX_BYTES", 5)
    assert not rig.ctrl.add_subtitle_file(str(f))
    assert rig.osd()[-1] == "Subtitle file is too large: a.srt"
    monkeypatch.undo()
    rig.eng.reject_subs = True
    assert not rig.ctrl.add_subtitle_file(str(f))
    assert rig.osd()[-1] == "Can't read subtitle file: a.srt"
    rig.eng.reject_subs = False
    assert not rig.ctrl.add_subtitle_file(str(rig.tmp / "gone.srt"))
    assert rig.osd()[-1] == "Can't read subtitle file: gone.srt"


def test_long_names_are_shortened_in_the_middle(rig):
    v = rig.video()
    f = rig.put("x" * 30 + "." + "y" * 30 + ".srt", b"")
    rig.open(v)
    rig.ctrl.add_subtitle_file(str(f))
    assert "…" in rig.osd()[-1] and len(rig.osd()[-1]) < 70


def test_remove_hides_detected_and_forget_brings_it_back(rig):
    v = rig.video()
    ar = rig.put("lesson1.ar.srt", AR)
    rig.open(v)
    assert rig.ctrl.external_selected == str(ar)
    rig.ctrl.remove_external(str(ar))
    assert [r.kind for r in rig.ctrl.sub_rows()] == ["off"] and rig.ctrl.external_selected is None
    assert rig.eng.of("remove_sub")
    rig.open(v)                                                    # stays hidden, never auto-selected
    assert [r.kind for r in rig.ctrl.sub_rows()] == ["off"] and rig.ctrl.has_folder_settings   # Forget is enabled for it
    rig.ctrl.forget_folder_settings()
    assert [r.kind for r in rig.ctrl.sub_rows()] == ["off", "ext"] and not rig.ctrl.has_folder_settings
    assert rig.osd()[-1].startswith("Folder settings cleared")


def test_remove_added_file_forgets_it(rig):
    v = rig.video()
    f = rig.put("x.srt", EN)
    rig.open(v)
    rig.ctrl.add_subtitle_file(str(f))
    rig.ctrl.remove_external(str(f))
    rig.open(v)
    assert [r.kind for r in rig.ctrl.sub_rows()] == ["off"]


def test_j_cycles_embedded_then_external_then_off(rig):
    v = rig.video()
    en = rig.put("lesson1.en.srt", EN)
    fr = rig.put("lesson1.fr.srt", EN)
    rig.open(v, subs=(S1,), sid=1)
    seen = []
    for _ in range(4):
        rig.ctrl.cycle_sub()
        seen.append(rig.ctrl.sub_status_text())
    assert seen == ["Subtitles: English — External", "Subtitles: French — External", "Subtitles: Off",
                    "Subtitles: English — SDH"]
    assert rig.added() == ["lesson1.en.srt", "lesson1.fr.srt"]     # loaded lazily, once each


def test_set_encoding_rereads_and_is_remembered(rig):
    v = rig.video()
    ar = rig.put("lesson1.ar.srt", AR)
    rig.open(v)
    rig.eng.clear_calls()
    rig.ctrl.set_sub_encoding("cp1252")
    assert rig.eng.of("remove_sub") and rig.added() == [rig.added()[0]]
    assert rig.osd()[-1] == "Subtitle encoding: Western (Windows-1252)"
    assert rig.store.get_file_subs(rig.ctrl._key).choice_enc == "cp1252"
    rig.open(v)                                                    # the override comes back with the file
    assert rig.ctrl.sub_encoding == "cp1252"
    rig.ctrl.set_sub_encoding("auto")
    assert rig.ctrl.sub_encoding == "auto" and rig.store.get_file_subs(rig.ctrl._key).choice_enc is None


# ---------------- folder preference + playlists ----------------
def test_folder_language_preference_picks_each_lessons_own_sidecar(rig):
    d = rig.tmp / "course"
    v1, v2 = rig.video("lesson1.mkv", d), rig.video("lesson2.mkv", d)
    rig.put("lesson1.ar.srt", AR, d)
    rig.put("lesson1.en.srt", EN, d)
    rig.put("lesson2.ar.srt", AR, d)
    rig.put("lesson2.en.srt", EN, d)
    rig.open(v1)
    rig.ctrl.select_external(str(d / "lesson1.en.srt"))            # choose English once: the folder remembers "English"
    rig.eng.clear_calls()
    rig.open(v2)
    assert rig.added() == ["lesson2.en.srt"]


def test_embedded_language_match_beats_external(rig):
    d = rig.tmp / "course"
    v = rig.video("lesson1.mkv", d)
    rig.put("lesson1.ar.srt", AR, d)
    rig.store.put_folder_settings(FolderSettings(os.path.normpath(str(d)), sub=pb.TrackPref("ara")))
    rig.open(v, subs=(S1, S2), sid=1)                              # S2 is embedded Arabic
    assert rig.eng.of("add_external_sub") == [] and rig.ctrl._sid == 2


def test_folder_off_preference_suppresses_everything(rig):
    d = rig.tmp / "course"
    v = rig.video("lesson1.mkv", d)
    rig.put("lesson1.ar.srt", AR, d)
    rig.store.put_folder_settings(FolderSettings(os.path.normpath(str(d)), sub=pb.TrackPref(off=True)))
    rig.open(v)
    assert rig.eng.of("add_external_sub") == [] and rig.ctrl._sid is None and not any("found" in t for t in rig.osd())


def test_playlist_autoadvance_each_file_picks_its_own_sidecar(rig):
    d = rig.tmp / "pl"
    rig.video("a.mkv", d)
    rig.video("b.mkv", d)
    rig.put("a.ar.srt", AR, d)
    rig.put("b.ar.srt", AR, d)
    rig.ctrl.open_folder(str(d))
    rig.eng.fake_loaded(100.0, [], [], None, None)
    rig.ctrl.toggle_pause()                                        # let the controller treat it as playing
    rig.eng.clear_calls()
    rig.eng.fake_eof()
    rig.eng.fake_loaded(100.0, [], [], None, None)
    assert rig.ctrl.current_path.endswith("b.mkv") and len(rig.added()) == 1
    assert rig.ctrl.external_selected.endswith("b.ar.srt")


# ---------------- delay / size ----------------
def test_adjust_applies_at_once_and_persists_debounced(rig, qtbot):
    v = rig.video()
    rig.open(v)
    rig.eng.clear_calls()
    for _ in range(3):
        rig.ctrl.adjust_sub_delay(1)
    rig.ctrl.adjust_sub_scale(1)
    assert [a[0] for a, k in rig.eng.of("set_sub_delay")] == [100, 200, 300]
    assert [a[0] for a, k in rig.eng.of("set_sub_scale")] == [110]
    assert rig.osd()[-2:] == ["Subtitle delay +0.3 s", "Subtitle size 110 %"]
    assert rig.store.get_file_subs(rig.ctrl._key).delay_ms is None             # not written yet (debounce)
    qtbot.wait(pb.ADJUST_SAVE_MS + 300)
    assert rig.store.get_file_subs(rig.ctrl._key).delay_ms == 300
    fs = rig.store.get_folder_settings(os.path.normpath(str(rig.tmp)))
    assert (fs.sub_delay_ms, fs.sub_scale) == (300, 110)


def test_limits_osd_and_no_osd_flag(rig):
    v = rig.video()
    rig.open(v)
    for _ in range(25):
        rig.ctrl.adjust_sub_scale(1)
    assert rig.osd()[-1] == "Subtitle size 300 % · max" and rig.ctrl.sub_scale == 300
    for _ in range(30):
        rig.ctrl.adjust_sub_scale(-1)
    assert rig.osd()[-1] == "Subtitle size 50 % · min"
    n = len(rig.osd())
    rig.ctrl.adjust_sub_delay(-1, True, osd=False)
    assert len(rig.osd()) == n and rig.ctrl.sub_delay_ms == -1000


def test_values_are_written_on_every_open_and_never_leak(rig):
    a_dir, b_dir = rig.tmp / "a", rig.tmp / "b"
    a1, a2 = rig.video("1.mkv", a_dir), rig.video("2.mkv", a_dir)
    b1 = rig.video("1.mkv", b_dir)
    rig.open(a1)
    rig.ctrl.adjust_sub_delay(1, True)
    rig.ctrl.adjust_sub_scale(1)
    rig.eng.clear_calls()
    rig.open(a2)                                                   # same folder: carried by the FOLDER value
    assert rig.eng.of("set_sub_delay")[0][0] == (1000,) and rig.eng.of("set_sub_scale")[0][0] == (110,)
    assert rig.osd()[-1] == "Subtitles · +1.0 s · 110 %"
    rig.eng.clear_calls()
    rig.open(b1)                                                   # another folder: back to 0 / 100, explicitly
    assert rig.eng.of("set_sub_delay")[0][0] == (0,) and rig.eng.of("set_sub_scale")[0][0] == (100,)


def test_own_file_delay_wins_over_folder(rig):
    d = rig.tmp / "c"
    v1, v2 = rig.video("1.mkv", d), rig.video("2.mkv", d)
    rig.open(v1)
    rig.ctrl.adjust_sub_delay(1, True)                             # folder +1.0 and v1 +1.0
    rig.open(v2)
    rig.ctrl.adjust_sub_delay(-1)                                  # v2 +0.9 (own); folder now +0.9
    rig.open(v1)
    assert rig.ctrl.sub_delay_ms == 1000                           # v1 keeps its own
    rig.open(v2)
    assert rig.ctrl.sub_delay_ms == 900


def test_reset_clears_saved_values_at_file_and_folder_level(rig):
    v = rig.video()
    rig.open(v)
    rig.ctrl.adjust_sub_delay(1)
    rig.ctrl.adjust_sub_scale(1)
    rig.ctrl.flush_sub_adjust()
    assert rig.store.get_folder_settings(os.path.normpath(str(rig.tmp))) is not None
    rig.ctrl.reset_sub_adjust()
    assert rig.osd()[-1] == "Subtitle delay and size reset"
    assert (rig.ctrl.sub_delay_ms, rig.ctrl.sub_scale) == (0, 100)
    rig.ctrl.flush_sub_adjust()
    assert rig.store.get_file_subs(rig.ctrl._key).delay_ms is None
    assert rig.store.get_folder_settings(os.path.normpath(str(rig.tmp))) is None


def test_forget_clears_delay_size_and_hidden_list(rig):
    v = rig.video()
    ar = rig.put("lesson1.ar.srt", AR)
    rig.open(v)
    rig.ctrl.remove_external(str(ar))
    rig.ctrl.adjust_sub_delay(1)
    rig.ctrl.adjust_sub_scale(1)
    rig.ctrl.flush_sub_adjust()
    assert rig.ctrl.has_folder_settings
    rig.ctrl.forget_folder_settings()
    folder = os.path.normpath(str(rig.tmp))
    assert rig.store.get_folder_settings(folder) is None
    got = rig.store.get_file_subs(rig.ctrl._key)
    assert got.delay_ms is None and got.hidden == ()
    assert [r.kind for r in rig.ctrl.sub_rows()] == ["off", "ext"]                 # the hidden row is back
    rig.open(v)
    assert (rig.ctrl.sub_delay_ms, rig.ctrl.sub_scale) == (0, 100)
    assert not rig.ctrl.has_folder_settings


def test_keys_do_nothing_without_a_file(rig):
    rig.ctrl.adjust_sub_delay(1)
    rig.ctrl.reset_sub_adjust()
    assert rig.eng.of("set_sub_delay") == [] or rig.eng.of("set_sub_delay")[-1][0] == (0,)
    assert rig.osd() == []
