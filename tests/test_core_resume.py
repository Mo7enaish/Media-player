import pytest

from hplayer.core import resume
from hplayer.core.types import FileKey

K = FileKey("C:/v/a.mkv", 100, 5.0)


def test_identity_change_discards_old_position():
    assert resume.saved_position(K, 500.0, K) == 500.0
    assert resume.saved_position(FileKey("C:/v/a.mkv", 101, 5.0), 500.0, K) is None
    assert resume.saved_position(FileKey("C:/v/a.mkv", 100, 6.0), 500.0, K) is None
    assert resume.saved_position(FileKey("C:/v/b.mkv", 100, 5.0), 500.0, K) is None
    assert resume.saved_position(None, 500.0, K) is None


def test_under_30s_not_saved():
    d = resume.decide(29.9, 3600)
    assert not d.save
    assert resume.decide(30.0, 3600).save


def test_over_95_percent_is_finished_and_restarts():
    d = resume.decide(3500, 3600)
    assert d.save and d.finished and d.position == 0.0
    assert not resume.decide(3420, 3600).finished  # exactly 95 %
    assert resume.saved_position(K, 0.0, K, finished=True) is None


@pytest.mark.parametrize("dur", [None, 0, 0.0, -1])
def test_unknown_duration_saves_nothing(dur):
    d = resume.decide(500, dur)
    assert not d.save and not d.finished


def test_short_file_saves_nothing():
    assert not resume.decide(19, 20).save
