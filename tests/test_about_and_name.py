"""Rename to "7enaish Player": About dialog (spec 1), logo geometry, version constant, version-info file."""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

import hplayer
from hplayer.ui import theme
from hplayer.ui.about_dialog import AboutDialog
from hplayer.ui.header import HeaderBar
from tests.test_ui_mainwindow import Env
from tests.test_ui_phase4b import header_menu

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def env(qtbot, tmp_path):
    return Env(qtbot, tmp_path)


def open_about(env):
    m = header_menu(env, "Settings")
    it = m.items()[-1]
    assert it.text == "About 7enaish Player"
    m.choose(it)
    return env.win.modal()


def test_about_dialog_content_and_geometry(env):
    a = open_about(env)
    assert isinstance(a, AboutDialog)
    assert a.version_text == f"Version {hplayer.__version__}" and a.made_by_text == "Made by Henaish"
    c = a.card_rect()
    assert c.width() == 360 and abs(c.center().x() - env.win.width() / 2) < 1
    assert list(a.button_rects()) == ["primary"] and a.primary_label == "OK"
    assert a.button_rects()["primary"].right() == pytest.approx(c.right() - theme.DIALOG_PAD_X)


@pytest.mark.parametrize("key", [Qt.Key.Key_Return, Qt.Key.Key_Escape, Qt.Key.Key_Enter])
def test_about_closes_with_keys(env, key):
    a = open_about(env)
    QTest.keyClick(a, key)
    assert env.win.modal() is None


def test_about_closes_with_ok_button_and_modal_blocks_menu(env):
    a = open_about(env)
    env.win._on_header_menu_requested("Settings")             # modal: no menu opens
    assert not env.win._header_menus["Settings"].is_open()
    QTest.mouseClick(a, Qt.MouseButton.LeftButton, pos=a.button_rects()["primary"].center().toPoint())
    assert env.win.modal() is None


def test_about_works_on_start_screen_and_while_playing(env):
    assert env.win._start_visible
    QTest.keyClick(open_about(env), Qt.Key.Key_Escape)
    env.open()
    a = open_about(env)
    assert isinstance(a, AboutDialog)


def test_logo_hit_area_covers_both_parts_and_stays_clear_of_nav(qtbot):
    h = HeaderBar()
    qtbot.addWidget(h)
    h.resize(640, theme.HEADER_H)
    h.show()
    lr = h.logo_rect()
    assert lr.right() >= theme.HEADER_PAD_X + h._logo_width()          # includes " Player"
    assert h._logo_width() > h._logo_w1() > 0
    assert lr.right() < h.button_rect("File").left()                    # no overlap with the nav
    assert h.button_rect("Settings").right() < 640 - theme.HEADER_PAD_X


def test_header_file_name_elided_at_min_width(qtbot):
    h = HeaderBar()
    qtbot.addWidget(h)
    h.resize(640, theme.HEADER_H)
    h.set_file_name("a very long file name " * 6 + ".mkv")
    h.show()
    img = h.grab().toImage()                                           # paints without error
    assert img.width() == 640 and h.file_name().endswith(".mkv")


def test_version_constant_and_version_info_file():
    assert re.fullmatch(r"\d+\.\d+\.\d+", hplayer.__version__)
    txt = (ROOT / "packaging" / "version_info.txt").read_text(encoding="utf-8")
    v4 = ", ".join([*hplayer.__version__.split("."), "0"])
    assert f"filevers=({v4})" in txt and f"prodvers=({v4})" in txt
    for needle in ("CompanyName', u'Henaish'", "ProductName', u'7enaish Player'", "FileDescription', u'7enaish Player'",
                   "InternalName', u'7enaishPlayer.exe'", "OriginalFilename', u'7enaishPlayer.exe'",
                   f"ProductVersion', u'{hplayer.__version__}.0'"):
        assert needle in txt


def test_installer_generated_include_is_fresh_and_consistent():
    from scripts.make_iss_extensions import render
    from hplayer.core.media_ext import MEDIA_EXTS
    gen = (ROOT / "installer" / "generated.iss").read_text(encoding="utf-8")
    assert gen.replace("\r\n", "\n") == render(), "run scripts/make_iss_extensions.py"
    assert gen.count("OpenWithProgids") == len(MEDIA_EXTS)
    iss = (ROOT / "installer" / "7enaishPlayer.iss").read_text(encoding="utf-8")
    for needle in ('#define AppName "7enaish Player"', '#define AppPublisher "Henaish"', "PrivilegesRequired=lowest",
                   "OutputBaseFilename=7enaishPlayer-Setup", "DefaultDirName={autopf}\{#AppName}",
                   'AppUserModelID: "7enaish.player"', "Flags: unchecked"):
        assert needle in iss
