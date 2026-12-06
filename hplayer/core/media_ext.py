"""Media file extensions shared by the Open dialog, drops and folder playlists."""
from __future__ import annotations

import os

VIDEO_EXTS = ("mkv", "mp4", "m4v", "avi", "mov", "webm", "wmv", "flv", "ts", "m2ts", "mpg", "mpeg", "ogv", "3gp")
AUDIO_EXTS = ("mp3", "flac", "m4a", "aac", "ogg", "opus", "wav", "wma", "mka", "ac3", "dts", "alac", "ape")
MEDIA_EXTS = VIDEO_EXTS + AUDIO_EXTS


def _ext(name: str) -> str:
    return os.path.splitext(name)[1][1:].lower()


def is_video(name: str) -> bool:
    return _ext(name) in VIDEO_EXTS


def is_audio(name: str) -> bool:
    return _ext(name) in AUDIO_EXTS


def is_media(name: str) -> bool:
    return _ext(name) in MEDIA_EXTS
