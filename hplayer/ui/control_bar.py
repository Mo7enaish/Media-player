"""Controls row (UI spec 3.2): one custom-painted widget, 56 px tall, drawn over the scrim.

Signals (contract): play_pause(), back30(), fwd30() (names kept; they skip +-theme.SKIP_BUTTON_S = 5 s), volume_changed(int), mute_toggled(),
audio_menu(), sub_menu(), speed_menu(), fullscreen(), hover_changed(bool).
Playlist (spec 9.1, additive): prev_file(), next_file(), playlist_toggled(). The three buttons exist only
after set_playlist(True, ...); Previous / Next are disabled (45 % opacity, no click) at the ends.
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFontMetrics, QPainter
from PySide6.QtWidgets import QToolTip, QWidget

from hplayer.ui import motion, theme
from hplayer.ui.fonts import font
from hplayer.ui.icons import paint_icon
from hplayer.ui.timeline import format_time

BTN_ACTIVE_ALPHA = theme.BTN_ACTIVE_BG.alphaF()
BUTTONS = ("prev", "play", "next", "back", "fwd", "volume", "playlist", "audio", "cc", "settings", "fs")


class ControlBar(QWidget):
    play_pause = Signal()
    back30 = Signal()
    fwd30 = Signal()
    volume_changed = Signal(int)
    mute_toggled = Signal()
    audio_menu = Signal()
    sub_menu = Signal()
    speed_menu = Signal()
    fullscreen = Signal()
    hover_changed = Signal(bool)
    prev_file = Signal()
    next_file = Signal()
    playlist_toggled = Signal()

    _SIGNALS = {"play": "play_pause", "back": "back30", "fwd": "fwd30", "volume": "mute_toggled",
                "audio": "audio_menu", "cc": "sub_menu", "settings": "speed_menu", "fs": "fullscreen",
                "prev": "prev_file", "next": "next_file", "playlist": "playlist_toggled"}

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFixedHeight(theme.CONTROLS_H)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._playing = False
        self._pos = 0.0
        self._dur: float | None = None
        self._volume = 100
        self._muted = False
        self._speed = 1.0
        self._audio_visible = False
        self._subs_enabled = False
        self._subs_on = False
        self._fullscreen = False
        self._active: str | None = None      # button whose menu is open
        self._playlist = False               # playlist mode: Previous / Next / Playlist buttons
        self._has_prev = False
        self._has_next = False
        self._panel_open = False
        self._fade = 1.0
        self._press: str | None = None
        self._vol_drag = False
        self._show_remaining = False
        self._f_time = font(theme.TIME_PX, 400, tabular=True)
        self._f_seek = font(theme.SEEK_LABEL_PX, 600)
        self._f_badge = font(theme.BADGE_PX, 700)
        self._rects: dict[str, QRect] | None = None
        self._hover_pos: QPoint | None = None
        self._bg = QColor(255, 255, 255)
        # ---- motion (spec 11) ----
        self._fx = {n: motion.ButtonFx(self._repaint_button(n)) for n in BUTTONS}
        self._pp = motion.Tween(0.0, self.update)                    # 1 = pause icon shown
        self._gear = motion.Tween(0.0, self._repaint_settings)
        self._badge_o = motion.Tween(0.0, self._repaint_settings)
        self._badge_s = motion.Tween(0.0, self._repaint_settings)    # raw spring progress, scale = 0.6 + 0.4 * s
        self._badge_text = ""
        self._vol = motion.Tween(0.0, self._repaint_volume)          # volume slider openness

    def _repaint_button(self, name: str):
        def cb() -> None:
            r = self._rect_for(name)
            if r is not None:
                self.update(r.adjusted(-4, -4, 4, 4))
        return cb

    def _rect_for(self, name: str) -> QRect | None:
        return self.button_rects().get(name)

    def _repaint_settings(self) -> None:
        r = self._rect_for("settings")
        if r is not None:
            self.update(r.adjusted(-6, -6, 6, 6))

    def _repaint_volume(self) -> None:
        v = self.button_rects()["volume"]
        self.update(QRect(v.x(), 0, theme.BTN + theme.VOL_SLIDER_W + theme.VOL_SLIDER_MARGIN_R + 160,
                          self.height()))

    # ---- state setters ----
    def set_playing(self, b: bool) -> None:
        if b != self._playing:
            self._playing = b
            self._pp.go(1.0 if b else 0.0, theme.MOTION_PLAYPAUSE_MS, motion.LINEAR)
            self.update()

    def _cur_text(self) -> str:
        """Elapsed "1:18", or remaining "-1:49:02" after clicking the time."""
        if self._show_remaining and self._dur:
            return "-" + format_time(max(0.0, self._dur - self._pos), hours=self._dur >= 3600)
        return format_time(self._pos)

    def _time_rect(self) -> QRect:
        fm = QFontMetrics(self._f_time)
        w = fm.horizontalAdvance(self._cur_text())
        if self._dur:
            w += fm.horizontalAdvance(" / " + format_time(self._dur, hours=self._dur >= 3600))
        return QRect(self.time_origin_x(), 0, w + 2, self.height())

    def set_time(self, position: float, duration: float | None) -> None:
        self._pos, self._dur = position, duration
        self.update()

    def set_volume(self, volume: int, muted: bool) -> None:
        if not self._vol_drag:
            self._volume = volume
        self._muted = muted
        self.update()

    def set_speed(self, speed: float) -> None:
        self._speed = speed
        if abs(speed - 1.0) > 1e-9:
            txt = f"{speed:g}\u00d7"
            shown = self._badge_o.target > 0.0
            changed = shown and txt != self._badge_text
            self._badge_text = txt
            if changed:
                self._badge_s.set(0.0)          # a new value pops in again (spring 0.6 -> 1)
            self._badge_o.go(1.0, theme.MOTION_BADGE_FADE_MS, motion.OUT)
            self._badge_s.go(1.0, theme.MOTION_BADGE_SCALE_IN_MS, motion.SPRING)
        else:
            self._badge_o.go(0.0, theme.MOTION_BADGE_OUT_MS, motion.EXIT)
            self._badge_s.go(0.0, theme.MOTION_BADGE_OUT_MS, motion.EXIT)
        self.update()

    def set_audio_visible(self, b: bool) -> None:
        self._audio_visible = b
        self._rects = None
        self.update()

    def set_subs(self, enabled: bool, on: bool) -> None:
        """enabled: file has subtitle tracks; on: subtitles currently shown."""
        self._subs_enabled, self._subs_on = enabled, on and enabled
        self.update()

    def set_fullscreen_state(self, b: bool) -> None:
        self._fullscreen = b
        self.update()

    def set_playlist(self, active: bool, index: int = -1, count: int = 0) -> None:
        """Playlist mode on/off; `index` / `count` decide which of Previous / Next are enabled."""
        self._playlist = bool(active)
        self._rects = None
        self._has_prev = self._playlist and index > 0
        self._has_next = self._playlist and 0 <= index < count - 1
        self.update()

    def set_panel_open(self, b: bool) -> None:
        self._panel_open = b
        self._sync_active()
        self.update()

    def set_active_button(self, name: str | None) -> None:
        self._active = name
        self._gear.go(1.0 if name == "settings" else 0.0, theme.MOTION_GEAR_MS, motion.ENTER)
        self._sync_active()
        self.update()

    def _sync_active(self) -> None:
        for n, fx in self._fx.items():
            fx.set_active(n == self._active or (n == "playlist" and self._panel_open))

    def set_fade(self, v: float) -> None:
        self._fade = v
        self.update()

    # ---- layout ----
    def resizeEvent(self, e) -> None:
        self._rects = None
        super().resizeEvent(e)

    def button_rects(self) -> dict[str, QRect]:
        if self._rects is None:
            self._rects = self._layout_rects()
        return self._rects

    def _layout_rects(self) -> dict[str, QRect]:
        s, g = theme.BTN, theme.BTN_GAP
        y = (self.height() - s) // 2
        x = theme.CONTROLS_PAD_X
        r: dict[str, QRect] = {}
        names = ("prev", "play", "next", "back", "fwd", "volume") if self._playlist \
            else ("play", "back", "fwd", "volume")
        for name in names:
            r[name] = QRect(x, y, s, s)
            x += s + g
        # right group, built from the right edge
        x = self.width() - theme.CONTROLS_PAD_X - s
        r["fs"] = QRect(x, y, s, s)
        x -= s + g
        r["settings"] = QRect(x, y, s, s)
        x -= s + g
        r["cc"] = QRect(x, y, s, s)
        if self._audio_visible:
            x -= s + g
            r["audio"] = QRect(x, y, s, s)
        if self._playlist:
            x -= s + g
            r["playlist"] = QRect(x, y, s, s)
        return r

    def slider_rect(self) -> QRect:
        v = self.button_rects()["volume"]
        return QRect(v.right() + 1, (self.height() - theme.VOL_SLIDER_H) // 2,
                     theme.VOL_SLIDER_W, theme.VOL_SLIDER_H)

    def time_origin_x(self) -> int:
        """The time label follows the volume slider while it opens / closes (prototype: flex row)."""
        v = self._vol.value
        vr = self.button_rects()["volume"]
        return vr.right() + 1 + round((theme.VOL_SLIDER_W + theme.VOL_SLIDER_MARGIN_R) * v) + theme.BTN_GAP

    def _hit(self, pos: QPoint) -> str | None:
        for name, r in self.button_rects().items():
            if r.contains(pos):
                if name == "cc" and not self._subs_enabled:
                    return None
                if (name == "prev" and not self._has_prev) or (name == "next" and not self._has_next):
                    return None
                return name
        return None

    def _in_slider(self, pos: QPoint) -> bool:
        """The slider only takes the pointer while it is (becoming) visible."""
        if self._vol.value <= 0.0:
            return False
        sr = self.slider_rect()
        w = round(sr.width() * min(1.0, self._vol.value))
        return QRect(sr.x(), sr.y() - 8, w, sr.height() + 16).contains(pos)

    def _vol_hot(self, pos: QPoint | None) -> bool:
        """Pointer over the volume button or over the (current) slider area: the slider stays open."""
        if self._vol_drag:
            return True
        if pos is None:
            return False
        vr = self.button_rects()["volume"]
        w = round((theme.VOL_SLIDER_W + theme.VOL_SLIDER_MARGIN_R) * self._vol.value)
        return QRect(vr.x(), vr.y(), vr.width() + w, vr.height()).contains(pos)

    def _sync_hover(self, pos: QPoint | None) -> None:
        self._hover_pos = pos
        hit = self._hit(pos) if pos is not None else None
        for n, fx in self._fx.items():
            fx.set_hover(n == hit)
        self._vol.go(1.0 if self._vol_hot(pos) else 0.0, theme.MOTION_VOL_MS, motion.ENTER)

    # ---- tooltips ----
    def tooltip_for(self, name: str) -> str:
        if name == "play":
            return "Pause (Space)" if self._playing else "Play (Space)"
        if name == "settings":
            return "Settings" if abs(self._speed - 1.0) < 1e-9 else f"Settings \u2014 speed {self._speed:g}\u00d7"
        if name == "fs":
            return "Exit fullscreen (F)" if self._fullscreen else "Fullscreen (F)"
        return {"prev": "Previous (P)", "next": "Next (N)", "playlist": "Playlist (L)",
                "back": f"Back {theme.SKIP_BUTTON_S} s", "fwd": f"Forward {theme.SKIP_BUTTON_S} s",
                "volume": "Volume (M)", "audio": "Audio track (A)", "cc": "Subtitles (J)"}[name]

    def event(self, e) -> bool:
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.Type.ToolTip:
            name = self._hit(e.pos())
            if name:
                QToolTip.showText(e.globalPos(), self.tooltip_for(name), self, self.button_rects()[name])
            else:
                QToolTip.hideText()
            return True
        return super().event(e)

    # ---- painting ----
    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setOpacity(self._fade)
        rects = self.button_rects()
        clip = QRectF(_e.rect())

        def icon(name: str, svg: str, size: int, color=theme.TEXT) -> None:
            r = rects[name]
            c = r.center()
            paint_icon(p, svg, QRectF(c.x() + 0.5 - size / 2, c.y() + 0.5 - size / 2, size, size), color)

        def begin(name: str) -> None:
            """Open the button's transform (press scale) and draw its hover / active background."""
            fx = self._fx[name]
            r = rects[name]
            p.save()
            sc = fx.scale()
            if sc != 1.0:
                cx, cy = r.x() + r.width() / 2, r.y() + r.height() / 2
                p.translate(cx, cy)
                p.scale(sc, sc)
                p.translate(-cx, -cy)
            a = max(theme.MOTION_BTN_HOVER_ALPHA * fx.hover.value, BTN_ACTIVE_ALPHA * fx.act.value)
            if a > 0.004:
                self._bg.setAlpha(int(a * 255 + 0.5))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(self._bg)
                p.drawRoundedRect(QRectF(r), theme.RADIUS_BUTTON, theme.RADIUS_BUTTON)

        def end() -> None:
            p.restore()

        for name, svg, ok in (("prev", "prev", self._has_prev), ("next", "next", self._has_next)):
            if name in rects:
                begin(name)
                if not ok:
                    p.setOpacity(p.opacity() * theme.DISABLED_OPACITY)
                icon(name, svg, theme.ICON_PREVNEXT)
                end()

        # play / pause: cross-fade, both icons scale 0.6 <-> 1 (prototype: .ico-pause / .ico-play)
        begin("play")
        pr = rects["play"]
        pc = QRectF(pr).center()
        q = self._pp.value
        for svg, k in (("pause", q), ("play", 1.0 - q)):
            op = motion.OUT(k)
            if op <= 0.0:
                continue
            sc = theme.MOTION_PLAYPAUSE_SCALE + (1.0 - theme.MOTION_PLAYPAUSE_SCALE) * motion.ENTER(k)
            p.save()
            p.setOpacity(p.opacity() * op)
            p.translate(pc.x() + 0.5, pc.y() + 0.5)
            p.scale(sc, sc)
            half = theme.ICON_PLAY / 2
            paint_icon(p, svg, QRectF(-half, -half, theme.ICON_PLAY, theme.ICON_PLAY), theme.TEXT)
            p.restore()
        end()

        for name, svg in (("back", "back-30"), ("fwd", "fwd-30")):
            begin(name)
            icon(name, svg, theme.ICON_SEEK)
            p.setPen(theme.TEXT)
            p.setFont(self._f_seek)
            r = rects[name]
            p.drawText(QRect(r.x(), r.y() + theme.SEEK_LABEL_TOP, r.width(), 12),
                       Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, str(theme.SKIP_BUTTON_S))
            end()

        begin("volume")
        icon("volume", "volume-x" if self._muted else "volume", theme.ICON_VOLUME)
        end()

        # volume slider: grows from 0 to 64 px (+ 10 px margin) while the button or slider is hovered
        v = self._vol.value
        if v > 0.0:
            sr = self.slider_rect()
            sw = theme.VOL_SLIDER_W * v
            fw = sr.width() * max(0, min(100, self._volume)) / 100.0
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.TRACK)
            track = QRectF(sr.x(), sr.y(), sw, sr.height())
            p.drawRoundedRect(track, 2, 2)
            if fw > 0:
                p.setClipRect(track)
                p.setBrush(theme.TEXT)
                p.drawRoundedRect(QRectF(sr.x(), sr.y(), fw, sr.height()), 2, 2)
            p.restore()

        # time: "42:10" in text, " / 1:48:32" in muted
        hours = bool(self._dur and self._dur >= 3600)
        cur = self._cur_text()
        p.setFont(self._f_time)
        fm = QFontMetrics(self._f_time)
        x = self.time_origin_x()
        p.setPen(theme.TEXT)
        p.drawText(QRect(x, 0, fm.horizontalAdvance(cur) + 2, self.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, cur)
        if self._dur:
            tot = " / " + format_time(self._dur, hours=hours)
            p.setPen(theme.MUTED)
            p.drawText(QRect(x + fm.horizontalAdvance(cur), 0, fm.horizontalAdvance(tot) + 2, self.height()),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, tot)

        # right group
        if "playlist" in rects:
            begin("playlist")
            icon("playlist", "playlist", theme.ICON_PLAYLIST)
            end()
        if "audio" in rects:
            begin("audio")
            icon("audio", "audio-waveform", theme.ICON_AUDIO)
            end()
        begin("cc")
        icon("cc", "captions", theme.ICON_CC, theme.TEXT if self._subs_enabled else theme.MUTED)
        if self._subs_on:
            r = rects["cc"]
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.ACCENT)
            p.drawRoundedRect(QRectF(r.x() + theme.CC_UL_INSET,
                                     r.bottom() + 1 - theme.CC_UL_BOTTOM - theme.CC_UL_H,
                                     r.width() - 2 * theme.CC_UL_INSET, theme.CC_UL_H), 1, 1)
        end()

        begin("settings")
        r = rects["settings"]
        gv = self._gear.value
        if gv != 0.0:
            c = QRectF(r).center()
            p.save()
            p.translate(c.x() + 0.5, c.y() + 0.5)
            p.rotate(theme.MOTION_GEAR_DEG * gv)
            half = theme.ICON_SETTINGS / 2
            paint_icon(p, "settings", QRectF(-half, -half, theme.ICON_SETTINGS, theme.ICON_SETTINGS), theme.TEXT)
            p.restore()
        else:
            icon("settings", "settings", theme.ICON_SETTINGS)
        bo = self._badge_o.value
        if bo > 0.0 and self._badge_text:
            bf = QFontMetrics(self._f_badge)
            bw = bf.horizontalAdvance(self._badge_text) + 2 * theme.BADGE_PAD_X
            br = QRectF(r.right() + 1 - theme.BADGE_RIGHT - bw, r.y() + theme.BADGE_TOP, bw, theme.BADGE_H)
            sc = theme.MOTION_BADGE_SCALE + (1.0 - theme.MOTION_BADGE_SCALE) * self._badge_s.value
            p.save()
            p.setOpacity(p.opacity() * min(1.0, bo))
            c = br.center()
            p.translate(c)
            p.scale(sc, sc)
            p.translate(-c.x(), -c.y())
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.ACCENT)
            p.drawRoundedRect(br, theme.BADGE_RADIUS, theme.BADGE_RADIUS)
            p.setPen(theme.ON_ACCENT)
            p.setFont(self._f_badge)
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, self._badge_text)
            p.restore()
        end()

        begin("fs")
        icon("fs", "minimize" if self._fullscreen else "maximize", theme.ICON_FULLSCREEN)
        end()

    # ---- mouse ----
    def enterEvent(self, e) -> None:
        self.hover_changed.emit(True)

    def leaveEvent(self, e) -> None:
        self._sync_hover(None)
        self.hover_changed.emit(False)

    def _vol_from_x(self, x: float) -> int:
        sr = self.slider_rect()
        return int(round(max(0.0, min(1.0, (x - sr.x()) / sr.width())) * 100))

    def mousePressEvent(self, e) -> None:
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        pos = e.position().toPoint()
        if self._in_slider(pos):
            self._vol_drag = True
            self._volume = self._vol_from_x(e.position().x())
            self.volume_changed.emit(self._volume)
            self.update()
        else:
            self._press = self._hit(pos)
            if self._press is not None:
                self._fx[self._press].set_press(True)
            elif self._dur and self._time_rect().contains(pos):
                self._show_remaining = not self._show_remaining   # click the time: elapsed <-> remaining
                self.update()
        e.accept()

    def mouseMoveEvent(self, e) -> None:
        if self._vol_drag:
            v = self._vol_from_x(e.position().x())
            if v != self._volume:
                self._volume = v
                self.volume_changed.emit(v)
                self.update()
        self._sync_hover(e.position().toPoint())
        e.accept()

    def mouseReleaseEvent(self, e) -> None:
        if self._vol_drag:
            self._vol_drag = False
            self._sync_hover(e.position().toPoint() if self.rect().contains(e.position().toPoint()) else None)
        elif self._press is not None:
            name = self._press
            self._press = None
            self._fx[name].set_press(False)
            if self._hit(e.position().toPoint()) == name:
                getattr(self, self._SIGNALS[name]).emit()
        e.accept()
