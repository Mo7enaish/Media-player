"""Audio mode UI (spec 13): stage lifecycle, waveform geometry in device pixels, seek / scrub, pulse, title rules,
cover, playlist panel, fullscreen, mp3 -> mp4 -> mp3, and the real engine."""
import os
from pathlib import Path

import pytest
from PySide6.QtCore import QObject, QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hplayer.controller.playback import PlaybackController
from hplayer.core.store import Store
from hplayer.ui import audio_layout as AL
from hplayer.ui import motion, theme
from hplayer.ui.main_window import MainWindow
from tests.arabic import AR_TITLE_TAG
from tests.fakes import A1, FakeClock, FakeEngine

ROOT = Path(__file__).resolve().parent.parent
MEDIA = ROOT / "test_media"
AUDIO = MEDIA / "audio"
DUR = 3600.0
PEAKS = [((i * 37) % 100) / 100.0 for i in range(2000)]
INFO = {"audio_only": True, "title": "Song", "artist": "Band", "album": "Disc", "has_cover": False}
VIDEO = {"audio_only": False, "title": "", "artist": "", "album": "", "has_cover": False}


class FakeWF(QObject):
    ready = Signal(str, object)
    failed = Signal(str, str)
    cover_ready = Signal(str, bytes)

    def __init__(self):
        super().__init__()
        self.enabled = True
        self.requests, self.covers, self.cancels = [], [], 0

    def request(self, path):
        self.requests.append(path)
        return "key:" + path

    def request_cover(self, path):
        self.covers.append(path)

    def cancel(self):
        self.cancels += 1

    def shutdown(self):
        pass


class AEnv:
    def __init__(self, qtbot, tmp_path):
        motion.driver().forced = False                 # animations jump to their end state
        self.clk = motion.ManualClock()
        self.tmp = tmp_path
        self.clock = FakeClock(1000.0)
        self.eng = FakeEngine()
        self.wf = FakeWF()
        self.ctrl = PlaybackController(self.eng, Store(":memory:"), self.clock)
        self.win = MainWindow(self.ctrl, self.eng, self.clock, waveforms=self.wf)
        qtbot.addWidget(self.win)
        self.win.resize(1280, 800)
        self.win.show()
        qtbot.waitExposed(self.win)
        self.win.click_delay_ms = 0

    @property
    def stage(self):
        return self.win.stage

    @property
    def wave(self):
        return self.win.stage.wave

    def open(self, name="a.mp3", info=INFO, dur=DUR):
        p = self.tmp / name
        p.write_bytes(b"x" * 10)
        self.ctrl.open(str(p))
        self.eng.media_info = lambda i=info: dict(i)
        self.eng.fake_loaded(dur, [A1], [], 1, None)
        self.hist = [n for n in self.eng.names() if n.endswith("level_meter")]    # kept across the clear below
        self.eng.clear_calls()
        return p

    def ready(self, peaks=PEAKS):
        self.wf.ready.emit(self.stage.key, peaks)

    def play(self):
        self.eng.fake_paused(False)

    def pos(self, frac):
        """Widget-local point of the waveform at time fraction `frac` (middle height)."""
        bl = self.wave.bar_layout()
        return QPoint(int(round(self.wave._ox + (bl.x0 + frac * bl.row_w) / bl.dpr)), self.wave.height() // 2)

    def seeks(self):
        return [a[0] for a, k in self.eng.of("seek_absolute")]


@pytest.fixture
def env(qtbot, tmp_path):
    return AEnv(qtbot, tmp_path)


def mv(widget, pos):
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent
    ev = QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(widget.mapToGlobal(pos)), Qt.MouseButton.NoButton,
                     Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(widget, ev)


def set_dpr(env, dpr):
    env.wave.dpr = lambda: dpr
    env.stage.relayout()


# ======================================================================= pure
def test_compact_rule_and_layouts():
    assert not AL.is_compact(1248, 732) and AL.is_compact(608, 292) and AL.is_compact(719, 600) and AL.is_compact(900, 479)
    big = AL.stage_layout(1248, 732)
    assert (big.margin, big.block_top, big.cover, big.box_w, big.box_h, big.box_y) == (64, 96, 96, 1120, 220, 294)
    small = AL.stage_layout(608, 292)
    assert (small.margin, small.block_top, small.cover, small.box_w, small.compact) == (24, 60, 56, 560, True)
    assert small.box_h == 64 and small.ctl_y + small.ctl_h <= 292 - 10      # 13.15: the whole stack fits with room around it


def test_fullscreen_layout():
    lay = AL.stage_layout(2560, 1440, fullscreen=True)
    assert lay.margin == 154 and lay.box_w == 2252 and lay.block_top == 144 and lay.box_h == 320
    assert AL.stage_layout(1280, 720, True).margin == 77 and AL.stage_layout(1000, 600, True).margin == 64
    assert AL.stage_layout(4000, 2000, True).margin == 160


def test_panel_shrink_rule():
    assert AL.panel_shrinks(1248) and AL.panel_shrinks(920) and not AL.panel_shrinks(919) and not AL.panel_shrinks(608)
    assert AL.stage_layout(1248, 732, inset=360).box_w == 1248 - 360 - 128


@pytest.mark.parametrize("w,dpr,n", [(1120, 1.0, 224), (1120, 2.0, 224), (560, 1.0, 112), (560, 2.0, 112), (2252, 1.0, 450),
                                     (1120, 1.25, 224), (1120, 1.5, 224)])
def test_bar_layout_device_pixels(w, dpr, n):
    bl = AL.bar_layout(w, dpr)
    assert bl.n == n and bl.box_dev == round(w * dpr)
    assert bl.pitch == pytest.approx(5 * dpr) and bl.bar == pytest.approx(3 * dpr)
    for i in (0, 1, n // 2, n - 1):                                  # every edge on a whole device pixel
        assert isinstance(bl.left(i), int) and bl.right(i) - bl.left(i) in (round(3 * dpr), round(3 * dpr) + 1, round(3 * dpr) - 1)
    assert bl.left(n - 1) + (bl.right(n - 1) - bl.left(n - 1)) <= bl.box_dev
    assert abs((bl.x0) - (bl.box_dev - (bl.right(n - 1)))) <= 2        # row centred


def test_bar_layout_time_mapping_dpr1_vs_2():
    for dpr in (1.0, 2.0):
        bl = AL.bar_layout(1120, dpr)
        assert bl.x_to_time(bl.x0, 100) == 0 and bl.x_to_time(bl.x0 + bl.row_w, 100) == pytest.approx(100)
        assert bl.x_to_time(bl.x0 + bl.row_w / 2, 100) == pytest.approx(50)
        assert bl.x_to_time(-50, 100) == 0 and bl.x_to_time(10 ** 6, 100) == pytest.approx(100)
        assert bl.time_to_x(50, 100) == bl.x0 + round(bl.row_w / 2)


def test_title_rules():
    assert AL.title_lines({"title": "T", "artist": "A", "album": "B"}, "c:/x/f.mp3") == ("T", "A \u00b7 B")
    assert AL.title_lines({"title": "T", "artist": "A"}, "f.mp3") == ("T", "A")
    assert AL.title_lines({"title": "T", "album": "B"}, "f.mp3") == ("T", "B")
    assert AL.title_lines({}, "c:/x/My Song.v2.mp3") == ("My Song.v2", "")
    assert AL.title_lines({"artist": "A"}, "d/file.flac") == ("file", "A")
    assert AL.first_strong_rtl(AR_TITLE_TAG) and not AL.first_strong_rtl("Hello " + AR_TITLE_TAG)
    assert AL.first_strong_rtl("123 " + AR_TITLE_TAG) and not AL.first_strong_rtl("123")


def test_pulse_weight_and_grow_progress():
    assert AL.pulse_weight(0) == 1.0 and AL.pulse_weight(6.1) == 0.0 and 0 < AL.pulse_weight(6) < 0.2
    assert AL.grow_progress(0, 0, 100) == 0 and AL.grow_progress(300, 0, 100) == 1
    assert AL.grow_progress(595, 99, 100) < 1 and AL.grow_progress(600, 99, 100) == 1       # the sweep takes at most 600 ms


# ======================================================================= lifecycle
def test_stage_only_in_audio_mode_and_hides_for_video_and_stop(env):
    assert not env.stage.isVisible() and not env.wave.isVisible()
    env.open("a.mp3")
    assert env.stage.active and env.stage.isVisible() and env.wave.isVisible()
    assert env.wf.requests == [str(env.tmp / "a.mp3")] and env.stage.key == "key:" + str(env.tmp / "a.mp3")
    env.open("b.mp4", VIDEO)
    assert not env.stage.active and not env.stage.isVisible() and not env.wave.isVisible()
    assert env.wf.cancels >= 1
    env.open("c.mp3")
    assert env.stage.isVisible()
    env.ctrl.stop()
    assert not env.stage.isVisible() and not env.wave.isVisible()


def test_flat_line_while_computing_then_bars(env):
    env.open()
    assert env.wave.mode == "flat" and not env.stage.peaks
    assert env.wave.bar_layout().n == 224
    env.ready()
    assert env.wave.mode == "ready" and env.stage.peaks == PEAKS
    assert len(env.wave._amps) == 224 and max(env.wave._amps) > 0.9
    img = env.wave.grab().toImage()
    assert any(img.pixelColor(x, img.height() // 2).alpha() for x in range(img.width()))


def test_flat_paint_is_track_colour_dots(env):
    env.open()
    img = env.wave.grab().toImage()
    cy = img.height() // 2
    xs = [x for x in range(img.width()) if img.pixelColor(x, cy).alpha() > 0]
    assert xs, "flat line drawn"
    c = img.pixelColor(xs[len(xs) // 2], cy)
    assert abs(c.red() - theme.TRACK.red()) <= 3 and abs(c.green() - theme.TRACK.green()) <= 3
    top = [y for y in range(img.height()) if img.pixelColor(xs[len(xs) // 2], y).alpha() > 0]
    assert max(top) - min(top) + 1 <= 4                               # a 3 px dot


def test_failed_flat_line_osd_once(env):
    env.open()
    env.wf.failed.emit(env.stage.key, "boom")
    env.wf.failed.emit(env.stage.key, "boom")
    assert env.wave.mode == "flat"
    assert [a[0] for a, k in env.eng.of("show_osd")].count(theme.AUDIO_FAIL_OSD) == 1
    env.open("b.mp3")                                                  # a new file may report again
    env.wf.failed.emit(env.stage.key, "boom")
    assert [a[0] for a, k in env.eng.of("show_osd")].count(theme.AUDIO_FAIL_OSD) == 1


def test_stale_results_ignored(env):
    env.open("a.mp3")
    old = env.stage.key
    env.open("b.mp3")
    env.wf.ready.emit(old, PEAKS)
    env.wf.failed.emit(old, "x")
    env.wf.cover_ready.emit(old, b"junk")
    assert env.wave.mode == "flat" and not env.stage.failed and env.eng.of("show_osd") == []
    env.ready()
    assert env.wave.mode == "ready"


def test_mp3_mp4_mp3_sequence(env):
    env.open("a.mp3")
    env.ready()
    first_key = env.stage.key
    env.open("b.mp4", VIDEO)
    assert not env.stage.isVisible()
    env.wf.ready.emit(first_key, PEAKS)                                # late result of the first file
    assert not env.stage.isVisible()
    env.open("a.mp3")
    assert env.stage.isVisible() and env.wave.mode == "flat"            # fresh flat line, not the old bars
    env.ready()
    assert env.wave.mode == "ready"
    assert len(env.wf.requests) == 2


def test_two_untagged_audio_files_in_a_row_update_stage(env):
    env.open("a.mp3", {"audio_only": True, "title": "", "artist": "", "album": "", "has_cover": False})
    assert env.stage.title == "a"
    env.open("b.mp3", {"audio_only": True, "title": "", "artist": "", "album": "", "has_cover": False})
    assert env.stage.title == "b" and env.stage.key.endswith("b.mp3")


def test_cover_shown_or_tile(env):
    env.open(info=dict(INFO, has_cover=True))
    assert env.stage.cover_wait and env.wf.covers
    png = (AUDIO / "cover.png")
    data = png.read_bytes() if png.exists() else None
    if data is None:
        img = QImage(64, 64, QImage.Format.Format_RGB32)
        img.fill(0xFFFF0000)
        from PySide6.QtCore import QBuffer, QIODevice
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        img.save(buf, "PNG")
        data = bytes(buf.data())
    env.wf.cover_ready.emit(env.stage.key, data)
    assert env.stage.has_cover_art() and not env.stage.cover_wait
    img = env.stage.grab().toImage()
    r = env.stage.block_rects()["cover"]
    c = img.pixelColor(int(r.center().x()), int(r.center().y()))
    assert c.alpha() > 0 and (c.red() != c.green() or c.green() != c.blue())      # art, not the grey tile
    env.open("n.mp3")                                                              # no cover: the tile with the note icon
    assert not env.stage.has_cover_art() and not env.stage.cover_wait
    img = env.stage.grab().toImage()
    r = env.stage.block_rects()["cover"]
    tile = img.pixelColor(int(r.left()) + 8, int(r.top()) + 8)
    assert abs(tile.red() - theme.SURFACE.red()) <= 3 and abs(tile.blue() - theme.SURFACE.blue()) <= 3


def test_announced_cover_that_never_comes_falls_back_to_tile(env):
    env.open(info=dict(INFO, has_cover=True))
    env.stage._cover_timer.timeout.emit()
    assert not env.stage.cover_wait


def test_cover_in_a_different_file_ignored(env):
    env.open("a.mp3", dict(INFO, has_cover=True))
    old = env.stage.key
    env.open("b.mp3")
    assert env.stage.set_cover(old, b"x") is False and not env.stage.has_cover_art()


# ======================================================================= title block
def test_title_block_ltr_and_rtl_alignment(env):
    env.open("a.mp3", dict(INFO, title="Hello"))
    r = env.stage.block_rects()
    lay = r["layout"]
    assert r["cover"].left() == lay.margin and r["title"].left() == lay.margin + 96 + 20 and not env.stage.rtl
    env.open("b.mp3", dict(INFO, title=AR_TITLE_TAG, artist=AR_TITLE_TAG))
    r = env.stage.block_rects()
    assert env.stage.rtl
    assert r["cover"].right() == env.stage.width() - lay.margin                  # cover moved to the right end
    assert r["title"].right() == r["cover"].left() - 20 and r["sub"].right() == r["title"].right()
    assert env.wave.geometry().left() > 0 and env.stage.layout_now(wave=True).box_x == lay.margin   # the waveform is not mirrored


def _ink_box(img: QImage, rect) -> tuple[int, int] | None:
    """(left, right) pixel columns inside `rect` (stage coordinates) that carry any painted ink."""
    cols = []
    for x in range(int(rect.left()), int(rect.right()) + 1):
        for y in range(int(rect.top()), int(rect.bottom()) + 1):
            if QColor(img.pixel(x, y)).alpha() > 40 and max(QColor(img.pixel(x, y)).red(), QColor(img.pixel(x, y)).green(),
                                                            QColor(img.pixel(x, y)).blue()) > 60:
                cols.append(x)
                break
    return (cols[0], cols[-1]) if cols else None


@pytest.mark.parametrize("size", [(1280, 800), (640, 360)], ids=["normal", "compact"])
@pytest.mark.parametrize("long", [False, True], ids=["short", "long"])
def test_arabic_title_lines_are_right_aligned_next_to_the_cover(env, size, long):
    """QA #4: in the mirrored block the title / artist lines hug the cover (right-aligned), not the far left."""
    title = (AR_TITLE_TAG + " ") * (8 if long else 0) + ("" if long else AR_TITLE_TAG)
    env.win.resize(*size)
    env.open("a.mp3", dict(INFO, title=title.strip(), artist=AR_TITLE_TAG, album=""))
    env.stage.relayout()
    img = env.stage.grab().toImage()
    r = env.stage.block_rects()
    for name in ("title", "sub"):
        box = _ink_box(img, r[name])
        assert box is not None, name
        assert abs(box[1] - r[name].right()) <= 6, (name, box, r[name])           # ink ends at the cover side
        if not long:
            assert box[0] > r[name].left() + r[name].width() * 0.5, (name, box, r[name])     # a short line is NOT at the far left
    # and a Latin title still starts at the left of its column
    env.open("b.mp3", dict(INFO, title="Hello", artist="Band", album=""))
    img = env.stage.grab().toImage()
    r = env.stage.block_rects()
    box = _ink_box(img, r["title"])
    assert abs(box[0] - r["title"].left()) <= 6


def test_no_tags_title_is_file_name_centred_against_cover(env):
    env.open("My Song.mp3", {"audio_only": True, "title": "", "artist": "", "album": "", "has_cover": False})
    assert (env.stage.title, env.stage.sub) == ("My Song", "")
    r = env.stage.block_rects()
    assert r["title"].center().y() == pytest.approx(r["cover"].center().y())


def test_second_line_joined(env):
    env.open(info=dict(INFO, album=""))
    assert env.stage.sub == "Band"
    env.open("b.mp3", dict(INFO))
    assert env.stage.sub == "Band \u00b7 Disc"


def test_long_title_is_elided_and_tooltip_after_delay(env):
    long = ("A very long title " * 20).strip()
    env.open(info=dict(INFO, title=long))
    env.stage.title_tip_delay_ms = 10
    r = env.stage.block_rects()["text"]
    env.stage.hover_text(QPoint(int(r.center().x()), int(r.center().y())))
    assert not env.stage.text_tip.isVisible() and env.stage._title_timer.isActive()
    assert env.stage._title_timer.interval() == 10
    assert theme.AUDIO_TITLE_TIP_DELAY_MS == 600
    env.stage._title_timer.timeout.emit()
    assert env.stage.text_tip.isVisible() and long in env.stage.text_tip.text() and "Band" in env.stage.text_tip.text()
    assert env.stage.text_tip.width() <= theme.AUDIO_TITLE_TIP_MAX_W
    env.stage.hover_text(None)
    assert not env.stage.text_tip.isVisible()
    img = env.stage.grab().toImage()                                   # one line only: nothing painted below the title block
    y = int(env.stage.block_rects()["layout"].block_bottom) + 4
    assert all(img.pixelColor(x, y).alpha() == 0 for x in range(0, img.width(), 7))


def test_compact_and_fullscreen_stage_geometry(env):
    env.open()
    env.win.resize(640, 360)
    QApplication.processEvents()
    lay = env.stage.layout_now()
    assert lay.compact and lay.cover == 56 and env.wave.bar_layout().n == 112
    env.win.resize(1280, 800)
    QApplication.processEvents()
    env.win.toggle_fullscreen()
    QApplication.processEvents()
    assert env.stage.fullscreen and env.stage.layout_now().margin >= 64
    assert env.stage.width() == env.win.surface.width()
    env.win.toggle_fullscreen()
    QApplication.processEvents()
    assert not env.stage.fullscreen


# ======================================================================= waveform interaction
def test_widgets_stack_and_hit_boxes(env):
    env.open()
    s = env.win.surface
    wave_pt = env.wave.mapTo(s, env.pos(0.5))
    assert s.childAt(wave_pt) is env.wave
    bg = QPoint(wave_pt.x(), 40)                                       # empty stage: the video surface gets the mouse
    assert s.childAt(bg) is None or s.childAt(bg) is s
    assert env.wave.height() == env.stage.layout_now(wave=True).box_h + 2 * 16


@pytest.mark.parametrize("dpr", [1.0, 2.0])
def test_click_seeks_to_time_under_pointer(env, dpr):
    env.open()
    set_dpr(env, dpr)
    env.ready()
    for f in (0.0, 0.25, 0.5, 1.0):
        env.eng.clear_calls()
        QTest.mouseClick(env.wave, Qt.MouseButton.LeftButton, pos=env.pos(f))
        assert env.seeks() and env.seeks()[-1] == pytest.approx(f * DUR, abs=DUR / env.wave.bar_layout().row_w * dpr + 0.5)
    # outside the bars (margin of the hit box) clamps to the ends
    env.eng.clear_calls()
    QTest.mouseClick(env.wave, Qt.MouseButton.LeftButton, pos=QPoint(0, env.wave.height() // 2))
    assert env.seeks()[-1] == pytest.approx(0, abs=DUR * 0.01)


def test_click_works_while_computing(env):
    env.open()
    QTest.mouseClick(env.wave, Qt.MouseButton.LeftButton, pos=env.pos(0.5))
    assert env.seeks() and env.seeks()[-1] == pytest.approx(DUR / 2, abs=10)


def test_seek_click_does_not_toggle_pause_or_fullscreen(env, qtbot):
    env.open()
    env.ready()
    env.play()
    env.eng.clear_calls()
    QTest.mouseClick(env.wave, Qt.MouseButton.LeftButton, pos=env.pos(0.4))
    QTest.mouseDClick(env.wave, Qt.MouseButton.LeftButton, pos=env.pos(0.6))
    QTest.qWait(60)
    assert "pause" not in env.eng.names() and "play" not in env.eng.names()
    assert not env.win.isFullScreen() and not env.win._click_timer.isActive()


def test_long_press_on_waveform_does_not_boost(env):
    env.open()
    env.ready()
    env.play()
    env.win.hold_ms = 20
    QTest.mousePress(env.wave, Qt.MouseButton.LeftButton, pos=env.pos(0.4))
    QTest.qWait(80)
    assert not env.ctrl.hold_boost_active
    QTest.mouseRelease(env.wave, Qt.MouseButton.LeftButton, pos=env.pos(0.4))


def test_stage_background_click_pauses_and_double_click_is_fullscreen(env):
    env.open()
    env.ready()
    env.play()
    s = env.win.surface
    env.eng.clear_calls()
    env.win.surface.clicked.emit()
    QTest.qWait(40)
    assert "pause" in env.eng.names()
    # a real press / release on the empty stage reaches the surface (the stage is mouse transparent)
    got = []
    s.left_pressed.connect(lambda p: got.append(p))
    QTest.mouseClick(s, Qt.MouseButton.LeftButton, pos=QPoint(300, 40))
    assert got
    s.double_clicked.emit()
    assert env.win.isFullScreen()
    env.win.toggle_fullscreen()


def test_drag_scrubs_sets_dragging_and_finishes(env):
    env.open()
    env.ready()
    env.eng.clear_calls()
    w = env.wave
    QTest.mousePress(w, Qt.MouseButton.LeftButton, pos=env.pos(0.2))
    assert not env.win._dragging                                         # under 3 px: still a click
    QTest.mouseMove(w, env.pos(0.3))
    assert env.win._dragging and env.win.vis._drag and w.dragging
    assert w.cursor().shape() == Qt.CursorShape.SizeHorCursor
    QTest.mouseMove(w, env.pos(0.5))
    assert w.time() == pytest.approx(0.5 * DUR, rel=0.01)
    assert env.win.overlay.timeline._pos == pytest.approx(0.5 * DUR, rel=0.01)       # the overlay timeline follows
    QTest.mouseRelease(w, Qt.MouseButton.LeftButton, pos=env.pos(0.5))
    assert not env.win._dragging and not env.win.vis._drag and not w.dragging
    assert w.cursor().shape() == Qt.CursorShape.PointingHandCursor
    assert env.seeks() and env.seeks()[-1] == pytest.approx(0.5 * DUR, rel=0.01)
    assert "pause" not in env.eng.names()


def test_drag_outside_clamps_to_ends(env):
    env.open()
    env.ready()
    w = env.wave
    QTest.mousePress(w, Qt.MouseButton.LeftButton, pos=env.pos(0.5))
    QTest.mouseMove(w, QPoint(w.width() + 400, 10))
    assert w.time() == pytest.approx(DUR)
    QTest.mouseMove(w, QPoint(-400, 10))
    assert w.time() == pytest.approx(0)
    QTest.mouseRelease(w, Qt.MouseButton.LeftButton, pos=QPoint(-400, 10))
    assert env.seeks()[-1] == pytest.approx(0)


def test_seek_at_the_right_end_stays_one_second_before_the_end(env):
    """QA #8: a click or drag at / past the last bar must not seek to EOF (that auto-advances a playlist)."""
    env.open()
    env.ready()
    w = env.wave
    for pos in (env.pos(1.0), QPoint(w.width() + 400, 10)):
        env.eng.clear_calls()
        QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=pos)
        assert env.seeks() and env.seeks()[-1] == pytest.approx(DUR - 1.0)
    env.eng.clear_calls()
    QTest.mousePress(w, Qt.MouseButton.LeftButton, pos=env.pos(0.5))
    QTest.mouseMove(w, QPoint(w.width() + 400, 10))
    QTest.mouseRelease(w, Qt.MouseButton.LeftButton, pos=QPoint(w.width() + 400, 10))
    assert env.seeks() and max(env.seeks()) <= DUR - 1.0 + 1e-9 and env.seeks()[-1] == pytest.approx(DUR - 1.0)
    # the left end and a very short file stay >= 0
    env.eng.clear_calls()
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=env.pos(0.0))
    assert env.seeks()[-1] == pytest.approx(0, abs=1)
    env.open("tiny.mp3", dur=0.5)
    env.ready()
    env.eng.clear_calls()
    QTest.mouseClick(w, Qt.MouseButton.LeftButton, pos=env.pos(1.0))
    assert env.seeks()[-1] == 0.0


def test_hover_tooltip_text_and_position(env):
    env.open()
    env.ready()
    mv(env.wave, env.pos(0.5))
    tip = env.stage.tip
    assert tip.isVisible() and tip._text == "0:30:00"
    mv(env.wave, env.pos(0.0))
    assert tip._text == "0:00:00" and tip.x() >= theme.AUDIO_TIP_MARGIN                     # clamped 8 px inside the stage
    box = env.wave.box()
    assert tip.y() + tip.height() == box[1] - theme.AUDIO_TIP_GAP
    env.open("long.mp3", dur=7278.0)                                                      # 2:01:18 shows hours
    env.ready()
    mv(env.wave, env.pos(1.0))
    assert env.stage.tip._text == "2:01:18"


def test_hover_tints_range_between_playhead_and_pointer(env):
    env.open()
    env.ready()
    env.stage.set_progress(0.2 * DUR, DUR, False, jump=True)
    mv(env.wave, env.pos(0.6))
    w = env.wave
    hb, pb = w._hover_bar, w._pbar
    assert pb < hb
    assert all(w._rc[i] == 1.0 for i in range(pb, hb + 1)) and w._rc[pb - 2] == 0 and w._rc[hb + 2] == 0
    assert w._uc[hb] == 1.0 and sum(w._uc) == 1.0
    env.wave.leaveEvent(None)
    assert max(w._rc) == 0 and max(w._uc) == 0


def test_hover_highlight_animates_in_100ms(env):
    env.open()
    env.ready()
    motion.driver().forced = None
    clk = env.clk
    env.stage.set_progress(0.2 * DUR, DUR, False, jump=True)
    mv(env.wave, env.pos(0.6))
    i = env.wave._hover_bar
    assert 0 < env.wave._rc[i] < 1 or env.wave._uc[i] < 1
    clk.advance(50)
    assert 0 < env.wave._uc[i] < 1
    clk.advance(100)
    assert env.wave._uc[i] == 1.0


def test_played_edge_is_pixel_exact_clip(env):
    env.open()
    env.ready([1.0] * 2000)
    bl = env.wave.bar_layout()
    target = bl.x0 + 556                                   # inside bar 111 (x 555..557): the bar is split
    env.stage.set_progress(target / bl.row_w * DUR if False else (target - bl.x0) / bl.row_w * DUR, DUR, False, jump=True)
    assert env.wave._px == target
    img = env.wave.grab().toImage()
    cy = img.height() // 2
    ox = int(env.wave._ox)
    left, right = img.pixelColor(ox + target - 1, cy), img.pixelColor(ox + target, cy)
    assert left.green() > 180 and left.red() < 90                        # accent up to the playhead pixel
    assert right.alpha() < 140 or right.red() > 100                      # muted 40 % from it on, same bar
    far = img.pixelColor(ox + bl.x0 + 100 * 5 + 1, cy)
    assert far.green() > 180 and far.red() < 90


def test_ended_all_bars_accent(env):
    env.open()
    env.ready([1.0] * 2000)
    env.stage.set_progress(DUR, DUR, False, ended=True, jump=True)
    assert env.wave._px == env.wave.bar_layout().x0 + round(env.wave.bar_layout().row_w)
    assert not env.wave.pulse_allowed()


# ======================================================================= pulse
def test_pulse_runs_only_while_playing(env):
    env.open()
    env.ready()
    motion.driver().forced = True                 # animations on (reduced motion off)
    env.stage.set_progress(0.5 * DUR, DUR, False, jump=True)
    assert env.wave.mode in ("grow", "ready")
    motion.driver().finish_all()
    assert not env.wave._ticker.running
    env.play()
    env.win._tick_ui()
    env.stage.set_progress(0.5 * DUR, DUR, True)
    assert env.wave.pulse_allowed() and env.wave._ticker.running
    env.eng.fake_level(0.8)
    clk = env.clk
    clk.advance(200)
    assert env.wave.pulse > 0.0
    env.stage.set_progress(0.5 * DUR, DUR, False)                          # paused: decays then the ticker stops
    clk.advance(60)
    assert env.wave.pulse > 0 or not env.wave._ticker.running
    clk.advance(2000)
    assert env.wave.pulse == 0.0 and not env.wave._ticker.running


def test_pulse_off_with_reduced_motion(env):
    env.open()
    env.ready()
    motion.driver().forced = False                 # Windows "Animation effects" off
    env.stage.set_progress(0.5 * DUR, DUR, True)
    assert not env.wave.pulse_allowed() and not env.wave._ticker.running and env.wave.pulse == 0.0
    assert env.wave.mode == "ready"                # grow-in skipped: final state at once


def test_pulse_off_while_computing_dragging_ended_and_failed(env):
    env.open()
    motion.driver().forced = True
    env.stage.set_progress(100, DUR, True)
    assert not env.wave.pulse_allowed()                                    # computing
    env.ready()
    motion.driver().finish_all()
    env.stage.set_progress(100, DUR, True)
    assert env.wave.pulse_allowed()
    env.wave._dragging = True
    assert not env.wave.pulse_allowed()
    env.wave._dragging = False
    env.stage.set_progress(DUR, DUR, True, ended=True)
    assert not env.wave.pulse_allowed()


def test_pulse_enlarges_bars_near_playhead_only(env):
    env.open()
    env.ready([0.5] * 2000)
    motion.driver().forced = True
    motion.driver().finish_all()
    env.stage.set_progress(0.5 * DUR, DUR, True)
    env.eng.fake_level(1.0)
    clk = env.clk
    clk.advance(300)
    assert 0 < env.wave.pulse <= 1
    img = env.wave.grab().toImage()
    bl = env.wave.bar_layout()
    ox = env.wave._ox

    def height(frac):
        x0 = int(ox + (bl.x0 + frac * bl.row_w) / bl.dpr)
        best = 0
        for x in range(x0 - 3, x0 + 4):
            ys = [y for y in range(img.height()) if img.pixelColor(x, y).alpha() > 60]
            best = max(best, (max(ys) - min(ys)) if ys else 0)
        return best
    near, far = height(0.5), height(0.1)
    assert near >= far and near <= far * 1.13 + 2                            # at most about x1.12


def test_playhead_extrapolates_between_reports(env):
    env.open()
    env.ready()
    motion.driver().forced = True
    motion.driver().finish_all()
    env.stage.set_progress(10.0, DUR, True, 1.0, jump=True)
    clk = env.clk
    clk.advance(1000)
    assert env.wave.time() == pytest.approx(11.0, abs=0.1)
    env.stage.set_progress(11.1, DUR, True)
    assert abs(env.wave.time() - 11.05) < 0.1


# ======================================================================= playlist panel
def playlist_env(env, n=3):
    d = env.tmp / "pl"
    d.mkdir()
    for i in range(n):
        (d / f"{i}.mp3").write_bytes(b"x" * 10)
    env.ctrl.open_folder(str(d))
    env.eng.media_info = lambda: dict(INFO)
    env.eng.fake_loaded(DUR, [A1], [], 1, None)


def test_panel_shrinks_stage_at_1280(env):
    playlist_env(env)
    env.ready()
    full = env.wave.box()[2]
    block_right = env.stage.block_rects()["text"].right()
    env.win.panel.open_panel()
    QApplication.processEvents()
    assert env.wave.box()[2] == full - theme.PANEL_W
    assert env.wave.geometry().right() < env.win.surface.width() - theme.PANEL_W
    assert env.stage.block_rects()["text"].right() == pytest.approx(block_right - theme.PANEL_W)
    assert env.wave.fade.value == 1.0
    env.win.panel.close_panel()
    QApplication.processEvents()
    assert env.wave.box()[2] == full


def test_panel_overlaps_at_640(env):
    playlist_env(env)
    env.win.resize(640, 360)
    QApplication.processEvents()
    full = env.wave.box()[2]
    env.win.panel.open_panel()
    QApplication.processEvents()
    assert env.wave.box()[2] == full == 560
    assert env.stage.block_rects()["text"].right() == pytest.approx(env.stage.width() - 24)


def test_panel_reflow_fades_wave_out_then_in(env):
    playlist_env(env)
    env.ready()
    motion.driver().forced = None
    clk = env.clk
    full = env.wave.box()[2]
    env.win.panel.open_panel()
    clk.advance(50)
    assert 0 < env.wave.fade.value < 1 and env.wave.box()[2] == full         # fading out, not re-flowed yet
    clk.advance(70)
    assert env.wave.box()[2] == full - theme.PANEL_W                         # re-flowed while invisible
    clk.advance(400)
    assert env.wave.fade.value == 1.0


def test_panel_closed_when_window_shrinks_below_room(env):
    playlist_env(env)
    env.win.panel.open_panel()
    QApplication.processEvents()
    env.win.resize(700, 500)
    QApplication.processEvents()
    assert env.wave.box()[2] == env.stage.layout_now(wave=True).box_w
    assert env.wave.box()[2] == env.win.surface.width() - 48          # compact margins, panel no longer shrinks


# ======================================================================= overlay / cursor / dpr
def test_overlay_hides_but_stage_stays(env):
    env.open()
    env.ready()
    env.play()
    env.win.vis._set(False, False)
    QApplication.processEvents()
    assert env.stage.isVisible() and env.wave.isVisible()
    assert env.wave.cursor().shape() == Qt.CursorShape.BlankCursor
    env.win.vis._set(True, True)
    assert env.wave.cursor().shape() == Qt.CursorShape.PointingHandCursor


def test_press_on_waveform_shows_overlay_and_drag_keeps_it(env):
    env.open()
    env.ready()
    env.play()
    env.win.vis._set(False, False)
    QTest.mousePress(env.wave, Qt.MouseButton.LeftButton, pos=env.pos(0.3))
    assert env.win.vis.visible
    QTest.mouseMove(env.wave, env.pos(0.4))
    env.clock.advance(10)
    env.win._tick_ui()
    assert env.win.vis.visible
    QTest.mouseRelease(env.wave, Qt.MouseButton.LeftButton, pos=env.pos(0.4))


def test_dpr_change_relayouts_bars_in_device_pixels(env):
    env.open()
    env.ready()
    n1 = env.wave.bar_layout().n
    w1 = env.wave.width()
    set_dpr(env, 2.0)
    bl = env.wave.bar_layout()
    assert bl.dpr == 2.0 and bl.n == n1 and bl.pitch == 10 and bl.bar == 6 and bl.box_dev == 2240
    assert abs(env.wave.width() - w1) <= 1
    env.win._on_dpr_changed(2.0)                                           # the real signal path also repaints


def test_resize_re_resamples_bars(env):
    env.open()
    env.ready()
    n = env.wave.bar_layout().n
    env.win.resize(900, 600)
    QApplication.processEvents()
    assert env.wave.bar_layout().n < n and len(env.wave._amps) == env.wave.bar_layout().n


def test_keyboard_unchanged_space_toggles_pause(env):
    env.open()
    env.ready()
    env.play()
    env.eng.clear_calls()
    QTest.keyClick(env.win, Qt.Key.Key_Space)
    assert "pause" in env.eng.names()
    assert env.wave.focusPolicy() == Qt.FocusPolicy.NoFocus


# ======================================================================= real engine
needs_media = pytest.mark.skipif(
    not (ROOT / "vendor").exists() or not (AUDIO / "cover.m4a").exists() or not (AUDIO / "nocover.mp3").exists(),
    reason="libmpv or audio test media missing")


@pytest.mark.slow
@needs_media
@pytest.mark.parametrize("name,title,cover", [("nocover.mp3", "Test Tone", False), ("cover.m4a", "M4A Tone", True)])
def test_real_engine_audio_files(qtbot, tmp_path, monkeypatch, name, title, cover):
    import main as app_main
    monkeypatch.setenv("HPLAYER_WAVEFORMS", "on")
    try:
        win, ctrl, eng, store = app_main.build(os.path.join(str(tmp_path), "db.sqlite"), dict(ao="null"),
                                               waveforms_dir_override=tmp_path / "wf")
    except Exception as e:                      # no libmpv DLL
        pytest.skip(f"engine unavailable: {e}")
    qtbot.addWidget(win)
    win.resize(1280, 800)
    win.show()
    qtbot.waitExposed(win)
    motion.driver().forced = False
    ctrl.open(str(AUDIO / name))
    qtbot.waitUntil(lambda: win.stage.active and win.stage.wave.mode == "ready", timeout=30000)
    assert win.stage.title == title and win.stage.wave.isVisible()
    if cover:
        qtbot.waitUntil(win.stage.has_cover_art, timeout=15000)
    else:
        assert not win.stage.has_cover_art()
    assert len(win.stage.peaks) >= 100 and win.stage.wave.bar_layout().n == 224
    img = win.grab().toImage()
    assert img.width() == 1280 and img.height() == 800
    wr = win.stage.wave.geometry()
    p0 = win.surface.mapTo(win, wr.topLeft())
    lit = sum(1 for y in range(p0.y(), p0.y() + wr.height(), 2) for x in range(p0.x(), p0.x() + wr.width(), 2)
              if img.pixel(x, y) & 0xFFFFFF)
    assert lit > 500, lit                                                    # bars were painted over the black surface
    ctrl.open(str(MEDIA / "h264.mp4"))
    qtbot.waitUntil(lambda: not win.stage.isVisible(), timeout=10000)
    ctrl.stop()
    win.close()
    store.close()


# ======================================================================= live loudness (changed 2026-12-06)
def test_db_to_level_mapping():
    from hplayer.core import waveform as W
    assert W.db_to_level(-60) == 0 and W.db_to_level(-90) == 0 and W.db_to_level("-inf") == 0
    assert W.db_to_level(float("nan")) == 0 and W.db_to_level(None) == 0 and W.db_to_level("junk") == 0
    assert W.db_to_level(-10) == 1 and W.db_to_level(0) == 1
    assert W.db_to_level(-35) == pytest.approx(0.5)
    assert W.parse_level({"lavfi.astats.Overall.RMS_level": "-35.0"}) == pytest.approx(0.5)
    assert W.parse_level({}) is None and W.parse_level(None) is None


def test_envelope_attack_faster_than_release():
    from hplayer.core import waveform as W
    e = W.LevelEnvelope(40, 300)
    for _ in range(3):
        e.step(1.0, 16.7)                                   # 50 ms of loud
    up = e.value
    assert up > 0.6                                         # fast attack
    for _ in range(3):
        e.step(0.0, 16.7)                                   # 50 ms of silence
    assert e.value > up * 0.7                               # slow release
    for _ in range(120):
        e.step(0.0, 16.7)
    assert e.value == 0.0                                   # decays all the way to 0
    # frame-rate independent
    a, b = W.LevelEnvelope(40, 300), W.LevelEnvelope(40, 300)
    for _ in range(10):
        a.step(1.0, 20)
    for _ in range(20):
        b.step(1.0, 10)
    assert a.value == pytest.approx(b.value, abs=1e-6)


def test_fake_level_stream_drives_pulse_and_stale_decays(env):
    env.open()
    env.ready()
    motion.driver().forced = True
    motion.driver().finish_all()
    env.stage.set_progress(0.5 * DUR, DUR, True)
    for v in (0.2, 0.9, 0.9, 0.9):
        env.eng.fake_level(v)
        env.clk.advance(40)
    hi = env.wave.pulse
    assert hi > 0.4
    env.clk.advance(1500)                                   # readings stopped: the target falls to 0
    assert env.wave.pulse < hi * 0.05 or env.wave.pulse == 0.0


def test_level_ignored_when_not_allowed(env):
    env.open()
    env.ready()
    env.eng.fake_level(1.0)
    env.clk.advance(100)
    assert env.wave.pulse == 0.0                            # paused / animations off


def test_meter_lifecycle_only_in_audio_mode(env):
    motion.driver().forced = True
    env.open("a.mp3")
    assert "start_level_meter" not in env.eng.names()       # computing: not yet
    env.eng.clear_calls()
    env.ready()
    assert env.eng.names().count("start_level_meter") == 1
    env.eng.clear_calls()
    env.open("b.mp4", VIDEO)                                # video: removed, never started
    assert "stop_level_meter" in env.hist and "start_level_meter" not in env.hist
    env.open("c.mp3")
    env.eng.clear_calls()
    env.ready()
    assert "start_level_meter" in env.eng.names()
    env.ctrl.stop()
    assert "stop_level_meter" in env.eng.names()


def test_meter_not_started_with_reduced_motion_or_after_end(env):
    env.open()
    env.ready()                                             # forced False = animations off
    assert "start_level_meter" not in env.eng.names()
    motion.driver().forced = True
    env.win._sync_meter()
    assert env.eng.names().count("start_level_meter") == 1
    env.eng.fake_eof()
    env.win._tick_ui()
    assert "stop_level_meter" in env.eng.names()


@needs_media
def test_real_engine_level_loud_tone_high_and_silence_zero(qapp, tmp_path):
    import subprocess, time as _t
    from hplayer.engine.player import PlayerEngine
    try:
        e = PlayerEngine(dict(vo="null", ao="null"))
    except Exception as ex:
        pytest.skip(f"engine unavailable: {ex}")
    got = []
    e.level.connect(got.append)

    def wait(cond, secs):
        end = _t.time() + secs
        while _t.time() < end and not cond():
            qapp.processEvents()
            _t.sleep(0.01)
        return cond()
    try:
        e.load(str(AUDIO / "tone.flac"), paused=False)
        assert wait(lambda: e.mpv.audio_pts is not None, 15)
        e.start_level_meter()
        assert any(f.get("label") == "lvl" for f in e.mpv.af) and e.mpv.af[-1]["name"] == "scaletempo2"
        assert wait(lambda: len(got) >= 10, 5), got
        loud = sorted(got)[len(got) // 2]
        assert 0.0 <= loud <= 1.0 and loud > 0.1, loud
        e.stop_level_meter()
        assert not any(f.get("label") == "lvl" for f in e.mpv.af)
        n = len(got)
        wait(lambda: False, 0.3)
        assert len(got) == n                                # polling stopped
    finally:
        e.shutdown()


@needs_media
def test_real_engine_level_of_silence_is_zero(qapp, tmp_path):
    import wave as wv
    from hplayer.engine.player import PlayerEngine
    p = tmp_path / "silence.wav"
    with wv.open(str(p), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(8000)
        f.writeframes(bytes(2) * 8000 * 6)
    try:
        e = PlayerEngine(dict(vo="null", ao="null"))
    except Exception as ex:
        pytest.skip(f"engine unavailable: {ex}")
    got = []
    e.level.connect(got.append)
    import time as _t
    try:
        e.load(str(p), paused=False)
        end = _t.time() + 15
        while _t.time() < end and e.mpv.audio_pts is None:
            qapp.processEvents()
            _t.sleep(0.01)
        e.start_level_meter()
        end = _t.time() + 3
        while _t.time() < end and len(got) < 8:
            qapp.processEvents()
            _t.sleep(0.01)
        assert len(got) >= 5 and max(got) == 0.0, got[:10]
    finally:
        e.shutdown()
