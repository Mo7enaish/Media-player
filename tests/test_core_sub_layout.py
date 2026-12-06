import pytest

from hplayer.core.sub_layout import DEFAULT_SUB_MARGIN, sub_margin


@pytest.mark.parametrize("h,exp", [(720, 100), (800, 90), (1080, 67), (2160, 33)])
def test_visible(h, exp):
    assert sub_margin(True, h) == exp


@pytest.mark.parametrize("h", [720, 800, 1080, 2160])
def test_hidden_default(h):
    assert sub_margin(False, h) == DEFAULT_SUB_MARGIN == 22


def test_bad_height_does_not_divide_by_zero():
    assert sub_margin(True, 0) >= DEFAULT_SUB_MARGIN
