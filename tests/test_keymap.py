"""Layout-independent shortcuts: keymap unit tests + MainWindow with Arabic-layout-like events."""
import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from hplayer.ui.keymap import has_command_modifier, is_altgr_or_ctrl_alt, logical_key
from tests.test_ui_mainwindow import env, surf_rect  # noqa: F401  (fixture)

NO = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
ALT = Qt.KeyboardModifier.AltModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def ev(key, vk=0, mods=NO, text=""):
    return QKeyEvent(QEvent.Type.KeyPress, int(key), mods, 0, vk, 0, text)


def ar(ch, vk, mods=NO):
    """Arabic-layout event: key() is the Arabic character code, text the character."""
    return ev(ord(ch), vk, mods, ch)


def press(win, e):
    QApplication.sendEvent(win, e)


# ---------------- pure keymap ----------------
def test_fallback_to_key_without_native_code():
    assert logical_key(ev(Qt.Key.Key_M)) == Qt.Key.Key_M
    assert logical_key(ev(Qt.Key.Key_BracketLeft)) == Qt.Key.Key_BracketLeft
    assert logical_key(ev(Qt.Key.Key_Escape)) == Qt.Key.Key_Escape


def test_native_code_wins_over_produced_character():
    assert logical_key(ar("ة", 0x4D)) == Qt.Key.Key_M
    assert logical_key(ar("ج", 0xDB)) == Qt.Key.Key_BracketLeft
    assert logical_key(ar("د", 0xDD)) == Qt.Key.Key_BracketRight
    assert logical_key(ev(Qt.Key.Key_unknown, 0xBE)) == Qt.Key.Key_Period
    assert logical_key(ev(Qt.Key.Key_unknown, 0xBC)) == Qt.Key.Key_Comma
    assert logical_key(ev(Qt.Key.Key_unknown, 0x24)) == Qt.Key.Key_Home
    assert logical_key(ev(Qt.Key.Key_unknown, 0x08)) == Qt.Key.Key_Backspace
    assert logical_key(ev(Qt.Key.Key_unknown, 0x20)) == Qt.Key.Key_Space
    assert logical_key(ev(Qt.Key.Key_unknown, 0x0D)) == Qt.Key.Key_Return
    assert logical_key(ev(Qt.Key.Key_unknown, 0x1B)) == Qt.Key.Key_Escape


def test_all_letters_map():
    for i in range(26):
        assert logical_key(ev(Qt.Key.Key_unknown, 0x41 + i)) == Qt.Key(int(Qt.Key.Key_A) + i)


def test_unmapped_native_code_falls_back_to_key():
    assert logical_key(ev(Qt.Key.Key_F5, 0x74)) == Qt.Key.Key_F5


def test_altgr_detection():
    assert is_altgr_or_ctrl_alt(CTRL | ALT)
    assert not is_altgr_or_ctrl_alt(CTRL) and not is_altgr_or_ctrl_alt(ALT)
    assert has_command_modifier(CTRL) and not has_command_modifier(SHIFT)


# ---------------- MainWindow with Arabic-layout events ----------------
def test_arabic_m_toggles_mute_osd_and_icon(env):
    env.open()
    env.win.overlay.controls.set_volume(100, False)
    press(env.win, ar("ة", 0x4D))
    assert env.store.muted
    assert env.osd()[-1] == "Muted"
    env.win._tick_ui()
    assert env.win.overlay.controls._muted      # painted as "volume-x"
    press(env.win, ar("ة", 0x4D))
    assert not env.store.muted
    assert env.osd()[-1] == "Unmuted"
    env.win._tick_ui()
    assert not env.win.overlay.controls._muted  # normal "volume" icon


def test_arabic_speed_keys(env):
    env.open()
    press(env.win, ar("د", 0xDD))
    press(env.win, ar("ج", 0xDB))
    press(env.win, ar("ج", 0xDB))
    assert [a[0] for a, k in env.eng.of("set_speed")] == [1.25, 1.0, 0.75]
    press(env.win, ev(Qt.Key.Key_unknown, 0x08))
    assert [a[0] for a, k in env.eng.of("set_speed")][-1] == 1.0


def test_arabic_letter_shortcuts(env):
    env.open()
    press(env.win, ar("ش", 0x41))      # A
    assert env.eng.count("set_audio_track") == 1
    press(env.win, ar("ا", 0x4A))      # J
    assert env.eng.count("set_sub_track") == 1
    press(env.win, ar("م", 0x56))      # V
    assert env.eng.count("set_sub_visible") == 1
    press(env.win, ar("ه", 0x49))      # I
    assert env.osd()[-1].startswith("Decoder:")
    press(env.win, ar("ل", 0x46))      # F
    assert env.win.isFullScreen()
    press(env.win, ev(Qt.Key.Key_unknown, 0x1B))
    assert not env.win.isFullScreen()


def test_arabic_playlist_next_prev_home_frame(env):
    env.open()
    press(env.win, ev(Qt.Key.Key_unknown, 0xBE))
    press(env.win, ev(Qt.Key.Key_unknown, 0xBC))
    assert env.eng.count("frame_step") == 1 and env.eng.count("frame_back_step") == 1
    called = []
    env.win.toggle_playlist = lambda: called.append("L")
    env.ctrl.next = lambda: called.append("N")
    env.ctrl.previous = lambda: called.append("P")
    env.ctrl.restart_from_zero = lambda: called.append("H")
    press(env.win, ar("ل", 0x4C))      # L
    press(env.win, ar("ت", 0x4E))      # N
    press(env.win, ar("ٹ", 0x50))      # P
    press(env.win, ev(Qt.Key.Key_unknown, 0x24))
    assert called == ["L", "N", "P", "H"]


def test_arabic_space_and_arrows(env):
    env.open()
    press(env.win, ev(Qt.Key.Key_unknown, 0x20))
    press(env.win, QKeyEvent(QEvent.Type.KeyRelease, int(Qt.Key.Key_unknown), NO, 0, 0x20, 0, ""))
    assert env.eng.count("pause") == 1          # Space toggles on release (a long press is the 2x hold)
    press(env.win, ev(Qt.Key.Key_unknown, 0x27, SHIFT))
    assert [a[0] for a, k in env.eng.of("seek_relative")] == [30]


def test_ctrl_o_and_ctrl_shift_o_arabic(env, qtbot):
    with qtbot.waitSignal(env.win.open_requested, timeout=500):
        press(env.win, ar("ذ", 0x4F, CTRL))
    called = []
    env.win.show_open_folder_dialog = lambda: called.append(1)
    press(env.win, ar("ذ", 0x4F, CTRL | SHIFT))
    assert called == [1]


def test_altgr_does_not_trigger_shortcut(env):
    env.open()
    press(env.win, ar("ة", 0x4D, CTRL | ALT))
    press(env.win, ev(Qt.Key.Key_unknown, 0xDD, CTRL | ALT))
    assert not env.store.muted
    assert env.eng.count("set_speed") == 0


def test_modal_enter_esc_layout_independent(env):
    from hplayer.ui.modal_card import ModalCard
    hits = []
    card = ModalCard(env.win, "T", secondary_label="No", primary_label="Yes")
    card.primary.connect(lambda: hits.append("p"))
    card.secondary.connect(lambda: hits.append("s"))
    card.keyPressEvent(ev(Qt.Key.Key_unknown, 0x0D))
    assert hits == ["p"]
    card2 = ModalCard(env.win, "T", secondary_label="No", primary_label="Yes")
    card2.secondary.connect(lambda: hits.append("s"))
    card2.keyPressEvent(ev(Qt.Key.Key_unknown, 0x1B))
    assert hits == ["p", "s"]
