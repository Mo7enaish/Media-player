"""Generate test_media/ with ffmpeg (must be on PATH). Skips existing files.

Run:  .venv/Scripts/python scripts/make_test_media.py
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "test_media"

sys.path.insert(0, str(ROOT))   # Arabic names come from tests/arabic.py (built from \u escapes)
from tests.arabic import AR_DIR, AR_FILE, AR_TEXT  # noqa: E402
from tests.arabic import AR_TITLE_TAG  # noqa: E402
from tests.arabic import AR_SENTENCE, AR_SENTENCE2, srt  # noqa: E402


FONT = Path("C:/Windows/Fonts/arial.ttf")
# Frame-number overlay (needs an explicit fontfile: ffmpeg has no fontconfig on Windows).
VF = ("drawtext=fontfile='C\\:/Windows/Fonts/arial.ttf':text='%{frame_num}':start_number=0:"
      "x=(w-tw)/2:y=h-th-20:fontsize=h/12:fontcolor=white:box=1:boxcolor=black@0.6"
      if FONT.exists() else "null")


def run(args: list[str]) -> None:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"] + args
    subprocess.run(cmd, check=True)


def make(dst: Path, size: str, dur: float, vcodec: list[str], *, audio: bool = True,
         extra_in: list[str] | None = None, maps: list[str] | None = None,
         extra_out: list[str] | None = None, fps: int = 25) -> None:
    if dst.exists():
        print(f"skip   {dst.relative_to(ROOT)}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    vf = VF
    a = ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate={fps}:duration={dur}"]
    if audio:
        a += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}"]
    a += extra_in or []
    a += ["-vf", vf] + vcodec
    if audio:
        a += ["-c:a", "aac", "-b:a", "128k"] if dst.suffix == ".mp4" else ["-c:a", "ac3"]
    a += maps or []
    a += extra_out or []
    run(a + [str(dst)])
    print(f"made   {dst.relative_to(ROOT)}")


H264 = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-g", "48"]
H265_8 = ["-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-profile:v", "main",
          "-x265-params", "log-level=error"]
H265_10 = ["-c:v", "libx265", "-preset", "ultrafast", "-pix_fmt", "yuv420p10le", "-profile:v", "main10",
           "-x265-params", "log-level=error"]


def make_multi(dst: Path, tmp: Path) -> None:
    if dst.exists():
        print(f"skip   {dst.relative_to(ROOT)}")
        return
    ara = tmp / "ara.srt"
    eng = tmp / "eng.srt"
    sdh = tmp / "sdh.ass"
    ara.write_text(f"1\n00:00:01,000 --> 00:00:08,000\n{AR_TEXT}\n\n2\n00:00:09,000 --> 00:00:15,000\n"
                   f"{AR_TEXT} 2\n", encoding="utf-8")
    eng.write_text("1\n00:00:01,000 --> 00:00:08,000\nHello world\n\n2\n00:00:09,000 --> 00:00:15,000\n"
                   "Second line\n", encoding="utf-8")
    sdh.write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 640\nPlayResY: 360\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        "Style: Default,Arial,24,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,2,1,2,10,10,20,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        "Dialogue: 0,0:00:01.00,0:00:08.00,Default,,0,0,0,,[music] Hello world\n", encoding="utf-8")
    dur = 20
    args = [
        "-f", "lavfi", "-i", f"testsrc2=size=640x360:rate=25:duration={dur}",
        "-f", "lavfi", "-i", f"sine=frequency=440:duration={dur}",
        "-f", "lavfi", "-i", f"sine=frequency=880:duration={dur}",
        "-i", str(ara), "-i", str(eng), "-i", str(sdh),
        "-map", "0:v", "-map", "1:a", "-map", "2:a", "-map", "3", "-map", "4", "-map", "5",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-c:s:0", "srt", "-c:s:1", "srt", "-c:s:2", "ass",
        "-metadata:s:a:0", "language=ara", "-metadata:s:a:0", "title=Arabic",
        "-metadata:s:a:1", "language=eng", "-metadata:s:a:1", "title=English",
        "-metadata:s:s:0", "language=ara", "-metadata:s:s:0", "title=Arabic",
        "-metadata:s:s:1", "language=eng", "-metadata:s:s:1", "title=English",
        "-metadata:s:s:2", "language=eng", "-metadata:s:s:2", "title=SDH",
        "-disposition:a:0", "default", "-disposition:s:0", "default",
        str(dst),
    ]
    run(args)
    print(f"made   {dst.relative_to(ROOT)}")


# ---- audio-only fixtures (test_media/audio/): tags + cover art variants for Audio mode ----
AUDIO = OUT / "audio"
SINE_STEP = "sine=frequency=440:duration=10"          # + volume step: quiet first half, loud second half
STEP_AF = "volume='if(lt(t,5),0.2,0.8)':eval=frame"


def _tags(**kv: str) -> list[str]:
    out: list[str] = []
    for k, v in kv.items():
        out += ["-metadata", f"{k}={v}"]
    return out


def make_audio(dst: Path, codec: list[str], tags: list[str], cover: Path | None = None,
               extra_out: list[str] | None = None) -> None:
    if dst.exists():
        print(f"skip   {dst.relative_to(ROOT)}")
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    a = ["-f", "lavfi", "-i", SINE_STEP]
    if cover is not None:
        a += ["-i", str(cover)]
    a += ["-af", STEP_AF, "-map", "0:a"]
    if cover is not None:
        a += ["-map", "1:v"]
    a += codec
    if cover is not None and dst.suffix != ".mkv":
        a += ["-c:v", "copy", "-disposition:v", "attached_pic"]
    a += tags + (extra_out or [])
    run(a + [str(dst)])
    print(f"made   {dst.relative_to(ROOT)}")


def make_audio_fixtures() -> None:
    AUDIO.mkdir(parents=True, exist_ok=True)
    cover = AUDIO / "cover.png"
    if not cover.exists():
        run(["-f", "lavfi", "-i", "testsrc2=size=320x320:rate=1:duration=1", "-frames:v", "1", str(cover)])
        print("made   test_media/audio/cover.png")
    t = _tags(title="Test Tone", artist="The Sines", album="Waves")
    make_audio(AUDIO / "nocover.mp3", ["-c:a", "libmp3lame", "-b:a", "128k"], t)
    make_audio(AUDIO / "tone.flac", ["-c:a", "flac"], _tags(TITLE="Flac Tone", ARTIST="Flac Artist", ALBUM="Flac Album"))
    make_audio(AUDIO / "cover.m4a", ["-c:a", "aac", "-b:a", "128k"], _tags(title="M4A Tone", artist="M4A Artist",
                                                                         album="M4A Album"), cover)
    make_audio(AUDIO / "cover.mp3", ["-c:a", "libmp3lame", "-b:a", "128k", "-id3v2_version", "3"], t, cover)
    make_audio(AUDIO / "arabic_tags.mp3", ["-c:a", "libmp3lame", "-b:a", "128k"],
               _tags(title=AR_TITLE_TAG, artist=AR_TEXT, album="Waves"))
    # mkv: audio + a cover as an ATTACHMENT (not a video stream)
    make_audio(AUDIO / "cover_attach.mkv", ["-c:a", "libopus", "-b:a", "96k"], t, None,
               ["-attach", str(cover), "-metadata:s:t", "mimetype=image/png", "-metadata:s:t", "filename=cover.png"])
    # audio + cover as a video stream in mkv (no attached_pic disposition: the stream is a single image)
    # a real video + audio file for the "normal" case is test_media/h264.mp4; no-audio is noaudio_nosubs.mp4
    # Arabic path (a file inside an Arabic folder) for Unicode-path decoding
    ar = AUDIO / AR_DIR / "\u0635\u0648\u062a.mp3"
    if ar.exists():
        print("skip   Arabic audio path")
    else:
        ar.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(AUDIO / "nocover.mp3", ar)
        print("made   Arabic audio path")


def main() -> int:
    if shutil.which("ffmpeg") is None:
        print("ffmpeg not found on PATH", file=sys.stderr)
        return 1
    OUT.mkdir(exist_ok=True)
    make(OUT / "h264.mp4", "1920x1080", 10, H264)
    make(OUT / "hevc8.mkv", "1920x1080", 10, H265_8)
    make(OUT / "hevc10.mkv", "1920x1080", 10, H265_10)
    make(OUT / "hevc4k10_longgop.mkv", "3840x2160", 15,
         H265_10[:-1] + ["log-level=error:keyint=250:min-keyint=250"])
    with tempfile.TemporaryDirectory() as t:
        make_multi(OUT / "multi.mkv", Path(t))
    make(OUT / "short20s.mp4", "640x360", 20, H264)
    make(OUT / "noaudio_nosubs.mp4", "640x360", 10, H264, audio=False)

    corrupt = OUT / "corrupt.mkv"
    if corrupt.exists():
        print("skip   test_media/corrupt.mkv")
    else:
        import random
        corrupt.write_bytes(random.Random(7).randbytes(64 * 1024))
        print("made   test_media/corrupt.mkv")
    notvideo = OUT / "notvideo.mkv"
    if notvideo.exists():
        print("skip   test_media/notvideo.mkv")
    else:
        notvideo.write_text("This is a text file, not a video.\n", encoding="utf-8")
        print("made   test_media/notvideo.mkv")

    ar = OUT / AR_DIR / AR_FILE
    if ar.exists():
        print("skip   Arabic-path copy")
    else:
        ar.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(OUT / "multi.mkv", ar)
        print("made   Arabic-path copy")
    make_audio_fixtures()
    from scripts.make_sub_fixtures import make_sub_fixtures
    make_sub_fixtures(make, OUT, H264)
    return 0


if __name__ == "__main__":
    sys.exit(main())
