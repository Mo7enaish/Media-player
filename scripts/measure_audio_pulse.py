"""Frame times of the Audio mode pulse (live loudness) with the real engine playing an mp3 (measure_motion.py pattern).

Run: .venv\Scripts\python scripts\measure_audio_pulse.py [seconds]
"""
from __future__ import annotations

import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"
os.environ["HPLAYER_WAVEFORMS"] = "on"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import main as app_main  # noqa: E402

from hplayer.ui import motion  # noqa: E402


def pump(app, secs):
    end = time.perf_counter() + secs
    while time.perf_counter() < end:
        app.processEvents()
        time.sleep(0.002)


def main() -> None:
    secs = float(sys.argv[1]) if len(sys.argv) > 1 else 6.0
    app = app_main.make_app()
    tmp = tempfile.mkdtemp()
    win, ctrl, eng, store = app_main.build(os.path.join(tmp, "db.sqlite"), dict(ao="null"),
                                           waveforms_dir_override=Path(tmp) / "wf")
    win.resize(1280, 800)
    win.show()
    pump(app, 0.5)
    motion.driver().forced = True
    ctrl.open(str(ROOT / "test_media" / "audio" / "tone.flac"))
    pump(app, 2.5)
    if ctrl._state.name != "PLAYING":
        ctrl.toggle_pause()
    ctrl.seek_to(1.0)
    pump(app, 1.5)                                       # grow-in done, meter running
    swaps, levels = [], []
    win.surface.frameSwapped.connect(lambda: swaps.append(time.perf_counter() * 1000))
    eng.level.connect(lambda v: levels.append(v))
    d = motion.driver()
    d.frame_log = []
    win._timer_ui.stop()
    win.vis.set_paused(False)
    print("audio mode:", ctrl.audio_mode, "| meter running:", win._meter_running, "| pulse allowed:",
          win.stage.wave.pulse_allowed(), "| refresh:", win.screen().refreshRate(), "Hz")
    t0 = time.perf_counter()
    pump(app, secs)
    wall = time.perf_counter() - t0
    ticks = d.frame_log or []
    d.frame_log = None
    iv = [b - a for a, b in zip(swaps, swaps[1:])]
    print(f"{secs:.0f} s of pulse: driver ticks n={len(ticks)} avg {statistics.mean(ticks):.1f} ms worst {max(ticks):.1f} ms "
          f"(>25 ms: {sum(1 for x in ticks if x > 25)})")
    if iv:
        print(f"frames swapped n={len(iv)} avg {statistics.mean(iv):.1f} ms worst {max(iv):.1f} ms (>25 ms: {sum(1 for x in iv if x > 25)})")
    print(f"level readings {len(levels) / wall:.1f}/s, min {min(levels, default=0):.2f} max {max(levels, default=0):.2f}")
    win.close()
    pump(app, 0.3)
    store.close()


if __name__ == "__main__":
    main()
