import os

import pytest

from hplayer.core import sub_files as sf
from tests.arabic import AR_SENTENCE, AR_SENTENCE2, srt

AR_SRT = srt(AR_SENTENCE, AR_SENTENCE2)


def fake_fs(tree):
    """tree: {dir: [names]} (dirs use os.path.join paths)."""
    def listdir(d):
        if d not in tree:
            raise FileNotFoundError(d)
        return tree[d]
    return listdir


V = os.path.join("C:\\", "vids", "lesson1.mkv")
D = os.path.dirname(V)


def names(cands):
    return [os.path.basename(c.path) for c in cands]


def test_exact_and_tagged_names():
    ls = fake_fs({D: ["lesson1.mkv", "lesson1.srt", "lesson1.ar.srt", "lesson1.en.sdh.srt", "lesson1.ara.forced.srt",
                      "lesson1.v2.srt", "LESSON1.EN.SRT", "notes.txt"]})
    c = sf.find_sidecars(V, ls)
    assert "lesson1.ar.srt" in names(c) and "lesson1.v2.srt" not in names(c)     # a free tag is not a sidecar (QA #15)
    by = {x.filename.lower(): x for x in c}
    assert by["lesson1.en.sdh.srt"].lang == "en" and "sdh" in by["lesson1.en.sdh.srt"].flags
    assert by["lesson1.ara.forced.srt"].forced
    assert "notes.txt" not in names(c)


def test_other_episode_never_matches():
    ls = fake_fs({D: ["lesson10.ar.srt", "lesson1x.srt", "lesson.srt", "lesson1_ar.srt", "other.srt"]})
    assert sf.find_sidecars(V, ls) == []


def test_subs_folders_and_stem_folder():
    sub = os.path.join(D, "Subs")
    ls = fake_fs({D: ["lesson1.mkv", "Subs", "SUBTITLES"], sub: ["lesson1.ar.srt", "lesson2.ar.srt", "lesson1", "x.srt"],
                  os.path.join(sub, "lesson1"): ["2_English.srt", "Arabic.srt", "readme.txt"],
                  os.path.join(D, "SUBTITLES"): ["lesson1.fr.srt"]})
    c = sf.find_sidecars(V, ls)
    assert sorted(names(c)) == sorted(["lesson1.ar.srt", "2_English.srt", "Arabic.srt", "lesson1.fr.srt"])
    assert {x.filename: x.lang for x in c}["2_English.srt"] == "eng"


def test_idx_sub_pair_and_cap_and_order():
    ls = fake_fs({D: ["lesson1.idx", "lesson1.sub"]})
    assert names(sf.find_sidecars(V, ls)) == ["lesson1.idx"]
    many = [f"lesson1.{code}.srt" for code in sf._LANGS if len(code) == 3][:40]
    assert len(sf.find_sidecars(V, fake_fs({D: many}))) == sf.MAX_CANDIDATES
    ls = fake_fs({D: ["lesson1.fr.srt", "lesson1.en.srt", "lesson1.ar.forced.srt", "lesson1.ar.srt", "lesson1.de.srt"]})
    assert names(sf.find_sidecars(V, ls)) == ["lesson1.ar.srt", "lesson1.ar.forced.srt", "lesson1.en.srt",
                                              "lesson1.fr.srt", "lesson1.de.srt"]


def test_missing_dirs_are_ignored():
    assert sf.find_sidecars(V, fake_fs({})) == []


def test_labels():
    c = sf.Candidate("a/lesson1.en.sdh.srt", "en", ("sdh",))
    assert sf.label_parts(c) == ("English", "SDH")
    c2 = sf.Candidate("b/lesson1.en.srt", "en")
    c3 = sf.Candidate("c/other.en.srt", "en")
    assert sf.label_parts(c2, others=[c2, c3])[1] == "lesson1.en.srt"
    assert sf.label_parts(sf.Candidate("x/lesson1.v2.srt", None, (), "v2")) == ("v2", "")
    assert sf.label_parts(sf.Candidate("x/foo bar.srt")) == ("foo bar", "")
    assert sf.shorten_middle("a" * 60).count("\u2026") == 1 and len(sf.shorten_middle("a" * 60)) == 40
    assert sf.shorten_middle("short.srt") == "short.srt"


def test_auto_pick_and_hint():
    ar = sf.Candidate("a.ar.srt", "ar")
    en = sf.Candidate("a.en.srt", "en")
    assert sf.auto_pick([ar, en]) is ar
    assert sf.auto_pick([ar, sf.Candidate("b.ara.srt", "ara")]) is None
    assert sf.auto_pick([en]) is None and sf.auto_pick([sf.Candidate("a.ar.forced.srt", "ar", ("forced",))]) is None
    assert sf.found_hint([ar, en]) == "Subtitle files found: Arabic, English \u00b7 J to choose"


# ---------------- encoding ----------------
def enc(data):
    return sf.detect_encoding(data).name


def test_detect_utf8_variants():
    assert enc(AR_SRT.encode("utf-8")) == "utf-8"
    assert sf.detect_encoding(b"\xef\xbb\xbf" + AR_SRT.encode("utf-8")).reason == "utf8-bom"
    assert sf.detect_encoding(b"1\n00:00:01,000 --> 00:00:02,000\nhello\n").reason == "ascii"


def test_detect_utf16():
    assert enc(b"\xff\xfe" + AR_SRT.encode("utf-16-le")) == "utf-16le"
    assert enc(b"\xfe\xff" + AR_SRT.encode("utf-16-be")) == "utf-16be"
    assert enc(AR_SRT.encode("utf-16-le")) == "utf-16le"          # no BOM, Arabic
    assert enc(AR_SRT.encode("utf-16-be")) == "utf-16be"
    assert enc(srt("hello there").encode("utf-16-le")) == "utf-16le"   # no BOM, ASCII (NULs are not UTF-8 text)


def test_detect_cp1256_arabic():
    g = sf.detect_encoding(AR_SRT.encode("cp1256"))
    assert g == ("cp1256", "arabic-cp1256")
    mixed = srt("Hello " + AR_SENTENCE + " world", "Good morning " + AR_SENTENCE2).encode("cp1256")
    assert enc(mixed) == "cp1256"
    assert enc(sf.decode_text(AR_SRT.encode("cp1256"), "cp1256").encode("cp1256")) == "cp1256"


def test_latin_text_is_not_arabic():
    cafe = srt("caf\u00e9 na\u00efve fa\u00e7ade r\u00e9sum\u00e9").encode("cp1252")
    assert enc(cafe) == "cp1252"
    spanish = srt("\u00bfC\u00f3mo est\u00e1s? Estoy aqu\u00ed, no s\u00e9 qu\u00e9 hacer con el ni\u00f1o").encode("cp1252")
    assert enc(spanish) == "cp1252"
    line = "\u041f\u0440\u0438\u0432\u0435\u0442, \u043a\u0430\u043a \u0434\u0435\u043b\u0430 \u0441\u0435\u0433\u043e\u0434\u043d\u044f \u0431\u0440\u0430\u0442"
    russian = srt(*([line] * 6)).encode("cp1251")   # real files are long; the alef/lam guard needs >= 12 letters
    assert enc(russian) != "cp1256"


def test_empty_and_nul():
    assert sf.detect_encoding(b"") == ("utf-8", "empty")


def test_arabic_threshold_borders():
    """>= 30 % of the letters Arabic (U+0600-06FF) after cp1256 decoding is Arabic; 29 % is not."""
    def make(n_ar, n_en):
        ar = ("\u0627\u0644" * n_ar)[:n_ar]
        return ("1\n00:00:01,000 --> 00:00:02,000\n" + ar + "x" * n_en + "\n").encode("cp1256")
    assert enc(make(30, 70)) == "cp1256"          # exactly 30 %
    assert enc(make(29, 71)) == "cp1252"          # 29 %
    assert enc(make(3, 7)) == "cp1256"
    # alef+lam guard: 20 Arabic letters without any alef / lam are rejected
    no_al = ("1\n00:00:01,000 --> 00:00:02,000\n" + "\u0645\u0631\u062d\u0628" * 5 + "\n").encode("cp1256")
    assert enc(no_al) == "cp1252"


def test_ass_dialogue_scored_without_headers():
    head = "[Script Info]\nTitle: Example Script With Lots Of English Words\n[V4+ Styles]\nStyle: Default,Arial,20\n[Events]\n"
    d = "".join(f"Dialogue: 0,0:00:0{i}.00,0:00:0{i + 1}.00,Default,,0,0,0,,{AR_SENTENCE}\n" for i in range(1, 5))
    assert enc((head + d).encode("cp1256")) == "cp1256"


def test_decode_text():
    for name, data in (("cp1256", AR_SRT.encode("cp1256")), ("utf-8", b"\xef\xbb\xbf" + AR_SRT.encode("utf-8")),
                       ("utf-16le", b"\xff\xfe" + AR_SRT.encode("utf-16-le")),
                       ("utf-16be", b"\xfe\xff" + AR_SRT.encode("utf-16-be")), ("utf-16", AR_SRT.encode("utf-16-le"))):
        assert AR_SENTENCE in sf.decode_text(data, name), name
    assert "\ufffd" in sf.decode_text(b"\xff\xfe\xfd", "utf-8")


# ---------------- sniff ----------------
def test_sniff():
    assert sf.sniff_subtitle(AR_SRT.encode("utf-8"), "srt") == "ok"
    assert sf.sniff_subtitle(b"\xff\xfe" + AR_SRT.encode("utf-16-le"), "srt") == "ok"
    assert sf.sniff_subtitle(b"", "srt") == "empty" and sf.sniff_subtitle(b" \r\n\r\n", "srt") == "empty"
    assert sf.sniff_subtitle(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" * 20, "srt") == "not_subtitle"
    assert sf.sniff_subtitle(b"just some text, no cues at all\n", "srt") == "not_subtitle"
    assert sf.sniff_subtitle(b"WEBVTT\n\n00:01.000 --> 00:02.000\nhi\n", "vtt") == "ok"
    assert sf.sniff_subtitle(b"WEBVTT\n\n", "vtt") == "empty"
    assert sf.sniff_subtitle(b"[Script Info]\nTitle: x\n[Events]\nFormat: a\n", "ass") == "empty"
    assert sf.sniff_subtitle(b"[Events]\nDialogue: 0,0:00:01.00,0:00:02.00,D,,0,0,0,,hi\n", "ass") == "ok"
    assert sf.sniff_subtitle(b"{25}{50}hello\n", "sub") == "ok"
    assert sf.sniff_subtitle(b"\x00\x00\x01\xba" + b"\x44" * 40, "sub") == "ok"


# ---------------- prepare ----------------
def test_prepare_utf8_is_used_as_is_and_cp1256_converted(tmp_path):
    cache = tmp_path / "cache"
    u8 = tmp_path / "a.srt"
    u8.write_bytes(AR_SRT.encode("utf-8"))
    p = sf.prepare_subtitle(str(u8), None, cache)
    assert p.load_path == str(u8) and not p.converted
    cp = tmp_path / "b.srt"
    raw = AR_SRT.encode("cp1256")
    cp.write_bytes(raw)
    p = sf.prepare_subtitle(str(cp), "auto", cache)
    assert p.converted and p.encoding == "cp1256" and p.load_path.endswith(".srt")
    assert AR_SENTENCE in open(p.load_path, encoding="utf-8").read()
    assert cp.read_bytes() == raw                                 # original untouched
    # explicit choice wins over detection
    p2 = sf.prepare_subtitle(str(cp), "iso-8859-6", cache)
    assert p2.encoding == "iso-8859-6" and p2.load_path != p.load_path


def test_prepare_errors(tmp_path):
    def kind(path):
        with pytest.raises(sf.SubFileError) as e:
            sf.prepare_subtitle(str(path), None, tmp_path / "c")
        return e.value.kind
    z = tmp_path / "z.srt"
    z.write_bytes(b"")
    assert kind(z) == "empty"
    assert kind(tmp_path / "gone.srt") == "unreadable"
    b = tmp_path / "bin.srt"
    b.write_bytes(bytes(range(256)) * 10)
    assert kind(b) == "not_subtitle"
    big = tmp_path / "big.srt"
    big.write_bytes(b"1\n00:00:01,000 --> 00:00:02,000\nx\n" + b"a" * sf.MAX_BYTES)
    assert kind(big) == "too_large"
    d = tmp_path / "dir.srt"
    d.mkdir()
    assert kind(d) in ("unreadable", "empty")


def test_sidecar_is_exact_stem_plus_language_and_flag_tokens_only():
    """QA #15: lesson.1.srt / lesson.part2.srt / lesson.backup.srt are not offered for lesson.mkv."""
    v = os.path.join("C:\\", "vids", "lesson.mkv")
    d = os.path.dirname(v)
    good = ["lesson.srt", "lesson.ar.srt", "lesson.en.sdh.srt", "lesson.ara.forced.srt", "lesson.Arabic.srt",
            "lesson.en.cc.srt", "lesson.eng.hi.srt", "lesson.fr.default.srt", "lesson.en.full.srt", "LESSON.DE.SRT",
            "lesson.pt-BR.srt", "lesson.عربي.srt"]
    bad = ["lesson.1.srt", "lesson.part2.srt", "lesson.backup.srt", "lesson.ar.backup.srt", "lesson.v2.srt",
           "lesson.2.en.srt", "lesson.new.srt"]
    got = names(sf.find_sidecars(v, fake_fs({d: good + bad})))
    assert sorted(got, key=str.lower) == sorted(good, key=str.lower)
