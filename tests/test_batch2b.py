"""QA batch 2b regressions (#14, #16, #17, #18, #19)."""
from __future__ import annotations

import os

import pytest

from hplayer.core.store import ResumeEntry
from hplayer.core.types import FileKey
from tests.test_ui_mainwindow import Env


@pytest.fixture
def env(qtbot, tmp_path):
    return Env(qtbot, tmp_path)


# ---------------- #14 stale Continue-watching card ----------------
def test_card_goes_stale_when_the_file_changes(env):
    p = env.tmp / "a.mkv"
    p.write_bytes(b"x" * 10)
    st = os.stat(p)
    env.store.put(ResumeEntry(FileKey(str(p), st.st_size, st.st_mtime), 120.0, 3600.0, False, None, None, False, 900.0))
    env.win._refresh_start()
    sc = env.win.start_widget
    assert [e.key.path for e in sc.card_entries()] == [str(p)]
    p.write_bytes(b"y" * 25)                       # the file was replaced: size / mtime differ
    env.win._refresh_start()
    assert sc.card_entries() == []                  # no "1 min left" with the old position
    assert [e.key.path for e in sc.recent_entries()] == [str(p)]
    assert sc.recent_entries()[0].position == 0.0
