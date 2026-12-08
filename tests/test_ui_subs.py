"""External subtitles in the window: subtitle menu rows, Adjust popup, keys (Arabic-layout physical keys), drops, File menu."""
from __future__ import annotations

import os

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from hplayer.core import sub_adjust as sa
from hplayer.ui import motion, theme
from hplayer.ui.keymap import logical_key
from hplayer.ui.menus import SHADOW_MARGIN
from tests.arabic import AR_SENTENCE, srt
from tests.fakes import S1, S2
from tests.test_keymap import ar, ev, press
from tests.test_ui_mainwindow import env  # noqa: F401  (fixture)
from tests.test_ui_phase4b import header_menu

SHIFT = Qt.KeyboardModifier.ShiftModifier
EN = srt("Hello world").encode("utf-8")
ARB = srt(AR_SENTENCE).encode("cp1256")


def put(env, name, data=EN, folder=None):
    d = folder or env.tmp
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)
    return d / name


def open_video(env, subs=(), sid=None, name="lesson1.mkv"):
    env.ctrl.sub_cache_dir = str(env.tmp / "cache")
    p = env.tmp / name
    p.write_bytes(b"x" * 10)
    env.ctrl.open(str(p))
    env.eng.fake_loaded(3600.0, [], list(subs), None, sid)
    env.eng.clear_calls()
    return p


def click_row(menu, i, dx=0):
    r = menu.row_rect(i)
    pos = QPointF(r.center().x() + SHADOW_MARGIN + dx, r.center().y() + SHADOW_MARGIN)
    for t in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonRelease):
        btn = Qt.MouseButton.LeftButton if t == QEvent.Type.MouseButtonRelease else Qt.MouseButton.NoButton
        QApplication.sendEvent(menu, QMouseEvent(t, pos, QPointF(menu.mapToGlobal(pos.toPoint())), btn, btn,
                                                 Qt.KeyboardModifier.NoModifier))


# ---------------- keys ----------------
def test_keymap_minus_and_equal_are_layout_independent():
    assert logical_key(ar("ـ", 0xBD)) == Qt.Key.Key_Minus            # Arabic layout: tatweel on the minus key
    assert logical_key(ar("ز", 0xBB)) == Qt.Key.Key_Equal
    assert logical_key(ev(Qt.Key.Key_Minus)) == Qt.Key.Key_Minus


def test_keys_z_x_minus_equal_shift_backspace_with_arabic_layout(env):
    open_video(env)
    w = env.win
    press(w, ar("ئ", 0x5A))                                          # Z -> delay -0.1
    press(w, ar("ء", 0x58))                                          # X -> +0.1
    press(w, ar("ء", 0x58))
    assert env.ctrl.sub_delay_ms == 100
    press(w, ar("ء", 0x58, SHIFT))                                   # Shift+X -> +1.0
    assert env.ctrl.sub_delay_ms == 1100
    press(w, ar("ئ", 0x5A, SHIFT))
    assert env.ctrl.sub_delay_ms == 100
    press(w, ar("ـ", 0xBB))                                          # '=' physical key
    press(w, ar("ـ", 0xBB))
    press(w, ar("ـ", 0xBD))                                          # '-'
    assert env.ctrl.sub_scale == 110
    assert env.osd()[-1] == "Subtitle size 110 %"
    press(w, ev(Qt.Key.Key_unknown, 0x08, SHIFT))                         # Shift+Backspace
    assert (env.ctrl.sub_delay_ms, env.ctrl.sub_scale) == (0, 100) and env.osd()[-1] == "Subtitle delay and size reset"
    n = len(env.eng.of("set_speed"))
    press(w, ev(Qt.Key.Key_unknown, 0x08))                                # plain Backspace is still the speed reset
    assert len(env.eng.of("set_speed")) == n + 1


def test_keys_do_nothing_without_a_file(env):
    press(env.win, ev(Qt.Key.Key_X))
    assert env.eng.of("set_sub_delay") == [] and env.ctrl.sub_delay_ms == 0


# ---------------- subtitle menu ----------------
def test_menu_rows_embedded_external_missing_actions_footer(env):
    far = put(env, "far.srt", folder=env.tmp / "usb")
    put(env, "lesson1.ar.srt", ARB)
    put(env, "lesson1.en.sdh.srt")
    open_video(env, subs=(S1, S2), sid=1)
    env.ctrl.add_subtitle_file(str(far))
    far.unlink()
    env.win.open_overlay_menu("cc")
    m = env.win._sub_menu
    its = m.items()
    assert [(i.kind, i.text) for i in its] == [
        ("item", "Off"), ("item", "English"), ("item", "Arabic"), ("item", "Arabic"), ("item", "English"),
        ("item", "far"), ("separator", ""), ("item", "Add subtitle file…"), ("item", "Adjust timing and size…")]
    ext = [i for i in its if i.removable]
    assert [i.tag for i in ext] == ["External", "External", "Missing"]
    assert ext[1].detail == "SDH" and ext[2].disabled and ext[2].tag_kind == "missing"
    assert all(i.scroll for i in its[:6]) and its[7].icon == "plus" and its[8].icon == "sliders" and its[8].chevron
    assert m._footer == "J next track · V show/hide" and m.m["width"] == 260
    assert m._vp is None                                                  # 6 track rows: no scrolling yet


def test_menu_selects_external_and_remove_hides_it(env):
    ar_ = put(env, "lesson1.ar.srt", ARB)
    put(env, "lesson1.en.srt")
    open_video(env, subs=(S1,), sid=1)
    env.win.open_overlay_menu("cc")
    m = env.win._sub_menu
    en_i = next(i for i, x in enumerate(m.items()) if x.removable and x.text == "English")
    ext_values = [x.value for x in m.items() if x.removable]
    m.choose(m.items()[en_i])
    assert env.ctrl.external_selected.endswith("lesson1.en.srt")
    assert env.osd()[-1] == "Subtitles: English — External"
    env.win.open_overlay_menu("cc")
    m = env.win._sub_menu
    m.remove_requested.emit(ext_values[0])                                # x on the Arabic row
    assert m.is_open() and [x.text for x in m.items() if x.removable] == ["English"]
    assert env.ctrl.sub_rows()[-1].checked


def test_remove_slot_click_emits_remove_requested(env):
    put(env, "lesson1.ar.srt", ARB)
    open_video(env)
    env.win.open_overlay_menu("cc")
    m = env.win._sub_menu
    got = []
    m.remove_requested.connect(got.append)
    i = next(n for n, x in enumerate(m.items()) if x.removable)
    r = m.row_rect(i)
    click_row(m, i, dx=r.width() // 2 - 6 - theme.REMOVE_SLOT // 2)          # the 24 px slot at the right end
    assert got and got[0][0] == "ext"


def test_empty_state_note_and_cc_enabled(env):
    open_video(env)
    assert env.win.overlay.controls._subs_enabled
    env.win.open_overlay_menu("cc")
    its = env.win._sub_menu.items()
    assert [i.kind for i in its][:2] == ["item", "note"] and its[1].text == "No subtitles found next to this video"
    assert its[0].checked


def test_more_than_seven_rows_scroll_and_actions_stay_fixed(env):
    for code in ("ar", "en", "fr", "de", "es", "it", "ja", "ko"):
        put(env, f"lesson1.{code}.srt")
    open_video(env)
    env.win.open_overlay_menu("cc")
    m = env.win._sub_menu
    assert m._vp is not None and m._vp.height() == 7 * 40 + 6 * 2          # 7 rows of 40 + gaps
    rows = m._rows
    act = next(r for it, r in rows if it.text == "Add subtitle file…")
    assert act.y() == m._vp.bottom() + 1 + 2 + 13 + 2                      # list, gap, separator (1 + 2x6), gap
    first = m._disp(1).y()
    m.wheelEvent(type("W", (), {"angleDelta": lambda s: QPoint(0, -120), "accept": lambda s: None})())
    assert m._scroll == 40 and m._disp(1).y() == first - 40
    assert m._thumb.value > 0


def test_adjust_row_shows_value_when_not_default(env):
    open_video(env)
    env.ctrl.adjust_sub_delay(1)
    env.ctrl.adjust_sub_scale(1)
    env.win.open_overlay_menu("cc")
    it = env.win._sub_menu.items()[-1]
    assert it.value_text == "+0.1 s · 110 %" and not it.chevron


def test_add_subtitle_file_row_uses_native_dialog_in_the_video_folder(env):
    f = put(env, "any name.srt")
    (env.tmp / "Subs").mkdir()
    open_video(env)
    seen = []
    env.win.sub_dialog = lambda parent, title, start: (seen.append(start), str(f))[1]
    env.win.open_overlay_menu("cc")
    m = env.win._sub_menu
    m.choose(next(i for i in m.items() if i.value == "add"))
    assert seen == [str(env.tmp / "Subs")]
    assert env.ctrl.external_selected == str(f) and env.osd()[-1] == "Subtitles loaded: any name.srt"


# ---------------- adjust popup ----------------
def test_popup_opens_from_menu_and_steps_through_the_controller(env):
    open_video(env)
    env.win.open_overlay_menu("cc")
    m = env.win._sub_menu
    m.choose(next(i for i in m.items() if i.value == "adjust"))
    p = env.win._adj_popup
    motion.driver().finish_all()
    assert p.is_open() and not m.is_open() and p.box_size()[0] == 260
    assert env.win.overlay.controls._active == "cc"                         # CC stays highlighted across the swap
    assert [i.kind for i in p.items()] == ["stepper", "stepper", "separator", "item"]       # no Encoding row
    assert p.items()[-1].disabled                                            # nothing to reset
    p.delay_step.emit(1, False)
    p.delay_step.emit(1, True)
    p.scale_step.emit(-1)
    assert (env.ctrl.sub_delay_ms, env.ctrl.sub_scale) == (1100, 90)
    assert not [t for t in env.osd() if t.startswith("Subtitle")]            # the popup is the feedback: no OSD
    assert not p.items()[-1].disabled
    assert p._value_text("delay") == "+1.1 s" and p._value_text("scale") == "90 %"
    p.delay_reset.emit()
    assert env.ctrl.sub_delay_ms == 0 and env.ctrl.sub_scale == 90
    p.reset_all.emit()
    assert (env.ctrl.sub_delay_ms, env.ctrl.sub_scale) == (0, 100) and p.items()[-1].disabled
    press(env.win, ev(Qt.Key.Key_X))                                         # keys keep working and update the popup
    assert p._delay == 100 and not [t for t in env.osd() if t.startswith("Subtitle")]
    assert env.win.close_menus() and not p.is_open()


def test_popup_back_button_returns_to_the_subtitle_menu(env):
    open_video(env)
    env.win.open_adjust_popup()
    p = env.win._adj_popup
    motion.driver().finish_all()
    assert p.is_open()
    back = p.back_rect()                                                     # a ‹ button left of the title
    assert back.width() >= 24 and back.height() >= 24
    pos = back.center() + QPoint(SHADOW_MARGIN, SHADOW_MARGIN)
    assert p._hit(pos) == "back"
    QTest.mouseClick(p, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pos)
    motion.driver().finish_all()
    assert not p.is_open() and env.win._sub_menu.is_open()
    assert env.win.overlay.controls._active == "cc"


def test_popup_steppers_disable_at_the_limit(env):
    open_video(env)
    for _ in range(25):
        env.ctrl.adjust_sub_scale(1)
    env.win.open_adjust_popup()
    p = env.win._adj_popup
    assert p._at_limit("scale", "+") and not p._at_limit("scale", "-")
    assert p._hit(QPoint(0, 0)) is None


def test_popup_encoding_row_only_for_external_text_and_applies(env):
    put(env, "lesson1.ar.srt", ARB)
    open_video(env, subs=(S1,), sid=1)
    env.win.open_adjust_popup()
    p = env.win._adj_popup
    assert [i.kind for i in p.items()].count("enc") == 0
    env.ctrl.select_external(str(env.tmp / "lesson1.ar.srt"))
    assert [i.kind for i in p.items()].count("enc") == 1 and p.items()[2].value == "Auto"
    enc_i = next(i for i, x in enumerate(p._rows) if x[0].kind == "enc")
    p._open_sub(*p._rows[enc_i])                                              # what hovering the row does
    assert p.enc_menu.is_open()
    p.enc_menu.choose(next(i for i in p.enc_menu.items() if i.value == "cp1256"))
    assert env.ctrl.sub_encoding == "cp1256" and env.osd()[-1] == "Subtitle encoding: Arabic (Windows-1256)"
    assert p.items()[2].value == "Arabic (Windows-1256)"
    assert [i.text for i in p.enc_menu.items() if i.kind == "item"] == [
        "Auto", "UTF-8", "Arabic (Windows-1256)", "Arabic (ISO-8859-6)", "Western (Windows-1252)", "Cyrillic (Windows-1251)", "UTF-16"]


# ---------------- File menu ----------------
def test_file_menu_open_subtitle_file(env):
    f = put(env, "lesson1.srt")
    m = header_menu(env, "File")
    it = m.items()[2]
    assert it.text == "Open subtitle file…" and it.disabled            # no video open yet
    env.win.close_menus()
    open_video(env)
    env.win.sub_dialog = lambda parent, title, start: str(f)
    m = header_menu(env, "File")
    it = m.items()[2]
    assert not it.disabled
    m.choose(it)
    assert env.ctrl.external_selected == str(f)


# ---------------- drops ----------------
def drop(env, paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    enter = QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                            Qt.KeyboardModifier.NoModifier)
    env.win.dragEnterEvent(enter)
    d = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
    env.win.dropEvent(d)
    return enter


def test_subtitle_dropped_alone_with_a_video_open_always_loads(env):
    f = put(env, "whatever.srt")
    open_video(env)
    enter = drop(env, [f])
    assert env.ctrl.external_selected == str(f) and enter.isAccepted()


def test_hint_shows_while_dragging_a_subtitle_only(env):
    f = put(env, "whatever.srt")
    open_video(env)
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(f))])
    env.win.dragEnterEvent(QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                                           Qt.KeyboardModifier.NoModifier))
    motion.driver().finish_all()
    assert env.win._hint.is_showing()
    env.win.dragLeaveEvent(QDragLeaveEvent())
    motion.driver().finish_all()
    assert not env.win._hint.isVisible()
    v = put(env, "other.mkv")
    mime.setUrls([QUrl.fromLocalFile(str(f)), QUrl.fromLocalFile(str(v))])      # a video in the drag: no hint
    env.win.dragEnterEvent(QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton,
                                           Qt.KeyboardModifier.NoModifier))
    assert not env.win._hint.isVisible()


def test_video_and_subtitle_together_the_video_wins(env):
    f = put(env, "other.srt")
    v = put(env, "other.mkv")
    seen = []
    env.ctrl.open_paths = seen.append
    drop(env, [v, f])
    assert [os.path.basename(p) for p in seen[0]] == ["other.mkv"]
    assert env.ctrl.external_selected is None


def test_subtitle_alone_on_the_start_screen_shows_the_toast(env):
    f = put(env, "x.srt")
    opened = []
    env.ctrl.open_paths = opened.append
    drop(env, [f])
    t = env.win.start_widget.toast
    assert t.is_showing() and t.name() == "" and t._prefix == "Open a video first, then drop the subtitle file"
    assert opened == []
