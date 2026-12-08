import pytest

from hplayer.core.store import ResumeEntry, Store, SUB_OFF
from hplayer.core.types import FileKey

AR = "D:\\test_media\\\u0623\u0641\u0644\u0627\u0645 \u0639\u0631\u0628\u064a\\\u0641\u064a\u0644\u0645 1.mkv"


@pytest.fixture
def st(tmp_path):
    s = Store(tmp_path / "7enaish.db")
    yield s
    s.close()


def entry(key, **kw):
    d = dict(key=key, position=100.0, duration=3600.0, finished=False,
             audio_id=2, sub_id=SUB_OFF, needs_software=True, last_watched=1000.0)
    d.update(kw)
    return ResumeEntry(**d)


def test_roundtrip_arabic_path_with_spaces(st):
    k = FileKey(AR, 12345, 1700000000.5)
    st.put(entry(k))
    got = st.get(k)
    assert got == entry(k)
    assert got.key.path == AR


def test_persists_across_reopen(tmp_path):
    p = tmp_path / "a.db"
    k = FileKey(AR, 1, 2.0)
    s = Store(p); s.put(entry(k)); s.set_setting("volume", 55); s.close()
    s = Store(p)
    assert s.get(k).position == 100.0
    assert s.volume == 55
    s.close()


def test_identity_change_discards_old_entry(st):
    k = FileKey("a.mkv", 1, 1.0)
    st.put(entry(k))
    k2 = FileKey("a.mkv", 2, 1.0)
    assert st.get(k2) is None
    # get() is read-only: the old row is purged lazily by the next write for that path (add_recent / put)
    st.add_recent(k2, now=5.0)
    assert st.get(k) is None  # old position discarded
    assert st.get(k2).position == 0.0 and not st.get(k2).needs_software


def test_none_choices_roundtrip(st):
    k = FileKey("a.mkv", 1, 1.0)
    st.put(entry(k, audio_id=None, sub_id=None, duration=None))
    g = st.get(k)
    assert g.audio_id is None and g.sub_id is None and g.duration is None


def test_recent_max10_newest_first(st):
    for i in range(15):
        st.add_recent(FileKey(f"f{i}.mkv", 1, 1.0), now=float(i))
    r = st.recent()
    assert len(r) == 10
    assert [e.key.path for e in r][:2] == ["f14.mkv", "f13.mkv"]
    assert r[-1].key.path == "f5.mkv"


def test_add_recent_keeps_position_and_bumps(st):
    a, b = FileKey("a", 1, 1.0), FileKey("b", 1, 1.0)
    st.put(entry(a, last_watched=1.0))
    st.add_recent(b, now=2.0)
    st.add_recent(a, now=3.0)
    assert [e.key.path for e in st.recent()] == ["a", "b"]
    assert st.get(a).position == 100.0


def test_clear_and_remove(st):
    a, b = FileKey("a", 1, 1.0), FileKey("b", 1, 1.0)
    st.add_recent(a, now=1.0); st.add_recent(b, now=2.0)
    st.remove(a)
    assert [e.key.path for e in st.recent()] == ["b"]
    assert st.get(a) is None
    st.clear_recent()
    assert st.recent() == []


def test_settings_defaults_and_roundtrip(st):
    assert st.volume == 100 and st.muted is False and st.force_software is False
    st.volume = 40; st.muted = True; st.force_software = True
    assert (st.volume, st.muted, st.force_software) == (40, True, True)
