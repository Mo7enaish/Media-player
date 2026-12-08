"""External subtitles against the REAL libmpv (skipped when the DLL or test_media/subs is missing).

The text mpv actually loads is read back from the `sub-text` property at a seek position (cue 1 = 1-4 s, cue 2 = 5-8 s).
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from tests.arabic import AR_SENTENCE, AR_SENTENCE2

ROOT = Path(__file__).resolve().parent.parent
SUBS = ROOT / "test_media" / "subs"
if not (ROOT / "vendor" / "libmpv-2.dll").exists():
    pytest.skip("vendor/libmpv-2.dll missing", allow_module_level=True)
if not (SUBS / "enc.mp4").exists():
    pytest.skip("test_media/subs missing (run scripts/make_test_media.py)", allow_module_level=True)

from hplayer.controller.playback import PlaybackController  # noqa: E402
from hplayer.core.store import Store  # noqa: E402
from hplayer.engine.player import PlayerEngine  # noqa: E402
from tests.fakes import FakeClock  # noqa: E402


def wait_until(cond, timeout=10.0, step=0.03):
    end = time.time() + timeout
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(step)
    return cond()


class Rig:
    def __init__(self, qtbot, tmp_path):
        self.qtbot = qtbot
        self.eng = PlayerEngine(dict(vo="null", ao="null"))
        self.store = Store(":memory:")
        self.ctrl = PlaybackController(self.eng, self.store, FakeClock(1000.0))
        self.ctrl.sub_cache_dir = str(tmp_path / "cache")
        self.m = self.eng.mpv
        self._restarts = 0

        @self.m.event_callback("playback-restart")
        def _restart(_ev):
            self._restarts += 1

    def open(self, path):
        self.ctrl.open(str(path))
        self.qtbot.waitUntil(lambda: self.ctrl._loaded_once, timeout=15000)
        self.eng.pause()
        self.qtbot.wait(100)

    def text_at(self, t, want=None, timeout=5.0):
        """sub-text at playback position t.

        `seek` is asynchronous: until mpv posts `playback-restart` the property still shows the cue of the OLD position
        (or is empty mid-seek), which used to satisfy `want` by accident and then be re-read as '' (the old flakiness).
        So: wait for the seek to finish first, then for the text, and return the value that was observed.
        """
        before = self._restarts
        self.m.command("seek", t, "absolute")
        wait_until(lambda: self._restarts > before, timeout)
        if want is None:
            time.sleep(0.3)                                  # nothing to wait for: let the renderer settle, then read once
            return self.m.sub_text or ""
        got = []
        wait_until(lambda: got.append(self.m.sub_text or "") or got[-1] == want, timeout)
        return got[-1]

    def close(self):
        self.eng.shutdown()


@pytest.fixture
def rig(qtbot, tmp_path):
    r = Rig(qtbot, tmp_path)
    yield r
    r.close()


@pytest.mark.parametrize("name", ["sample_utf8", "sample_utf8bom", "sample_utf16le", "sample_utf16be",
                                  "sample_cp1256"])
def test_every_arabic_encoding_loads_the_same_text(rig, name):
    rig.open(SUBS / "enc.mp4")
    assert rig.ctrl.add_subtitle_file(str(SUBS / "enc" / f"{name}.srt"))
    assert rig.text_at(2.0, AR_SENTENCE) == AR_SENTENCE
    assert rig.text_at(6.0, AR_SENTENCE2) == AR_SENTENCE2


def test_iso8859_6_needs_the_picker(rig):
    """ISO-8859-6 shares its byte range with Windows-1256, so Auto reads it as cp1256 (wrong letters). The picker fixes it."""
    rig.open(SUBS / "enc.mp4")
    assert rig.ctrl.add_subtitle_file(str(SUBS / "enc" / "sample_iso8859_6.srt"))
    assert rig.text_at(2.0) != AR_SENTENCE
    rig.ctrl.set_sub_encoding("iso-8859-6")
    assert rig.text_at(2.0, AR_SENTENCE) == AR_SENTENCE


def test_mixed_english_arabic_cp1256(rig):
    rig.open(SUBS / "enc.mp4")
    assert rig.ctrl.add_subtitle_file(str(SUBS / "enc" / "sample_mixed_cp1256.srt"))
    want = "Hello " + AR_SENTENCE + " world"
    assert rig.text_at(2.0, want) == want


def test_latin1_english_file_is_not_read_as_arabic(rig):
    rig.open(SUBS / "enc.mp4")
    assert rig.ctrl.add_subtitle_file(str(SUBS / "enc" / "sample_cp1252_en.srt"))
    assert rig.text_at(2.0, "café naïve") == "café naïve"


def test_unusable_files_are_refused_with_osd(rig):
    rig.open(SUBS / "enc.mp4")
    osd = []
    rig.eng.show_osd = lambda text, ms=1500: osd.append(text)
    assert not rig.ctrl.add_subtitle_file(str(SUBS / "enc" / "sample_empty.srt"))
    assert not rig.ctrl.add_subtitle_file(str(SUBS / "enc" / "sample_notsub.srt"))
    assert not rig.ctrl.add_subtitle_file(str(SUBS / "enc" / "gone.srt"))
    assert osd == ["Subtitle file is empty: sample_empty.srt", "Not a subtitle file: sample_notsub.srt",
                   "Can't read subtitle file: gone.srt"]


def test_encoding_picker_rereads_the_file(rig):
    rig.open(SUBS / "enc.mp4")
    path = str(SUBS / "enc" / "sample_cp1256.srt")
    assert rig.ctrl.add_subtitle_file(path)
    assert rig.text_at(2.0, AR_SENTENCE) == AR_SENTENCE
    rig.ctrl.set_sub_encoding("cp1252")                        # wrong on purpose: Latin mojibake
    assert rig.text_at(2.0) != AR_SENTENCE
    rig.ctrl.set_sub_encoding("auto")
    assert rig.text_at(2.0, AR_SENTENCE) == AR_SENTENCE
    assert rig.ctrl.sub_encoding == "auto"


def test_sidecar_cp1256_is_auto_selected_and_delay_shifts_the_cue(rig):
    rig.open(SUBS / "sidecar.mp4")
    rows = rig.ctrl.sub_rows()
    assert [r.kind for r in rows] == ["off", "ext"] and rows[1].name == "Arabic" and rows[1].checked
    assert rig.text_at(2.0, AR_SENTENCE) == AR_SENTENCE                     # the Arabic file really is the shown one
    assert rig.text_at(1.2, AR_SENTENCE) == AR_SENTENCE                     # cue 1 starts at 1.0 s
    assert rig.text_at(4.2) == ""                                           # ... and ends at 4.0 s
    rig.ctrl.adjust_sub_delay(1)                                            # +0.1 s
    for _ in range(4):
        rig.ctrl.adjust_sub_delay(1)                                        # +0.5 s in total
    assert rig.ctrl.sub_delay_ms == 500 and abs(rig.m.sub_delay - 0.5) < 1e-9
    assert rig.text_at(1.2) == ""                                           # cue now starts at 1.5 s
    assert rig.text_at(1.7, AR_SENTENCE) == AR_SENTENCE
    assert rig.text_at(4.2, AR_SENTENCE) == AR_SENTENCE                     # ... and ends at 4.5 s
    rig.ctrl.reset_sub_adjust()
    assert rig.m.sub_delay == 0 and rig.m.sub_scale == 1.0


def test_pack_with_two_files_stays_off_and_cycles(rig):
    rig.open(SUBS / "pack.mp4")                                             # pack.ar.srt + pack.en.srt: Arabic is exactly one
    assert rig.ctrl.sub_rows()[1].checked and rig.ctrl.sub_status_text() == "Subtitles: Arabic — External"
    rig.ctrl.cycle_sub()                                                    # next: English (loaded on demand)
    assert rig.text_at(2.0, "Hello world") == "Hello world"
    rig.ctrl.cycle_sub()                                                    # then Off
    assert rig.ctrl.sub_status_text() == "Subtitles: Off"


def bright_pixels(m) -> int:
    img = m.command("screenshot-raw", "subtitles")
    data, stride = bytes(img["data"]), img["stride"]
    n = 0
    for y in range(img["h"]):
        row = data[y * stride:(y + 1) * stride]
        for x in range(0, img["w"], 2):
            if row[x * 4] > 240 and row[x * 4 + 1] > 240 and row[x * 4 + 2] > 240:
                n += 1
    return n


@pytest.mark.parametrize("name", ["sample.ass", "sample_utf8.srt"])
def test_size_grows_text_for_ass_and_srt(rig, name):
    """sub-scale + sub-ass-override=scale really enlarges the text of an ASS file that sets its own size."""
    rig.open(SUBS / "enc.mp4")
    assert rig.m.sub_ass_override == "scale"
    assert rig.ctrl.add_subtitle_file(str(SUBS / "enc" / name))
    rig.m.command("seek", 2.0, "absolute")
    time.sleep(0.8)
    rig.m.sub_visibility = False
    time.sleep(0.4)
    base = bright_pixels(rig.m)
    rig.m.sub_visibility = True
    time.sleep(0.4)
    one = bright_pixels(rig.m) - base
    for _ in range(10):
        rig.ctrl.adjust_sub_scale(1)                                         # 100 % -> 200 %
    assert rig.ctrl.sub_scale == 200 and rig.m.sub_scale == 2.0
    time.sleep(0.5)
    two = bright_pixels(rig.m) - base
    assert one > 0 and two > 1.8 * one, (one, two)


RU_SENTENCE = "Привет, мир! Это проверка перевода"


def test_cyrillic_cp1251_is_offered_and_reads_correctly(rig, tmp_path):
    """The picker lists Cyrillic (Windows-1251) (user request 2026-12-08); Auto order is unchanged (cp1251 is not auto-detected)."""
    from hplayer.core import sub_files as sf
    from tests.arabic import srt
    assert ("cp1251", "Cyrillic (Windows-1251)") in sf.ENCODINGS
    path = tmp_path / "ru.srt"
    path.write_bytes(srt(RU_SENTENCE).encode("cp1251"))
    rig.open(SUBS / "enc.mp4")
    assert rig.ctrl.add_subtitle_file(str(path))
    assert rig.text_at(2.0) != RU_SENTENCE                                   # Auto: not Cyrillic
    rig.ctrl.set_sub_encoding("cp1251")
    assert rig.text_at(2.0, RU_SENTENCE) == RU_SENTENCE
    assert rig.ctrl.sub_encoding == "cp1251"
