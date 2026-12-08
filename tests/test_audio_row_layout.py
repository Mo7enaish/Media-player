"""Audio mode control row maths (spec 13.15): pure functions of audio_layout, no Qt."""
import math

import pytest

from hplayer.ui import audio_layout as AL
from hplayer.ui import theme


def rects(w, h, fs=False, inset=0.0, **kw):
    lay = AL.stage_layout(w, h, fs, inset)
    return lay, AL.row_geometry(lay, int(round(w - inset)), **kw)


def test_regular_stack_1280x800():
    lay, g = rects(1248, 732)
    assert (lay.box_x, lay.box_y, lay.box_w, lay.box_h) == (64, 294, 1120, 220)
    assert lay.block_bottom == 192 and lay.box_y - lay.block_bottom == 102             # 13.15: 102 px above ...
    assert lay.times_y == 294 + 220 + 8 and lay.ctl_y == lay.times_y + 16 + 20 and lay.ctl_h == 72
    assert 732 - (lay.ctl_y + lay.ctl_h) == 102                                        # ... and 102 px below
    r = g.rects
    assert r["play"] == (588, 558, 72, 72)
    assert r["back"] == (512, 568, 52, 52) and r["fwd"] == (684, 568, 52, 52)
    assert r["volume"] == (64, 570, 48, 48) and r["gear"] == (1136, 570, 48, 48)
    assert r["fs"] == (1192, 676, 40, 40) and g.pill_right == 1136 - 2
    assert "prev" not in r and "audio" not in r and "playlist" not in r and "cc" not in r
    assert not lay.compact


def test_compact_stack_640x360():
    lay, g = rects(608, 292)
    assert lay.compact and (lay.box_x, lay.box_w, lay.box_h) == (24, 560, 64)
    assert lay.box_y == 116 + 12 and 292 - (lay.ctl_y + lay.ctl_h) == 12               # 12 px above and below
    assert lay.times_y == lay.box_y + 64 + 6 and lay.ctl_y == lay.times_y + 16 + 10 and lay.ctl_h == 56
    r = g.rects
    assert r["play"][2:] == (56, 56) and r["back"][2:] == (44, 44) and r["volume"][2:] == (40, 40)
    assert r["play"][0] == (608 - 56) // 2 and r["back"][0] == r["play"][0] - 16 - 44
    assert r["fwd"][0] == r["play"][0] + 56 + 16
    assert r["volume"][0] == 54 and r["gear"][0] == 608 - 54 - 40
    assert r["fs"] == (608 - 6 - 40, 292 - 6 - 40, 40, 40)
    assert g.pill_right == r["gear"][0] - 2


def test_centre_group_is_on_the_stage_centre_line_whatever_the_columns_hold():
    for w, h in ((1248, 732), (608, 292), (888, 732)):
        for pl in (False, True):
            lay, g = rects(w, h, playlist=pl, audio_visible=pl)
            r = g.rects
            first = r["prev"] if pl else r["back"]
            last = r["next"] if pl else r["fwd"]
            assert (first[0] + last[0] + last[2]) / 2 == pytest.approx(w / 2, abs=1)
            assert (r["play"][0] + r["play"][2] / 2) == pytest.approx(w / 2, abs=1)


def test_playlist_prev_next_flank_the_centre_group_and_top_right_buttons():
    lay, g = rects(1248, 732, playlist=True, audio_visible=True)
    r = g.rects
    assert r["prev"][2:] == (44, 44) and r["next"][2:] == (44, 44)
    assert r["prev"][0] + 44 + 12 == r["back"][0] and r["fwd"][0] + 52 + 12 == r["next"][0]
    assert r["playlist"] == (1248 - 12 - 40, 12, 40, 40) and r["audio"] == (1248 - 12 - 40 - 8 - 40, 12, 40, 40)
    assert r["audio"][0] + 40 + 8 == r["playlist"][0]
    lay, g = rects(608, 292, playlist=True, audio_visible=False)
    r = g.rects
    assert r["prev"][2:] == (40, 40) and r["prev"][0] + 40 + 8 == r["back"][0]
    assert r["playlist"] == (608 - 8 - 40, 8, 40, 40) and "audio" not in r
    # 13.15: at 560 px the compact row leaves 88 px or more per side column even with a playlist
    lay, g = rects(560, 292, playlist=True)
    r = g.rects


def test_columns_never_collapse_at_the_minimum_stage():
    lay, g = rects(560, 292, playlist=True)
    r = g.rects
    assert r["volume"][0] + 40 + 48 <= r["prev"][0]                                    # volume button + 48 px slider fit
    assert r["gear"][0] - (r["next"][0] + 40) >= 2 + 43                                # the pill ("1.5x", about 43 px) fits


def test_waveform_box_shrinks_so_each_side_keeps_24px():
    lay = AL.stage_layout(1000, 480)               # regular, 480 tall: 30 % would be 144, but only 124 fit with 24 px each side
    assert lay.box_h == 124
    assert lay.box_y - lay.block_bottom == 24 and 480 - (lay.ctl_y + lay.ctl_h) == 24
    lay = AL.stage_layout(1248, 560)               # roomy enough: 30 % of 560
    assert lay.box_h == 168 and lay.box_y - lay.block_bottom >= 24
    c = AL.stage_layout(600, 300)                  # compact: 22 % of 300 = 66 fits (avail 184 - 88 - 20 = 76)
    assert c.compact and c.box_h == 66
    c = AL.stage_layout(600, 260)                  # compact, tight: avail 144 -> 36 px box would be < 48, so the minimum 48
    assert c.compact and c.box_h == 48


def test_fullscreen_stack_1920x1200():
    lay, g = rects(1920, 1200, fs=True)
    assert not lay.compact and lay.margin == 115 and lay.block_top == 120 and lay.box_h == 320
    assert lay.ctl_h == 72 and lay.times_y - (lay.box_y + lay.box_h) == 8
    top, bottom = lay.box_y - lay.block_bottom, 1200 - (lay.ctl_y + lay.ctl_h)
    assert top == bottom == 274 or abs(top - bottom) <= 1
    r = g.rects
    assert r["volume"][0] == 115 and r["gear"][0] == 1920 - 115 - 48 and r["play"][0] == (1920 - 72) // 2
    assert r["fs"] == (1920 - 16 - 40, 1200 - 16 - 40, 40, 40)                          # sizes are never scaled up


def test_fullscreen_stack_3840x2400():
    lay, g = rects(3840, 2400, fs=True)
    assert lay.margin == 160 and lay.block_top == 240 and lay.box_h == 320 and lay.ctl_h == 72
    r = g.rects
    assert r["volume"][0] == 160 and r["gear"][0] == 3840 - 160 - 48
    assert r["play"][2:] == (72, 72) and r["back"][2:] == (52, 52) and r["fs"] == (3840 - 16 - 40, 2400 - 16 - 40, 40, 40)
    assert (lay.box_y - lay.block_bottom) == pytest.approx(2400 - (lay.ctl_y + lay.ctl_h), abs=1)


def test_time_row_aligns_with_first_and_last_bar_at_dpr_1_and_2():
    for w, h, fs, dpr in ((1248, 732, False, 1.0), (1920, 1200, True, 2.0), (608, 292, False, 1.0), (3840, 2400, True, 2.0)):
        lay = AL.stage_layout(w, h, fs)
        left, right = AL.time_row_span(lay, dpr)
        bl = AL.bar_layout(lay.box_w, dpr)
        assert left == pytest.approx(lay.box_x + bl.x0 / dpr)
        assert right == pytest.approx(lay.box_x + (bl.x0 + bl.row_w) / dpr)
        assert left >= lay.box_x and right <= lay.box_x + lay.box_w


def test_panel_open_reflows_with_the_stage_width():
    lay, g = rects(1248, 732, inset=360, playlist=True, audio_visible=True)           # 888 wide stage, still regular
    assert not lay.compact and lay.box_w == 888 - 128
    r = g.rects
    assert r["play"][0] + 36 == pytest.approx(888 / 2, abs=1)
    assert r["gear"][0] == 888 - 64 - 48 and r["fs"][0] == 888 - 16 - 40 and r["playlist"][0] == 888 - 12 - 40
    # 1100 px window: 1068 - 360 = 708 -> the stage is compact (rule evaluated on the stage width, 13.2)
    assert AL.stage_layout(1068, 732, inset=360).compact and not AL.stage_layout(1068, 732).compact
    # 640 px window: the panel overlaps and the stage keeps its full width
    assert not AL.panel_shrinks(608) and AL.stage_layout(608, 292).box_w == 560


def test_panel_shrink_threshold_is_560():
    assert AL.panel_shrinks(920) and not AL.panel_shrinks(919)
    assert theme.AUDIO_PANEL_SHRINK_MIN == 560 and theme.AUDIO_PANEL_BOTTOM == 64


def test_audio_panel_bottom():
    assert AL.panel_bottom(True) == 64 and AL.panel_bottom(False) == theme.PANEL_BOTTOM == 84


def test_menu_rect_stays_inside_the_stage_and_above_the_gear():
    # regular: the menu sits 8 px above the gear, right-aligned to it
    x, y, w, h = AL.menu_rect(1136 + 48, 570, 190, 392, 732)
    assert (x + w, y + h) == (1184, 570 - 8) and h == 392
    # compact (stage 292 tall): the menu scrolls inside, 8 px inside the stage, never over the gear
    x, y, w, h = AL.menu_rect(514 + 40, 232, 190, 392, 292)
    assert y >= 8 and y + h <= 232 - 8 and h < 392 and h <= 292 - 16


def test_pill_text():
    assert AL.pill_text(1.5) == "1.5\u00d7" and AL.pill_text(0.75) == "0.75\u00d7" and AL.pill_text(2.0) == "2\u00d7"
    assert AL.pill_visible(1.0) is False and AL.pill_visible(1.0000000001) is False and AL.pill_visible(1.25)
