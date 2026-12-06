"""Windows Explorer name order: shlwapi.StrCmpLogicalW (fallback: natural key on other systems)."""
from __future__ import annotations

import re
import sys
from functools import cmp_to_key

_cmp = None
if sys.platform == "win32":
    try:
        import ctypes
        _f = ctypes.windll.shlwapi.StrCmpLogicalW
        _f.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p]
        _f.restype = ctypes.c_int
        _f("a", "b")                       # probe
        _cmp = _f
    except Exception:
        _cmp = None

_DIGITS = re.compile(r"(\d+)")


def _fallback_key(s: str):
    return [(0, int(p), "") if p.isdigit() else (1, 0, p.casefold()) for p in _DIGITS.split(s) if p != ""]


def compare(a: str, b: str) -> int:
    if _cmp is not None:
        return _cmp(a, b)
    ka, kb = _fallback_key(a), _fallback_key(b)
    return (ka > kb) - (ka < kb)


natural_key = cmp_to_key(compare)


def natural_sorted(names):
    return sorted(names, key=natural_key)
