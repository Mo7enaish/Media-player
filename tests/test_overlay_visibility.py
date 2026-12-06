import pytest

from hplayer.core.overlay_visibility import OverlayVisibility
from tests.fakes import FakeClock


@pytest.fixture
def env():
    c = FakeClock()
    o = OverlayVisibility(c)
    o.changes = 0
    o.on_changed.append(lambda: setattr(o, "changes", o.changes + 1))
    o.mouse_moved_in_video()
    return c, o


def wait(c, o, s, step=0.1):
    n = int(round(s / step))
    for _ in range(n):
        c.advance(step)
        o.tick()


def test_starts_visible(env):
    assert env[1].visible and env[1].cursor_visible


def test_mouse_leave_hides_at_once(env):
    c, o = env
    o.mouse_left_video()
    assert not o.visible


def test_idle_hides_overlay_and_cursor(env):
    c, o = env
    wait(c, o, 2.4)
    assert o.visible and o.cursor_visible
    wait(c, o, 0.2)
    assert not o.visible and not o.cursor_visible


def test_mouse_move_shows_and_restarts_timer(env):
    c, o = env
    wait(c, o, 3)
    assert not o.visible
    o.mouse_moved_in_video()
    assert o.visible and o.cursor_visible
    wait(c, o, 2.0)
    o.mouse_moved_in_video()
    wait(c, o, 2.0)
    assert o.visible
    wait(c, o, 0.6)
    assert not o.visible


def test_key_press_shows_and_restarts_timer(env):
    c, o = env
    wait(c, o, 3)
    o.key_pressed()
    assert o.visible and o.cursor_visible
    wait(c, o, 2.0)
    o.key_pressed()
    wait(c, o, 2.0)
    assert o.visible
    wait(c, o, 0.6)
    assert not o.visible


@pytest.mark.parametrize("setter", ["set_paused", "set_hover_controls", "set_menu_open", "set_dragging"])
def test_never_hides_while_blocked(env, setter):
    c, o = env
    getattr(o, setter)(True)
    wait(c, o, 10)
    assert o.visible and o.cursor_visible


@pytest.mark.parametrize("setter", ["set_paused", "set_hover_controls", "set_menu_open", "set_dragging"])
def test_leaving_video_while_blocked_does_not_hide(env, setter):
    c, o = env
    getattr(o, setter)(True)
    o.mouse_left_video()
    assert o.visible
    wait(c, o, 10)
    assert o.visible


@pytest.mark.parametrize("setter", ["set_paused", "set_hover_controls", "set_menu_open", "set_dragging"])
def test_timer_restarts_when_condition_clears(env, setter):
    c, o = env
    getattr(o, setter)(True)
    wait(c, o, 10)
    getattr(o, setter)(False)
    assert o.visible
    wait(c, o, 2.4)
    assert o.visible
    wait(c, o, 0.2)
    assert not o.visible


def test_blocking_shows_hidden_overlay(env):
    c, o = env
    wait(c, o, 3)
    assert not o.visible
    o.set_paused(True)
    assert o.visible and o.cursor_visible


def test_two_blocks_need_both_cleared(env):
    c, o = env
    o.set_paused(True); o.set_menu_open(True)
    o.set_paused(False)
    wait(c, o, 10)
    assert o.visible
    o.set_menu_open(False)
    wait(c, o, 3)
    assert not o.visible


def test_same_rules_in_fullscreen(env):
    # Fullscreen is not an input to the model: identical behaviour by construction.
    c, o = env
    o.set_paused(True)
    wait(c, o, 5)
    assert o.visible
    o.set_paused(False)
    wait(c, o, 2.6)
    assert not o.visible


def test_on_changed_fires_only_on_change(env):
    c, o = env
    n = o.changes
    o.mouse_moved_in_video()
    assert o.changes == n
    wait(c, o, 3)
    assert o.changes == n + 1
    wait(c, o, 3)
    assert o.changes == n + 1
