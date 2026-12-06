from hplayer.core import sub_adjust as a


def test_delay_steps_and_limits():
    assert a.step_delay(0, 1) == 100 and a.step_delay(0, -1) == -100
    assert a.step_delay(0, 1, coarse=True) == 1000
    assert a.step_delay(a.DELAY_MAX_MS, 1) == a.DELAY_MAX_MS
    assert a.step_delay(a.DELAY_MIN_MS, -1, True) == a.DELAY_MIN_MS
    assert a.step_delay(299_500, 1, True) == a.DELAY_MAX_MS
    assert a.at_delay_limit(a.DELAY_MAX_MS, 1) and not a.at_delay_limit(a.DELAY_MAX_MS, -1)


def test_no_drift_over_1000_steps():
    v = 0
    for _ in range(1000):
        v = a.step_delay(v, 1)
    assert v == 100_000
    for _ in range(1000):
        v = a.step_delay(v, -1)
    assert v == 0


def test_scale_steps_and_limits():
    assert a.step_scale(100, 1) == 110 and a.step_scale(100, -1) == 90
    assert a.step_scale(300, 1) == 300 and a.step_scale(50, -1) == 50
    assert a.at_scale_limit(300, 1) and a.at_scale_limit(50, -1) and not a.at_scale_limit(100, 1)


def test_formats_use_real_minus():
    assert a.format_delay(300) == "+0.3 s" and a.format_delay(0) == "0.0 s"
    assert a.format_delay(-1500) == "\u22121.5 s" and a.format_delay(300_000) == "+300.0 s"
    assert a.format_scale(110) == "110 %"
    assert a.summary(300, 110) == "+0.3 s \u00b7 110 %"
    assert a.is_default(0, 100) and not a.is_default(0, 110)
    assert a.mpv_delay(-1500) == -1.5 and a.mpv_scale(110) == 1.1
