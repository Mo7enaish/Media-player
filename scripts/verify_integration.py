"""Phase 5 integration checks with the REAL engine (ao=null so it is silent). Run:
    .venv\\Scripts\\python scripts\\verify_integration.py
Prints PASS/FAIL per check; exit code 1 if anything failed."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
MEDIA = ROOT / "test_media"
from tests.arabic import AR_DIR, AR_FILE, AR_TITLE  # noqa: E402
AR = MEDIA / AR_DIR / AR_FILE
FAILS: list[str] = []
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def check(name: str, ok: bool, detail: str = "") -> None:
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)
    if not ok:
        FAILS.append(name)


def make_long(dst: Path) -> Path:
    if not dst.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=120",
                        "-f", "lavfi", "-i", "sine=f=440:d=120", "-c:v", "libx264", "-preset", "veryfast",
                        "-g", "50", "-c:a", "aac", "-shortest", str(dst)], check=True)
    return dst


def pump(app, secs: float) -> None:
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def wait(app, cond, timeout=10.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        app.processEvents()
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def mean_luma(img) -> float:
    img = img.scaled(64, 40)
    tot = 0
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixel(x, y)
            tot += ((c >> 16) & 255) + ((c >> 8) & 255) + (c & 255)
    return tot / (3 * img.width() * img.height())


# ---------------------------------------------------------------- child (kill test)
def child(db: str, media: str) -> None:
    import main as app_main
    app = app_main.make_app()
    win, ctrl, eng, store = app_main.build(db, dict(ao="null"))
    win.show()
    ctrl.open(media)
    wait(app, lambda: ctrl._loaded_once and not win.modal(), 10)
    ctrl.seek_to(45.0)
    pump(app, 7.5)                       # > one 5 s save tick, still playing
    print("READY", flush=True)
    while True:
        app.processEvents()
        time.sleep(0.05)


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--child":
        child(sys.argv[2], sys.argv[3])
        return 0
    import main as app_main
    from hplayer.core.store import Store
    from hplayer.core.types import PlayState
    from hplayer.ui.resume_prompt import FileNotFoundDialog, ResumePrompt

    app = app_main.make_app()
    tmp = Path(tempfile.mkdtemp())
    long90 = make_long(tmp / "long120.mp4")

    # ---- A. every test media opens and plays with the real engine ----
    win, ctrl, eng, store = app_main.build(str(tmp / "a.db"), dict(ao="null"))
    win.resize(1280, 800)
    win.show()
    pump(app, 0.5)
    states, fatals = [], []
    ctrl.state_changed.connect(states.append)
    ctrl.fatal.connect(fatals.append)
    names = ["h264.mp4", "hevc8.mkv", "hevc10.mkv", "hevc4k10_longgop.mkv", "multi.mkv", "short20s.mp4",
             "noaudio_nosubs.mp4", None]
    for n in names:
        p = AR if n is None else MEDIA / n
        ctrl.open(str(p))
        ok = wait(app, lambda: states and states[-1].state == PlayState.PLAYING, 10)
        t0 = states[-1].position if states else 0
        pump(app, 1.2)
        t1 = states[-1].position
        pump(app, 0.3)
        luma = mean_luma(win.surface.grabFramebuffer())
        label = p.name if n else "arabic-path"
        title_ok = win.windowTitle() == (AR_TITLE if n is None else f"{n} — 7enaish Player")
        i = eng.info()
        check(f"open+play {label}", ok and t1 > t0 + 0.5 and luma > 8 and title_ok,
              f"pos {t0:.2f}->{t1:.2f} luma {luma:.0f} title_ok={title_ok} hw={i['hwdec-current']} {i['size']}")
        if n == "multi.mkv":
            check("multi.mkv tracks (2 audio, 3 subs, audio button shown)",
                  len(ctrl._audio) == 2 and len(ctrl._subs) == 3 and not win.overlay.controls._audio_btn.isHidden()
                  if hasattr(win.overlay.controls, "_audio_btn") else len(ctrl._audio) == 2 and len(ctrl._subs) == 3)
        states.clear()
    check("no fatal during normal opens", not fatals, str(fatals))
    ctrl.stop()
    pump(app, 0.3)
    check("stop -> start screen", win._start_visible and win.windowTitle() == "7enaish Player")

    # ---- C. corrupt / notvideo -> toast, start screen, not in recent ----
    for bad in ("corrupt.mkv", "notvideo.mkv"):
        fatals.clear()
        loads = []
        orig = eng.load
        eng.load = lambda *a, _o=orig, **k: (loads.append(k.get("hwdec", True)), _o(*a, **k))[1]
        ctrl.open(str(MEDIA / bad))
        ok = wait(app, lambda: bool(fatals), 15)
        eng.load = orig
        toast = getattr(win.start_widget, "toast", None)
        recent = [os.path.basename(e.key.path) for e in store.recent()]
        check(f"{bad}: fatal once, start screen, toast, not in recent",
              ok and fatals == [bad] and win._start_visible and win.windowTitle() == "7enaish Player"
              and bad not in recent and (toast is None or toast.isVisible()),
              f"fatals={fatals} loads(hwdec)={loads} recent={recent}")
    ctrl.stop()

    # ---- D. hardware failure injection on a real file ----
    fatals.clear()
    loads = []
    orig = eng.load
    eng.load = lambda *a, _o=orig, **k: (loads.append(k.get("hwdec", True)), _o(*a, **k))[1]
    ctrl.open(str(MEDIA / "hevc8.mkv"))
    wait(app, lambda: states and states[-1].state == PlayState.PLAYING, 10)
    pump(app, 0.5)
    eng.ended.emit("error")                          # injected decoder failure #1
    wait(app, lambda: len(loads) >= 2, 5)
    ok2 = wait(app, lambda: states[-1].state == PlayState.PLAYING and ctrl._loaded_once, 10)
    check("hw failure -> exactly one software retry, playing again", loads == [True, False] and ok2 and not fatals,
          f"loads(hwdec)={loads}")
    eng.ended.emit("error")                          # failure #2 (software) -> fatal
    pump(app, 0.5)
    eng.load = orig
    check("second failure -> fatal", len(fatals) == 1 and win._start_visible, str(fatals))
    ctrl.stop()
    pump(app, 0.2)
    win.close()
    pump(app, 0.3)
    store.close()

    # ---- B. resume prompt on reopen (clean close) ----
    db = str(tmp / "b.db")
    win, ctrl, eng, store = app_main.build(db, dict(ao="null"))
    win.show()
    ctrl.open(str(long90))
    wait(app, lambda: eng.mpv.duration and ctrl._loaded_once, 10)
    pump(app, 0.5)
    ctrl.seek_to(60.0)
    pump(app, 1.5)
    win.close()
    pump(app, 0.3)
    store.close()
    win, ctrl, eng, store = app_main.build(db, dict(ao="null"))
    win.show()
    ctrl.open(str(long90))
    ok = wait(app, lambda: isinstance(win.modal(), ResumePrompt), 10)
    pos = ctrl._pending_resume
    check("resume prompt appears on reopen", ok and 55 < pos < 70, f"offered {pos:.1f}")
    win.modal().close_card() if win.modal() else None
    win.close()
    pump(app, 0.3)
    store.close()

    # ---- kill -9 keeps the position ----
    db = str(tmp / "k.db")
    pr = subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--child", db, str(long90)],
                          stdout=subprocess.PIPE, text=True)
    line = ""
    t_end = time.time() + 40
    while time.time() < t_end:
        line = pr.stdout.readline().strip()
        if line == "READY":
            break
    subprocess.run(["taskkill", "/F", "/PID", str(pr.pid)], capture_output=True)
    pr.wait()
    s = Store(db)
    rec = s.recent()
    saved = rec[0].position if rec else None
    s.close()
    check("hard kill keeps saved position", line == "READY" and saved is not None and 44 <= saved <= 60,
          f"saved={saved}")
    win, ctrl, eng, store = app_main.build(db, dict(ao="null"))
    win.show()
    ctrl.open(str(long90))
    ok = wait(app, lambda: isinstance(win.modal(), ResumePrompt), 10)
    check("resume prompt after hard kill", ok, f"offered {ctrl._pending_resume:.1f}")
    win.modal().close_card() if win.modal() else None
    win.close()
    pump(app, 0.3)
    store.close()

    # ---- missing file -> dialog ----
    win, ctrl, eng, store = app_main.build(str(tmp / "m.db"), dict(ao="null"))
    win.show()
    ctrl.open(str(tmp / "nope.mkv"))
    pump(app, 0.3)
    check("missing file -> File-not-found dialog", isinstance(win.modal(), FileNotFoundDialog))
    win.close()
    pump(app, 0.3)
    store.close()
    # ---- folder playlist: auto-advance end to end ----
    from hplayer.core.types import FileKey
    demo = MEDIA / "playlist_demo"
    clips = [demo / "2 first.mp4", demo / "10 second.mp4", demo / "Part B" / "1 third.mp4"]
    for i, c in enumerate(clips):
        if not c.exists():
            c.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=320x180:r=25:d={2 + i % 2}",
                            "-f", "lavfi", "-i", f"sine=f={300 + 100 * i}:d={2 + i % 2}", "-c:v", "libx264",
                            "-preset", "veryfast", "-c:a", "aac", "-shortest", str(c)], check=True)
    win, ctrl, eng, store = app_main.build(str(tmp / "pl.db"), dict(ao="null"))
    win.show()
    pump(app, 0.5)
    titles = []
    ctrl.title_changed.connect(titles.append)
    ctrl.open_folder(str(demo))
    ok = wait(app, lambda: win._start_visible and len(titles) >= 4, 40)
    expect = ["2 first.mp4 (1/3) \u2014 7enaish Player", "10 second.mp4 (2/3) \u2014 7enaish Player",
              "1 third.mp4 (3/3) \u2014 7enaish Player", "7enaish Player"]
    done = 0
    for c in clips:
        e = store.get(FileKey(str(c), c.stat().st_size, c.stat().st_mtime))
        done += bool(e and e.finished)
    check("folder auto-advance: 3 clips in Explorer order, then start screen",
          ok and titles == expect and ctrl.playlist is None and done == 3,
          f"titles={titles} finished={done} entry={store.get_playlist(str(demo))}")
    win.close()
    pump(app, 0.3)
    store.close()
    # ---- open_paths end to end: 3 clips + a subfolder + an audio file, real engine ----
    op = MEDIA / "open_paths_demo"
    (op / "folder").mkdir(parents=True, exist_ok=True)

    def mk(dst, d, f):
        if not dst.exists():
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=320x180:r=25:d={d}", "-f", "lavfi",
                            "-i", f"sine=f={f}:d={d}", "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac",
                            "-shortest", str(dst)], check=True)
    for i, nm in enumerate(["c1.mp4", "c2.mp4", "c3.mp4"]):
        mk(op / nm, 2, 300 + 50 * i)
    mk(op / "folder" / "s1.mp4", 2, 700)
    aud = op / "tone2.mp3"
    if not aud.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=f=500:d=2", "-c:a", "libmp3lame", str(aud)], check=True)
    win, ctrl, eng, store = app_main.build(str(tmp / "op.db"), dict(ao="null"))
    win.show()
    pump(app, 0.5)
    titles = []
    ctrl.title_changed.connect(titles.append)
    ctrl.open_paths([str(aud), str(op / "folder"), str(op / "c3.mp4"), str(op / "c1.mp4"), str(op / "c2.mp4")])
    ok = wait(app, lambda: win._start_visible and len(titles) >= 6, 40)
    D = chr(0x2014)
    expect = [f"c1.mp4 (1/5) {D} 7enaish Player", f"c2.mp4 (2/5) {D} 7enaish Player", f"c3.mp4 (3/5) {D} 7enaish Player",
              f"s1.mp4 (4/5) {D} 7enaish Player", f"tone2.mp3 (5/5) {D} 7enaish Player", "7enaish Player"]
    check("open_paths: 3 clips + subfolder + audio -> one playlist in order, audio plays through, then start screen",
          ok and titles == expect and store.recent_playlists() == [], f"titles={titles}")
    win.close()
    pump(app, 0.3)
    store.close()
    # ---- per-folder settings: speed set in section 1 follows into section 2 and into a later session ----
    course = tmp / "course"
    sec = [course / "Section 1" / "a1.mp4", course / "Section 2" / "b1.mp4"]
    for i, c in enumerate(sec):
        c.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=25:d=4",
                        "-f", "lavfi", "-i", f"sine=f={300 + 100 * i}:d=4", "-c:v", "libx264", "-preset", "veryfast",
                        "-c:a", "aac", "-shortest", str(c)], check=True)
    fdb = str(tmp / "fs.db")
    win, ctrl, eng, store = app_main.build(fdb, dict(ao="null"))
    win.show()
    pump(app, 0.5)
    ctrl.open_folder(str(course))
    wait(app, lambda: ctrl._loaded_once and ctrl._state == PlayState.PLAYING, 10)
    ctrl.set_speed(1.5)
    ok = wait(app, lambda: ctrl.playlist_index == 1 and ctrl._loaded_once and ctrl._state == PlayState.PLAYING, 20)
    pump(app, 0.5)
    sp = float(eng._mpv.speed)
    saved = store.get_folder_settings(str(course))
    check("folder settings: speed 1.5 set in section 1 is active in section 2 (real engine)",
          ok and abs(sp - 1.5) < 1e-6 and saved is not None and saved.speed == 1.5,
          f"speed={sp} idx={ctrl.playlist_index}")
    ctrl.stop()
    win.close()
    pump(app, 0.3)
    store.close()
    win, ctrl, eng, store = app_main.build(fdb, dict(ao="null"))
    win.show()
    pump(app, 0.5)
    ctrl.open(str(sec[1]))                              # section-2 file opened directly, new session
    ok = wait(app, lambda: ctrl._loaded_once, 10)
    pump(app, 0.5)
    sp = float(eng._mpv.speed)
    check("folder settings: reopening a section-2 file directly applies the course speed 1.5",
          ok and abs(sp - 1.5) < 1e-6 and ctrl.has_folder_settings, f"speed={sp}")
    win.close()
    pump(app, 0.3)
    store.close()
    # ---- Audio mode: real engine detects an audio-only file, WaveformService peaks, cache hit on reopen ----
    from hplayer.engine.waveform import WaveformService
    mp3 = MEDIA / "audio" / "cover.mp3"
    if mp3.exists():
        wdir = tmp / "wf"
        adb = str(tmp / "audio.db")
        win, ctrl, eng, store = app_main.build(adb, dict(ao="null"))
        win.show()
        ev, got = [], []
        ctrl.audio_mode_changed.connect(lambda on, info: ev.append((on, info)))
        svc = WaveformService(wdir, enabled=True)
        svc.ready.connect(lambda k, p: got.append((k, p)))
        ctrl.open(str(mp3))
        ok = wait(app, lambda: ctrl.audio_mode, 10)
        t0 = time.time()
        svc.request(str(mp3))
        ok2 = wait(app, lambda: got, 10)
        t1 = time.time() - t0
        print(f"       audio_mode={ctrl.audio_mode} info={ctrl.media_info} peaks={len(got[0][1]) if got else 0} first={t1:.2f}s")
        check("audio mode: real mp3 is detected (cover art is not video) and peaks arrive",
              ok and ok2 and len(got[0][1]) == 2000 and ctrl.media_info["has_cover"])
        svc.shutdown()
        got.clear()

        def no_decode(*a):
            raise AssertionError("decoder called on a cache hit")
        svc2 = WaveformService(wdir, no_decode, enabled=True)
        svc2.ready.connect(lambda k, p: got.append((k, p)))
        t0 = time.time()
        svc2.request(str(mp3))
        ok3 = wait(app, lambda: got, 5)
        print(f"       reopen: cache hit {time.time() - t0:.3f}s, files={os.listdir(wdir)}")
        check("audio mode: reopening uses the waveform cache (no decode)", ok3 and len(got[0][1]) == 2000)
        svc2.shutdown()
        ctrl.open(str(MEDIA / "h264.mp4"))
        wait(app, lambda: ctrl._loaded_once, 10)
        pump(app, 0.3)
        check("audio mode: a video file is not audio mode", not ctrl.audio_mode and ev[-1][0] is False)
        win.close()
        pump(app, 0.3)
        store.close()
    # ---- External subtitles: a clip with a Windows-1256 Arabic sidecar, real engine, real window ----
    from tests.arabic import AR_SENTENCE
    sdir = MEDIA / "subs"
    if (sdir / "sidecar.mp4").exists():
        win, ctrl, eng, store = app_main.build(str(tmp / "subs.db"), dict(ao="null"))
        ctrl.sub_cache_dir = str(tmp / "subcache")
        win.resize(1280, 800)
        win.show()
        pump(app, 0.5)
        ctrl.open(str(sdir / "sidecar.mp4"))
        wait(app, lambda: ctrl._loaded_once, 10)
        ctrl.toggle_pause()
        pump(app, 0.3)
        m = eng.mpv
        rows = ctrl.sub_rows()
        check("subs: sidecar .ar.srt (cp1256) is listed and auto-selected (no embedded subs)",
              [r.kind for r in rows] == ["off", "ext"] and rows[1].checked and rows[1].name == "Arabic",
              str([(r.kind, r.name, r.checked) for r in rows]))

        def text_at(t, want=None):
            ctrl.seek_to(t)
            wait(app, lambda: (m.sub_text or "") == want if want is not None else False, 3)
            pump(app, 0.4)
            return m.sub_text or ""

        check("subs: mpv really loaded the Arabic text of the cp1256 file", text_at(2.0, AR_SENTENCE) == AR_SENTENCE)
        check("subs: cue 1 not shown after its end (4.0 s)", text_at(4.2) == "")
        for _ in range(5):
            ctrl.adjust_sub_delay(1)                    # +0.5 s
        check("subs: delay +0.5 s moves the cue (starts 1.5 s, ends 4.5 s)",
              text_at(1.2) == "" and text_at(1.7, AR_SENTENCE) == AR_SENTENCE and text_at(4.2, AR_SENTENCE) == AR_SENTENCE
              and abs(m.sub_delay - 0.5) < 1e-9)
        ctrl.flush_sub_adjust()
        ctrl.open(str(MEDIA / "h264.mp4"))
        wait(app, lambda: ctrl._loaded_once and ctrl.current_path.endswith("h264.mp4"), 10)
        pump(app, 0.3)
        check("subs: the next file starts at 0 s / 100 % (no leak across folders)",
              m.sub_delay == 0 and m.sub_scale == 1.0, f"delay {m.sub_delay} scale {m.sub_scale}")
        win.close()
        pump(app, 0.3)
        store.close()
    print("\n%d failed" % len(FAILS) if FAILS else "\nall passed")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
