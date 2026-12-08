"""7enaish Player entry point.  Usage:  python main.py [files and/or folders...]"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QSurfaceFormat  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402


class SystemClock:
    """Wall clock (the store keeps `last_watched` as epoch seconds)."""

    def now(self) -> float:
        return time.time()

    def monotonic(self) -> float:
        """Durations (hardware stall watchdog): immune to wall-clock changes."""
        return time.monotonic()


def configure_qt() -> None:
    """Must run before the QApplication is created."""
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_UseDesktopOpenGL)
    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(QSurfaceFormat.OpenGLContextProfile.CoreProfile)
    fmt.setSwapInterval(1)
    QSurfaceFormat.setDefaultFormat(fmt)


APP_USER_MODEL_ID = "7enaish.player"
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def set_app_user_model_id() -> None:
    """Windows: explicit AppUserModelID so the taskbar groups us and shows our icon (not python.exe's)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def app_icon():
    """Multi-size QIcon built from the bundled PNGs (works from source and frozen)."""
    from PySide6.QtGui import QIcon

    from hplayer.paths import app_icon_dir
    icon = QIcon()
    for s in ICON_SIZES:
        f = app_icon_dir() / f"7enaish-{s}.png"
        if f.exists():
            icon.addFile(str(f))
    return icon


def make_app() -> QApplication:
    set_app_user_model_id()
    configure_qt()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("7enaish Player")
    app.setOrganizationName("Henaish")
    app.setWindowIcon(app_icon())
    from hplayer.ui.fonts import load_fonts
    from hplayer.ui.main_window import apply_app_palette
    load_fonts()
    apply_app_palette(app)
    return app


def build(store_path=None, mpv_overrides=None, thumbs_dir_override=None, waveforms_dir_override=None):
    """Create engine, store, controller and window. Returns (window, controller, engine, store)."""
    from hplayer.controller.playback import PlaybackController
    from hplayer.core.store import Store
    from hplayer.engine.player import PlayerEngine
    from hplayer.ui.main_window import MainWindow

    engine = PlayerEngine(mpv_overrides)
    store = Store(store_path)
    clock = SystemClock()
    controller = PlaybackController(engine, store, clock)
    thumbs = None
    if os.environ.get("HPLAYER_THUMBS", "on") != "off":          # tests / scripts can switch card thumbnails off
        from hplayer.engine.thumbs import ThumbService
        from hplayer.paths import thumbs_dir
        thumbs = ThumbService(thumbs_dir() if thumbs_dir_override is None else thumbs_dir_override)
    from hplayer.engine.waveform import WaveformService
    from hplayer.paths import covers_dir, waveforms_dir
    waveforms = WaveformService(waveforms_dir() if waveforms_dir_override is None else waveforms_dir_override,
                                cover_dir=covers_dir() if waveforms_dir_override is None else None)
    from hplayer.paths import subs_cache_dir
    controller.sub_cache_dir = str(subs_cache_dir() if waveforms_dir_override is None
                                   else Path(waveforms_dir_override).parent / "subs-cache")
    window = MainWindow(controller, engine, clock, store=store, thumbs=thumbs, waveforms=waveforms)

    window.open_requested.connect(window.show_open_dialog)   # Ctrl+O, File > Open..., start screen button
    return window, controller, engine, store


# flags (ours and Qt's) that take the NEXT argument as their value: it is consumed, never opened as a file
VALUE_FLAGS = frozenset({"--selftest", "--selftest-secs", "-platform", "--platform", "-style", "--style", "-stylesheet",
                         "--stylesheet", "-qwindowgeometry", "-qwindowtitle", "-display", "-geometry", "-session",
                         "-plugin"})


def parse_args(argv: list[str]) -> tuple[list[str], str | None, float]:
    """(file / folder paths in order, selftest output dir, selftest seconds). Feed it sys.argv (Unicode-safe).

    Unknown `-x` / `--x[=v]` flags are ignored. A flag in VALUE_FLAGS swallows the next argument. The argument after
    an UNKNOWN flag is ambiguous (its value, or a file?): it counts as a path only if it exists on disk."""
    paths: list[str] = []
    out = None
    secs = 5.0
    args = argv[1:]
    i = 0
    after_unknown = False
    while i < len(args):
        a = args[i]
        i += 1
        was_unknown, after_unknown = after_unknown, False
        if a.startswith("-") and len(a) > 1:
            name, eq, val = a.partition("=")
            if name in ("--selftest", "--selftest-secs"):
                if not eq:
                    val = args[i] if i < len(args) else None
                    i += 1 if i < len(args) else 0
                if name == "--selftest":
                    out = val
                else:
                    try:
                        secs = float(val if val is not None else "5")
                    except ValueError:
                        pass
            elif name in VALUE_FLAGS:
                if not eq and i < len(args):
                    i += 1
            else:
                after_unknown = not eq
            continue
        if was_unknown and not os.path.exists(a):
            continue
        paths.append(a)
    return paths, out, secs


def paths_from_args(app: QApplication) -> list[str]:
    """Unicode-safe: Python's sys.argv is the wide-char Windows command line.
    (QApplication.arguments() is NOT safe: PySide hands Qt a narrow argv and Arabic becomes '?'.)"""
    return parse_args(sys.argv)[0]


def run_selftest(app: QApplication, window, controller, engine, out_dir: str) -> None:
    """Packaging check: screenshot + facts about the running window written to <out_dir>, then quit."""
    import json

    from PySide6.QtGui import QFontDatabase

    from hplayer.paths import assets_dir, frozen

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    shot = window.grab()
    shot.save(str(out / "selftest.png"))
    fb = window.surface.grabFramebuffer().scaled(64, 40)
    luma = sum(((c >> 16) & 255) + ((c >> 8) & 255) + (c & 255)
               for c in (fb.pixel(x, y) for x in range(fb.width()) for y in range(fb.height()))) / (3 * 64 * 40)
    st = controller._state
    info = {}
    try:
        info = engine.info()
    except Exception:
        pass
    facts = {
        "frozen": frozen(), "title": window.windowTitle(), "state": str(st), "position": controller._position,
        "video_mean_luma": luma, "size": [window.width(), window.height()], "info": info,
        "sora": "Sora" in QFontDatabase.families(), "naskh": "Noto Naskh Arabic" in QFontDatabase.families(),
        "assets_dir": str(assets_dir()), "assets_ok": (assets_dir() / "icons" / "play.svg").exists(),
        "libmpv": getattr(engine.mpv, "mpv_version", ""),
    }
    (out / "selftest.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    window.close()
    app.quit()


def main() -> int:
    from PySide6.QtCore import QTimer

    app = make_app()
    paths, selftest_dir, secs = parse_args(sys.argv)
    store_path = str(Path(selftest_dir) / "selftest.db") if selftest_dir else None
    window, controller, engine, store = build(store_path, dict(ao="null") if selftest_dir else None)
    window.show()
    if paths:
        window.open_when_ready(paths)
    if selftest_dir:
        QTimer.singleShot(int(secs * 1000), lambda: run_selftest(app, window, controller, engine, selftest_dir))
    # Ctrl+C in the terminal: close the window normally (saves the position).
    # The timer lets Python run its signal handler while Qt's loop is busy.
    import signal
    signal.signal(signal.SIGINT, lambda *_: window.close())
    sigint_timer = QTimer()
    sigint_timer.start(200)
    sigint_timer.timeout.connect(lambda: None)
    code = app.exec()
    store.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
