"""Native Windows Open dialogs (files / folder) carrying the app icon in their title bar.

Native dialogs ignore Qt window icons, so while a dialog is up a short QTimer poll finds its HWND (this process,
class '#32770', visible) and sends WM_SETICON with HICONs loaded from 7enaish.ico. Everything about the icon is
best effort: if anything is missing or fails the dialog is simply shown without it.
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog, QWidget

from hplayer.core.media_ext import MEDIA_EXTS

SUB_FILTER = "Subtitles (*.srt *.ass *.ssa *.vtt *.sub);;All files (*.*)"
MEDIA_FILTER = "Media files (" + " ".join(f"*.{e}" for e in MEDIA_EXTS) + ");;All files (*.*)"

_ICONS: dict[int, int] = {}          # pixel size -> HICON (cached; released by release_icons())
POLL_MS = 25
POLL_MAX = 200                       # ~5 s


def _load_icon(size: int) -> int:
    if size not in _ICONS:
        import ctypes

        from hplayer.paths import app_icon_path
        ico = app_icon_path()
        h = 0
        if ico.exists():
            u32 = ctypes.windll.user32
            u32.LoadImageW.restype = ctypes.c_void_p
            u32.LoadImageW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_int,
                                       ctypes.c_int, ctypes.c_uint]
            h = u32.LoadImageW(None, str(ico), 1, size, size, 0x10) or 0      # IMAGE_ICON, LR_LOADFROMFILE
        _ICONS[size] = int(h)
    return _ICONS[size]


def release_icons() -> None:
    if sys.platform != "win32":
        return
    import ctypes
    for h in _ICONS.values():
        if h:
            ctypes.windll.user32.DestroyIcon(ctypes.c_void_p(h))
    _ICONS.clear()


def dialog_windows() -> list[int]:
    """Visible '#32770' top-level windows of this process (the native common dialog)."""
    import ctypes
    from ctypes import wintypes
    u32 = ctypes.windll.user32
    pid = os.getpid()
    out: list[int] = []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, _lp):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(32)
            u32.GetClassNameW(hwnd, buf, 32)
            if buf.value == "#32770":
                out.append(int(hwnd or 0))
        return True
    u32.EnumWindows(PROC(cb), 0)
    return out


def set_window_icon(hwnd: int) -> bool:
    import ctypes
    u32 = ctypes.windll.user32
    u32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_void_p]
    u32.SendMessageW.restype = ctypes.c_void_p
    small = _load_icon(u32.GetSystemMetrics(49) or 16)       # SM_CXSMICON
    big = _load_icon(u32.GetSystemMetrics(11) or 32)         # SM_CXICON
    if not (small or big):
        return False
    if small:
        u32.SendMessageW(hwnd, 0x0080, 0, small)             # WM_SETICON, ICON_SMALL
    if big:
        u32.SendMessageW(hwnd, 0x0080, 1, big)               # ICON_BIG
    return True


class _IconPoller:
    """Started just before the (blocking) dialog call; its timer keeps firing inside the dialog's modal loop."""

    def __init__(self, parent: QWidget | None) -> None:
        self.done: set[int] = set()
        self.n = 0
        self.timer = QTimer(parent)
        self.timer.setInterval(POLL_MS)
        self.timer.timeout.connect(self.tick)

    def start(self) -> None:
        if sys.platform == "win32":
            self.timer.start()

    def stop(self) -> None:
        self.timer.stop()
        self.timer.deleteLater()

    def tick(self) -> None:
        self.n += 1
        try:
            for h in dialog_windows():
                if h not in self.done:
                    self.done.add(h)
                    set_window_icon(h)
            if self.done or self.n >= POLL_MAX:
                self.timer.stop()
        except Exception:
            self.timer.stop()


def choose_files(parent: QWidget | None, title: str = "Open", directory: str = "") -> list[str]:
    """Native multi-select file dialog; [] when cancelled."""
    poll = _IconPoller(parent)
    poll.start()
    try:
        paths, _flt = QFileDialog.getOpenFileNames(parent, title, directory, MEDIA_FILTER)
    finally:
        poll.stop()
    return [os.path.normpath(p) for p in paths]


def choose_folder(parent: QWidget | None, title: str = "Open folder", directory: str = "") -> str:
    """Native folder picker; '' when cancelled."""
    poll = _IconPoller(parent)
    poll.start()
    try:
        path = QFileDialog.getExistingDirectory(parent, title, directory)
    finally:
        poll.stop()
    return os.path.normpath(path) if path else ""


def choose_sub_file(parent: QWidget | None, title: str = "Open subtitle file", directory: str = "") -> str:
    """Native single-file dialog filtered to subtitles (+ All files); '' when cancelled."""
    poll = _IconPoller(parent)
    poll.start()
    try:
        path, _flt = QFileDialog.getOpenFileName(parent, title, directory, SUB_FILTER)
    finally:
        poll.stop()
    return os.path.normpath(path) if path else ""
