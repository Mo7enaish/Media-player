"""Verify the built exe: Windows version resource (via GetFileVersionInfoW) and the embedded icon.

  .venv\Scripts\python scripts\check_exe_props.py [exe]     exit 0 = PASS
"""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hplayer import __version__  # noqa: E402

EXE = ROOT / "dist" / "7enaishPlayer" / "7enaishPlayer.exe"
EXPECT = {"CompanyName": "Henaish", "ProductName": "7enaish Player", "FileDescription": "7enaish Player",
          "InternalName": "7enaishPlayer.exe", "OriginalFilename": "7enaishPlayer.exe",
          "LegalCopyright": "\u00a9 Henaish", "ProductVersion": __version__ + ".0", "FileVersion": __version__ + ".0"}


def read_version_strings(exe: Path) -> dict[str, str]:
    ver = ctypes.WinDLL("version")
    size = ver.GetFileVersionInfoSizeW(str(exe), None)
    if not size:
        return {}
    buf = ctypes.create_string_buffer(size)
    ver.GetFileVersionInfoW(str(exe), 0, size, buf)
    ptr, ln = ctypes.c_void_p(), wintypes.UINT()
    ver.VerQueryValueW(buf, "\VarFileInfo\Translation", ctypes.byref(ptr), ctypes.byref(ln))
    lang, cp = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD * 2)).contents
    out = {}
    for k in EXPECT:
        if ver.VerQueryValueW(buf, f"\StringFileInfo\{lang:04x}{cp:04x}\{k}", ctypes.byref(ptr), ctypes.byref(ln)):
            out[k] = ctypes.wstring_at(ptr.value, ln.value - 1)
    return out


def icon_count(exe: Path) -> int:
    return ctypes.windll.shell32.ExtractIconExW(str(exe), -1, None, None, 0)


def main() -> int:
    exe = Path(sys.argv[1]) if len(sys.argv) > 1 else EXE
    got = read_version_strings(exe)
    ok = True
    for k, v in EXPECT.items():
        good = got.get(k) == v
        ok &= good
        print(("ok   " if good else "FAIL ") + k + " = " + ascii(got.get(k)))
    n = icon_count(exe)
    ok &= n > 0
    print(("ok   " if n > 0 else "FAIL ") + f"embedded icon groups: {n}")
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
