"""The one place that decides when two paths are the same file / folder (Windows paths are case-insensitive)."""
from __future__ import annotations

import os


def norm_key(path: str) -> str:
    """Storage / lookup key of a path: os.path.normcase(os.path.realpath(path)). Case, slashes, `..`, links and 8.3 names
    do not matter; a vanished file never raises; UNC paths and drive roots work. Display text keeps the original path."""
    if not path:
        return ""
    try:
        real = os.path.realpath(path)
    except (OSError, ValueError):
        real = os.path.abspath(path)
    return os.path.normcase(real)
