from hplayer.core import speed


def test_steps():
    assert speed.STEPS == (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 4.0)


def test_up_down_walk():
    assert speed.up(1.0) == 1.25
    assert speed.down(1.0) == 0.75
    assert speed.up(2.0) == 2.5
    assert speed.down(2.5) == 2.0


def test_limits():
    assert speed.up(4.0) == 4.0
    assert speed.down(0.25) == 0.25
    assert speed.up(0.25) == 0.5


def test_reset():
    assert speed.reset() == 1.0


def test_off_step_values_snap():
    assert speed.up(1.1) == 1.25
    assert speed.down(1.1) == 1.0
    assert speed.up(9) == 4.0
    assert speed.down(0.1) == 0.25
