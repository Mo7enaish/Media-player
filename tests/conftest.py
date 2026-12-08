"""Shared pytest setup for UI tests: desktop OpenGL (QOpenGLWidget needs a real GL context) + fonts."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "windows")
os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"        # pixel-based tests must not depend on the monitor's scaling (1x/2x screens)
os.environ.setdefault("HPLAYER_THUMBS", "off")      # no background mpv thumbnails (or APPDATA writes) in tests
os.environ.setdefault("HPLAYER_WAVEFORMS", "off")   # no background waveform decoding (or APPDATA writes) in tests unless a test enables it

import main as app_main  # noqa: E402

app_main.configure_qt()


@pytest.fixture(scope="session", autouse=True)
def _ui_fonts_and_palette(qapp):
    from hplayer.ui.fonts import load_fonts
    from hplayer.ui.main_window import apply_app_palette
    load_fonts()
    apply_app_palette(qapp)


@pytest.fixture(autouse=True)
def _motion_reset(qapp):
    """Every test starts with an idle motion driver and the real clock."""
    from hplayer.ui import motion
    motion.driver().reset()
    yield
    motion.driver().reset()


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: starts the real app / engine for several seconds (still part of the suite)")


@pytest.fixture(autouse=True)
def _fsjobs_inline():
    """Filesystem jobs run synchronously in the suite (results are available right after the call); the tests of the
    worker threads themselves switch FsJobs.inline off (tests/test_batch2b.py::real_threads)."""
    from hplayer.engine.fsjobs import FsJobs
    FsJobs.inline = True
    yield
    FsJobs.inline = True
