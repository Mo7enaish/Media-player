"""Resolve bundled resources for both a source checkout and a PyInstaller (frozen) build."""
from __future__ import annotations

import sys
from pathlib import Path


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Folder that holds the bundled data: sys._MEIPASS when frozen, the project root otherwise."""
    if frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def assets_dir() -> Path:
    """hplayer/assets (fonts/, icons/)."""
    if frozen():
        return bundle_root() / "hplayer" / "assets"
    return Path(__file__).resolve().parent / "assets"


def app_icon_dir() -> Path:
    return assets_dir() / "icons" / "app"


def app_icon_path() -> Path:
    """Multi-size Windows .ico of the app icon."""
    return app_icon_dir() / "7enaish.ico"


def dll_dirs() -> list[Path]:
    """Folders searched for libmpv-2.dll, best first."""
    out: list[Path] = []
    if frozen():
        out.append(bundle_root())
        out.append(Path(sys.executable).parent)
    out.append(Path(__file__).resolve().parent.parent / "vendor")
    return out


def thumbs_dir() -> Path:
    """%APPDATA%\7enaish\thumbs : cache of start-screen card thumbnails."""
    import os
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "7enaish" / "thumbs"


def waveforms_dir() -> Path:
    r"""%APPDATA%\7enaish\waveforms : cache of Audio-mode peaks (one small .wf file per audio file version)."""
    import os
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "7enaish" / "waveforms"


def covers_dir() -> Path:
    r"""%APPDATA%\7enaish\covers : embedded cover art extracted from audio files (same keys as the waveforms)."""
    return waveforms_dir().parent / "covers"


def subs_cache_dir() -> Path:
    r"""%APPDATA%enaish\subs-cache : UTF-8 copies of non-UTF-8 subtitle files (the originals are never touched)."""
    return waveforms_dir().parent / "subs-cache"
