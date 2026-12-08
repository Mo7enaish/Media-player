"""MainWindow: header, start screen, player screen (video surface with overlay), dialogs, shortcuts.

Hooks (Phase 4a) still available:
  - set_start_widget(widget)           replace the start screen
  - track_menu(menu)                   register a PopupMenu so Esc / outside clicks close it and the
                                       overlay never hides while it is open
  - open_requested                     Ctrl+O / File > Open... / "Open file" button; main.py connects it to
                                       show_open_dialog()
  - resume_prompt_handler              optional callable(position, duration, title) replacing the real prompt

Playlist phase (spec 9, 10): prev / next / playlist buttons, PlaylistPanel (L), folder cards, Ctrl+Shift+O
(open folder), playlist_empty toast. While the panel is open it counts as an open menu (overlay never hides).

Phase 4b: StartScreen, header menus (File / Playback / Settings), ResumePrompt, FileNotFoundDialog, error toast
(controller.fatal), drag and drop of files.
"""
from __future__ import annotations

import os
import sys
from typing import Callable

from PySide6.QtCore import QElapsedTimer, QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QStackedLayout, QVBoxLayout, QWidget

from hplayer.controller.playback import BUSY_READING, PlaybackController
from hplayer.core import fsprobe
from hplayer.core import speed as speed_steps
from hplayer.core import sub_adjust
from hplayer.core import sub_files
from hplayer.core import tracks as track_labels
from hplayer.core.media_ext import is_media
from hplayer.core.overlay_visibility import OverlayVisibility
from hplayer.core.types import FileKey, PlayerState, PlayState
from hplayer.engine.fsjobs import FsError
from hplayer.engine.protocol import EngineProtocol
from hplayer.ui import motion, theme
from hplayer.ui import audio_layout as AL
from hplayer.ui.audio_stage import AudioStage
from hplayer.ui.header import HeaderBar
from hplayer.ui.keymap import is_altgr_or_ctrl_alt, logical_key
from hplayer.ui.menus import MenuItem, PopupMenu, header_item, separator
from hplayer.ui.about_dialog import AboutDialog
from hplayer.ui.modal_card import ModalCard
from hplayer.ui.drop_hint import DropHint
from hplayer.ui.open_dialog import choose_files, choose_folder, choose_sub_file, release_icons
from hplayer.ui.overlay import Overlay
from hplayer.ui.play_flash import PlayFlash
from hplayer.ui.playlist_panel import PlaylistPanel
from hplayer.ui.resume_prompt import FileNotFoundDialog, ResumePrompt
from hplayer.ui.seek_bubble import SeekBubbles
from hplayer.ui.sub_popup import AdjustPopup
from hplayer.ui.start_screen import FolderInfo, StartScreen
from hplayer.ui.video_surface import VideoSurface

APP_NAME = "7enaish Player"
NO_MEDIA_MSG = "No videos or audio files found"
TITLE_SUFFIX = " \u2014 " + APP_NAME
MINUS = "\u2212"
SCRUB_MIN_INTERVAL_MS = 50


def apply_app_palette(app: QApplication) -> None:
    """Palette from theme tokens only (window background, text, native tooltips)."""
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, theme.BG)
    pal.setColor(QPalette.ColorRole.WindowText, theme.TEXT)
    pal.setColor(QPalette.ColorRole.Base, theme.SURFACE)
    pal.setColor(QPalette.ColorRole.Text, theme.TEXT)
    pal.setColor(QPalette.ColorRole.ToolTipBase, theme.SURFACE)
    pal.setColor(QPalette.ColorRole.ToolTipText, theme.TEXT)
    pal.setColor(QPalette.ColorRole.Button, theme.SURFACE_2)
    pal.setColor(QPalette.ColorRole.ButtonText, theme.TEXT)
    app.setPalette(pal)


PROBE_TIMEOUT_S = 3.0        # start screen: a file / folder that has not answered a stat / scan by then is "Not available"


class MainWindow(QWidget):
    open_requested = Signal()
    fullscreen_changed = Signal(bool)

    def __init__(self, controller: PlaybackController, engine: EngineProtocol, clock,
                 parent: QWidget | None = None, store=None, thumbs=None, waveforms=None) -> None:
        super().__init__(parent)
        self.waveforms = waveforms           # WaveformService | None (Audio mode peaks + covers)
        self.thumbs = thumbs                 # ThumbService | None (start-screen card thumbnails)
        if thumbs is not None:
            thumbs.set_gate(lambda: getattr(self, "_start_visible", False))   # safe during teardown
        self.controller = controller
        self.probe_timeout_s = PROBE_TIMEOUT_S      # a start-screen path that does not answer by then is "Not available"
        self._fs: dict[str, object] = {}            # latest worker answer per start-screen path (FileProbe | FolderProbe)
        self._fs_gen = 0                            # token of the newest start-screen refresh
        self._fs_kicking = False
        self.store = store if store is not None else controller._store
        self.engine = engine
        self.clock = clock
        self.setWindowTitle(APP_NAME)
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QPalette.ColorRole.Window, theme.BG)
        self.setPalette(pal)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(640, 360)
        self.setAcceptDrops(True)
        self.resize(1280, 800)

        # ---- widgets ----
        self.header = HeaderBar(self)
        self.surface = VideoSurface(engine)
        self.overlay = Overlay(self.surface)
        self.stage = AudioStage(self.surface)          # Audio mode (spec 13): title block + waveform, below the overlay
        self.stage.set_anchor(self.overlay)
        self.holder = QWidget(self)
        self._holder_layout = QVBoxLayout(self.holder)
        self._holder_layout.setContentsMargins(theme.VIDEO_MARGIN_X, 0, theme.VIDEO_MARGIN_X,
                                               theme.VIDEO_MARGIN_BOTTOM)
        self._holder_layout.addWidget(self.surface)
        self.panel = PlaylistPanel(self._file_state, self.surface)
        self.bubbles = SeekBubbles(self.surface)
        self.flash = PlayFlash(self.surface)           # play / pause flash (spec 11, 2026-12-08)
        self.start_widget: QWidget = StartScreen(
            self.store.recent, self._fs_exists, clock.now,
            playlists=self.store.recent_playlists, folder_info=self._folder_info, thumbs=thumbs,
            folder_exists=self._fs_folder_exists, same_file=self._fs_same_file, unavailable=self._fs_unavailable)
        self._stack = QStackedLayout()
        self._stack.setStackingMode(QStackedLayout.StackingMode.StackAll)
        self._stack.addWidget(self.holder)
        self._stack.addWidget(self.start_widget)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.header)
        root.addLayout(self._stack, 1)

        # ---- overlay menus (children of the video surface) ----
        self._speed_menu = PopupMenu("speed", self.surface)
        self._sub_menu = PopupMenu("track", self.surface)
        self._audio_menu = PopupMenu("track", self.surface)
        self._adj_popup = AdjustPopup(self.surface)       # "Subtitle timing & size" (spec 12.2), opened from the CC menu
        self._speed_menu.chosen.connect(self.controller.set_speed)
        self._sub_menu.chosen.connect(self._on_sub_chosen)
        self._sub_menu.remove_requested.connect(self._on_sub_remove)
        self._audio_menu.chosen.connect(self.controller.select_audio)
        self._overlay_menu_name: dict[PopupMenu, str] = {
            self._speed_menu: "settings", self._sub_menu: "cc", self._audio_menu: "audio", self._adj_popup: "cc"}
        self._open_menus: set[PopupMenu] = set()
        self._tracked: list[PopupMenu] = []
        for m in (self._speed_menu, self._sub_menu, self._audio_menu, self._adj_popup):
            self.track_menu(m)
        ap = self._adj_popup
        ap.delay_step.connect(lambda d, coarse: self.controller.adjust_sub_delay(d, coarse, osd=False))
        ap.scale_step.connect(lambda d: self.controller.adjust_sub_scale(d, osd=False))
        ap.delay_reset.connect(lambda: self.controller.reset_sub_delay(osd=False))
        ap.scale_reset.connect(lambda: self.controller.reset_sub_scale(osd=False))
        ap.reset_all.connect(lambda: self.controller.reset_sub_adjust(osd=False))
        ap.back.connect(lambda: self.open_overlay_menu("cc"))         # "‹": back to the subtitle menu
        ap.chosen.connect(self.controller.set_sub_encoding)
        self.sub_dialog = choose_sub_file                  # native single-file dialog (parent, title, dir) -> path; replaceable in tests
        self._hint = DropHint(self.surface)
        self._start_hint = DropHint(self.start_widget)      # 12.5: subtitle-only drag on the start screen

        # ---- header menus (children of the window, below their header button) ----
        self._recent_sub = PopupMenu("submenu", self)
        self._header_menus: dict[str, PopupMenu] = {n: PopupMenu("header", self) for n in ("File", "Playback", "Settings")}
        self._header_menu_name: dict[PopupMenu, str] = {m: n for n, m in self._header_menus.items()}
        for m in self._header_menus.values():
            m.chosen.connect(self._on_header_choice)      # fired on the root for submenu picks too
            self.track_menu(m)
        self.open_dialog = choose_files                   # native multi-select; (parent, title, start dir) -> [paths]; replaceable in tests
        self.folder_dialog = choose_folder                # native folder picker; replaceable in tests
        self._modal: ModalCard | None = None

        # ---- state ----
        self.vis = OverlayVisibility(clock)
        self.vis.on_changed.append(self._on_vis_changed)
        self._latest: PlayerState | None = None
        self._dirty = True
        self._paused_flag = True
        self._audio: list = []
        self._subs: list = []
        self._aid = None
        self._sid = None
        self._subs_visible = True
        self._dragging = False
        self._meter_running = False
        self._scrub_timer = QElapsedTimer()
        self._scrub_timer.start()
        self.resume_prompt_handler: Callable[[float, object, str], None] | None = None
        self._start_visible = True
        self._view = motion.Tween(1.0, self._on_view_tween, self._on_view_done)    # start-screen presence
        self._stack.setCurrentWidget(self.holder)
        # hold = temporary 2x: Space or the left mouse button held longer than hold_ms
        self.hold_ms = theme.HOLD_MS
        self._hold_timer = QTimer(self)
        self._hold_timer.setSingleShot(True)
        self._hold_timer.timeout.connect(self._hold_fire)
        self._space_down = False        # a Space press is in progress (the key is down)
        self._mouse_down = False        # a left press on the video is in progress
        self._mouse_origin = QPoint()
        self._hold_fired = False        # the hold time elapsed during this press (a boost may not have been possible)
        self._hold_boosted = False      # the boost was started by this press
        self._press_toggled = False     # this press toggled play / pause and nothing has settled it since (double-click undo)

        # ---- wiring ----
        self.surface.resized.connect(self._on_surface_resized)
        self.surface.dpr_changed.connect(self._on_dpr_changed)
        self.surface.double_clicked.connect(self._on_video_double_click)
        self.surface.left_pressed.connect(self._on_left_pressed)
        self.surface.left_moved.connect(self._on_left_moved)
        self.surface.left_released.connect(self._on_left_released)
        c = self.overlay.controls
        c.play_pause.connect(self.controller.toggle_pause)
        c.back30.connect(lambda: self.seek_by(-theme.SKIP_BUTTON_S))
        c.fwd30.connect(lambda: self.seek_by(theme.SKIP_BUTTON_S))
        c.volume_changed.connect(self.controller.set_volume)
        c.mute_toggled.connect(self.controller.toggle_mute)
        c.audio_menu.connect(lambda: self.open_overlay_menu("audio"))
        c.sub_menu.connect(lambda: self.open_overlay_menu("cc"))
        c.speed_menu.connect(lambda: self.open_overlay_menu("settings"))
        c.fullscreen.connect(self.toggle_fullscreen)
        c.hover_changed.connect(self._on_hover_controls)
        c.prev_file.connect(self.controller.previous)
        c.next_file.connect(self.controller.next)
        c.playlist_toggled.connect(self.panel.toggle)
        c.remaining_changed.connect(self.stage.row.set_remaining)
        r = self.stage.row                      # audio mode (13.15): the same actions from the control row under the waveform
        r.play_pause.connect(self.controller.toggle_pause)
        r.back30.connect(lambda: self.seek_by(-theme.SKIP_BUTTON_S))
        r.fwd30.connect(lambda: self.seek_by(theme.SKIP_BUTTON_S))
        r.volume_changed.connect(self.controller.set_volume)
        r.mute_toggled.connect(self.controller.toggle_mute)
        r.audio_menu.connect(lambda: self.open_overlay_menu("audio"))
        r.speed_menu.connect(lambda: self.open_overlay_menu("settings"))
        r.fullscreen.connect(self.toggle_fullscreen)
        r.prev_file.connect(self.controller.previous)
        r.next_file.connect(self.controller.next)
        r.playlist_toggled.connect(self.panel.toggle)
        r.remaining_clicked.connect(lambda: c.set_remaining(not c.remaining()))
        self.panel.jump_requested.connect(self.controller.jump_to)
        self.panel.close_requested.connect(self.panel.close_panel)
        self.panel.opened.connect(self._panel_state_changed)
        self.panel.closed.connect(self._panel_state_changed)
        w = self.stage.wave                     # the waveform is the only seek surface in audio mode (spec 13.6)
        w.seek_requested.connect(self._on_wave_seek)
        w.drag_started.connect(self._on_drag_started)
        w.drag_moved.connect(self._on_wave_drag_moved)
        w.drag_finished.connect(self._on_drag_finished)
        self.stage.waveform_failed.connect(lambda: self.engine.show_osd(theme.AUDIO_FAIL_OSD))
        self.controller.audio_mode_changed.connect(self._on_audio_mode)
        self.controller.sub_files_changed.connect(self._on_sub_files_changed)
        self.controller.sub_adjust_changed.connect(self._sync_adjust_popup)
        engine.level.connect(self.stage.wave.on_level)       # live loudness for the pulse (13.8)
        if waveforms is not None:
            waveforms.ready.connect(self._on_wave_ready)
            waveforms.failed.connect(self.stage.set_failed)
            waveforms.cover_ready.connect(self.stage.set_cover)
        t = self.overlay.timeline
        t.hover_changed.connect(self._on_hover_controls)
        t.seek_requested.connect(self.controller.seek_to)
        t.drag_started.connect(self._on_drag_started)
        t.drag_moved.connect(self._on_drag_moved)
        t.drag_finished.connect(self._on_drag_finished)
        self.header.menu_requested.connect(self._on_header_menu_requested)
        self.controller.folder_settings_changed.connect(self._on_folder_settings_changed)
        self.header.logo_clicked.connect(self._on_logo_clicked)
        self._wire_start(self.start_widget)

        ctrl = self.controller
        ctrl.state_changed.connect(self._on_state)
        ctrl.tracks_changed.connect(self._on_tracks)
        ctrl.title_changed.connect(self._on_title)
        ctrl.resume_prompt.connect(self._on_resume_prompt)
        ctrl.fatal.connect(self._on_fatal)
        ctrl.missing_file.connect(self._on_missing_file)
        ctrl.recent_changed.connect(self._refresh_start)
        ctrl.busy_changed.connect(self._on_busy)
        ctrl.playlist_changed.connect(self._on_playlist_changed)
        ctrl.playlist_index_changed.connect(self._on_playlist_index)
        ctrl.playlist_empty.connect(self._on_playlist_empty)

        self._timer_ui = QTimer(self)
        self._timer_ui.setInterval(100)
        self._timer_ui.timeout.connect(self._tick_ui)
        self._timer_ui.start()
        self._timer_ctrl = QTimer(self)
        self._timer_ctrl.setInterval(1000)
        self._timer_ctrl.timeout.connect(self.controller.tick)
        self._timer_ctrl.start()

        self._set_tracking(self.surface)
        QApplication.instance().installEventFilter(self)
        self._apply_fs_layout()

    # ================= helpers =================
    @staticmethod
    def _set_tracking(w: QWidget) -> None:
        w.setMouseTracking(True)
        for ch in w.findChildren(QWidget):
            ch.setMouseTracking(True)

    def set_start_widget(self, w: QWidget) -> None:
        """Replace the start screen."""
        self._stack.removeWidget(self.start_widget)
        self.start_widget.deleteLater()
        self.start_widget = w
        self._stack.addWidget(w)
        self._wire_start(w)
        self._show_start(self._start_visible, animate=False)

    def _wire_start(self, w: QWidget) -> None:
        for sig, slot in (("open_requested", self.open_requested.emit),
                          ("folder_open_requested", self.show_open_folder_dialog),
                          ("file_chosen", self.controller.open),
                          ("remove_requested", self.controller.remove_entry),
                          ("folder_chosen", self.controller.open_folder),
                          ("folder_remove_requested", self._remove_playlist)):
            if hasattr(w, sig):
                getattr(w, sig).connect(slot)

    def _refresh_start(self) -> None:
        if self.panel.is_open():
            self.panel.refresh()
        if not self._start_visible:
            return                      # folder cards scan their folders: refresh when the screen is shown
        self._kick_probes()
        r = getattr(self.start_widget, "refresh", None)
        if r:
            r()                         # at once, with what is known (a path not yet answered is shown as before)

    # ---- start-screen filesystem probes (QA #19): stat / scan on worker threads, answers cached here ----
    def _kick_probes(self) -> None:
        """Start one probe per Continue-watching / Recent file and per folder card. A probe that has not answered after
        `probe_timeout_s` marks its path "unavailable"; answers of an older refresh are dropped (generation token)."""
        self._fs_gen += 1
        gen = self._fs_gen
        files = [e.key.path for e in self.store.recent()]
        folders = [pe.folder for pe in self.store.recent_playlists()]
        self._fs = {p: v for p, v in self._fs.items() if p in set(files) | set(folders)}
        self._fs_kicking = True
        try:
            for kind, paths in (("file", files), ("folder", folders)):
                for path in dict.fromkeys(paths):
                    self._probe(gen, kind, path)
        finally:
            self._fs_kicking = False

    def _probe(self, gen: int, kind: str, path: str) -> None:
        if kind == "file":
            work = lambda: fsprobe.probe_file(path)             # noqa: E731  (looked up at call time)
            gone = fsprobe.FileProbe("unavailable")
        else:
            work = lambda: fsprobe.probe_folder(path)           # noqa: E731
            gone = fsprobe.FolderProbe("unavailable")
        self.controller.fs_jobs.run(("probe", kind, path), work,
                                    lambda res: self._probe_done(gen, kind, path, res),
                                    self.probe_timeout_s, lambda: self._probe_done(gen, kind, path, gone))

    def _probe_done(self, gen: int, kind: str, path: str, res) -> None:
        if gen != self._fs_gen:
            return                      # a newer refresh superseded this request
        if isinstance(res, FsError):
            res = fsprobe.FileProbe("unavailable") if kind == "file" else fsprobe.FolderProbe("unavailable")
        self._fs[path] = res
        if not self._fs_kicking and self._start_visible:
            r = getattr(self.start_widget, "refresh", None)
            if r:
                r()

    def _fs_state(self, path: str) -> str:
        p = self._fs.get(path)
        return p.state if p is not None else "pending"

    def _fs_exists(self, entry) -> bool:
        return self._fs_state(entry.key.path) in ("ok", "pending")      # not yet answered: assume it is there

    def _fs_folder_exists(self, folder: str) -> bool:
        return self._fs_state(folder) in ("ok", "pending")

    def _fs_unavailable(self, path: str) -> bool:
        return self._fs_state(path) == "unavailable"

    def _fs_same_file(self, entry) -> bool:
        p = self._fs.get(entry.key.path)
        if not isinstance(p, fsprobe.FileProbe) or p.ident is None:
            return True
        return p.ident.size == entry.key.size and p.ident.mtime == entry.key.mtime

    def _on_busy(self, text: str) -> None:
        """A folder scan is slow (> 300 ms): a small hint, gone when it ends. Start screen: the toast; player: the OSD."""
        toast = getattr(self.start_widget, "toast", None)
        if self._start_visible and toast is not None:
            if text:
                toast.show_error("", text)
            elif toast.is_showing() and toast._prefix == BUSY_READING:
                toast.dismiss(True)
        elif text:
            self.engine.show_osd(text)

    def _show_start(self, show: bool, animate: bool = True) -> None:
        """Start screen <-> player cross-fade (spec 11, 200 ms). The logic (flags, focus, overlay) switches at once;
        only the painted alpha of the start screen animates, and it takes no mouse once it is on its way out."""
        self._start_visible = show
        w = self.start_widget
        w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, not show)
        if show:
            if isinstance(self._modal, ResumePrompt):
                self._modal.close_card()            # back to the start screen: the prompt is moot
            self._refresh_start()
            w.show()
            w.raise_()
            self.overlay.hide()
            self.setFocus()
            if animate:
                self._view.go(1.0, theme.MOTION_VIEW_MS, motion.ENTER)
            else:
                self._view.set(1.0)
        else:
            d = getattr(w, "toast", None)
            if d is not None:
                d.dismiss()
            self._sync_overlay(animate=False)
            self.surface.setFocus()
            if animate:
                self._view.go(0.0, theme.MOTION_VIEW_MS, motion.OUT)
            else:
                self._view.set(0.0)

    def _on_view_tween(self) -> None:
        v = self._view.value
        w = self.start_widget
        if hasattr(w, "set_transition"):
            if self._start_visible:       # incoming: opacity and scale 0.98 -> 1
                w.set_transition(v, theme.MOTION_VIEW_SCALE + (1.0 - theme.MOTION_VIEW_SCALE) * v)
            else:                         # outgoing: plain fade, the player shows through
                w.set_transition(v, 1.0)
        else:
            w.update()

    def _on_view_done(self) -> None:
        if not self._start_visible and self._view.value <= 0.0:
            self.start_widget.hide()
        elif hasattr(self.start_widget, "set_transition"):
            self.start_widget.set_transition(1.0, 1.0)

    def track_menu(self, menu: PopupMenu) -> None:
        """Register a root PopupMenu: it blocks overlay hiding while open, and Esc / an outside click closes it."""
        self._tracked.append(menu)
        menu.opened.connect(lambda m=menu: self._menu_opened(m))
        menu.closed.connect(lambda m=menu: self._menu_closed(m))

    def _menu_opened(self, m: PopupMenu) -> None:
        if m._parent_menu is not None:      # submenus do not count separately
            return
        self._open_menus.add(m)
        self._cancel_hold()
        self._sync_menu_open()
        name = self._overlay_menu_name.get(m)
        if name:
            self.overlay.controls.set_active_button(name)
            self.stage.row.set_active_button(name)
        hname = self._header_menu_name.get(m)
        if hname:
            self.header.set_active(hname)

    def _menu_closed(self, m: PopupMenu) -> None:
        if m._parent_menu is not None:
            return
        self._open_menus.discard(m)
        self._sync_menu_open()
        if m in self._overlay_menu_name and not any(o.is_open() for o in self._overlay_menu_name if o is not m):
            self.overlay.controls.set_active_button(None)
            self.stage.row.set_active_button(None)
        if m in self._header_menu_name:
            self.header.set_active(None)
        if self._modal is None:
            (self.setFocus if self._start_visible else self.surface.setFocus)()

    def _sync_menu_open(self) -> None:
        """The playlist panel counts as an open menu (spec 9.2 / 3.3)."""
        self.vis.set_menu_open(bool(self._open_menus) or self.panel.is_open())

    def close_menus(self) -> bool:
        """Close every open menu. True if one was open."""
        was = bool(self._open_menus)
        for m in list(self._open_menus):
            m.close_menu()
        return was

    def set_menu_open(self, b: bool) -> None:
        """For header menus that are not PopupMenus (kept for symmetry)."""
        self.vis.set_menu_open(b)

    # ================= engine / controller signals =================
    def _on_state(self, st: PlayerState) -> None:
        first = self._latest is None
        self._latest = st
        self._dirty = True
        paused = st.state != PlayState.PLAYING
        if paused != self._paused_flag or first:
            self._paused_flag = paused
            self.vis.set_paused(paused)
            self.overlay.controls.set_playing(not paused)
            self.stage.row.set_playing(not paused)
        idle = st.state == PlayState.IDLE
        if idle:
            self.stage.hide_now()                       # stop / start screen: the stage never lingers
        elif not self.controller.audio_mode and st.state != PlayState.LOADING:
            self.stage.hide_now()                       # a video file is playing
        elif not self._dragging:
            self.stage.set_progress(st.position, st.duration, st.state == PlayState.PLAYING, st.speed,
                                    st.state == PlayState.ENDED)
            if self.stage.active and (st.state == PlayState.ENDED) == self._meter_running:
                self._sync_meter()
        if idle != self._start_visible:
            self._show_start(idle)
            if not idle:
                self.vis.key_pressed()

    def _on_tracks(self, audio, subs, aid, sid, subs_visible) -> None:
        self._audio, self._subs, self._aid, self._sid, self._subs_visible = audio, subs, aid, sid, subs_visible
        c = self.overlay.controls
        c.set_audio_visible(len(audio) > 1)
        self.stage.row.set_audio_visible(len(audio) > 1)
        c.set_subs(True, sid is not None and subs_visible)      # CC stays usable without tracks: "Add subtitle file..." lives there
        self.overlay.relayout(self.surface.width(), self.surface.height())

    def _on_title(self, title: str) -> None:
        self.setWindowTitle(title)
        name = title[: -len(TITLE_SUFFIX)] if title.endswith(TITLE_SUFFIX) else ""
        pl = self.controller.playlist
        if pl is not None and self.controller.playlist_index >= 0:
            # spec 9.2: the header shows "<file name> · 6 / 8"
            suffix = f" ({self.controller.playlist_index + 1}/{len(pl)})"
            if name.endswith(suffix):
                name = name[: -len(suffix)] + f" \u00b7 {self.controller.playlist_index + 1} / {len(pl)}"
        self.header.set_file_name(name)

    def _on_resume_prompt(self, position: float, duration, title: str) -> None:
        if self.resume_prompt_handler is not None:
            self.resume_prompt_handler(position, duration, title)
            return
        card = ResumePrompt(self, position, duration, title)
        card.answered.connect(self.controller.resume_answer)
        self._open_modal(card)

    def _on_missing_file(self, entry) -> None:
        card = FileNotFoundDialog(self, os.path.basename(entry.key.path))
        card.remove_requested.connect(lambda k=entry.key: self._remove_missing(k))
        self._open_modal(card)

    def _remove_missing(self, key) -> None:
        self.controller.remove_entry(key)
        if self.store.get_playlist(key.path) is not None:      # a missing folder card: drop it too
            self._remove_playlist(key.path)

    def _on_fatal(self, name: str) -> None:
        if self._modal is not None:
            self._modal.close_card()
        show = getattr(self.start_widget, "show_error", None)
        if show:
            show(name)

    def _open_modal(self, card: ModalCard) -> None:
        self._cancel_hold()
        self.close_menus()
        if self._modal is not None:
            self._modal.close_card()
        self._modal = card
        card.dismissed.connect(lambda c=card: self._modal_gone(c))
        card.setFocus(Qt.FocusReason.PopupFocusReason)

    def show_about(self) -> None:
        self._open_modal(AboutDialog(self))

    def _modal_gone(self, card: ModalCard) -> None:
        if self._modal is card:
            self._modal = None
            (self.setFocus if self._start_visible else self.surface.setFocus)()

    def modal(self) -> ModalCard | None:
        return self._modal

    # ================= playlist =================
    def _file_state(self, path: str):
        """(position, duration, finished) of a playlist file from the store, or None. The file's identity comes from
        the scan that built the playlist (no disk access here)."""
        i = self.controller.file_identity(path)
        if i is None:
            return None
        e = self.store.get(FileKey(path, i.size, i.mtime))
        return (e.position, e.duration, e.finished) if e else None

    def _folder_info(self, pe) -> FolderInfo | None:
        """Folder card data from the worker's scan of the folder (cached in self._fs) + ONE batched store query."""
        p = self._fs.get(pe.folder)
        if not isinstance(p, fsprobe.FolderProbe) or p.state != "ok" or p.playlist is None or len(p.playlist) == 0:
            return None
        pl = p.playlist
        keyed = [(it, p.idents[it.path]) for it in pl.items if it.path in p.idents]
        got = self.store.get_many([FileKey(it.path, i.size, i.mtime) for it, i in keyed], [i.nk for _it, i in keyed])
        ent = {it.path: got.get(i.nk) for it, i in keyed}
        nxt = next((n for n, it in enumerate(pl.items) if not (ent.get(it.path) and ent[it.path].finished)), 0)
        # start-folder.html: "Next up: 33 NN Backpropagation" (number kept, extension dropped)
        it = pl.item(nxt)
        e, i = ent.get(it.path), p.idents.get(it.path)
        return FolderInfo(len(pl), nxt + 1, os.path.splitext(it.name)[0], it.path,
                          e.position if e else 0.0, e.duration if e else None,
                          i.size if i else None, i.mtime if i else None)

    def _remove_playlist(self, folder: str) -> None:
        self.store.remove_playlist(folder)
        self._refresh_start()

    def _update_playlist_controls(self) -> None:
        pl = self.controller.playlist
        n = len(pl) if pl is not None else 0
        self.overlay.controls.set_playlist(pl is not None, self.controller.playlist_index, n)
        self.stage.row.set_playlist(pl is not None, self.controller.playlist_index, n)

    def _on_playlist_changed(self, pl) -> None:
        self.panel.set_playlist(pl)
        self.panel.set_index(self.controller.playlist_index)
        self._update_playlist_controls()

    def _on_playlist_index(self, index: int) -> None:
        self.panel.set_index(index)
        self._update_playlist_controls()

    def _panel_state_changed(self) -> None:
        self.overlay.controls.set_panel_open(self.panel.is_open())
        self.stage.row.set_panel_open(self.panel.is_open())
        self.stage.set_panel_open(self.panel.is_open())
        self._sync_menu_open()
        if self.panel.is_open():
            self._cancel_hold()
            self.close_menus()
            self.vis.key_pressed()

    def toggle_playlist(self) -> None:
        if self.controller.playlist is not None and not self._start_visible:
            self.panel.toggle()

    def _on_playlist_empty(self, name: str) -> None:
        if self._start_visible:
            show = getattr(self.start_widget, "toast", None)
            if show is not None:
                show.show_error("", NO_MEDIA_MSG)
        else:
            self.engine.show_osd(NO_MEDIA_MSG)

    def show_open_folder_dialog(self) -> None:
        path = self.folder_dialog(self, "Open folder", "")
        if path:
            self.controller.open_folder(path)

    # ================= periodic =================
    def _tick_ui(self) -> None:
        self.vis.tick()
        self._apply_state()

    def _apply_state(self) -> None:
        if not self._dirty or self._latest is None:
            return
        self._dirty = False
        st = self._latest
        c = self.overlay.controls
        if not self._dragging:
            c.set_time(st.position, st.duration)
            self.overlay.timeline.set_progress(st.position, st.duration)
            self.stage.row.set_time(st.duration if st.state == PlayState.ENDED and st.duration else st.position,
                                    st.duration)
        c.set_volume(st.volume, st.muted)
        c.set_speed(st.speed)
        self.stage.row.set_volume(st.volume, st.muted)
        self.stage.row.set_speed(st.speed)

    # ================= overlay visibility =================
    def _on_vis_changed(self) -> None:
        self._sync_overlay()
        self._apply_cursor()
        self.controller.on_overlay_changed(self.vis.visible and not self.controller.audio_mode, self.surface.height())

    def _sync_overlay(self, animate: bool = True) -> None:
        """The bottom overlay follows the show / hide rules for video; in audio mode there is none at all (13.15)."""
        if not self._start_visible:
            self.overlay.fade_to(self.vis.visible and not self.controller.audio_mode, animate=animate)

    def _apply_cursor(self) -> None:
        """The cursor hides with the overlay for video (3.3); in audio mode it never hides (13.9)."""
        show = self.vis.cursor_visible or self.controller.audio_mode
        if show:
            self.surface.unsetCursor()
        else:
            self.surface.setCursor(Qt.CursorShape.BlankCursor)
        self.stage.set_cursor_hidden(not show)

    def _on_hover_controls(self, b: bool) -> None:
        self.vis.set_hover_controls(b)

    def _on_dpr_changed(self, _dpr: float) -> None:
        """Moved to a monitor with another scale: everything is laid out in logical px, so only repaint the
        overlay widgets (the video surface re-renders itself at the new framebuffer size)."""
        self.overlay.update()
        self.overlay.controls.update()
        self.header.update()
        self.stage.on_dpr_changed()

    def _on_surface_resized(self, w: int, h: int) -> None:
        self.overlay.relayout(w, h)
        self.stage.relayout(w, h)
        self._apply_panel_bottom()
        self.bubbles.place(w, h)
        self.flash.place(w, h)
        self.controller.on_overlay_changed(self.vis.visible, h)
        for m in list(self._open_menus):
            name = self._overlay_menu_name.get(m)
            if m is self._adj_popup:
                self.open_adjust_popup()
            elif name:
                self.open_overlay_menu(name)

    # ================= timeline =================
    def _on_drag_started(self) -> None:
        self._dragging = True
        self.vis.set_dragging(True)

    def _on_drag_moved(self, t: float) -> None:
        dur = self._latest.duration if self._latest else None
        self.overlay.controls.set_time(t, dur)
        if self._scrub_timer.elapsed() >= SCRUB_MIN_INTERVAL_MS:
            self._scrub_timer.restart()
            self.controller.seek_to(t)

    def _on_wave_seek(self, t: float) -> None:
        self.controller.seek_to(t)

    def _on_wave_drag_moved(self, t: float) -> None:
        self._on_drag_moved(t)
        self.stage.row.set_time(t, self._latest.duration if self._latest else None)

    # ================= audio mode (spec 13) =================
    def _apply_panel_bottom(self) -> None:
        """9.2 / 13.15: the playlist panel stops 64 px above the bottom in audio mode (the fullscreen button stays reachable)."""
        self.panel.set_bottom(AL.panel_bottom(self.controller.audio_mode))
        self.panel.place()

    def _on_wave_ready(self, key: str, peaks) -> None:
        self.stage.set_peaks(key, peaks)
        self._sync_meter()

    def _sync_meter(self) -> None:
        """The loudness-measuring audio filter exists only while the pulse can show: Audio mode, bars ready, animations
        on, window not minimised, file not ended. (Paused: the engine keeps the filter but stops polling.)"""
        want = (self.controller.audio_mode and self.stage.active and motion.driver().enabled and not self.isMinimized()
                and self.stage.wave.mode in ("grow", "ready")
                and not (self._latest is not None and self._latest.state == PlayState.ENDED))
        self._meter_running = want
        if want:
            self.engine.start_level_meter()
        else:
            self.engine.stop_level_meter()

    def _on_audio_mode(self, on: bool, info: dict) -> None:
        self._sync_overlay(animate=False)          # audio mode: no overlay; the video overlay returns for a video file
        self._apply_cursor()
        self._apply_panel_bottom()
        if not on:
            self.engine.stop_level_meter()
            if self.waveforms is not None:
                self.waveforms.cancel()
            self.stage.begin_leave()
            return
        path = self.controller.current_path
        key = None
        if self.waveforms is not None and path:
            key = self.waveforms.request(path)
            if info.get("has_cover"):
                self.waveforms.request_cover(path)
        self.stage.show_file(path, info, key)
        self.stage.set_fullscreen(self.isFullScreen())
        self._apply_cursor()
        st = self._latest
        if st is not None:
            self.stage.set_progress(st.position, st.duration, st.state == PlayState.PLAYING, st.speed,
                                    st.state == PlayState.ENDED, jump=True)
        self._sync_meter()

    def _on_drag_finished(self, t: float) -> None:
        self._dragging = False
        self.controller.seek_to(t)
        self._dirty = True
        self.vis.set_dragging(False)

    # ================= menus =================
    def open_overlay_menu(self, kind: str) -> None:
        """kind: 'settings' (speed), 'cc' (subtitles), 'audio'."""
        menu = {"settings": self._speed_menu, "cc": self._sub_menu, "audio": self._audio_menu}[kind]
        for m in (self._speed_menu, self._sub_menu, self._audio_menu, self._adj_popup):
            if m is not menu and m.is_open():
                m.close_menu()
        audio_ui = self.controller.audio_mode and self.stage.active and kind in ("settings", "audio")
        menu.set_max_height(10 ** 6 if audio_ui else None)       # audio mode: every row, then cut to the room (13.15)
        if kind == "settings":
            cur = self._latest.speed if self._latest else 1.0
            items = [MenuItem("Normal" if s == 1.0 else f"{s:g}\u00d7", s, checked=abs(s - cur) < 1e-9, scroll=audio_ui)
                     for s in speed_steps.STEPS]
            menu.set_items(items, title="Playback speed")
        elif kind == "cc":
            menu.set_items(self._sub_menu_items(), title="Subtitles", footer="J next track \u00b7 V show/hide")
        else:
            items = [MenuItem(track_labels.audio_label(t), t.id, checked=self._aid == t.id) for t in self._audio]
            menu.set_items(items, title="Audio", footer="A next track")
        if audio_ui:
            self._popup_audio_menu(kind, menu)
            return
        rect = self.overlay.controls.button_rects()[kind]
        right = self.overlay.controls.mapTo(self.surface, QPoint(rect.right() + 1, 0)).x()
        menu.popup_above(right, self.surface.height() - theme.MENU_BOTTOM_GAP)

    def _popup_audio_menu(self, kind: str, menu: PopupMenu) -> None:
        """13.15: the speed menu opens above the gear (right-aligned, 8 px gap, 8 px inside the stage; a stage too short
        for it scrolls inside); the audio-track menu opens below its button at the stage's top-right."""
        row = self.stage.row
        w, natural = menu.box_size()
        sh = self.surface.height()
        if kind == "settings":
            g = row.gear_rect()
            x, y, w, h = AL.menu_rect(g.right() + 1, g.y(), w, natural, sh)
            menu.set_max_height(h)
            menu.popup_above(g.right() + 1, y + h)
        else:
            b = row.rect_of("audio")
            left = max(theme.AUDIO_MENU_INSET, b.right() + 1 - w)
            menu.set_max_height(max(80, sh - (b.bottom() + 1 + theme.AUDIO_MENU_GAP) - theme.AUDIO_MENU_INSET))
            menu.popup_below(left, b.bottom() + 1 + theme.AUDIO_MENU_GAP)

    # ---- subtitle menu (spec 12.1) ----
    def _sub_menu_items(self) -> list[MenuItem]:
        rows = self.controller.sub_rows()
        items: list[MenuItem] = []
        for r in rows:
            if r.kind == "off":
                items.append(MenuItem("Off", None, checked=r.checked, scroll=True))
            elif r.kind == "emb":
                items.append(MenuItem(r.name, r.id, detail=r.detail, checked=r.checked, scroll=True))
            else:
                items.append(MenuItem(r.name, ("ext", r.path), detail=r.detail, checked=r.checked and not r.missing,
                                      tag="Missing" if r.missing else "External", tag_kind="missing" if r.missing else "",
                                      removable=True, disabled=r.missing, scroll=True, tooltip=r.path or ""))
        if len(rows) == 1:
            items.append(MenuItem(text="No subtitles found next to this video", kind="note"))
        d, s = self.controller.sub_delay_ms, self.controller.sub_scale
        custom = not sub_adjust.is_default(d, s)
        items += [separator(),
                  MenuItem("Add subtitle file\u2026", "add", icon="plus"),
                  MenuItem("Adjust timing and size\u2026", "adjust", icon="sliders",
                           value_text=sub_adjust.summary(d, s) if custom else "", chevron=not custom)]
        return items

    def _on_sub_chosen(self, value) -> None:
        c = self.controller
        if value == "add":
            self.show_sub_dialog()
        elif value == "adjust":
            self.open_adjust_popup()
        elif isinstance(value, tuple) and value[0] == "ext":
            if c.select_external(value[1]):
                self._osd_sub()
        else:
            c.select_sub(value)

    def _on_sub_remove(self, value) -> None:
        if isinstance(value, tuple) and value[0] == "ext":
            self.controller.remove_external(value[1])

    def _on_sub_files_changed(self) -> None:
        if self._sub_menu.is_open():
            self.open_overlay_menu("cc")
        if self._adj_popup.is_open():
            self._sync_adjust_popup()

    def _sync_adjust_popup(self, *_a) -> None:
        c = self.controller
        self._adj_popup.set_state(c.sub_delay_ms, c.sub_scale, c.sub_encoding, c.encoding_applies)

    def open_adjust_popup(self) -> None:
        for m in (self._speed_menu, self._sub_menu, self._audio_menu):
            if m.is_open():
                m.close_menu()
        self._sync_adjust_popup()
        rect = self.overlay.controls.button_rects()["cc"]
        right = self.overlay.controls.mapTo(self.surface, QPoint(rect.right() + 1, 0)).x()
        self._adj_popup.popup_above(right, self.surface.height() - theme.MENU_BOTTOM_GAP)

    def show_sub_dialog(self) -> None:
        """Add subtitle file... / File > Open subtitle file...: native dialog starting in the video's folder (or its Subs folder)."""
        cur = self.controller.current_path
        if cur is None or self._start_visible:
            return
        start = os.path.dirname(cur)
        for n in ("Subs", "Subtitles"):
            if os.path.isdir(os.path.join(start, n)):
                start = os.path.join(start, n)
                break
        path = self.sub_dialog(self, "Open subtitle file", start)
        if path:
            self.controller.add_subtitle_file(path)

    def _on_header_menu_requested(self, name: str) -> None:
        menu = self._header_menus[name]
        was_open = menu.is_open()
        self.close_menus()
        if was_open or self._modal is not None:
            return
        {"File": self._build_file_menu, "Playback": self._build_playback_menu,
         "Settings": self._build_settings_menu}[name](menu)
        menu.popup_below(self.header.button_rect(name).left(), theme.HEADER_MENU_TOP)

    def _on_logo_clicked(self) -> None:
        """The logo is a button: during playback it does what File/Playback > Stop does; on the start screen nothing."""
        if not self._start_visible:
            self._on_header_choice("stop")

    def _build_file_menu(self, menu: PopupMenu) -> None:
        entries = self.store.recent()
        sub = [header_item("Recent files")]
        sub += [MenuItem(os.path.basename(e.key.path), ("recent", e.key.path)) for e in entries[:10]]
        sub += [separator(), MenuItem("Clear list", "clear")]
        self._recent_sub.set_items(sub)
        menu.set_items([
            MenuItem("Open\u2026", "open", shortcut="Ctrl+O"),
            MenuItem("Open folder…", "open_folder", shortcut="Ctrl+Shift+O"),
            MenuItem("Open subtitle file\u2026", "open_sub", disabled=self._start_visible),
            MenuItem("Recent files", None, submenu=self._recent_sub, disabled=not entries),
            separator(),
            MenuItem("Exit", "exit", shortcut="Alt+F4"),
        ])

    def _build_playback_menu(self, menu: PopupMenu) -> None:
        off = self._start_visible          # no file open
        no_pl = off or self.controller.playlist is None      # playlist items need a playlist
        rows = [("Play/Pause", "playpause", "Space"), ("Stop", "stop", ""), None,
                ("Next file", "next_file", "N", no_pl), ("Previous file", "prev_file", "P", no_pl),
                ("Playlist", "playlist", "L", no_pl), None,
                ("Faster", "faster", "]"), ("Slower", "slower", "["), ("Normal speed", "normal", "Backspace"), None,
                ("Next frame", "next_frame", "."), ("Previous frame", "prev_frame", ","), None,
                ("Fullscreen", "fullscreen", "F"), ("Show info", "info", "I"), None,
                ("Reopen with software decoding", "reopen_sw", "")]
        menu.set_items([separator() if r is None else MenuItem(r[0], r[1], shortcut=r[2],
                                                               disabled=r[3] if len(r) > 3 else off)
                        for r in rows])

    def _build_settings_menu(self, menu: PopupMenu) -> None:
        menu.set_items([MenuItem("Force software decoding", "force_sw", checkable=True,
                                 checked=self.store.force_software),
                        separator(),
                        MenuItem("Forget settings for this folder", "forget_folder",
                                 disabled=self._start_visible or not self.controller.has_folder_settings),
                        separator(),
                        MenuItem(f"About {APP_NAME}", "about")])

    def _on_folder_settings_changed(self, _has: bool) -> None:
        """Keep an open Settings menu in step (saved / cleared / another file)."""
        m = self._header_menus["Settings"]
        if m.is_open():
            self._build_settings_menu(m)

    def _on_header_choice(self, value) -> None:
        c = self.controller
        if isinstance(value, tuple) and value[0] == "recent":
            c.open(value[1])
            return
        actions = {
            "open": self.open_requested.emit, "open_folder": self.show_open_folder_dialog,
            "open_sub": self.show_sub_dialog, "next_file": c.next, "prev_file": c.previous, "playlist": self.toggle_playlist, "exit": self.close, "clear": c.clear_recent,
            "playpause": self.user_toggle_pause, "stop": c.stop, "faster": c.speed_up, "slower": c.speed_down,
            "normal": c.speed_reset, "next_frame": c.frame_step, "prev_frame": c.frame_back_step,
            "fullscreen": self.toggle_fullscreen, "info": self.show_info, "reopen_sw": c.reopen_software,
            "forget_folder": c.forget_folder_settings, "about": self.show_about,
            "force_sw": lambda: c.set_force_software(not self.store.force_software),
        }
        fn = actions.get(value)
        if fn:
            fn()

    def open_when_ready(self, path: str | list[str]) -> None:
        """Open `path` (one path or a list of files / folders) once the video surface has its GL context and mpv's render context exists.
        (Loading before that makes vo=libmpv fail, e.g. for a path given on the command line.)"""
        if self.surface._gl_ready:
            self.controller.open_paths([path] if isinstance(path, str) else list(path))
        else:
            QTimer.singleShot(20, lambda: self.open_when_ready(path))

    # ================= open dialog / drag and drop =================
    def show_open_dialog(self) -> None:
        paths = self.open_dialog(self, "Open", "")
        if paths:
            self.controller.open_paths(list(paths))

    @staticmethod
    def _dropped_paths(mime) -> list[str]:
        """Existing local files and folders in the drop, in the order given."""
        return [p for p in (u.toLocalFile() for u in mime.urls() if u.isLocalFile()) if os.path.exists(p)]

    @staticmethod
    def _split_drop(paths: list[str]) -> tuple[list[str], list[str]]:
        """(subtitle files, everything else): only .srt .ass .ssa .vtt .sub FILES count as subtitles."""
        subs = [p for p in paths if os.path.isfile(p) and sub_files.is_sub_ext(p)]
        return subs, [p for p in paths if p not in subs]

    def _sub_only_drag(self, mime) -> bool:
        subs, rest = self._split_drop(self._dropped_paths(mime))
        return bool(subs) and not rest

    def dragEnterEvent(self, e) -> None:
        m = e.mimeData()
        if self._modal is None and self._dropped_paths(m):
            e.acceptProposedAction()
            if self._sub_only_drag(m):
                if not self._start_visible and self.controller.current_path:
                    self._hint.show_for(os.path.basename(self.controller.current_path))
                elif self._start_visible:
                    drop = self.start_widget.geo().drop
                    if drop is not None and not drop.isEmpty():
                        self._start_hint.show_for("", theme.DROP_START_HINT, drop.toRect())

    def dragMoveEvent(self, e) -> None:
        m = e.mimeData()
        if self._modal is None and self._dropped_paths(m):
            e.acceptProposedAction()

    def dragLeaveEvent(self, e) -> None:
        self._hint.hide_hint()
        self._start_hint.hide_hint()
        super().dragLeaveEvent(e)

    def dropEvent(self, e) -> None:
        self._hint.hide_hint()
        self._start_hint.hide_hint()
        if self._modal is not None:
            return
        paths = self._dropped_paths(e.mimeData())
        if not paths:
            return
        e.acceptProposedAction()
        subs, rest = self._split_drop(paths)
        if rest:                                   # a video / folder in the drop: the video wins, subtitles are ignored
            self.controller.open_paths(rest)
        elif subs:
            if self._start_visible or self.controller.current_path is None:
                toast = getattr(self.start_widget, "toast", None)
                if toast is not None:
                    toast.show_error("", theme.DROP_START_TOAST)
            else:
                self.controller.add_subtitle_files(subs)

    # ================= actions =================
    def seek_by(self, s: int) -> None:
        self.controller.seek_by(s)
        if not self.controller.audio_mode:          # 13.9: the on-screen skip buttons animate instead; the OSD stays
            self.bubbles.flash(s, ("+" if s > 0 else MINUS) + f"{abs(s)} s")
        self.engine.show_osd(("+" if s > 0 else MINUS) + f"{abs(s)} s")

    def toggle_fullscreen(self) -> None:
        self._cancel_hold()
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()
        self._apply_fs_layout()
        self.surface.setFocus()

    def _apply_fs_layout(self) -> None:
        fs = self.isFullScreen()
        self.header.setVisible(not fs)
        m = 0 if fs else theme.VIDEO_MARGIN_X
        self._holder_layout.setContentsMargins(m, 0, m, 0 if fs else theme.VIDEO_MARGIN_BOTTOM)
        self.surface.mask.set_radius(0 if fs else theme.RADIUS_VIDEO)
        self.stage.set_fullscreen(fs)
        self.overlay.controls.set_fullscreen_state(fs)
        self._holder_layout.activate()
        self.layout().activate()
        self.fullscreen_changed.emit(fs)

    def changeEvent(self, e) -> None:
        if e.type() == QEvent.Type.WindowStateChange:
            self._apply_fs_layout()
            self._sync_meter()
        elif e.type() == QEvent.Type.ActivationChange and not self.isActiveWindow():
            self._cancel_hold()
        super().changeEvent(e)

    # ---- play / pause on PRESS, hold = temporary 2x (Space / left mouse button) ----
    def user_toggle_pause(self, flash: bool = True) -> bool:
        """A user toggle (Space, click, menu, media key). True if it changed the state. The new state's icon flashes
        on the video (not in audio mode: the big play button shows it); programmatic pauses never come through here."""
        c = self.controller
        before = c.play_state
        c.toggle_pause()
        changed = c.play_state != before
        if changed and flash and not c.audio_mode:
            self.flash.flash(c.play_state == PlayState.PAUSED)
        return changed

    def _press_toggle(self) -> None:
        """First thing of a Space / button press: toggle at once, then arm the hold timer."""
        if self._modal is None and not self._start_visible:
            self._press_toggled = self.user_toggle_pause()
        self._hold_start()

    def _hold_start(self) -> None:
        self._hold_boosted = False
        self._hold_fired = False
        if self._modal is None and not self._start_visible:
            self._hold_timer.start(self.hold_ms)

    def _hold_fire(self) -> None:
        if not (self._space_down or self._mouse_down):
            return
        self._hold_fired = True             # it IS a hold now: the hold wins over the press toggle
        self._press_toggled = False
        self.flash.cancel()                 # no flash for the hold (nor for its silent resume)
        if self.controller.play_state == PlayState.PAUSED:
            self.controller.toggle_pause()  # the press paused it: a hold means "playing at 2x"
        if self.controller.begin_hold_boost():
            self._hold_boosted = True
            self.vis.key_pressed()          # counts as activity; normal auto-hide rules apply

    def _hold_end(self) -> bool:
        """Release of Space / the button: stop the timer, restore the speed. True if it was a hold (longer than
        hold_ms). A release never toggles."""
        self._hold_timer.stop()
        boosted, self._hold_boosted = self._hold_boosted, False
        fired, self._hold_fired = self._hold_fired, False
        if boosted:
            self.controller.end_hold_boost()
        return boosted or fired

    def _cancel_hold(self) -> None:
        """Abort a press in progress (focus lost, menu / modal / panel opened, fullscreen toggled, close):
        always restore the speed; the later release does nothing."""
        self._space_down = self._mouse_down = False
        self._hold_end()
        self.controller.end_hold_boost()

    def _on_left_pressed(self, pos) -> None:
        if self._start_visible or self._modal is not None:
            return
        self._mouse_down = True
        self._mouse_origin = QPoint(pos)
        self._press_toggled = False
        self.vis.mouse_moved_in_video()
        if not self._space_down:
            self._press_toggle()

    def _on_left_moved(self, pos) -> None:
        if self._mouse_down and not self._hold_boosted and self._hold_timer.isActive()                 and (pos - self._mouse_origin).manhattanLength() > theme.HOLD_SLOP_PX:
            self._hold_timer.stop()         # a drag, not a click and not a hold
            if self._press_toggled:         # take the press toggle back (silently): the net state is unchanged
                self._press_toggled = False
                self.flash.cancel()
                self.controller.toggle_pause()

    def _on_left_released(self) -> None:
        was_down, self._mouse_down = self._mouse_down, False
        if was_down and not self._space_down:
            self._hold_end()

    def _on_video_double_click(self) -> None:
        """The press of the first click already toggled; the double-click is fullscreen and puts play / pause back
        (no second flash), so the net play state is unchanged."""
        if self._press_toggled:
            self._press_toggled = False
            self.controller.toggle_pause()
            self.flash.cancel()
        self.toggle_fullscreen()

    def show_info(self) -> None:
        i = self.engine.info()
        w, h = i.get("size", (0, 0))
        self.engine.show_osd(
            f"Decoder: {i.get('hwdec-current', 'no')}\n{i.get('codec', '')}  {w}\u00d7{h}\n"
            f"Dropped frames: {i.get('dropped', 0)}", 4000)

    def _osd_sub(self) -> None:
        text = self.controller.sub_status_text()
        if text:
            self.engine.show_osd(text)

    def _osd_audio(self) -> None:
        t = next((x for x in self._audio if x.id == self._aid), None)
        if t is not None:
            self.engine.show_osd("Audio: " + track_labels.audio_label(t))

    # ================= keyboard =================
    def keyPressEvent(self, e) -> None:
        k = logical_key(e)          # physical key: independent of the active keyboard layout
        mods = e.modifiers()
        Key = Qt.Key
        if is_altgr_or_ctrl_alt(mods):      # AltGr (= Ctrl+Alt) never triggers a shortcut
            super().keyPressEvent(e)
            return
        if self._modal is not None:
            self._modal.keyPressEvent(e)
            return
        if self._open_menus and (not e.isAutoRepeat() or k in (Key.Key_Up, Key.Key_Down)):
            for m in list(self._open_menus):
                if m.handle_key(k, mods):       # an open menu owns Up / Down / Home / End / Enter / Space / Delete
                    e.accept()
                    return
        if k == Key.Key_Escape:
            if self.close_menus():
                return
            if self.panel.is_open():
                self.panel.close_panel()
                return
            if self.isFullScreen():
                self.toggle_fullscreen()
            return
        ctrl = self.controller
        shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
        if (mods & Qt.KeyboardModifier.ControlModifier) and k == Key.Key_O:
            if shift:
                self.show_open_folder_dialog()
            else:
                self.open_requested.emit()
            return
        if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            super().keyPressEvent(e)
            return
        handled = True
        if k == Key.Key_Space:
            # toggles on PRESS; still down after hold_ms = resume + temporary 2x (release restores). Auto-repeat ignored.
            if not e.isAutoRepeat() and not self._space_down:
                self._space_down = True
                if not self._mouse_down:
                    self._press_toggle()
                self._press_toggled = False         # only a mouse press can be taken back (drag / double-click)
        elif k == Key.Key_MediaTogglePlayPause:
            if not e.isAutoRepeat():
                self.user_toggle_pause()
        elif k == Key.Key_Left:
            self.seek_by(-30 if shift else -5)
        elif k == Key.Key_Right:
            self.seek_by(30 if shift else 5)
        elif k == Key.Key_Up:
            ctrl.volume_by(5)
        elif k == Key.Key_Down:
            ctrl.volume_by(-5)
        elif k == Key.Key_M:
            ctrl.toggle_mute()
        elif k == Key.Key_BracketRight:
            ctrl.speed_up()
        elif k == Key.Key_BracketLeft:
            ctrl.speed_down()
        elif k == Key.Key_Backspace:
            if shift:
                ctrl.reset_sub_adjust(osd=not self._adj_popup.is_open())
            else:
                ctrl.speed_reset()
        elif k == Key.Key_Z:
            ctrl.adjust_sub_delay(-1, shift, osd=not self._adj_popup.is_open())
        elif k == Key.Key_X:
            ctrl.adjust_sub_delay(1, shift, osd=not self._adj_popup.is_open())
        elif k == Key.Key_Minus:
            ctrl.adjust_sub_scale(-1, osd=not self._adj_popup.is_open())
        elif k in (Key.Key_Equal, Key.Key_Plus):
            ctrl.adjust_sub_scale(1, osd=not self._adj_popup.is_open())
        elif k == Key.Key_Period:
            ctrl.frame_step()
        elif k == Key.Key_Comma:
            ctrl.frame_back_step()
        elif k == Key.Key_A:
            ctrl.cycle_audio()
            self._osd_audio()
        elif k == Key.Key_J:
            ctrl.cycle_sub()
            self._osd_sub()
        elif k == Key.Key_V:
            ctrl.toggle_subs()
            self._osd_sub()
        elif k == Key.Key_F:
            self.toggle_fullscreen()
        elif k == Key.Key_I:
            self.show_info()
        elif k == Key.Key_N:
            ctrl.next()
        elif k == Key.Key_P:
            ctrl.previous()
        elif k == Key.Key_L:
            self.toggle_playlist()
        elif k == Key.Key_Home:
            ctrl.restart_from_zero()
        else:
            handled = False
        if handled:
            self.vis.key_pressed()
            e.accept()
        else:
            super().keyPressEvent(e)

    def keyReleaseEvent(self, e) -> None:
        if e.isAutoRepeat() or self._modal is not None or logical_key(e) != Qt.Key.Key_Space or not self._space_down:
            super().keyReleaseEvent(e)
            return
        self._space_down = False
        if not self._mouse_down:
            self._hold_end()
        self.vis.key_pressed()
        e.accept()

    # ================= global events =================
    def _in_surface(self, obj) -> bool:
        return isinstance(obj, QWidget) and (obj is self.surface or self.surface.isAncestorOf(obj))

    def eventFilter(self, obj, ev) -> bool:
        t = ev.type()
        if t == QEvent.Type.MouseMove:
            if self._in_surface(obj) and not self._start_visible:
                self.vis.mouse_moved_in_video()
                self.stage.hover_text(ev.position().toPoint() if obj is self.surface else None)
        elif t == QEvent.Type.FocusOut and obj is self.surface:
            self._cancel_hold()
        elif t == QEvent.Type.Leave:
            if obj is self.surface:
                self.vis.mouse_left_video()
                self.stage.hover_text(None)
        elif t == QEvent.Type.MouseButtonPress and self._open_menus:
            gp = ev.globalPosition().toPoint()
            if not any(m.contains_global(gp) for m in self._open_menus):
                self.close_menus()
                return True
        return False

    # ================= lifecycle =================
    def showEvent(self, e) -> None:
        super().showEvent(e)
        if getattr(self.store, "startup_notice", None):
            QTimer.singleShot(0, self._show_startup_notice)     # once the window has its final size

    def _show_startup_notice(self) -> None:
        """One-time notice from the store (database reset / read-only), shown as a toast on the start screen."""
        msg = getattr(self.store, "startup_notice", None)
        toast = getattr(self.start_widget, "toast", None)
        if not msg or toast is None:
            return
        self.store.startup_notice = None
        toast.show_error("", msg)

    def closeEvent(self, e) -> None:
        """Every cleanup step runs in its own try/except: whatever fails, mpv is terminated and its render context freed."""
        def step(label: str, fn) -> None:
            try:
                fn()
            except Exception:
                import traceback
                print(f"[shutdown] {label} failed:", file=sys.stderr)
                traceback.print_exc()

        def stop_timers() -> None:
            self._cancel_hold()
            self._timer_ui.stop()
            self._timer_ctrl.stop()
            QApplication.instance().removeEventFilter(self)

        def stop_meter() -> None:
            self.engine.stop_level_meter()

        try:
            step("timers", stop_timers)
            step("controller", self.controller.shutdown)
            if self.thumbs is not None:
                step("thumbs", self.thumbs.shutdown)
            if self.waveforms is not None:
                step("waveforms", self.waveforms.shutdown)
            step("audio stage", self.stage.hide_now)
            step("level meter", stop_meter)
            step("icons", release_icons)
        finally:
            try:
                step("render context", self.surface.shutdown_render)
            finally:
                sd = getattr(self.engine, "shutdown", None)
                if sd:
                    step("engine", sd)
        super().closeEvent(e)
