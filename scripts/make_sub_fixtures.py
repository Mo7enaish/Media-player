"""External-subtitle fixtures (test_media/subs/): tiny clips plus the same Arabic sentences in every encoding.
Called from make_test_media.py. Arabic text comes from tests/arabic.py (unicode escapes only).

Cue 1 is shown 1.0-4.0 s, cue 2 5.0-8.0 s.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tests.arabic import AR_SENTENCE, AR_SENTENCE2, srt  # noqa: E402

ASS_HEAD = (
    "[Script Info]\nScriptType: v4.00+\nPlayResX: 640\nPlayResY: 360\n\n[V4+ Styles]\n"
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
    "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
    "MarginL, MarginR, MarginV, Encoding\n"
    "Style: Default,Arial,24,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,1,2,10,10,20,1\n\n"
    "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")


def _put(root: Path, dst: Path, data: bytes) -> None:
    if dst.exists():
        print(f"skip   {dst.relative_to(root)}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)
    print(f"made   {dst.relative_to(root)}")


def make_sub_fixtures(make, out: Path, h264: list[str]) -> None:
    """`make` = make_test_media.make (clip generator); `out` = test_media/."""
    subs = out / "subs"
    subs.mkdir(parents=True, exist_ok=True)
    ar = srt(AR_SENTENCE, AR_SENTENCE2)
    en = srt("Hello world", "Second line")
    mixed = srt("Hello " + AR_SENTENCE + " world", "Chapter 1: " + AR_SENTENCE2)
    for clip in ("sidecar", "pack", "enc"):
        make(subs / f"{clip}.mp4", "640x360", 8, h264)
    put = lambda dst, data: _put(out.parent, dst, data)  # noqa: E731
    put(subs / "sidecar.ar.srt", ar.encode("cp1256"))                    # the usual download: Windows-1256, no BOM
    put(subs / "pack.ar.srt", ar.encode("cp1256"))
    put(subs / "pack.en.srt", en.encode("utf-8"))
    d = subs / "enc"
    put(d / "sample_utf8.srt", ar.encode("utf-8"))
    put(d / "sample_utf8bom.srt", b"\xef\xbb\xbf" + ar.encode("utf-8"))
    put(d / "sample_utf16le.srt", b"\xff\xfe" + ar.encode("utf-16-le"))
    put(d / "sample_utf16be.srt", b"\xfe\xff" + ar.encode("utf-16-be"))
    put(d / "sample_cp1256.srt", ar.encode("cp1256"))
    put(d / "sample_iso8859_6.srt", ar.encode("iso-8859-6"))
    put(d / "sample_cp1252_en.srt", srt("café naïve", "façade résumé").encode("cp1252"))
    put(d / "sample_mixed_cp1256.srt", mixed.encode("cp1256"))
    put(d / "sample_empty.srt", b"")
    put(d / "sample_notsub.srt", bytes(range(256)) * 8)
    put(d / "sample.ass", (ASS_HEAD + f"Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,{AR_SENTENCE}\n"
                           f"Dialogue: 0,0:00:05.00,0:00:08.00,Default,,0,0,0,,{AR_SENTENCE2}\n").encode("utf-8"))
