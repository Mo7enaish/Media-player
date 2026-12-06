"""Audio mode stage maths (spec 13), no Qt: layout rules, bar layout in DEVICE pixels, title text rules, pulse falloff.

All stage geometry is in logical pixels relative to the video area. The bar row is laid out in device pixels
(`BarLayout`): 3 logical px bars with 2 px gaps scaled by the device pixel ratio, every edge snapped to a whole
device pixel.
"""
from __future__ import annotations

import math
import os
import unicodedata
from dataclasses import dataclass

from hplayer.core import waveform as W
from hplayer.ui import theme

EPS = 1e-6


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def is_compact(w: float, h: float) -> bool:
    return w < theme.AUDIO_COMPACT_W or h < theme.AUDIO_COMPACT_H


@dataclass(frozen=True)
class StageLayout:
    compact: bool
    margin: int
    block_top: int
    cover: int
    cover_radius: int
    gap: int
    box_x: int          # waveform box (logical px in the stage)
    box_y: int
    box_w: int
    box_h: int
    block_bottom: int


def stage_layout(w: int, h: int, fullscreen: bool = False, inset: float = 0.0) -> StageLayout:
    """`w` x `h` = the video area; `inset` = the playlist panel width the stage currently gives up on the right."""
    compact = (not fullscreen) and is_compact(w, h)
    if fullscreen:
        margin = int(round(clamp(theme.AUDIO_FS_MARGIN_PCT * w, theme.AUDIO_MARGIN, theme.AUDIO_FS_MARGIN_MAX)))
        top = int(round(max(theme.AUDIO_BLOCK_TOP, theme.AUDIO_FS_TOP_PCT * h)))
        cap = theme.AUDIO_WAVE_MAX_H_FS
    else:
        margin = theme.AUDIO_MARGIN_COMPACT if compact else theme.AUDIO_MARGIN
        top = theme.AUDIO_BLOCK_TOP_COMPACT if compact else theme.AUDIO_BLOCK_TOP
        cap = theme.AUDIO_WAVE_MAX_H
    cover = theme.AUDIO_COVER_COMPACT if compact else theme.AUDIO_COVER
    radius = theme.AUDIO_COVER_RADIUS_COMPACT if compact else theme.AUDIO_COVER_RADIUS
    gap = theme.AUDIO_COVER_GAP_COMPACT if compact else theme.AUDIO_COVER_GAP
    bw = max(0, int(round(w - inset - 2 * margin)))
    bh = int(round(clamp(theme.AUDIO_WAVE_FRAC * h, theme.AUDIO_WAVE_MIN_H, cap)))
    bottom = top + cover
    tl_top = h - theme.AUDIO_TL_ROW
    y = int(round((bottom + tl_top) / 2 - bh / 2))
    y = max(min(y, tl_top - theme.AUDIO_WAVE_TL_GAP - bh), bottom)
    return StageLayout(compact, margin, top, cover, radius, gap, margin, y, bw, bh, bottom)


def panel_shrinks(stage_w: float, panel_w: float = theme.PANEL_W) -> bool:
    """13.2: the playlist panel shrinks the stage only while at least 480 px remain; otherwise it overlaps."""
    return stage_w - panel_w >= theme.AUDIO_PANEL_SHRINK_MIN


# ---------------------------------------------------------------- bar layout (device pixels)
@dataclass(frozen=True)
class BarLayout:
    n: int
    dpr: float
    box_dev: int        # box width in device px
    x0: int             # device px of the first bar's left edge inside the box
    pitch: float        # device px between bar starts (5 * dpr)
    bar: float          # device px bar width (3 * dpr)
    row_w: float        # n * pitch - gap, device px

    def left(self, i: int) -> int:
        return self.x0 + int(round(i * self.pitch))

    def right(self, i: int) -> int:
        return self.x0 + int(round(i * self.pitch + self.bar))

    def x_to_time(self, x_dev: float, duration: float | None) -> float:
        return W.x_to_time(x_dev - self.x0, self.row_w, duration)

    def time_to_x(self, t: float, duration: float | None) -> int:
        """Device px (relative to the box) of the playhead edge, snapped to a whole device pixel."""
        return self.x0 + int(round(W.time_to_x(t, self.row_w, duration)))

    def bar_at(self, x_dev: float) -> int:
        if self.n <= 0:
            return -1
        return int(clamp(math.floor((x_dev - self.x0) / self.pitch), 0, self.n - 1))


def bar_layout(box_w: float, dpr: float = 1.0) -> BarLayout:
    dpr = dpr if dpr and dpr > 0 else 1.0
    box_dev = max(0, int(math.floor(box_w * dpr + 0.5)))
    bar, gap = theme.AUDIO_BAR_W * dpr, theme.AUDIO_BAR_GAP * dpr
    n = W.bar_count(box_dev + EPS, bar, gap) if box_dev > 0 else 0
    pitch = bar + gap
    row_w = n * pitch - gap
    x0 = int(round((box_dev - row_w) / 2)) if n else 0
    return BarLayout(n, dpr, box_dev, x0, pitch, bar, row_w)


def bar_heights(layout: BarLayout, peaks) -> list[float]:
    """0..1 bar heights (max-pooled peaks, then gamma 0.8) for `layout`; flat zeros without peaks."""
    if layout.n <= 0:
        return []
    raw = W.bars_for_width(layout.box_dev + EPS, peaks, layout.bar, theme.AUDIO_BAR_GAP * layout.dpr)
    return W.display_curve(raw, theme.AUDIO_GAMMA)


def pulse_weight(d_bars: float) -> float:
    """13.8 falloff: 0.5 + 0.5 cos(pi d / 7) inside 6 bars of the playhead, 0 outside."""
    d = abs(d_bars)
    if d > theme.AUDIO_PULSE_RADIUS:
        return 0.0
    return 0.5 + 0.5 * math.cos(math.pi * d / theme.AUDIO_PULSE_FALLOFF)


def grow_progress(elapsed_ms: float, i: int, n: int) -> float:
    """Linear 0..1 progress of bar i of n: it starts i/n x 300 ms after the first and runs 300 ms."""
    start = (i / n if n else 0.0) * theme.AUDIO_GROW_STAGGER_MS
    return clamp((elapsed_ms - start) / theme.AUDIO_GROW_BAR_MS, 0.0, 1.0)


GROW_TOTAL_MS = theme.AUDIO_GROW_STAGGER_MS + theme.AUDIO_GROW_BAR_MS


# ---------------------------------------------------------------- title block text (13.4 / 13.5)
def title_lines(info: dict, path: str | None) -> tuple[str, str]:
    """(title, second line). Title = tag title, else the file name without extension; second line = artist . album
    (one of them alone without a separator); no tags at all = no second line."""
    info = info or {}
    title = (info.get("title") or "").strip()
    if not title:
        title = os.path.splitext(os.path.basename(path or ""))[0]
    parts = [p for p in ((info.get("artist") or "").strip(), (info.get("album") or "").strip()) if p]
    return title, " \u00b7 ".join(parts)


def first_strong_rtl(text: str) -> bool:
    """Direction by the first strong character (Latin = LTR, Arabic / Hebrew = RTL); no strong character = LTR."""
    for ch in text:
        b = unicodedata.bidirectional(ch)
        if b == "L":
            return False
        if b in ("R", "AL"):
            return True
    return False
