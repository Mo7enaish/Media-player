from hplayer.core import tracks
from hplayer.core.tracks import audio_label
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


def test_unknown_channel_layout_shows_the_channel_count():
    """QA #12: mpv names a layout it does not know 'unknown1' / 'unknown2' (the count is in the name)."""
    from hplayer.engine.player import _tracks
    tl = [{"type": "audio", "id": 2, "lang": "eng", "codec": "aac", "demux-channels": "unknown1", "demux-channel-count": 1},
          {"type": "audio", "id": 3, "codec": "aac", "demux-channels": "unknown2"},
          {"type": "audio", "id": 4, "codec": "ac3", "demux-channels": "5.1(side)", "demux-channel-count": 6},
          {"type": "audio", "id": 5, "codec": "aac", "demux-channels": "stereo", "demux-channel-count": 2}]
    labels = [audio_label(t) for t in _tracks(tl, "audio")]
    assert labels == ["English — AAC 1ch", "AAC 2ch", "AC3 5.1(side)", "AAC stereo"]
    assert audio_label(Track(1, codec="aac", channels="unknown6")) == "AAC 6ch"


def test_real_multi_mkv_english_track_label():
    from pathlib import Path
    import pytest
    root = Path(__file__).resolve().parent.parent
    if not (root / "vendor" / "libmpv-2.dll").exists() or not (root / "test_media" / "multi.mkv").exists():
        pytest.skip("libmpv / test media missing")
    import time
    from hplayer.engine.player import _tracks, mpv
    m = mpv.MPV(vo="null", ao="null", pause="yes")
    try:
        m.loadfile(str(root / "test_media" / "multi.mkv"))
        end = time.time() + 10
        while time.time() < end and not any(t.get("type") == "audio" for t in (m.track_list or [])):
            time.sleep(0.05)
        labels = [audio_label(t) for t in _tracks(m.track_list, "audio")]
    finally:
        m.terminate()
    assert all("unknown" not in l for l in labels), labels
