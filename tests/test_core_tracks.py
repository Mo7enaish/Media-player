from hplayer.core import tracks
from hplayer.core.types import Track


def test_language_names():
    assert tracks.language_name("ara") == "Arabic"
    assert tracks.language_name("ENG") == "English"
    assert tracks.language_name("fr") == "French"
    assert tracks.language_name("und") is None
    assert tracks.language_name(None) is None
    assert tracks.language_name("zzz") == "zzz"


def test_audio_label():
    t = Track(1, lang="ara", codec="ac3", channels="5.1")
    assert tracks.audio_label(t) == "Arabic \u2014 AC3 5.1"
    assert tracks.audio_label(Track(2, lang="eng", codec="aac")) == "English \u2014 AAC"
    assert tracks.audio_label(Track(3)) == "Track 3"


def test_sub_label_and_parts():
    assert tracks.sub_label(Track(1, lang="eng", title="SDH")) == "English \u2014 SDH"
    assert tracks.sub_label(Track(2, lang="ara")) == "Arabic"
    assert tracks.sub_parts(Track(1, lang="eng", title="SDH")) == ("English", "SDH")
    assert tracks.sub_label(Track(4)) == "Track 4"
    assert tracks.sub_label(Track(5, title="Commentary")) == "Commentary"


def test_cycle_audio_wraps():
    a = [Track(1), Track(2)]
    assert tracks.cycle_audio(a, 1) == 2
    assert tracks.cycle_audio(a, 2) == 1
    assert tracks.cycle_audio(a, None) == 1
    assert tracks.cycle_audio([], None) is None


def test_cycle_sub_includes_off():
    s = [Track(1), Track(2)]
    assert tracks.cycle_sub(s, None) == 1
    assert tracks.cycle_sub(s, 1) == 2
    assert tracks.cycle_sub(s, 2) is None  # Off
    assert tracks.cycle_sub([], None) is None
