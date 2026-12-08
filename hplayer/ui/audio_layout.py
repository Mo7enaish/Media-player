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
    times_y: int        # 13.15: top of the 16 px time row, the control row, and its height
    ctl_y: int
    ctl_h: int
    stage_w: int        # the stage's own width (the area minus the playlist panel while it shrinks the stage)
    stage_h: int


def _round(v: float) -> int:
    return int(math.floor(v + 0.5))


def stage_layout(w: int, h: int, fullscreen: bool = False, inset: float = 0.0,
                 compact_inset: float | None = None) -> StageLayout:
    """`w` x `h` = the video area; `inset` = the playlist panel width the stage currently gives up on the right.
    `compact_inset` = the inset the compact rule is judged on (13.2: the stage's width after the shrink); it defaults
    to `inset`, the title block passes the panel's final state while its margin is still animating."""
    ci = inset if compact_inset is None else compact_inset
    compact = (not fullscreen) and is_compact(w - ci, h)
    k = 1 if compact else 0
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
    sw = max(0, int(round(w - inset)))
    bw = max(0, sw - 2 * margin)
    # 13.15: the whole bottom stack (waveform + time row + control row) is centred in the free band under the title block
    min_h = theme.AUDIO_WAVE_MIN_H_COMPACT if compact else theme.AUDIO_WAVE_MIN_H
    frac = theme.AUDIO_WAVE_FRAC_COMPACT if compact else theme.AUDIO_WAVE_FRAC
    min_m = theme.AUDIO_STACK_MIN_MARGIN_COMPACT if compact else theme.AUDIO_STACK_MIN_MARGIN
    g1, g2, ch = theme.AUDIO_ROW_GAP_TIME[k], theme.AUDIO_ROW_GAP_CTL[k], theme.AUDIO_ROW_H[k]
    fixed = theme.AUDIO_TIME_H + g1 + g2 + ch
    bottom = top + cover
    avail = h - bottom
    bh = clamp(frac * h, min_h, cap)
    bh = _round(min(bh, max(min_h, avail - fixed - 2 * min_m)))
    y = _round(bottom + (avail - (bh + fixed)) / 2)
    times_y = y + bh + g1
    return StageLayout(compact, margin, top, cover, radius, gap, margin, y, bw, bh, bottom, times_y,
                       times_y + theme.AUDIO_TIME_H + g2, ch, sw, int(h))


def panel_shrinks(stage_w: float, panel_w: float = theme.PANEL_W) -> bool:
    """13.2: the playlist panel shrinks the stage only while at least 560 px remain; otherwise it overlaps."""
    return stage_w - panel_w >= theme.AUDIO_PANEL_SHRINK_MIN


def panel_bottom(audio: bool) -> int:
    """9.2 / 13.15: how far above the bottom the playlist panel stops (64 px in audio mode, 84 px otherwise)."""
    return theme.AUDIO_PANEL_BOTTOM if audio else theme.PANEL_BOTTOM


def time_row_span(lay: StageLayout, dpr: float = 1.0) -> tuple[float, float]:
    """Left edge of the first bar and right edge of the last bar (stage logical px): the time labels align to them."""
    bl = bar_layout(lay.box_w, dpr)
    if bl.n <= 0:
        return float(lay.box_x), float(lay.box_x + lay.box_w)
    return lay.box_x + bl.x0 / bl.dpr, lay.box_x + (bl.x0 + bl.row_w) / bl.dpr


@dataclass(frozen=True)
class RowGeometry:
    rects: dict                 # name -> (x, y, w, h) in stage coordinates
    pill_right: int             # the speed pill's right edge: 2 px left of the gear
    compact: bool


def row_geometry(lay: StageLayout, stage_w: int, playlist: bool = False, audio_visible: bool = False) -> RowGeometry:
    """Rectangles of every control of 13.15 (stage coordinates). The centre group sits on the stage's centre line; the
    volume button is the left column, the gear the right column (a 3-column grid `1fr auto 1fr`); Previous / Next
    (playlist only) flank the centre group; Audio track / Playlist sit at the top-right, the fullscreen button at the
    bottom-right corner. Always left-to-right."""
    k = 1 if lay.compact else 0
    T = theme
    sk, pp, cg = T.AUDIO_SKIP[k], T.AUDIO_PP[k], T.AUDIO_CENTER_GAP[k]
    pn, pg, sb = T.AUDIO_PN[k], T.AUDIO_PN_GAP[k], T.AUDIO_SIDE_BTN[k]
    y, rh = lay.ctl_y, lay.ctl_h

    def cy(size: int) -> int:
        return y + (rh - size) // 2

    items = [("back", sk), ("play", pp), ("fwd", sk)]
    if playlist:
        items = [("prev", pn)] + items + [("next", pn)]
    gaps = [pg if (a in ("prev",) or b in ("next",)) else cg for (a, _), (b, _) in zip(items, items[1:])]
    total = sum(sz for _, sz in items) + sum(gaps)
    x = _round(stage_w / 2 - total / 2)
    r: dict = {}
    for i, (name, sz) in enumerate(items):
        r[name] = (x, cy(sz), sz, sz)
        x += sz + (gaps[i] if i < len(gaps) else 0)
    inset = max(lay.margin, T.AUDIO_ROW_INSET[k])
    r["volume"] = (inset, cy(sb), sb, sb)
    gx = stage_w - inset - sb
    r["gear"] = (gx, cy(sb), sb, sb)
    s = T.AUDIO_SMALL_BTN
    fi = T.AUDIO_FS_INSET[k]
    r["fs"] = (stage_w - fi - s, lay.stage_h - fi - s, s, s)
    ti = T.AUDIO_TOP_INSET[k]
    tx = stage_w - ti - s
    if playlist:
        r["playlist"] = (tx, ti, s, s)
        tx -= s + T.AUDIO_TOP_GAP
    if audio_visible:
        r["audio"] = (tx, ti, s, s)
    return RowGeometry(r, gx - T.AUDIO_PILL_GAP, lay.compact)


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


# ---------------------------------------------------------------- speed menu / pill (13.15)
def menu_rect(right: int, gear_top: int, menu_w: int, natural_h: int, stage_h: int) -> tuple[int, int, int, int]:
    """(x, y, w, h) of the speed menu: right-aligned to the gear (`right` = the gear's right edge), 8 px above it, 8 px
    inside the stage. A menu taller than the room above the gear (640x360) is cut to that room (the list then scrolls
    inside; never taller than stage height - 16)."""
    bottom = gear_top - theme.AUDIO_MENU_GAP
    h = int(min(natural_h, stage_h - 2 * theme.AUDIO_MENU_INSET, bottom - theme.AUDIO_MENU_INSET))
    return right - menu_w, bottom - h, menu_w, h


def pill_text(speed: float) -> str:
    return f"{speed:g}×"


def pill_visible(speed: float) -> bool:
    """13.15: the speed pill shows only when the speed is not 1x."""
    return abs(speed - 1.0) > 1e-9
