"""Audio mode, pure parts (no Qt, no mpv, no PyAV): detection, peak normalisation / display curve, cache file format
and eviction, loudness at the playhead, and the seek / bar-layout maths the waveform widget needs.

Peaks
-----
`PEAK_COUNT` (2000) max-amplitude values over the whole file, each 0..1.
Normalisation (`normalize_peaks`): divide by the file's global maximum, but never by less than `NORM_FLOOR`
(0.02 = -34 dBFS). A normal track therefore reaches 1.0 at its loudest point; a silent / near-silent file
stays flat (its tiny noise is not blown up to full height). The stored / emitted peaks are these LINEAR values.
`display_curve(peaks)` compresses them for drawing (power curve, gamma 0.5 by default): quiet passages stay
visible instead of becoming slivers next to the loud ones. Use it for the bar heights; use the raw peaks for
`level_at` (it applies its own smoothing).
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass

PEAK_COUNT = 2000
NORM_FLOOR = 0.02
CACHE_MAX = 200
CACHE_VERSION = 1
_MAGIC = b"HPWF"
_HEADER = struct.Struct("<4sHHIf")        # magic, version, reserved, count, duration (<0 = unknown)

# ---------------------------------------------------------------- detection
IMAGE_CODECS = frozenset({"mjpeg", "mjpegb", "jpeg", "jpegls", "png", "bmp", "webp", "tiff", "jpeg2000", "apng"})


def _is_cover_track(t: dict) -> bool:
    """A video-type mpv track that is only a picture: album art / attached_pic / still image, or a single-frame
    image codec (mjpeg / png / bmp ...) with no real frame rate."""
    if t.get("albumart") or t.get("attached_pic") or t.get("image"):
        return True
    if str(t.get("codec") or "").lower() in IMAGE_CODECS:
        fps = t.get("demux-fps")
        try:
            return not fps or float(fps) <= 1.0
        except (TypeError, ValueError):
            return True
    return False


def is_audio_only(track_list) -> bool:
    """True when the file has an audio track and no REAL video track (embedded cover art does not count)."""
    tl = [t for t in (track_list or []) if isinstance(t, dict)]
    if not any(t.get("type") == "audio" for t in tl):
        return False
    return not any(t.get("type") == "video" and not _is_cover_track(t) for t in tl)


def has_embedded_cover(track_list) -> bool:
    """A cover picture inside the file (an external cover.jpg that mpv found next to it does not count)."""
    return any(isinstance(t, dict) and t.get("type") == "video" and _is_cover_track(t) and not t.get("external")
               for t in (track_list or []))


_TAG_KEYS = {
    "title": ("title", "tit2", "©nam", "name"),
    "artist": ("artist", "tpe1", "©art", "author", "performer", "album_artist", "albumartist", "tpe2"),
    "album": ("album", "talb", "©alb"),
}


def extract_tags(metadata) -> dict:
    """{'title','artist','album'} (str, '' when absent) from mpv's metadata dict. Keys are matched
    case-insensitively across ID3 (TIT2/TPE1/TALB), Vorbis (TITLE/ARTIST/ALBUM) and MP4 (title/artist/album)."""
    low: dict[str, str] = {}
    for k, v in (metadata or {}).items():
        if v is None:
            continue
        low.setdefault(str(k).lower(), str(v).strip())
    out = {}
    for field, names in _TAG_KEYS.items():
        out[field] = next((low[n] for n in names if low.get(n)), "")
    return out


def build_media_info(track_list, metadata) -> dict:
    """The dict PlayerEngine.media_info() returns."""
    info = extract_tags(metadata)
    info["audio_only"] = is_audio_only(track_list)
    info["has_cover"] = has_embedded_cover(track_list)
    return info


EMPTY_INFO = {"audio_only": False, "title": "", "artist": "", "album": "", "has_cover": False}


# ---------------------------------------------------------------- peaks
def pool_max(values, n: int) -> list[float]:
    """Max-pool `values` down to at most n items (fewer values than n are returned unchanged)."""
    v = list(values)
    m = len(v)
    if m <= n or n <= 0:
        return v
    return [max(v[i * m // n:max(i * m // n + 1, (i + 1) * m // n)]) for i in range(n)]


def normalize_peaks(raw, floor: float = NORM_FLOOR) -> list[float]:
    """Linear 0..1: raw / max(global max, floor). `raw` values are linear amplitudes (1.0 = full scale)."""
    r = [min(1.0, max(0.0, float(x))) if x == x else 0.0 for x in raw]
    if not r:
        return []
    top = max(max(r), floor)
    return [min(1.0, x / top) for x in r]


def display_curve(peaks, gamma: float = 0.5) -> list[float]:
    """Compress normalised peaks for drawing: p ** gamma (0.5 = sqrt). 0 stays 0, 1 stays 1."""
    return [max(0.0, min(1.0, p)) ** gamma for p in peaks]


# ---------------------------------------------------------------- cache keys / file format
def file_id(path: str) -> str:
    return hashlib.sha1(path.encode("utf-8", "surrogatepass")).hexdigest()[:12]


def path_key(path: str, size: int, mtime: float) -> str:
    """Identity of one version of one file: changes when the path, size or mtime change."""
    raw = f"{path}|{size}|{mtime!r}|v{CACHE_VERSION}"
    return hashlib.sha1(raw.encode("utf-8", "surrogatepass")).hexdigest()[:20]


def cache_filename(path: str, key: str, ext: str = "wf") -> str:
    return f"{file_id(path)}_{key}.{ext}"


def stale_for_file(names: list[str], path: str, filename: str) -> list[str]:
    """Cache files of the same path that are not `filename` (older size / mtime)."""
    pre = file_id(path) + "_"
    return [n for n in names if n.startswith(pre) and n != filename]


def evict(files: list[tuple[str, float]], cap: int = CACHE_MAX) -> list[str]:
    """files = (name, mtime). Names to delete so that at most `cap` remain (oldest first)."""
    if len(files) <= cap:
        return []
    old = sorted(files, key=lambda f: (f[1], f[0]))
    return [n for n, _m in old[:len(files) - cap]]


def encode_peaks(peaks, duration: float | None) -> bytes:
    """Header (magic, version, count, duration) + count x uint16 (0..65535 = 0..1)."""
    q = [int(round(max(0.0, min(1.0, p)) * 65535)) for p in peaks]
    d = float(duration) if duration and duration > 0 else -1.0
    return _HEADER.pack(_MAGIC, CACHE_VERSION, 0, len(q), d) + struct.pack(f"<{len(q)}H", *q)


def decode_peaks(data: bytes) -> tuple[list[float], float | None] | None:
    """(peaks, duration|None) or None when the data is not a valid cache file of this version."""
    try:
        if len(data) < _HEADER.size:
            return None
        magic, ver, _r, n, dur = _HEADER.unpack_from(data, 0)
        if magic != _MAGIC or ver != CACHE_VERSION or len(data) != _HEADER.size + 2 * n or n <= 0:
            return None
        q = struct.unpack_from(f"<{n}H", data, _HEADER.size)
        return [x / 65535.0 for x in q], (dur if dur > 0 else None)
    except (struct.error, ValueError):
        return None


# ---------------------------------------------------------------- loudness at the playhead
@dataclass
class LevelState:
    """Smoothing memory of level_at (one per widget)."""
    value: float = 0.0


def level_at(peaks, position: float, duration: float | None, state: LevelState | None = None, *,
             window: int = 3, attack: float = 0.6, release: float = 0.12) -> float:
    """Smoothed 0..1 loudness near the playhead, from the precomputed (normalised) peaks.

    Target = triangular-weighted mean of the peaks within +-`window` bars of the playhead bar. The returned
    value follows the target with a one-pole filter per CALL (call it at a steady rate, e.g. every UI tick):
    rising uses `attack`, falling uses `release` (0 = frozen, 1 = no smoothing). `state` carries the previous
    value between calls; without it the raw target is returned."""
    if not peaks or not duration or duration <= 0:
        target = 0.0
    else:
        n = len(peaks)
        centre = max(0, min(n - 1, int(position / duration * n)))
        num = den = 0.0
        for d in range(-window, window + 1):
            i = centre + d
            if 0 <= i < n:
                w = window + 1 - abs(d)
                num += peaks[i] * w
                den += w
        target = num / den if den else 0.0
    target = max(0.0, min(1.0, target))
    if state is None:
        return target
    coef = attack if target > state.value else release
    state.value += (target - state.value) * max(0.0, min(1.0, coef))
    return state.value


# ---------------------------------------------------------------- live loudness (Audio mode pulse)
# Changed at the user's request 2026-12-06: the pulse follows LIVE loudness measured by an mpv audio filter
# (lavfi astats, overall RMS in dB, ~25 readings per second), not the cached peaks. `level_at` above is kept for the
# shape-only maths (and its tests); the pulse uses db_to_level + LevelEnvelope.
LEVEL_FLOOR_DB = -60.0        # at or below: 0
LEVEL_CEIL_DB = -10.0         # at or above: 1 (loud music has an overall RMS around -10 .. -14 dB)
LEVEL_KEY = "lavfi.astats.Overall.RMS_level"


def db_to_level(db, floor: float = LEVEL_FLOOR_DB, ceil: float = LEVEL_CEIL_DB) -> float:
    """dB -> 0..1 (linear in dB between floor and ceil). '-inf', nan and junk -> 0."""
    try:
        v = float(db)
    except (TypeError, ValueError):
        return 0.0
    if v != v or v <= floor:
        return 0.0
    return min(1.0, (v - floor) / (ceil - floor))


def parse_level(meta) -> float | None:
    """0..1 loudness from mpv's af-metadata map ({} / None / no key -> None: no reading yet)."""
    if not isinstance(meta, dict) or LEVEL_KEY not in meta:
        return None
    return db_to_level(meta[LEVEL_KEY])


class LevelEnvelope:
    """Fast-attack / slow-release one-pole envelope in TIME (call with the frame's dt in ms, any rate)."""
    __slots__ = ("attack_ms", "release_ms", "value")

    def __init__(self, attack_ms: float, release_ms: float) -> None:
        self.attack_ms, self.release_ms, self.value = attack_ms, release_ms, 0.0

    def step(self, target: float, dt_ms: float) -> float:
        tau = self.attack_ms if target > self.value else self.release_ms
        self.value += (target - self.value) * (1.0 - math.exp(-max(0.0, dt_ms) / tau))
        if self.value < 0.002 and target <= 0.0:
            self.value = 0.0
        return self.value


# ---------------------------------------------------------------- seek mapping / bar layout (UI maths)
def x_to_time(x: float, width: float, duration: float | None, margin: float = 0.0) -> float:
    """Pixel x on a waveform `width` wide (a `margin` at each end is not part of the track) -> seconds, clamped."""
    usable = width - 2 * margin
    if not duration or duration <= 0 or usable <= 0:
        return 0.0
    return max(0.0, min(1.0, (x - margin) / usable)) * duration


def time_to_x(t: float, width: float, duration: float | None, margin: float = 0.0) -> float:
    usable = width - 2 * margin
    if not duration or duration <= 0 or usable <= 0:
        return float(margin)
    return margin + max(0.0, min(1.0, t / duration)) * usable


def bar_count(width: float, bar_w: float = 3, gap: float = 2) -> int:
    """How many bars of `bar_w` with `gap` between them fit in `width` (same unit; HiDPI: pass device px)."""
    if width <= 0 or bar_w <= 0:
        return 0
    return max(1, int((width + gap) // (bar_w + gap)))


def bars_for_width(width: float, peaks, bar_w: float = 3, gap: float = 2) -> list[float]:
    """Bar heights (0..1) for a waveform `width` wide. More peaks than bars: max-pooled (a short spike survives);
    fewer (short file): each bar repeats the peak under it (step upsampling, no interpolation). No peaks: flat zeros."""
    n = bar_count(width, bar_w, gap)
    p = list(peaks or [])
    if n == 0:
        return []
    if not p:
        return [0.0] * n
    m = len(p)
    if m >= n:
        return pool_max(p, n)
    return [p[min(m - 1, i * m // n)] for i in range(n)]


def bar_index_at(x: float, width: float, peaks_len: int, margin: float = 0.0) -> int:
    """Index into the peaks under pixel x (for hover)."""
    if peaks_len <= 0:
        return 0
    usable = width - 2 * margin
    if usable <= 0:
        return 0
    f = max(0.0, min(1.0, (x - margin) / usable))
    return min(peaks_len - 1, int(math.floor(f * peaks_len)))
