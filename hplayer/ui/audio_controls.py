"""Audio mode control row (UI spec 13.15): the time row and the fixed, never-hiding controls under the waveform.

Everything is a small painted child of the video surface (so the empty stage around the controls keeps the video-area
click / double click / hold conventions, and a click on a control never reaches them). Painting reuses the player bar's
helpers (`control_bar.begin_button`, `paint_playpause`, `paint_volume_slider`, ...) and the §11 `ButtonFx`; no graphics
effects, every fade is a painted alpha driven by `motion`.

`AudioControlRow` owns the widgets, lays them out from `audio_layout.row_geometry` and exposes the same signal contract
as `ControlBar` (play_pause, back30, fwd30, volume_changed, mute_toggled, audio_menu, speed_menu, fullscreen, prev_file,
next_file, playlist_toggled) plus `remaining_clicked`. Always left-to-right.
"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QToolTip, QWidget

from hplayer.core.timefmt import format_time
from hplayer.ui import audio_layout as AL
from hplayer.ui import motion, theme
from hplayer.ui.control_bar import (begin_button, paint_playpause, paint_rotated_icon, paint_volume_slider,
                                    press_transform, tooltip_text)
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon

_ICONS = {"back": "back-30", "fwd": "fwd-30", "prev": "prev", "next": "next", "play": "play", "gear": "settings",
          "audio": "audio-waveform", "playlist": "playlist", "fs": "maximize"}
_TIP = {"gear": "settings"}                       # row name -> the ControlBar tooltip name


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    return QColor.fromRgbF(a.redF() + (b.redF() - a.redF()) * t, a.greenF() + (b.greenF() - a.greenF()) * t,
                           a.blueF() + (b.blueF() - a.blueF()) * t)


class _Fadable(QWidget):
    """A control that paints with an opacity and a translateY (the enter / panel-reflow motion of 13.12)."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._alpha = 1.0
        self._dy = 0.0
        self.tip_fn = None                     # () -> str

    def set_alpha(self, alpha: float, dy: float) -> None:
        self._alpha, self._dy = alpha, dy
        self.update()

    def _begin(self) -> QPainter:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setOpacity(self._alpha)
        p.translate(0, self._dy)
        return p

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.ToolTip:
            text = self.tip_fn() if self.tip_fn else ""
            if text:
                QToolTip.showText(e.globalPos(), text, self, self.rect())
            else:
                QToolTip.hideText()
            return True
        return super().event(e)


class RowButton(_Fadable):
    """One 13.15 button: plain icon (hover wash), skip (icon + the "5"), the accent play circle, or the gear."""
    clicked = Signal()

    def __init__(self, parent: QWidget, name: str) -> None:
        super().__init__(parent)
        self.name = name
        self.icon_px = 22
        self.label_px = 10
        self._playing = False
        self._fullscreen = False
        self._enabled = True
        self._press = False
        self._bg = QColor(255, 255, 255)
        self._fx = motion.ButtonFx(self.update)
        self._pp = motion.Tween(0.0, self.update)           # 1 = pause icon shown (play button)
        self._gear = motion.Tween(0.0, self.update)         # 1 = rotated 45 degrees (gear)
        self._f_label = font(self.label_px, 600)

    # ---- state ----
    def set_metrics(self, icon_px: int, label_px: int = 10) -> None:
        self.icon_px = icon_px
        if label_px != self.label_px:
            self.label_px = label_px
            self._f_label = font(label_px, 600)
        self.update()

    def set_playing(self, b: bool) -> None:
        if b != self._playing:
            self._playing = b
            self._pp.go(1.0 if b else 0.0, theme.MOTION_PLAYPAUSE_MS, motion.LINEAR)

    def set_fullscreen(self, b: bool) -> None:
        self._fullscreen = b
        self.update()

    def set_enabled_look(self, b: bool) -> None:
        self._enabled = b
        if not b:
            self._fx.set_hover(False)
        self.update()

    def set_active(self, b: bool) -> None:
        self._fx.set_active(b)
        if self.name == "gear":
            self._gear.go(1.0 if b else 0.0, theme.MOTION_GEAR_MS, motion.ENTER)

    def gear_value(self) -> float:
        return self._gear.value

    def hover_value(self) -> float:
        return self._fx.hover.value

    def press_value(self) -> float:
        return self._fx.press.value

    # ---- mouse ----
    def enterEvent(self, e) -> None:
        if self._enabled:
            self._fx.set_hover(True)

    def leaveEvent(self, e) -> None:
        self._fx.set_hover(False)
        if self._press:
            self._press = False
            self._fx.set_press(False)

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        if self._enabled:
            self._press = True
            self._fx.set_press(True)
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        was, self._press = self._press, False
        self._fx.set_press(False)
        if was and self._enabled and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        e.accept()

    # ---- painting ----
    def paintEvent(self, _e) -> None:
        p = self._begin()
        r = QRectF(self.rect())
        c = r.center()
        n = self.name
        if not self._enabled:
            p.setOpacity(p.opacity() * theme.DISABLED_OPACITY)
        if n == "play":
            p.save()
            press_transform(p, r, self._fx)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(_mix(theme.ACCENT, theme.ACCENT_HOVER, self._fx.hover.value))
            p.drawEllipse(r)
            paint_playpause(p, QPointF(c.x() - 0.5, c.y() - 0.5), self.icon_px, self._pp.value,
                            theme.ON_ACCENT)
            p.restore()
            return
        begin_button(p, r, self._fx, self._bg)
        half = self.icon_px / 2
        box = QRectF(c.x() - half, c.y() - half, self.icon_px, self.icon_px)
        if n == "gear":
            paint_rotated_icon(p, "settings", QPointF(c.x() - 0.5, c.y() - 0.5), self.icon_px,
                               theme.MOTION_GEAR_DEG * self._gear.value, theme.TEXT)
        elif n == "fs":
            paint_icon(p, "minimize" if self._fullscreen else "maximize", box, theme.TEXT)
        else:
            paint_icon(p, _ICONS[n], box, theme.TEXT)
        if n in ("back", "fwd"):
            p.setPen(theme.TEXT)
            p.setFont(self._f_label)
            p.drawText(QRectF(r.x(), c.y() + 1 - 6, r.width(), 12), Qt.AlignmentFlag.AlignCenter, str(theme.SKIP_BUTTON_S))
        p.restore()


class VolumeControl(_Fadable):
    """Volume button + the hover-to-open slider (§11, 160 ms) on its right. The widget spans the open slider; presses
    outside the button and the visible slider are passed on to the stage underneath."""
    volume_changed = Signal(int)
    mute_toggled = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.btn = 48
        self.icon_px = 22
        self.slider_w = 64
        self._volume = 100
        self._muted = False
        self._drag = False
        self._press = False
        self._bg = QColor(255, 255, 255)
        self._fx = motion.ButtonFx(self.update)
        self._open = motion.Tween(0.0, self.update)

    def set_metrics(self, btn: int, icon_px: int, slider_w: int) -> None:
        self.btn, self.icon_px, self.slider_w = btn, icon_px, slider_w
        self.update()

    def openness(self) -> float:
        return self._open.value

    def button_rect(self) -> QRect:
        return QRect(0, 0, self.btn, self.height())

    def slider_rect(self) -> QRect:
        return QRect(self.btn, (self.height() - theme.VOL_SLIDER_H) // 2, self.slider_w, theme.VOL_SLIDER_H)

    def set_volume(self, volume: int, muted: bool) -> None:
        if not self._drag:
            self._volume = volume
        self._muted = muted
        self.update()

    def volume(self) -> int:
        return self._volume

    def _in_slider(self, pos: QPoint) -> bool:
        if self._open.value <= 0.0:
            return False
        sr = self.slider_rect()
        w = round(sr.width() * min(1.0, self._open.value))
        return QRect(sr.x(), sr.y() - 8, w, sr.height() + 16).contains(pos)

    def _hot(self, pos: QPoint | None) -> bool:
        if self._drag:
            return True
        if pos is None:
            return False
        w = round(self.slider_w * self._open.value)
        return QRect(0, 0, self.btn + w, self.height()).contains(pos)

    def _sync_hover(self, pos: QPoint | None) -> None:
        self._fx.set_hover(pos is not None and self.button_rect().contains(pos))
        self._open.go(1.0 if self._hot(pos) else 0.0, theme.MOTION_VOL_MS, motion.ENTER)

    def _vol_from_x(self, x: float) -> int:
        sr = self.slider_rect()
        return int(round(max(0.0, min(1.0, (x - sr.x()) / sr.width())) * 100))

    def enterEvent(self, e) -> None:
        self._sync_hover(self.mapFromGlobal(self.cursor().pos()))

    def leaveEvent(self, e) -> None:
        if not self._drag:
            self._sync_hover(None)

    def mouseMoveEvent(self, e) -> None:
        pos = e.position().toPoint()
        if self._drag:
            v = self._vol_from_x(e.position().x())
            if v != self._volume:
                self._volume = v
                self.volume_changed.emit(v)
                self.update()
        self._sync_hover(pos)
        e.accept()

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        pos = e.position().toPoint()
        if self._in_slider(pos):
            self._drag = True
            self._volume = self._vol_from_x(e.position().x())
            self.volume_changed.emit(self._volume)
            self.update()
        elif self.button_rect().contains(pos):
            self._press = True
            self._fx.set_press(True)
        else:
            e.ignore()                            # the invisible part beside the button belongs to the stage
            return
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if self._drag:
            self._drag = False
            pos = e.position().toPoint()
            self._sync_hover(pos if self.rect().contains(pos) else None)
        elif self._press:
            self._press = False
            self._fx.set_press(False)
            if self.button_rect().contains(e.position().toPoint()):
                self.mute_toggled.emit()
        e.accept()

    def paintEvent(self, _e) -> None:
        p = self._begin()
        br = QRectF(self.button_rect())
        begin_button(p, br, self._fx, self._bg)
        c = br.center()
        h = self.icon_px / 2
        paint_icon(p, "volume-x" if self._muted else "volume", QRectF(c.x() - h, c.y() - h, self.icon_px, self.icon_px),
                   theme.TEXT)
        p.restore()
        paint_volume_slider(p, self.slider_rect(), self._open.value, self._volume, self.slider_w)


class SpeedPill(_Fadable):
    """The accent speed pill left of the gear (13.15): hidden at 1x, §11 "Speed badge" spring when it appears."""
    clicked = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._text = ""
        self._pad = 10
        self._ph = 26
        self._press = False
        self._f = font(theme.AUDIO_PILL_PX, 600, tabular=True)
        self._fx = motion.ButtonFx(self.update)
        self._o = motion.Tween(0.0, self.update, self._done)
        self._s = motion.Tween(0.0, self.update)            # raw spring progress, scale = 0.6 + 0.4 * s
        self.allowed = False                                 # only while the audio control row is shown (never in video mode)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hide()

    def set_metrics(self, pad: int, height: int) -> None:
        self._pad, self._ph = pad, height
        self.update()

    def text(self) -> str:
        return self._text

    def shown(self) -> bool:
        return self._o.target > 0.0

    def opacity(self) -> float:
        return self._o.value

    def width_px(self) -> int:
        return QFontMetrics(self._f).horizontalAdvance(self._text) + 2 * self._pad

    def set_speed(self, speed: float) -> None:
        if AL.pill_visible(speed):
            txt = AL.pill_text(speed)
            changed = self._o.target > 0.0 and txt != self._text
            self._text = txt
            if changed:
                self._s.set(0.0)                       # a new value pops in again (spring 0.6 -> 1)
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
            if self.allowed:
                self.show()
            self._o.go(1.0, theme.MOTION_BADGE_FADE_MS, motion.OUT)
            self._s.go(1.0, theme.MOTION_BADGE_SCALE_IN_MS, motion.SPRING)
        else:
            self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self._fx.set_hover(False)
            self._o.go(0.0, theme.MOTION_BADGE_OUT_MS, motion.EXIT)
            self._s.go(0.0, theme.MOTION_BADGE_OUT_MS, motion.EXIT)
        self.update()

    def _done(self) -> None:
        if self._o.target <= 0.0 and self._o.value <= 0.0:
            self.hide()

    def enterEvent(self, e) -> None:
        self._fx.set_hover(True)

    def leaveEvent(self, e) -> None:
        self._fx.set_hover(False)
        if self._press:
            self._press = False
            self._fx.set_press(False)

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        self._press = True
        self._fx.set_press(True)
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        was, self._press = self._press, False
        self._fx.set_press(False)
        if was and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        e.accept()

    def paintEvent(self, _e) -> None:
        o = self._o.value
        if o <= 0.0 or not self._text:
            return
        p = self._begin()
        w = QRectF(self.rect())
        vis = QRectF(0, (w.height() - self._ph) / 2, w.width(), self._ph)
        c = vis.center()
        sc = theme.MOTION_BADGE_SCALE + (1.0 - theme.MOTION_BADGE_SCALE) * self._s.value
        p.setOpacity(p.opacity() * min(1.0, o))
        p.translate(c)
        p.scale(sc, sc)
        p.translate(-c.x(), -c.y())
        press_transform(p, vis, self._fx)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(_mix(theme.ACCENT, theme.ACCENT_HOVER, self._fx.hover.value))
        p.drawRoundedRect(vis, self._ph / 2, self._ph / 2)
        p.setPen(theme.ON_ACCENT)
        p.setFont(self._f)
        p.drawText(vis, Qt.AlignmentFlag.AlignCenter, self._text)


class TimeLabel(_Fadable):
    """Elapsed (left) or total (right) of the time row: 13 px muted, tabular. The elapsed one is the remaining-time
    toggle (4 px hit padding, pointing hand); the total one only swallows the click (it must not pause)."""
    clicked = Signal()

    def __init__(self, parent: QWidget, clickable: bool) -> None:
        super().__init__(parent)
        self._text = ""
        self._clickable = clickable
        self._f = font(theme.AUDIO_TIME_PX, 400, tabular=True)
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)

    def text(self) -> str:
        return self._text

    def set_text(self, text: str) -> bool:
        if text == self._text:
            return False
        self._text = text
        self.update()
        return True

    def width_px(self) -> int:
        pad = theme.AUDIO_TIME_PAD
        return QFontMetrics(self._f).horizontalAdvance(self._text) + 2 * pad + 2

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if self._clickable and e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        e.accept()

    def paintEvent(self, _e) -> None:
        if not self._text:
            return
        p = self._begin()
        pad = theme.AUDIO_TIME_PAD
        p.setFont(self._f)
        p.setPen(theme.MUTED)
        r = self.rect().adjusted(pad, pad, -pad, -pad)
        p.drawText(r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignAbsolute,
                   self._text)


class AudioControlRow(QObject):
    play_pause = Signal()
    back30 = Signal()
    fwd30 = Signal()
    volume_changed = Signal(int)
    mute_toggled = Signal()
    audio_menu = Signal()
    speed_menu = Signal()
    fullscreen = Signal()
    prev_file = Signal()
    next_file = Signal()
    playlist_toggled = Signal()
    remaining_clicked = Signal()

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._parent = parent
        self.b: dict[str, RowButton] = {n: RowButton(parent, n) for n in ("back", "play", "fwd", "prev", "next", "gear",
                                                                          "fs", "audio", "playlist")}
        self.volume = VolumeControl(parent)
        self.pill = SpeedPill(parent)
        self.elapsed = TimeLabel(parent, True)
        self.total = TimeLabel(parent, False)
        self._playing = False
        self._speed = 1.0
        self._fullscreen = False
        self._playlist = False
        self._audio_visible = False
        self._has_prev = False
        self._has_next = False
        self._pos = 0.0
        self._dur: float | None = None
        self._remaining = False
        self._enter = 0.0                       # 13.12: opacity 0 -> 1 + translateY 8 -> 0 with the title block
        self._fade = 1.0                        # the waveform's fade while the playlist panel re-flows the stage
        self._lay: AL.StageLayout | None = None
        self._stage_w = 0
        self._dpr = 1.0
        self._rects: dict[str, tuple] = {}
        self._shown = False
        self._active: str | None = None
        self._panel_open = False
        for n, w in self.b.items():
            w.tip_fn = (lambda n=n: tooltip_text(_TIP.get(n, n), self._playing, self._speed, self._fullscreen))
        self.volume.tip_fn = lambda: tooltip_text("volume")
        self.pill.tip_fn = lambda: "Playback speed"
        self.elapsed.tip_fn = lambda: "Click: elapsed / remaining"
        for n, sig in (("back", self.back30), ("fwd", self.fwd30), ("play", self.play_pause), ("prev", self.prev_file),
                       ("next", self.next_file), ("gear", self.speed_menu), ("fs", self.fullscreen),
                       ("audio", self.audio_menu), ("playlist", self.playlist_toggled)):
            self.b[n].clicked.connect(sig)
        self.pill.clicked.connect(self.speed_menu)
        self.volume.volume_changed.connect(self.volume_changed)
        self.volume.mute_toggled.connect(self.mute_toggled)
        self.elapsed.clicked.connect(self.remaining_clicked)
        self.hide_all()

    # ---- all widgets ----
    def widgets(self) -> list[QWidget]:
        return list(self.b.values()) + [self.volume, self.pill, self.elapsed, self.total]

    def _fadables(self) -> list[_Fadable]:
        return self.widgets()

    def show_all(self) -> None:
        self._shown = True
        self.pill.allowed = True
        self._apply_visibility()
        self.layout_now()

    def hide_all(self) -> None:
        self._shown = False
        self.pill.allowed = False
        for w in self.widgets():
            w.hide()

    def _apply_visibility(self) -> None:
        if not self._shown:
            return
        vis = {"back": True, "play": True, "fwd": True, "gear": True, "fs": True,
               "prev": self._playlist, "next": self._playlist, "playlist": self._playlist, "audio": self._audio_visible}
        for n, w in self.b.items():
            w.setVisible(vis[n])
        self.volume.show()
        self.elapsed.show()
        self.total.setVisible(self._dur is not None)
        if self.pill.shown() or self.pill.opacity() > 0.0:
            self.pill.show()

    def stack_under(self, anchor: QWidget) -> None:
        for w in self.widgets():
            w.stackUnder(anchor)

    def set_enter(self, v: float) -> None:
        self._enter = v
        self._apply_alpha()

    def set_fade(self, v: float) -> None:
        self._fade = v
        self._apply_alpha()

    def _apply_alpha(self) -> None:
        a = self._enter * self._fade
        dy = theme.AUDIO_BLOCK_DY * (1.0 - self._enter)
        for w in self._fadables():
            w.set_alpha(a, dy)

    # ---- layout ----
    def layout_now(self, lay: AL.StageLayout | None = None, stage_w: int | None = None, dpr: float | None = None) -> None:
        if lay is not None:
            self._lay = lay
        if stage_w is not None:
            self._stage_w = stage_w
        if dpr is not None:
            self._dpr = dpr
        lay = self._lay
        if lay is None:
            return
        k = 1 if lay.compact else 0
        g = AL.row_geometry(lay, self._stage_w, self._playlist, self._audio_visible)
        self._rects = dict(g.rects)
        T = theme
        for n, (x, y, w, h) in g.rects.items():
            if n == "volume":
                self.volume.set_metrics(T.AUDIO_SIDE_BTN[k], T.AUDIO_SIDE_ICON[k], T.AUDIO_VOL_SLIDER[k])
                self.volume.setGeometry(x, y, w + T.AUDIO_VOL_SLIDER[k], h)
                continue
            self.b[n].setGeometry(x, y, w, h)
        icons = {"back": (T.AUDIO_SKIP_ICON[k], T.AUDIO_SKIP_LABEL_PX[k]), "fwd": (T.AUDIO_SKIP_ICON[k], T.AUDIO_SKIP_LABEL_PX[k]),
                 "play": (T.AUDIO_PP_ICON[k], 10), "prev": (T.AUDIO_PN_ICON[k], 10), "next": (T.AUDIO_PN_ICON[k], 10),
                 "gear": (T.AUDIO_SIDE_ICON[k], 10), "fs": (T.AUDIO_SMALL_ICON, 10), "audio": (T.AUDIO_SMALL_ICON, 10),
                 "playlist": (T.AUDIO_SMALL_ICON, 10)}
        for n, (ip, lp) in icons.items():
            self.b[n].set_metrics(ip, lp)
        self.pill.set_metrics(T.AUDIO_PILL_PAD[k], T.AUDIO_PILL_H[k])
        self._place_pill(g.pill_right)
        self._place_times()
        self._apply_visibility()

    def _place_pill(self, right: int | None = None) -> None:
        if not self._rects:
            return
        gx, gy, gw, gh = self._rects["gear"]
        right = gx - theme.AUDIO_PILL_GAP if right is None else right
        w = self.pill.width_px()
        h = theme.AUDIO_PILL_HIT_H
        self.pill.setGeometry(right - w, gy + (gh - h) // 2, w, h)

    def _place_times(self) -> None:
        lay = self._lay
        if lay is None:
            return
        left, right = AL.time_row_span(lay, self._dpr)
        pad = theme.AUDIO_TIME_PAD
        h = theme.AUDIO_TIME_H + 2 * pad
        y = lay.times_y - pad
        w = self.elapsed.width_px()
        self.elapsed.setGeometry(int(round(left)) - pad, y, w, h)
        w = self.total.width_px()
        self.total.setGeometry(int(round(right)) + pad - w, y, w, h)

    def rect_of(self, name: str) -> QRect:
        """Stage (= video surface) coordinates of a control."""
        return QRect(*self._rects[name])

    def gear_rect(self) -> QRect:
        return self.rect_of("gear")

    # ---- state ----
    def set_playing(self, b: bool) -> None:
        self._playing = b
        self.b["play"].set_playing(b)

    def set_fullscreen_state(self, b: bool) -> None:
        self._fullscreen = b
        self.b["fs"].set_fullscreen(b)

    def set_volume(self, volume: int, muted: bool) -> None:
        self.volume.set_volume(volume, muted)

    def set_speed(self, speed: float) -> None:
        self._speed = speed
        self.pill.set_speed(speed)
        self._place_pill()

    def set_audio_visible(self, b: bool) -> None:
        if b != self._audio_visible:
            self._audio_visible = b
            self.layout_now()

    def set_playlist(self, active: bool, index: int = -1, count: int = 0) -> None:
        was = self._playlist
        self._playlist = bool(active)
        self._has_prev = self._playlist and index > 0
        self._has_next = self._playlist and 0 <= index < count - 1
        self.b["prev"].set_enabled_look(self._has_prev)
        self.b["next"].set_enabled_look(self._has_next)
        if was != self._playlist:
            self.layout_now()
        self._apply_visibility()

    def set_panel_open(self, b: bool) -> None:
        self._panel_open = b
        self._sync_active()

    def set_active_button(self, name: str | None) -> None:
        """`name` = the ControlBar name of the button whose menu is open ("settings" -> the gear, "audio")."""
        self._active = name
        self._sync_active()

    def _sync_active(self) -> None:
        self.b["gear"].set_active(self._active == "settings")
        self.b["audio"].set_active(self._active == "audio")
        self.b["playlist"].set_active(self._panel_open)

    # ---- time row ----
    def set_time(self, position: float, duration: float | None) -> None:
        self._pos, self._dur = position, duration
        self._refresh_times()

    def set_remaining(self, b: bool) -> None:
        self._remaining = b
        self._refresh_times()

    def remaining(self) -> bool:
        return self._remaining

    def elapsed_text(self) -> str:
        if self._remaining and self._dur:
            return "-" + format_time(max(0.0, self._dur - self._pos), hours=self._dur >= 3600)
        return format_time(self._pos)

    def total_text(self) -> str:
        return format_time(self._dur, hours=self._dur >= 3600) if self._dur else ""

    def _refresh_times(self) -> None:
        a = self.elapsed.set_text(self.elapsed_text())
        b = self.total.set_text(self.total_text())
        if a or b:
            self._place_times()
            if self._shown:
                self.total.setVisible(self._dur is not None)

    # ---- tests / captures ----
    def set_dpr(self, dpr: float) -> None:
        self._dpr = dpr
        self._place_times()
