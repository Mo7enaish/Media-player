from hplayer.core.hw_watchdog import HwWatchdog
from tests.fakes import FakeClock


def make():
    c = FakeClock()
    w = HwWatchdog(c, stall_s=4.0)
    w.start()
    return c, w


def test_moving_position_never_stalls():
    c, w = make()
    for i in range(20):
        c.advance(1)
        w.on_position(i)
        assert not w.is_stalled()


def test_stalls_when_position_frozen():
    c, w = make()
    w.on_position(10.0)
    c.advance(3.9)
    assert not w.is_stalled()
    c.advance(0.2)
    assert w.is_stalled()


def test_paused_never_stalls_and_resume_restarts_timer():
    c, w = make()
    w.on_position(10.0)
    w.set_paused(True)
    c.advance(100)
    assert not w.is_stalled()
    w.set_paused(False)
    c.advance(3)
    assert not w.is_stalled()
    c.advance(1.5)
    assert w.is_stalled()


def test_inactive_never_stalls():
    c = FakeClock()
    w = HwWatchdog(c, stall_s=4.0)
    c.advance(100)
    assert not w.is_stalled()
    w.start(); w.stop(); c.advance(100)
    assert not w.is_stalled()


def test_reset_clears_stall():
    c, w = make()
    w.on_position(1.0)
    c.advance(10)
    assert w.is_stalled()
    w.reset()
    assert not w.is_stalled()
