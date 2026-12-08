"""PlayState.ENDED against the REAL libmpv (keep-open pauses right after eof)."""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CLIP = ROOT / "test_media" / "short20s.mp4"
if not (ROOT / "vendor" / "libmpv-2.dll").exists() or not CLIP.exists():
    pytest.skip("libmpv or test_media/short20s.mp4 missing", allow_module_level=True)

from hplayer.controller.playback import PlaybackController  # noqa: E402
from hplayer.core.store import Store  # noqa: E402
from hplayer.core.types import PlayState  # noqa: E402
from hplayer.engine.player import PlayerEngine  # noqa: E402
from tests.fakes import FakeClock  # noqa: E402


def test_ended_is_reached_and_kept_with_the_real_engine(qtbot):
    eng = PlayerEngine(dict(vo="null", ao="null"))
    try:
        ctrl = PlaybackController(eng, Store(":memory:"), FakeClock(1000.0))
        states = []
        ctrl.state_changed.connect(lambda s: states.append(s.state))
        ctrl.open(str(CLIP))
        qtbot.waitUntil(lambda: ctrl._loaded_once, timeout=15000)
        ctrl.resume_answer(False) if ctrl._prompt_open else None
        ctrl.toggle_pause() if ctrl._state == PlayState.PAUSED else None
        ctrl.seek_to(18.5)
        qtbot.waitUntil(lambda: PlayState.ENDED in states, timeout=15000)
        qtbot.wait(800)                                    # the keep-open pause event arrives after eof
        assert eng.mpv.pause is True
        assert ctrl._state == PlayState.ENDED
        ctrl.seek_to(2.0)
        qtbot.waitUntil(lambda: ctrl._state == PlayState.PAUSED, timeout=5000)
    finally:
        eng.shutdown()
