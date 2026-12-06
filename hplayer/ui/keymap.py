"""Layout-independent keyboard mapping (pure, no widgets).

Shortcuts are matched on the PHYSICAL key (Windows virtual-key code from
QKeyEvent.nativeVirtualKey()), not on the character the active layout produces: with the Arabic
layout "M" types "ة", "[" types "ج", ... and event.key() is then that character or Key_unknown.
When nativeVirtualKey() is 0 (synthetic events, tests, non-Windows) event.key() is used instead.
"""
from __future__ import annotations

from PySide6.QtCore import Qt

K = Qt.Key

_VK: dict[int, Qt.Key] = {
    0x08: K.Key_Backspace, 0x0D: K.Key_Return, 0x1B: K.Key_Escape, 0x20: K.Key_Space,
    0x24: K.Key_Home, 0x25: K.Key_Left, 0x26: K.Key_Up, 0x27: K.Key_Right, 0x28: K.Key_Down,
    0xDB: K.Key_BracketLeft,     # VK_OEM_4  "[" on the US layout
    0xDD: K.Key_BracketRight,    # VK_OEM_6  "]"
    0xBE: K.Key_Period,          # VK_OEM_PERIOD
    0xBC: K.Key_Comma,           # VK_OEM_COMMA
    0xBD: K.Key_Minus,           # VK_OEM_MINUS  (subtitle size -)
    0xBB: K.Key_Equal,           # VK_OEM_PLUS   (the '=' / '+' key, subtitle size +)
}
for _c in range(0x41, 0x5B):     # VK_A .. VK_Z
    _VK[_c] = Qt.Key(int(K.Key_A) + _c - 0x41)

_MOD = Qt.KeyboardModifier


def logical_key(event) -> Qt.Key:
    """Physical key of a QKeyEvent as a Qt.Key (layout independent); falls back to event.key()."""
    vk = int(event.nativeVirtualKey())
    if vk:
        k = _VK.get(vk)
        if k is not None:
            return k
    return Qt.Key(event.key()) if _is_key(event.key()) else K.Key_unknown


def _is_key(code: int) -> bool:
    try:
        Qt.Key(code)
        return True
    except ValueError:
        return False


def is_altgr_or_ctrl_alt(mods) -> bool:
    """AltGr arrives on Windows as Ctrl+Alt: never a shortcut."""
    both = _MOD.ControlModifier | _MOD.AltModifier
    return (mods & both) == both


def has_command_modifier(mods) -> bool:
    """Ctrl or Alt held (Shift alone is not a command modifier)."""
    return bool(mods & (_MOD.ControlModifier | _MOD.AltModifier))
