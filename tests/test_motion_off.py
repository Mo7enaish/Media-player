"""Windows "Animation effects" off applies APP-WIDE (added at the user's request 2026-12-06): every animation goes through
the shared motion driver, so with it off each one reaches its END STATE instantly (same end state as when animated)
and nothing is left running on the driver."""
from __future__ import annotations

import pathlib
import re

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget

from hplayer.ui import motion, theme
from hplayer.ui.control_bar import ControlBar
from hplayer.ui.menus import MenuItem, PopupMenu
from hplayer.ui.modal_card import ModalCard
from tests.test_motion import folder_env, send_move
from tests.test_ui_mainwindow import Env

UI = pathlib.Path(motion.__file__).parent
HPLAYER = UI.parent


@pytest.fixture
def env(qtbot, tmp_path):
    e = Env(qtbot, tmp_path)
    motion.driver().forced = False                      # Windows "Animation effects" off
    return e


@pytest.fixture
def bar(qtbot):
    motion.driver().forced = False
    b = ControlBar()
    b.resize(1248, 56)
    qtbot.addWidget(b)
    b.show()
    return b


def idle():
    assert motion.driver().running() == 0, "something is still animating with Animation effects off"


def test_no_animation_framework_outside_the_driver():
    """Nothing in the app animates through Qt's own animation classes or a fade driven by a private timer."""
    banned = re.compile(r"QPropertyAnimation|QVariantAnimation|QAbstractAnimation|QTimeLine|QGraphicsOpacityEffect"
                        r"|QSequentialAnimationGroup|QParallelAnimationGroup")
    bad = []
    for f in HPLAYER.rglob("*.py"):
        for n, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
            if banned.search(ln) and not ln.lstrip().startswith(("#", '"', "'")) and "no QGraphicsOpacityEffect" not in ln:
                bad.append(f"{f.name}:{n}: {ln.strip()}")
    assert not bad, bad


def test_every_timer_in_ui_is_logic_not_animation():
    """The only QTimers in hplayer/ui are logic delays (hold / toast hold / bubble hold / play-flash static display (motion off) /
    title tooltip / cover wait / UI tick / dialog icon poll) and the motion driver's own 16 ms timer; none steps a visual value."""
    allowed = {"main_window.py", "audio_stage.py", "toast.py", "seek_bubble.py", "play_flash.py", "open_dialog.py", "motion.py"}
    found = {f.name for f in UI.glob("*.py") if "QTimer(" in f.read_text(encoding="utf-8")}
    assert found <= allowed, found - allowed


def test_overlay_fades_instantly(env):
    env.open()
    ov = env.win.overlay
    ov.fade_to(False)
    assert ov._fade == 0.0 and not ov.isVisible()
    ov.fade_to(True)
    assert ov._fade == 1.0 and ov.isVisible()
    idle()


def test_menus_open_close_and_submenu_instantly(qtbot):
    motion.driver().forced = False
    h = QWidget()
    h.resize(1248, 716)
    qtbot.addWidget(h)
    h.show()
    m = PopupMenu("speed", h)
    m.set_items([MenuItem("A", 1), MenuItem("B", 2)], title="X")
    m.popup_above(300, 600)
    assert m.isVisible()
    idle()
    m.close_menu()
    assert not m.isVisible()
    idle()


def test_control_bar_animations_instant(bar):
    bar.set_playing(True)
    assert bar._pp.value == 1.0
    bar.set_playing(False)
    assert bar._pp.value == 0.0
    bar.set_active_button("settings")
    assert bar._gear.value == 1.0
    bar.set_active_button(None)
    assert bar._gear.value == 0.0
    bar.set_speed(1.5)
    assert bar._badge_s.value == 1.0 and bar._badge_o.value == 1.0               # the spring lands, no overshoot frames
    bar.set_speed(1.0)
    assert bar._badge_o.value == 0.0 and bar._badge_s.value == 0.0
    r = bar.button_rects()["back"]
    send_move(bar, r.center())
    assert bar._fx["back"].hover.value == 1.0
    idle()


def test_panel_and_bubbles_and_toast_and_dialog_instant(env):
    folder_env(env)
    p = env.win.panel
    p.open_panel()
    assert p._op.value == 1.0 and p._tx.value == 1.0
    p.close_panel()
    assert p._op.value == 0.0 and not p.isVisible()
    env.win.bubbles.flash(5, "+5 s")
    assert env.win.bubbles.fwd.value() == 1.0                                    # shown at once, hold timer still hides it
    s = env.win.start_widget
    s.show_error("x.mkv")
    assert s.toast._opacity == 1.0 and s.toast._dy == 0.0
    s.toast.dismiss(True)
    assert not s.toast.isVisible()
    card = ModalCard(env.win, "T", secondary_label="No", primary_label="Yes", subtitle="s")
    assert card._bd.value == 1.0 and card._cv.value == 1.0
    card.trigger("secondary")
    assert not card.isVisible()
    idle()


def test_start_screen_player_crossfade_instant(env):
    assert env.win._view.value == 1.0
    env.open()
    assert env.win._view.value == 0.0 and not env.win.start_widget.isVisible()
    env.ctrl.stop()
    assert env.win._view.value == 1.0 and env.win.start_widget.isVisible()
    idle()


def test_timeline_hover_growth_instant(qtbot):
    from hplayer.ui.timeline import Timeline
    motion.driver().forced = False
    t = Timeline()
    t.resize(600, 16)
    qtbot.addWidget(t)
    t.show()
    t.set_progress(10, 100)
    send_move(t, t.rect().center())
    assert t._hot.value == 1.0
    idle()


def test_audio_stage_animations_instant(env):
    from tests.test_audio_stage import INFO, PEAKS, FakeWF
    wf = FakeWF()
    env.win.waveforms = wf
    wf.ready.connect(env.win._on_wave_ready)
    wf.failed.connect(env.win.stage.set_failed)
    from hplayer.ui import audio_stage
    st = env.win.stage
    env.eng.media_info = lambda: dict(INFO)
    p = env.tmp / "a.mp3"
    p.write_bytes(b"x")
    env.ctrl.open(str(p))
    env.eng.fake_loaded(3600.0, [], [], None, None)
    assert st._blk.value == 1.0 and st.wave.mode == "flat"
    wf.ready.emit(st.key, PEAKS)
    assert st.wave.mode == "ready" and st.wave._grow.value == 1.0                  # grow-in skipped: final bars at once
    env.eng.fake_paused(False)
    st.set_progress(10, 3600, True)
    assert not st.wave._ticker.running and not st.wave.pulse_allowed() and st.wave.pulse == 0.0
    st.wave.set_peaks(PEAKS)
    env.stage = st
    st.begin_leave()
    assert not st.isVisible()                                                       # fades jump: hidden at once
    assert audio_stage.AudioStage is type(st)
    idle()
    # the meter is never installed with animations off
    assert "start_level_meter" not in env.eng.names()


def test_audio_stage_playlist_panel_reflow_instant(env):
    from tests.test_audio_stage import INFO, PEAKS
    folder_env(env)
    st = env.win.stage
    env.eng.media_info = lambda: dict(INFO)
    env.eng.fake_loaded(3600.0, [], [], None, None)
    full = st.wave.box()[2]
    env.win.panel.open_panel()
    assert st.wave.box()[2] == full - theme.PANEL_W and st.wave.fade.value == 1.0 and st._inset.value == 1.0
    env.win.panel.close_panel()
    assert st.wave.box()[2] == full and st._inset.value == 0.0
    idle()
