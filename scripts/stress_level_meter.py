"""Audio mode level meter: CPU while playing an mp3, then a crash hunt (rapid open / seek / stop / speed / pause /
file changes with the filter active) with the REAL window and engine.

Run: .venv\\Scripts\\python scripts\\stress_level_meter.py [--secs 300] [--cpu-secs 20]
"""
from __future__ import annotations

import os
import random
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
os.environ["HPLAYER_WAVEFORMS"] = "on"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
MEDIA = ROOT / "test_media"

import main as app_main  # noqa: E402

from hplayer.ui import motion  # noqa: E402


def arg(name, default):
    return float(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


def pump(app, secs):
    end = time.perf_counter() + secs
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.004)


def cpu_percent(app, secs):
    c0, w0 = time.process_time(), time.perf_counter()
    pump(app, secs)
    return 100.0 * (time.process_time() - c0) / (time.perf_counter() - w0)


def main() -> None:
    app = app_main.make_app()
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"),
                                           waveforms_dir_override=Path(tmp) / "wf")
    win.resize(1280, 800)
    win.show()
    pump(app, 0.6)
    motion.driver().forced = True
    got = []
    eng.level.connect(got.append)
    ctrl.open(str(MEDIA / "audio" / "nocover.mp3"))
    pump(app, 2.0)
    ctrl.toggle_pause() if ctrl._state.name != "PLAYING" else None
    pump(app, 1.5)
    secs = arg("--cpu-secs", 20)
    spent = [0.0, 0]
    orig = eng._meter_poll

    def timed():
        t = time.perf_counter()
        orig()
        spent[0] += time.perf_counter() - t
        spent[1] += 1
    eng._meter_timer.timeout.disconnect(orig)
    eng._meter_timer.timeout.connect(timed)
    win.stage.wave.set_peaks(win.stage.wave._peaks or [0.5] * 2000)
    print("meter running:", win._meter_running, "levels so far:", len(got))
    with_meter = cpu_percent(app, secs)
    print(f"  Python side of the meter: {spent[1]} polls, {1000 * spent[0] / max(1, spent[1]):.3f} ms per poll = "
          f"{100 * spent[0] / secs:.2f} % of a core")
    print(f"playing nocover.mp3 WITH meter+pulse: process CPU {with_meter:.1f} % of one core; "
          f"{(len(got)) / secs:.1f} readings/s")
    eng.stop_level_meter()
    win.stage.wave._ticker.stop()
    no_meter = cpu_percent(app, secs)
    print(f"meter + pulse OFF (stage idle):       process CPU {no_meter:.1f} % ; delta {with_meter - no_meter:+.1f} %")
    win._sync_meter()
    # ---- crash hunt
    files = [MEDIA / "audio" / n for n in ("nocover.mp3", "cover.mp3", "cover.m4a", "tone.flac", "arabic_tags.mp3",
                                            "cover_attach.mkv")]
    files += [MEDIA / "h264.mp4", MEDIA / "hevc8.mkv", MEDIA / "short20s.mp4", MEDIA / "corrupt.mkv"]
    rnd = random.Random(7)
    end = time.time() + arg("--secs", 300)
    ops = 0
    while time.time() < end:
        op = rnd.choice(["open", "open", "open", "seek", "seek", "stop", "pause", "speed", "meter", "wait", "wait", "fs"])
        try:
            if op == "open":
                ctrl.open(str(rnd.choice(files)))
            elif op == "seek":
                ctrl.seek_to(rnd.random() * 10)
            elif op == "stop":
                ctrl.stop()
            elif op == "pause":
                ctrl.toggle_pause()
            elif op == "speed":
                ctrl.set_speed(rnd.choice([0.25, 0.5, 1.0, 2.0, 4.0]))
            elif op == "meter":
                (eng.start_level_meter if rnd.random() < 0.5 else eng.stop_level_meter)()
            elif op == "fs":
                win.toggle_fullscreen()
        except Exception as e:      # a Python exception is a finding, a process crash ends the run
            print("exception in", op, repr(e))
        pump(app, rnd.choice([0.005, 0.02, 0.05, 0.1, 0.3, 0.6]))
        ops += 1
        if ops % 200 == 0:
            print(f"  {ops} ops, {int(end - time.time())} s left, levels={len(got)}, audio_mode={ctrl.audio_mode}, "
                  f"af={[f.get('name') for f in eng.mpv.af]}", flush=True)
    ctrl.stop()
    pump(app, 0.5)
    print("af after stop:", [f.get("name") for f in eng.mpv.af], "| ops:", ops, "| no crash")
    win.close()
    pump(app, 0.3)
    store.close()


if __name__ == "__main__":
    main()
