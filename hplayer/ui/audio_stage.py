"""Audio mode stage (UI spec 13): title block (cover, title, artist . album) and the waveform seek surface, painted
as children of the video area over the black GL surface. No graphics effects: every fade is a painted alpha.

* `AudioStage` (mouse transparent, so clicks / double clicks / holds on the rest of the stage reach the video surface)
  paints the title block and owns the layout, the data (peaks, cover) and the states (computing, ready, failed).
* `WaveformWidget` (a sibling, only as big as the waveform hit box) paints the bars and takes the mouse: hover,
  click-to-seek, drag-to-scrub, live pulse. Bars are laid out in DEVICE pixels (`audio_layout.BarLayout`).
* `AudioControlRow` (13.15, `audio_controls.py`): the time row and the never-hiding control row under the waveform, laid
  out here together with the waveform (one stack, `audio_layout.stage_layout`).
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QPixmap, QTextOption
from PySide6.QtWidgets import QWidget

from hplayer.core import waveform as W
from hplayer.core.timefmt import format_time
from hplayer.ui import audio_layout as AL
from hplayer.ui.audio_controls import AudioControlRow
from hplayer.ui import motion, theme
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon
from hplayer.ui.timeline import DRAG_THRESHOLD_PX, TimeTip


def _rgb(c: QColor) -> tuple[float, float, float]:
    return c.redF(), c.greenF(), c.blueF()


ACC, MUT, TXT, TRK = _rgb(theme.ACCENT), _rgb(theme.MUTED), _rgb(theme.TEXT), _rgb(theme.TRACK)


def _mix(a, b, t: float):
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t)


_PLAYED = (*ACC, 1.0)
_PLAYED_HOT = (*ACC, theme.AUDIO_HOVER_PLAYED_ALPHA)
_UNPLAYED = (*MUT, theme.AUDIO_UNPLAYED_ALPHA)
_UNPLAYED_HOT = (*MUT, theme.AUDIO_HOVER_UNPLAYED_ALPHA)
_UNDER = (*TXT, theme.AUDIO_HOVER_BAR_ALPHA)
_FLAT = (*TRK, 1.0)


class WaveformWidget(QWidget):
    """The bars + the seek surface. Geometry = the hit box (bars' x range +- half a gap, box height +- 16 px)."""
    seek_requested = Signal(float)
    drag_started = Signal()
    drag_moved = Signal(float)
    drag_finished = Signal(float)
    hover_changed = Signal(bool)
    pressed = Signal()
    pointer_moved = Signal(float, float)      # x in stage coordinates (clamped to the bars), time under the pointer
    pointer_left = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cursor_hidden = False
        # ---- data
        self._box = (0, 0, 0, 0)                 # x, y, w, h in stage coordinates
        self._bl = AL.bar_layout(0, 1.0)
        self._peaks: list[float] | None = None
        self._amps: list[float] = []
        self._xl: list[float] = []               # widget-local logical x of every bar (left / right)
        self._xr: list[float] = []
        self._ld: list[int] = []                 # the same in device px relative to the box (for the playhead split)
        self._rd: list[int] = []
        self._ox = 0.0                           # widget-local logical x of the box's left edge
        self._half = 0.0
        self._cy = 0.0
        self._dpr = 1.0
        # ---- state
        self.mode = "flat"                       # flat (computing / failed) | grow | ready
        self._dur: float | None = None
        self._t = 0.0
        self._ended = False
        self._playing = False
        self._speed = 1.0
        self._px = 0                             # playhead, device px relative to the box
        self._pbar = -1
        self._dragging = False
        self._pressed = False
        self._press_x = 0.0
        self._grow = motion.Tween(1.0, self.update, self._grow_done)
        self._shrink = motion.Tween(0.0, self.update)
        self.fade = motion.Tween(1.0, self.update)
        # ---- hover (per-bar tint, one animation clock)
        self._hover_bar = -1
        self._hovering = False
        self._rf: list[float] = []               # range tint: from / to / current
        self._rt: list[float] = []
        self._rc: list[float] = []
        self._uf: list[float] = []               # under-pointer tint
        self._ut: list[float] = []
        self._uc: list[float] = []
        self._anim_idx: list[int] = []
        self._hv = motion.Tween(1.0, self._on_hv)
        # ---- pulse
        self._env = W.LevelEnvelope(theme.AUDIO_PULSE_ATTACK_MS, theme.AUDIO_PULSE_RELEASE_MS)
        self._level = 0.0                        # latest live reading 0..1 (engine.level, ~25 Hz)
        self._level_age = 0.0                    # ms since it arrived
        self.pulse = 0.0
        self._ticker = motion.Ticker(self._frame)

    # ================= data =================
    def dpr(self) -> float:
        return self.devicePixelRatioF()

    def set_box(self, x: int, y: int, w: int, h: int) -> None:
        """Place the waveform box (stage coordinates); recomputes the bars for its width at the current ratio."""
        self._box = (x, y, w, h)
        self.relayout()

    def relayout(self) -> None:
        x, y, w, h = self._box
        dpr = self._dpr = self.dpr()
        bl = self._bl = AL.bar_layout(w, dpr)
        if bl.n <= 0:
            self.setGeometry(x, y, 0, 0)
            self._amps, self._xl, self._xr, self._ld, self._rd = [], [], [], [], []
            return
        left = x + int(math.floor(bl.x0 / dpr)) - 1
        right = x + int(math.ceil((bl.x0 + bl.row_w) / dpr)) + 1
        pad = theme.AUDIO_HIT_PAD_Y
        self.setGeometry(left, y - pad, right - left, h + 2 * pad)
        self._ox = x - left
        self._half = h / 2.0
        self._cy = pad + h / 2.0
        self._ld = [bl.left(i) for i in range(bl.n)]
        self._rd = [bl.right(i) for i in range(bl.n)]
        self._xl = [self._ox + d / dpr for d in self._ld]
        self._xr = [self._ox + d / dpr for d in self._rd]
        self._amps = AL.bar_heights(bl, self._peaks) if self._peaks else [0.0] * bl.n
        for a in ("_rf", "_rt", "_rc", "_uf", "_ut", "_uc"):
            setattr(self, a, [0.0] * bl.n)
        self._anim_idx = []
        self._hv.set(1.0)
        self._px = self._playhead_px()
        self._pbar = bl.bar_at(self._px) if (self._dur or self._ended) else -1
        self._hover_bar = -1
        self.update()

    def set_peaks(self, peaks: list[float] | None, animate: bool = True) -> None:
        self._peaks = list(peaks) if peaks else None
        self._shrink.set(0.0)
        self._amps = AL.bar_heights(self._bl, self._peaks) if (self._peaks and self._bl.n) else [0.0] * self._bl.n
        if not self._peaks:
            self.mode = "flat"
        elif animate and motion.driver().enabled:
            self.mode = "grow"
            self._grow.set(0.0)
            self._grow.go(1.0, AL.GROW_TOTAL_MS, motion.LINEAR)
        else:
            self.mode = "ready"
            self._grow.set(1.0)
        self._retarget()
        self._sync_ticker()
        self.update()

    def _grow_done(self) -> None:
        if self._grow.value >= 1.0 and self.mode == "grow":
            self.mode = "ready"
            self._sync_ticker()

    def reset_flat(self) -> None:
        """New file: back to the flat line at once (no peaks)."""
        self._peaks = None
        self._shrink.set(0.0)
        self._grow.set(0.0)
        self.mode = "flat"
        self._amps = [0.0] * self._bl.n
        self.pulse = 0.0
        self._env.value = 0.0
        self._level = 0.0
        self._t = 0.0
        self._ended = False
        self._dur = None
        self._playing = False
        self._ticker.stop()
        self._clear_hover()
        self.fade.set(1.0)
        self._px = self._playhead_px()
        self._pbar = -1
        self.update()

    def begin_shrink(self) -> None:
        """Bars back to the flat line (160 ms, exit); the old peaks stay until the next file resets us."""
        if self.mode in ("grow", "ready") and self._peaks:
            if self.mode == "grow":
                self._grow.set(1.0)
                self.mode = "ready"
            self._shrink.set(0.0)
            self._shrink.go(1.0, theme.AUDIO_SHRINK_MS, motion.EXIT)
        self._ticker.stop()
        self.pulse = 0.0
        self._env.value = 0.0

    # ================= playhead =================
    def _playhead_px(self) -> int:
        bl = self._bl
        if bl.n <= 0:
            return 0
        if self._ended:
            return bl.x0 + int(round(bl.row_w))
        return bl.time_to_x(self._t, self._dur)

    def set_time(self, t: float, duration: float | None, playing: bool = False, speed: float = 1.0,
                 ended: bool = False, jump: bool = False) -> None:
        """Position report. `jump` = a seek / drag: no smoothing against the extrapolated playhead."""
        self._dur = duration if duration and duration > 0 else None
        self._playing, self._speed, self._ended = playing, speed or 1.0, ended
        if playing and not jump and not self._dragging and abs(t - self._t) < 0.3:
            self._t += 0.5 * (t - self._t)
        else:
            self._t = max(0.0, t)
        self._moved(jump)
        self._sync_ticker()

    def time(self) -> float:
        return self._t

    def _moved(self, everything: bool = False) -> None:
        px = self._playhead_px()
        if px == self._px and not everything:
            return
        old = self._px
        self._px = px
        bl = self._bl
        if bl.n <= 0:
            return
        pb = bl.bar_at(px) if (self._dur or self._ended) else -1
        if pb != self._pbar:
            self._pbar = pb
            self._retarget()
        if everything or abs(px - old) > bl.pitch * 3:
            self.update()
        else:
            self._update_around(px)

    def _update_around(self, px: int) -> None:
        bl = self._bl
        if bl.n <= 0:
            return
        r = theme.AUDIO_PULSE_RADIUS + 2
        pos = (px - bl.x0) / bl.pitch
        a = max(0, min(bl.n - 1, int(pos) - r))
        b = max(0, min(bl.n - 1, int(pos) + r))
        x0 = int(self._xl[a]) - 2
        x1 = int(self._xr[b]) + 3
        self.update(x0, 0, x1 - x0, self.height())

    # ================= pulse =================
    def pulse_allowed(self) -> bool:
        if not (self._playing and not self._ended and self.mode == "ready" and self._peaks and not self._dragging
                and motion.driver().enabled and self.isVisible()):
            return False
        w = self.window()
        return not (w is not None and w.isMinimized())

    def on_level(self, v: float) -> None:
        """A live loudness reading (0..1) from the engine's level meter (~25 per second). The 60 fps frame smooths it
        with the attack / release envelope, which also interpolates between readings."""
        self._level = max(0.0, min(1.0, v))
        self._level_age = 0.0

    def _sync_ticker(self) -> None:
        if self.pulse_allowed() or (self.pulse > 0.002 and motion.driver().enabled):
            self._ticker.start()
        elif self._ticker.running and self.pulse <= 0.002:
            self._ticker.stop()

    def _frame(self, dt: float) -> None:
        """One driver frame (60 fps while playing): advance the playhead, smooth the loudness, repaint near the playhead."""
        dt = max(0.0, min(dt, 100.0))
        allowed = self.pulse_allowed()
        if self._playing and not self._dragging and self._dur and not self._ended:
            self._t = min(self._dur, self._t + dt / 1000.0 * self._speed)
        if allowed:
            self._level_age += dt
            target = self._level if self._level_age < theme.AUDIO_PULSE_STALE_MS else 0.0
        else:
            target = 0.0
        if allowed or self.pulse > 0.0:
            self.pulse = self._env.step(target, dt)
        px = self._playhead_px()
        self._px = px
        pb = self._bl.bar_at(px) if (self._dur and self._bl.n) else -1
        if pb != self._pbar:
            self._pbar = pb
            self._retarget()
        if self.pulse > 0.0 or allowed:
            self._update_around(px)
        if not allowed and self.pulse <= 0.0:
            self._ticker.stop()

    # ================= hover tint =================
    def _retarget(self) -> None:
        n = self._bl.n
        if n <= 0 or not self._rt:
            return
        hb, pb = self._hover_bar, self._pbar
        lo = hi = -1
        on = self.mode != "flat"
        if on and hb >= 0 and pb >= 0:
            lo, hi = (hb, pb) if hb < pb else (pb, hb)
        rt, ut, rf, uf, rc, uc = self._rt, self._ut, self._rf, self._uf, self._rc, self._uc
        changed = []
        for i in range(n):
            tr = 1.0 if (lo >= 0 and lo <= i <= hi) else 0.0
            tu = 1.0 if (on and i == hb) else 0.0
            if tr != rt[i] or tu != ut[i]:
                rf[i], uf[i] = rc[i], uc[i]
                rt[i], ut[i] = tr, tu
                changed.append(i)
        if not changed:
            return
        if self._anim_idx:
            seen = set(changed)
            changed += [i for i in self._anim_idx if i not in seen]
        self._anim_idx = changed
        self._hv.set(0.0)
        self._hv.go(1.0, theme.AUDIO_HOVER_MS, motion.LINEAR)
        self.update()

    def _on_hv(self) -> None:
        p = self._hv.value
        rf, rt, rc, uf, ut, uc = self._rf, self._rt, self._rc, self._uf, self._ut, self._uc
        for i in self._anim_idx:
            rc[i] = rf[i] + (rt[i] - rf[i]) * p
            uc[i] = uf[i] + (ut[i] - uf[i]) * p
        if p >= 1.0:
            self._anim_idx = []
        self.update()

    def _clear_hover(self) -> None:
        self._hovering = False
        self._hover_bar = -1
        self._retarget()

    # ================= painting =================
    def paintEvent(self, e) -> None:
        bl = self._bl
        n = bl.n
        if n <= 0 or self.fade.value <= 0.0 or not self._amps:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setOpacity(self.fade.value)
        r = e.rect()
        dpr = self._dpr
        i0 = max(0, bl.bar_at((r.left() - self._ox) * dpr) - 1)
        i1 = min(n - 1, bl.bar_at((r.right() + 1 - self._ox) * dpr) + 1)
        flat = self.mode == "flat"
        px = self._px
        pxl = self._ox + px / dpr
        half_box, cy = self._half, self._cy
        grow_ms = self._grow.value * AL.GROW_TOTAL_MS if self.mode == "grow" else AL.GROW_TOTAL_MS
        keep = 1.0 - motion.EXIT(self._shrink.value) if self._shrink.value > 0.0 else 1.0
        pulse = self.pulse
        pos_b = (px - bl.x0) / bl.pitch
        pr = theme.AUDIO_PULSE_RADIUS
        pmax = theme.AUDIO_PULSE_MAX
        minh = theme.AUDIO_BAR_MIN_HALF
        rad = theme.AUDIO_BAR_RADIUS
        col = QColor()
        rect = QRectF()
        amps, xl, xr, ld, rd, rc, uc = self._amps, self._xl, self._xr, self._ld, self._rd, self._rc, self._uc
        grow = self.mode == "grow"
        height = self.height()
        for i in range(i0, i1 + 1):
            if flat:
                half = minh
                un = pl = _FLAT
            else:
                g = motion.ENTER(AL.grow_progress(grow_ms, i, n)) if grow else 1.0
                half = amps[i] * half_box * g * keep
                if pulse > 0.002:
                    d = (i + 0.3) - pos_b
                    if -pr <= d <= pr:
                        half *= 1.0 + pmax * pulse * (0.5 + 0.5 * math.cos(math.pi * d / theme.AUDIO_PULSE_FALLOFF))
                half = min(half_box, max(minh, half))
                un = _mix(_UNPLAYED, _UNPLAYED_HOT, rc[i])
                pl = _mix(_PLAYED, _PLAYED_HOT, rc[i])
                if uc[i] > 0.0:
                    un = _mix(un, _UNDER, uc[i])
                    pl = _mix(pl, _UNDER, uc[i])
            x0, x1 = xl[i], xr[i]
            rect.setRect(x0, cy - half, x1 - x0, half * 2)
            if flat or ld[i] >= px:
                col.setRgbF(*un)
                p.setBrush(col)
                p.drawRoundedRect(rect, rad, rad)
            elif rd[i] <= px:
                col.setRgbF(*pl)
                p.setBrush(col)
                p.drawRoundedRect(rect, rad, rad)
            else:                                  # the playhead edge passes through this bar: exact clip
                p.save()
                p.setClipRect(QRectF(x0, 0, pxl - x0, height))
                col.setRgbF(*pl)
                p.setBrush(col)
                p.drawRoundedRect(rect, rad, rad)
                p.setClipRect(QRectF(pxl, 0, x1 - pxl, height))
                col.setRgbF(*un)
                p.setBrush(col)
                p.drawRoundedRect(rect, rad, rad)
                p.restore()

    # ================= mouse =================
    def set_cursor_hidden(self, hidden: bool) -> None:
        self._cursor_hidden = hidden
        self._apply_cursor()

    def _apply_cursor(self) -> None:
        if self._cursor_hidden:
            self.setCursor(Qt.CursorShape.BlankCursor)
        else:
            self.setCursor(Qt.CursorShape.SizeHorCursor if self._dragging else Qt.CursorShape.PointingHandCursor)

    def _dev_x(self, x: float) -> float:
        return (x - self._ox) * self._dpr

    def time_at(self, x: float) -> float:
        """Time under widget-local logical x (clamped to the first / last bar)."""
        return self._bl.x_to_time(self._dev_x(x), self._dur)

    def seek_time_at(self, x: float) -> float:
        """The time a click / drag at widget-local x seeks to: `time_at`, but never closer than 1 s to the end (a seek
        to exactly the duration is EOF and auto-advances a playlist; QA #8) and never below 0."""
        t = self.time_at(x)
        if self._dur:
            t = min(t, self._dur - theme.AUDIO_SEEK_END_GUARD_S)
        return max(0.0, t)

    def _stage_x(self, x: float) -> float:
        bl = self._bl
        dx = max(float(bl.x0), min(bl.x0 + bl.row_w, self._dev_x(x)))
        return self._box[0] + dx / self._dpr

    def enterEvent(self, e) -> None:
        self._hovering = True
        self.hover_changed.emit(True)

    def leaveEvent(self, e) -> None:
        if self._dragging:
            return
        self._clear_hover()
        self.hover_changed.emit(False)
        self.pointer_left.emit()

    def _hover_to(self, x: float) -> None:
        hb = self._bl.bar_at(self._dev_x(x))
        if hb != self._hover_bar:
            self._hover_bar = hb
            self._retarget()
        self.pointer_moved.emit(self._stage_x(x), self.time_at(x))

    def mouseMoveEvent(self, e) -> None:
        x = e.position().x()
        if not self._hovering:
            self._hovering = True
            self.hover_changed.emit(True)
        self._hover_to(x)
        if self._pressed:
            if not self._dragging and abs(x - self._press_x) >= DRAG_THRESHOLD_PX:
                self._dragging = True
                self._apply_cursor()
                self._ticker.stop()
                self.pulse = 0.0
                self._env.value = 0.0
                self.drag_started.emit()
            if self._dragging:
                self._t = self.time_at(x)                  # the playhead follows the pointer exactly
                self._moved(True)
                self.drag_moved.emit(self.seek_time_at(x))
        e.accept()

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        self._pressed = True
        self._press_x = e.position().x()
        self.pressed.emit()
        e.accept()

    def mouseDoubleClickEvent(self, e) -> None:
        self.mousePressEvent(e)                # no fullscreen, no hold: a second press is just another seek press

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton or not self._pressed:
            e.ignore()
            return
        self._pressed = False
        x = e.position().x()
        t = self.seek_time_at(x)
        if self._dragging:
            self._dragging = False
            self._apply_cursor()
            self._t = t
            self._moved(True)
            self.drag_finished.emit(t)
            self._sync_ticker()
        elif self._dur:
            self._t = t
            self._moved(True)
            self.seek_requested.emit(t)
        if not self.rect().contains(e.position().toPoint()):
            self._clear_hover()
            self.hover_changed.emit(False)
            self.pointer_left.emit()
        e.accept()

    @property
    def dragging(self) -> bool:
        return self._dragging

    def bar_layout(self) -> AL.BarLayout:
        return self._bl

    def box(self) -> tuple[int, int, int, int]:
        return self._box


class _TextTip(QWidget):
    """Full title + second line (13.4): the 3.1 tooltip style, weight 400, max width 420."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._f = font(theme.TL_TIP_PX, 400)
        self._text = ""
        self._rtl = False
        self.hide()

    def set_text(self, text: str, rtl: bool) -> None:
        self._text = text
        self._rtl = rtl
        pad = theme.TL_TIP_PAD_X
        maxw = theme.AUDIO_TITLE_TIP_MAX_W - 2 * pad - 2
        br = QFontMetrics(self._f).boundingRect(0, 0, maxw, 10000, int(Qt.TextFlag.TextWordWrap), text)
        self.resize(br.width() + 2 * pad + 2, max(theme.TL_TIP_H, br.height() + 12))
        self.update()

    def text(self) -> str:
        return self._text

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(theme.BORDER, 1))
        p.setBrush(theme.SURFACE)
        p.drawRoundedRect(r, theme.TL_TIP_RADIUS, theme.TL_TIP_RADIUS)
        p.setPen(theme.TEXT)
        p.setFont(self._f)
        opt = QTextOption((Qt.AlignmentFlag.AlignRight if self._rtl else Qt.AlignmentFlag.AlignLeft)
                          | Qt.AlignmentFlag.AlignAbsolute)
        opt.setTextDirection(Qt.LayoutDirection.RightToLeft if self._rtl else Qt.LayoutDirection.LeftToRight)
        opt.setWrapMode(QTextOption.WrapMode.WordWrap)
        pad = theme.TL_TIP_PAD_X
        p.drawText(QRectF(pad + 1, 6, self.width() - 2 * pad - 2, self.height() - 12), self._text, opt)


class AudioStage(QWidget):
    """Title block + coordinator of the waveform. Child of the video surface, below the overlay."""
    waveform_failed = Signal()          # the OSD "Waveform unavailable", once per file

    def __init__(self, surface: QWidget) -> None:
        super().__init__(surface)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.wave = WaveformWidget(surface)
        self.row = AudioControlRow(surface)
        self.tip = TimeTip(surface)
        self.text_tip = _TextTip(surface)
        self.tip_fade = motion.Tween(0.0, self._on_tip_fade)
        self.active = False               # audio mode is on for the current file
        self._shown = False               # widgets visible (also while fading out)
        self.path: str | None = None
        self.key: str | None = None
        self.info: dict = {}
        self.title = ""
        self.sub = ""
        self.rtl = False
        self.peaks: list[float] | None = None
        self.failed = False
        self._fail_reported = False
        self.fullscreen = False
        self._dur: float | None = None
        self._fonts: dict = {}
        self._wave_inset = 0.0            # px the waveform has given up to the playlist panel
        self._panel_want = False
        self._reflow_pending = False
        self._tip_x = 0.0
        self._hover_tip_pos: QPoint | None = None
        # cover
        self._cover_src: QImage | None = None
        self._cover_pm: QPixmap | None = None
        self._cover_pm_key: tuple | None = None
        self.cover_wait = False           # a cover is announced (has_cover) and not decoded yet: nothing in the box
        self._cover_timer = QTimer(self)
        self._cover_timer.setSingleShot(True)
        self._cover_timer.timeout.connect(self._cover_gave_up)
        self._cover_fade = motion.Tween(0.0, self.update)
        # motion
        self._blk = motion.Tween(0.0, self._blk_changed, self._blk_done)   # block + row opacity + translateY
        self._inset = motion.Tween(0.0, self.update)                       # block side margin (panel)
        self.wave.fade.on_done = self._wave_fade_done
        self.wave.fade.on_change = self._wave_fade_changed
        self.title_tip_delay_ms = theme.AUDIO_TITLE_TIP_DELAY_MS
        self._title_timer = QTimer(self)
        self._title_timer.setSingleShot(True)
        self._title_timer.timeout.connect(self._show_title_tip)
        self.wave.pointer_moved.connect(self._on_pointer)
        self.wave.pointer_left.connect(self._on_pointer_left)
        self.hide()
        self.wave.hide()
        self.tip.hide()

    # ================= layout =================
    def set_anchor(self, w: QWidget) -> None:
        """The stage and the waveform sit just below `w` (the overlay) in the video area's stacking order."""
        self._anchor = w
        self._restack()

    def _restack(self) -> None:
        a = getattr(self, "_anchor", None)
        if a is not None:
            self.stackUnder(a)
            self.wave.stackUnder(a)
            self.row.stack_under(a)

    def _blk_changed(self) -> None:
        self.row.set_enter(self._blk.value)
        self.update()

    def _wave_fade_changed(self) -> None:
        self.wave.update()
        self.row.set_fade(self.wave.fade.value)

    def layout_now(self, wave: bool = False) -> AL.StageLayout:
        """`wave`: the layout the waveform / time row / control row use now (they re-flow after their fade-out); otherwise
        the title block's, whose margin animates. 13.2: the compact rule is judged on the stage's width after the shrink,
        i.e. on the panel's final state."""
        if wave:
            return AL.stage_layout(self.width(), self.height(), self.fullscreen, self._wave_inset)
        return AL.stage_layout(self.width(), self.height(), self.fullscreen, theme.PANEL_W * self._inset.value,
                               compact_inset=theme.PANEL_W if self._panel_want else 0.0)

    def relayout(self, w: int | None = None, h: int | None = None) -> None:
        """The video area was resized (or the layout rules changed): re-lay out at once, no animation."""
        par = self.parentWidget()
        if w is None and par is not None:
            w, h = par.width(), par.height()
        if w is not None:
            self.setGeometry(0, 0, w, h)
        if self._panel_want and not AL.panel_shrinks(self.width()):       # no room: the panel overlaps instead
            self._panel_want = False
            self._inset.set(0.0)
            self._wave_inset = 0.0
        self._apply_wave_layout()
        self.update()

    def _apply_wave_layout(self) -> None:
        lay = self.layout_now(wave=True)
        self.wave.set_box(lay.box_x, lay.box_y, lay.box_w, lay.box_h)
        self.row.layout_now(lay, lay.stage_w, self.wave.dpr())

    def on_dpr_changed(self) -> None:
        self._cover_pm = None
        self._cover_pm_key = None
        self.wave.relayout()
        self.row.layout_now(dpr=self.wave.dpr())
        self.update()

    def set_fullscreen(self, fs: bool) -> None:
        if fs != self.fullscreen:
            self.fullscreen = fs
            self._fonts.clear()
            self.relayout()
        self.row.set_fullscreen_state(fs)

    # ================= file lifecycle =================
    def show_file(self, path: str | None, info: dict, key: str | None) -> None:
        """Audio mode on for a file: the flat line (computing), the title block fading in."""
        self.active = True
        self.path, self.key, self.info = path, key, dict(info or {})
        self.title, self.sub = AL.title_lines(self.info, path)
        self.rtl = AL.first_strong_rtl(self.title)
        self.peaks, self.failed, self._fail_reported = None, False, False
        self._cover_src = None
        self._cover_pm = None
        self._cover_pm_key = None
        self._cover_fade.set(0.0)
        self.cover_wait = bool(self.info.get("has_cover"))
        if self.cover_wait:
            self._cover_timer.start(theme.AUDIO_COVER_WAIT_MS)
        else:
            self._cover_timer.stop()
        self._hide_tips()
        self.wave.reset_flat()
        self._dur = None
        self._shown = True
        par = self.parentWidget()
        self.setGeometry(0, 0, par.width(), par.height())
        self._apply_wave_layout()
        self.show()
        self.wave.show()
        self.row.show_all()
        self.row.set_enter(self._blk.value)
        self._restack()
        self._blk.go(1.0, theme.AUDIO_BLOCK_IN_MS, motion.ENTER)
        self.update()

    def begin_leave(self) -> None:
        """Audio mode off because another file is opening (or a video follows): the block fades out in 100 ms, the bars
        shrink to the flat line in 160 ms, then the widgets hide. `hide_now()` is the immediate version (stop)."""
        self.active = False
        self._hide_tips()
        if not self._shown or self._blk.value <= 0.0:
            self.hide_now()
            return
        self.wave.begin_shrink()
        self._blk.go(0.0, theme.AUDIO_BLOCK_OUT_MS, motion.EXIT)

    def hide_now(self) -> None:
        if not self._shown and not self.active:
            return
        self.active = False
        self._shown = False
        self._blk.set(0.0)
        self._cover_timer.stop()
        self._hide_tips()
        self.wave._ticker.stop()
        self.wave.hide()
        self.row.hide_all()
        self.hide()

    def _blk_done(self) -> None:
        if not self.active and self._blk.value <= 0.0 and self._blk.target <= 0.0:
            self.hide_now()

    def set_peaks(self, key: str, peaks: list[float]) -> bool:
        if not self.active or key != self.key:
            return False                  # a result for a previous file
        self.peaks = list(peaks)
        self.wave.set_peaks(peaks)
        return True

    def set_failed(self, key: str, reason: str = "") -> bool:
        if not self.active or key != self.key:
            return False
        self.failed = True
        self.wave.set_peaks(None)
        if not self._fail_reported:
            self._fail_reported = True
            self.waveform_failed.emit()
        return True

    def set_cover(self, key: str, data: bytes) -> bool:
        if not self.active or key != self.key:
            return False
        img = QImage.fromData(data)
        if img.isNull():
            self._cover_gave_up()
            return False
        self._cover_src = img
        self._cover_pm = None
        self._cover_pm_key = None
        self.cover_wait = False
        self._cover_timer.stop()
        self._cover_fade.go(1.0, theme.AUDIO_COVER_FADE_MS, motion.ENTER)
        self.update()
        return True

    def _cover_gave_up(self) -> None:
        if self.cover_wait:
            self.cover_wait = False
            self.update()

    def has_cover_art(self) -> bool:
        return self._cover_src is not None

    def set_progress(self, position: float, duration: float | None, playing: bool, speed: float = 1.0,
                     ended: bool = False, jump: bool = False) -> None:
        self._dur = duration
        if self._shown:
            self.wave.set_time(position, duration, playing, speed, ended, jump)
            if not self.wave.dragging:
                self.row.set_time(0.0 if ended and not duration else (duration if ended and duration else position),
                                  duration)

    def set_cursor_hidden(self, hidden: bool) -> None:
        self.wave.set_cursor_hidden(hidden)

    # ================= playlist panel (13.2 / 13.12) =================
    def set_panel_open(self, open_: bool) -> None:
        want = bool(open_) and AL.panel_shrinks(self.width())
        if want == self._panel_want:
            return
        self._panel_want = want
        if want:
            self._inset.go(1.0, theme.AUDIO_PANEL_MARGIN_IN_MS, motion.ENTER)
        else:
            self._inset.go(0.0, theme.AUDIO_PANEL_MARGIN_OUT_MS, motion.EXIT)
        if not self._shown:
            self._wave_inset = theme.PANEL_W if want else 0.0
            return
        self._reflow_pending = True
        self.wave.fade.go(0.0, theme.AUDIO_WAVE_FADE_OUT_MS, motion.EXIT)
        if self.wave.fade.value <= 0.0 and not self.wave.fade.running:
            self._wave_fade_done()

    def _wave_fade_done(self) -> None:
        if self._reflow_pending and self.wave.fade.value <= 0.0:
            self._reflow_pending = False
            self._wave_inset = theme.PANEL_W if self._panel_want else 0.0
            self._apply_wave_layout()
            self.wave.fade.go(1.0, theme.AUDIO_WAVE_FADE_IN_MS, motion.ENTER)

    # ================= tooltip over the waveform (13.7) =================
    def _on_pointer(self, sx: float, t: float) -> None:
        dur = self._dur or 0
        self.tip.set_text(format_time(t, hours=dur >= 3600))
        self._tip_x = sx
        self.tip.show()
        self._place_tip()
        self.tip.raise_()
        self.tip_fade.go(1.0, theme.AUDIO_TIP_FADE_MS, motion.OUT)

    def _on_pointer_left(self) -> None:
        self.tip_fade.go(0.0, theme.AUDIO_TIP_FADE_MS, motion.OUT)
        if self.tip_fade.value <= 0.0:
            self.tip.hide()

    def _on_tip_fade(self) -> None:
        self.tip.set_fade(self.tip_fade.value)
        if self.tip_fade.value <= 0.0 and self.tip_fade.target <= 0.0:
            self.tip.hide()

    def _place_tip(self) -> None:
        if self.width() <= 0:
            return
        by = self.wave.box()[1]
        m = theme.AUDIO_TIP_MARGIN
        x = int(round(self._tip_x - self.tip.width() / 2))
        x = max(m, min(self.width() - self.tip.width() - m, x))
        self.tip.move(x, by - theme.AUDIO_TIP_GAP - self.tip.height())

    # ================= title block =================
    def _font_set(self, compact: bool, rtl: bool):
        key = (compact, rtl)
        fs = self._fonts.get(key)
        if fs is None:
            if compact:
                tpx = theme.AUDIO_TITLE_PX_AR_COMPACT if rtl else theme.AUDIO_TITLE_PX_COMPACT
                spx = theme.AUDIO_SUB_PX_COMPACT
            else:
                tpx = theme.AUDIO_TITLE_PX_AR if rtl else theme.AUDIO_TITLE_PX
                spx = theme.AUDIO_SUB_PX
            ft, fsub = font(tpx, 600), font(spx, 400)
            for f in (ft, fsub):
                f.setFamilies([theme.FONT_FAMILY, theme.SUB_FONT_FAMILY])
            fs = self._fonts[key] = (ft, fsub)
        return fs

    def block_rects(self) -> dict:
        """cover, text column, title line and second line rectangles (stage coordinates, before the fade translate)."""
        lay = self.layout_now()
        right = self.width() - theme.PANEL_W * self._inset.value - lay.margin
        c = lay.cover
        top = lay.block_top
        if self.rtl:
            cover = QRectF(right - c, top, c, c)
            tx0, tx1 = lay.margin, cover.left() - lay.gap
        else:
            cover = QRectF(lay.margin, top, c, c)
            tx0, tx1 = cover.right() + lay.gap, right
        tw = max(0.0, tx1 - tx0)
        compact = lay.compact
        tl = theme.AUDIO_TITLE_LINE_COMPACT if compact else theme.AUDIO_TITLE_LINE
        sl = theme.AUDIO_SUB_LINE_COMPACT if compact else theme.AUDIO_SUB_LINE
        gap = theme.AUDIO_TEXT_GAP_COMPACT if compact else theme.AUDIO_TEXT_GAP
        total = tl + (gap + sl if self.sub else 0)
        ty = top + (c - total) / 2
        return {"cover": cover, "text": QRectF(tx0, ty, tw, total), "title": QRectF(tx0, ty, tw, tl),
                "sub": QRectF(tx0, ty + tl + gap, tw, sl) if self.sub else QRectF(), "layout": lay}

    def _cover_pixmap(self, size: int) -> QPixmap:
        dpr = max(2.0, self.devicePixelRatioF())
        key = (size, dpr)
        if self._cover_pm is None or self._cover_pm_key != key:
            side = int(round(size * dpr))
            src = self._cover_src
            s = min(src.width(), src.height())                    # aspect-fill square crop
            sq = src.copy((src.width() - s) // 2, (src.height() - s) // 2, s, s)
            sq = sq.scaled(side, side, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
            pm = QPixmap.fromImage(sq)
            pm.setDevicePixelRatio(dpr)
            self._cover_pm, self._cover_pm_key = pm, key
        return self._cover_pm

    def paintEvent(self, _e) -> None:
        if not self._shown or self._blk.value <= 0.0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        v = self._blk.value
        p.setOpacity(v)
        p.translate(0, theme.AUDIO_BLOCK_DY * (1.0 - v))
        r = self.block_rects()
        lay: AL.StageLayout = r["layout"]
        cv: QRectF = r["cover"]
        rad = lay.cover_radius
        if self._cover_src is not None:
            inner = cv.adjusted(1, 1, -1, -1)
            pm = self._cover_pixmap(int(inner.width()))
            p.save()
            p.setOpacity(v * self._cover_fade.value)
            clip = QPainterPath()
            clip.addRoundedRect(inner, rad - 1, rad - 1)
            p.setClipPath(clip)
            p.drawPixmap(inner.toRect(), pm)
            p.restore()
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(theme.BORDER, 1))
            p.drawRoundedRect(cv.adjusted(0.5, 0.5, -0.5, -0.5), rad - 0.5, rad - 0.5)
        elif not self.cover_wait:
            p.setPen(QPen(theme.BORDER, 1))
            p.setBrush(theme.SURFACE)
            p.drawRoundedRect(cv.adjusted(0.5, 0.5, -0.5, -0.5), rad - 0.5, rad - 0.5)
            isz = theme.AUDIO_NOTE_ICON_COMPACT if lay.compact else theme.AUDIO_NOTE_ICON
            paint_icon(p, "music", QRectF(cv.center().x() - isz / 2, cv.center().y() - isz / 2, isz, isz), theme.MUTED)
        ft, fsub = self._font_set(lay.compact, self.rtl)
        # QA #4: the alignment is ABSOLUTE (a logical AlignRight in a right-to-left layout is mirrored back to the left),
        # so the lines hug the cover side whatever the text direction.
        edge = Qt.AlignmentFlag.AlignRight if self.rtl else Qt.AlignmentFlag.AlignLeft
        opt = QTextOption(Qt.AlignmentFlag.AlignVCenter | edge | Qt.AlignmentFlag.AlignAbsolute)
        opt.setTextDirection(Qt.LayoutDirection.RightToLeft if self.rtl else Qt.LayoutDirection.LeftToRight)
        opt.setWrapMode(QTextOption.WrapMode.NoWrap)
        for name, fnt, color, text in (("title", ft, theme.TEXT, self.title), ("sub", fsub, theme.MUTED, self.sub)):
            rect: QRectF = r[name]
            if not text or rect.width() <= 0:
                continue
            p.setFont(fnt)
            p.setPen(color)
            el = QFontMetrics(fnt).elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width()))
            p.drawText(rect, el, opt)

    # ================= title tooltip (13.4: full text after 600 ms) =================
    def hover_text(self, pos: QPoint | None) -> None:
        """Pointer at `pos` (stage coordinates) over the video area, or None when it left. Starts the 600 ms timer
        while over the title block's text column."""
        if pos is None or not self._shown or not self.active:
            self._title_timer.stop()
            self.text_tip.hide()
            self._hover_tip_pos = None
            return
        if self.block_rects()["text"].contains(QPointF(pos)):
            if self._hover_tip_pos is None:
                self._title_timer.start(self.title_tip_delay_ms)
            self._hover_tip_pos = QPoint(pos)
        else:
            self._title_timer.stop()
            self.text_tip.hide()
            self._hover_tip_pos = None

    def _show_title_tip(self) -> None:
        pos = self._hover_tip_pos
        if pos is None or not self.active:
            return
        self.text_tip.set_text(self.title + (("\n" + self.sub) if self.sub else ""), self.rtl)
        m = theme.AUDIO_TIP_MARGIN
        x = max(m, min(self.width() - self.text_tip.width() - m, pos.x() - self.text_tip.width() // 2))
        self.text_tip.move(x, int(self.block_rects()["text"].bottom()) + 8)
        self.text_tip.show()
        self.text_tip.raise_()

    def _hide_tips(self) -> None:
        self._title_timer.stop()
        self._hover_tip_pos = None
        self.text_tip.hide()
        self.tip.hide()
        self.tip_fade.set(0.0)
