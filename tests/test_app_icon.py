import struct

from PySide6.QtGui import QImage

import main
from hplayer.paths import app_icon_dir, app_icon_path
from hplayer.ui.theme import ACCENT, BG


def test_qicon_has_all_sizes(qapp):
    icon = main.app_icon()
    assert not icon.isNull()
    sizes = {(s.width(), s.height()) for s in icon.availableSizes()}
    assert sizes >= {(n, n) for n in main.ICON_SIZES}


def test_png_colors_use_theme_tokens():
    img = QImage(str(app_icon_dir() / "7enaish-256.png"))
    assert img.pixelColor(128, 128).alpha() == 255
    assert img.pixelColor(0, 0).alpha() == 0                 # rounded corner is transparent
    assert img.pixelColor(30, 128).rgb() == BG.rgb()
    colors = {img.pixelColor(x, y).rgb() for x in range(256) for y in range(256)}
    assert ACCENT.rgb() in colors


def test_ico_valid():
    data = app_icon_path().read_bytes()
    reserved, kind, count = struct.unpack("<HHH", data[:6])
    assert (reserved, kind) == (0, 1) and count >= 6
    dims = set()
    for i in range(count):
        w, h, _c, _r, _p, _b, size, off = struct.unpack("<BBBBHHII", data[6 + 16 * i:22 + 16 * i])
        dims.add(w or 256)
        assert off + size <= len(data)
    assert {16, 32, 48, 256} <= dims
