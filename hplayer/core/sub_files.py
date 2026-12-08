"""External subtitle files (design 2026-12-06 external-subtitles): finding sidecars, labels, content sniffing,
encoding detection and conversion. Pure Python: no Qt, no mpv. Disk access only through `listdir` (injected for
tests) and in `prepare_subtitle` (reads the file, writes a UTF-8 copy into the cache folder; the original is never
touched).

Encoding "Auto" (user decision 2026-12-06), in this order:
  1. strict UTF-8, with or without BOM (a file containing NUL bytes is never UTF-8 text);
  2. UTF-16 (BOM, or a no-BOM heuristic);
  3. Windows-1256 when the bytes decode as cp1256 into MOSTLY Arabic letters (see `looks_arabic_cp1256`);
  4. fallback. The brief said "mpv's own detection"; the bundled libmpv's `sub-codepage=auto` was measured to turn
     Latin-1 `\u00e9` into `\u00da` and to read cp1256 as the wrong Arabic letters, so the app uses explicit
     Windows-1252 (latin-1 when it has undefined bytes) here instead. The Encoding picker covers every other case.
"""
from __future__ import annotations

import codecs
import hashlib
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, NamedTuple

from .natsort import natural_key
from .tracks import _LANGS, language_name
from .types import Track

SUB_EXTS = ("srt", "ass", "ssa", "vtt", "sub")                  # offered by the dialog / accepted by drops
SIDECAR_EXTS = SUB_EXTS + ("idx",)                              # idx = entry of a VobSub pair
SUB_DIRS = ("subs", "sub", "subtitles", "subtitle")
FLAGS = ("forced", "sdh", "hi", "cc", "default")
# words that may follow the stem besides a language: the flags, and descriptive words players / rippers use (QA #15)
EXTRA_TAGS = ("full", "hearing", "impaired", "captions", "caption", "commentary", "signs", "songs", "normal")
MAX_CANDIDATES = 24
MAX_BYTES = 10 * 1024 * 1024
OSD_NAME_MAX = 40

# ---- Windows-1256 detection thresholds (documented in the report; border tests in tests/test_sub_files.py) ----
ARABIC_MIN_SHARE = 0.30        # >= 30 % of ALL letters must lie in U+0600-06FF
ARABIC_MAX_REPLACEMENT = 0.01  # at most 1 % of the decoded characters may be U+FFFD
ALEF_LAM_MIN_SHARE = 0.12      # when there are >= ALEF_LAM_MIN_LETTERS Arabic letters, alef+lam must be >= 12 % of them
ALEF_LAM_MIN_LETTERS = 12      # (real Arabic: about 25 %; Russian cp1251 read as cp1256: about 3 %)

# ---- encodings the picker offers: (mpv/python name, label) ----
ENC_AUTO = "auto"
ENCODINGS: tuple[tuple[str, str], ...] = (
    (ENC_AUTO, "Auto"), ("utf-8", "UTF-8"), ("cp1256", "Arabic (Windows-1256)"),
    ("iso-8859-6", "Arabic (ISO-8859-6)"), ("cp1252", "Western (Windows-1252)"), ("cp1251", "Cyrillic (Windows-1251)"),
    ("utf-16", "UTF-16"))


def encoding_label(name: str | None) -> str:
    for n, label in ENCODINGS:
        if n == (name or ENC_AUTO):
            return label
    return name or "Auto"


class EncodingGuess(NamedTuple):
    name: str          # "utf-8" | "utf-16le" | "utf-16be" | "cp1256" | "cp1252" | "latin-1"
    reason: str        # why: "empty" "ascii" "utf8" "utf8-bom" "utf16-bom" "utf16-heuristic" "arabic-cp1256" "legacy-fallback"


# ------------------------------------------------------------------ language tokens
_AR = "\u0639\u0631\u0628\u064a"                 # عربي
_AR2 = "\u0627\u0644\u0639\u0631\u0628\u064a\u0629"   # العربية
_EN = "\u0627\u0646\u062c\u0644\u064a\u0632\u064a"    # انجليزي
_EXTRA_WORDS = {_AR: "ara", _AR2: "ara", _EN: "eng"}


def _build_names() -> dict[str, str]:
    out: dict[str, str] = {}
    for code, name in _LANGS.items():
        if len(code) == 3:
            out.setdefault(name.lower(), code)
    out.update(_EXTRA_WORDS)
    return out


_NAME_TO_CODE = _build_names()
_TOKEN_SPLIT = re.compile(r"[\W_]+", re.UNICODE)


def lang_from_token(tok: str) -> str | None:
    """'ar' -> 'ar', 'ARA' -> 'ara', 'arabic' -> 'ara'; None when it is not a language."""
    t = tok.strip().lower()
    if not t:
        return None
    if t in _NAME_TO_CODE:
        return _NAME_TO_CODE[t]
    if len(t) in (2, 3) and t in _LANGS:
        return t
    return None


def lang_from_name(filename: str) -> str | None:
    """Language of a free-form file name ('2_English.srt', 'Arabic.srt', 'movie_ara_forced.srt'): the first token
    that is a language; whole-word names win over 2-letter codes."""
    stem = os.path.splitext(filename)[0]
    toks = [t for t in _TOKEN_SPLIT.split(stem) if t]
    for t in toks:
        if t.lower() in _NAME_TO_CODE:
            return _NAME_TO_CODE[t.lower()]
    for t in toks:
        if len(t) in (2, 3) and t.lower() in _LANGS:
            return t.lower()
    return None


def flags_from_name(filename: str) -> tuple[str, ...]:
    toks = {t.lower() for t in _TOKEN_SPLIT.split(os.path.splitext(filename)[0]) if t}
    return tuple(f for f in FLAGS if f in toks)


# ------------------------------------------------------------------ candidates
@dataclass(frozen=True)
class Candidate:
    path: str
    lang: str | None = None
    flags: tuple[str, ...] = ()
    tag: str = ""              # free text tag of the name ("v2"), shown when there is no language
    source: str = "sidecar"    # "sidecar" | "added"

    @property
    def filename(self) -> str:
        return os.path.basename(self.path)

    @property
    def forced(self) -> bool:
        return "forced" in self.flags


def is_sub_ext(name: str) -> bool:
    return os.path.splitext(name)[1][1:].lower() in SUB_EXTS


def norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def candidate_for_file(path: str, video_path: str | None = None, source: str = "added") -> Candidate:
    """A manually added or dropped file: language / flags read from its name (video stem removed first)."""
    name = os.path.basename(path)
    if video_path:
        stem = os.path.splitext(os.path.basename(video_path))[0]
        if name.lower().startswith(stem.lower() + "."):
            name = name[len(stem) + 1:]
    return Candidate(path, lang_from_name(name), flags_from_name(name), "", source)


def _parse_tags(rest: str) -> tuple[str | None, tuple[str, ...], str]:
    """Tags of `<stem>.<tag>.<tag>.ext` (rest = the part between the stem dot and the extension)."""
    lang: str | None = None
    flags: list[str] = []
    free: list[str] = []
    for tok in rest.split("."):
        low = tok.lower()
        if not low:
            continue
        if low in FLAGS:
            flags.append(low)
            continue
        lg = lang_from_token(low)
        if lg is not None and lang is None:
            lang = lg
            continue
        free.append(tok)
    return lang, tuple(flags), " ".join(free)


def _sidecar_tags(rest: str) -> tuple[str | None, tuple[str, ...]] | None:
    """Tags between the video stem and the extension, for a SIDECAR match: language tokens (code, name, `pt-BR`) and
    flag words only. Anything else (`1`, `part2`, `backup`) -> None: such a file is not offered for the video."""
    lang: str | None = None
    flags: list[str] = []
    for tok in rest.split("."):
        low = tok.lower()
        if not low:
            return None
        if low in FLAGS:
            flags.append(low)
        elif low in EXTRA_TAGS:
            continue
        else:
            lg = lang_from_token(low)
            if lg is None:
                head, _, region = low.replace("_", "-").partition("-")
                if region and region.isalpha() and 2 <= len(region) <= 4:
                    lg = lang_from_token(head)
            if lg is None or lang is not None:
                return None
            lang = lg
    return lang, tuple(flags)


def _rank_pref(lang: str | None) -> int:
    n = (language_name(lang) or "").lower() if lang else ""
    return 0 if n == "arabic" else 1 if n == "english" else 2


def sort_candidates(c: list[Candidate]) -> list[Candidate]:
    """Preferred languages first (Arabic, English), then language name A-Z (no language last), then not-forced
    before forced, then the file name in natural order."""
    def key(x: Candidate):
        name = (language_name(x.lang) or "").lower() if x.lang else ""
        return (_rank_pref(x.lang), name or "\uffff", x.forced, natural_key(x.filename))
    return sorted(c, key=key)


def find_sidecars(video_path: str, listdir: Callable[[str], list[str]] = os.listdir) -> list[Candidate]:
    """Subtitle files that belong to `video_path` (design 8.1). Looks only in: the video's folder; its Subs / Sub /
    Subtitles / Subtitle folders; one level below those, a folder named like the video stem. A file matches when
    its name is `<stem>.<ext>` or `<stem>.<tags...>.<ext>` (stem compared case-insensitively, the dot after the
    stem is required, so `lesson10.ar.srt` never belongs to `lesson1.mkv`); inside `Subs\\<stem>\\` every subtitle
    file matches. At most 24, ordered by `sort_candidates`."""
    vdir = os.path.dirname(video_path)
    stem = os.path.splitext(os.path.basename(video_path))[0]
    stem_l = stem.lower()
    found: list[Candidate] = []
    seen: set[str] = set()

    def ls(d: str) -> list[str]:
        try:
            return list(listdir(d))
        except (OSError, ValueError):
            return []

    def add(d: str, name: str, anything: bool) -> None:
        base, ext = os.path.splitext(name)
        if ext[1:].lower() not in SIDECAR_EXTS:
            return
        base_l = base.lower()
        full = os.path.join(d, name)
        if norm(full) in seen:
            return
        if anything:
            cand = Candidate(full, lang_from_name(name), flags_from_name(name))
        elif base_l == stem_l:
            cand = Candidate(full)
        elif base_l.startswith(stem_l + "."):
            tags = _sidecar_tags(base[len(stem) + 1:])
            if tags is None:
                return
            cand = Candidate(full, tags[0], tags[1])
        else:
            return
        seen.add(norm(full))
        found.append(cand)

    def scan(d: str, in_subs: bool) -> None:
        names = ls(d)
        low = {n.lower() for n in names}
        for n in names:
            b, e = os.path.splitext(n)
            if e.lower() == ".sub" and (b + ".idx").lower() in low:
                continue                                  # the .idx is the entry of a VobSub pair
            add(d, n, False)
        if in_subs:
            for n in names:
                if n.lower() == stem_l:                   # Subs\<video stem>\ : every subtitle file belongs
                    sub = os.path.join(d, n)
                    inner = ls(sub)
                    ilow = {x.lower() for x in inner}
                    for x in inner:
                        b, e = os.path.splitext(x)
                        if e.lower() == ".sub" and (b + ".idx").lower() in ilow:
                            continue
                        add(sub, x, True)

    scan(vdir, False)
    for n in ls(vdir):
        if n.lower() in SUB_DIRS:
            scan(os.path.join(vdir, n), True)
    return sort_candidates(found)[:MAX_CANDIDATES]


# ------------------------------------------------------------------ labels
def _flag_text(flags: tuple[str, ...]) -> str:
    parts = []
    if "sdh" in flags or "hi" in flags:
        parts.append("SDH")
    if "cc" in flags:
        parts.append("CC")
    if "forced" in flags:
        parts.append("Forced")
    return ", ".join(parts)


def label_parts(c: Candidate, video_path: str | None = None, others: list[Candidate] | None = None) -> tuple[str, str]:
    """(name, detail) of a menu row: the language name, else the free tag, else the file name without extension;
    detail = SDH / Forced / CC, or the file name when two rows would read the same."""
    name = language_name(c.lang) if c.lang else None
    if not name:
        name = c.tag or os.path.splitext(c.filename)[0]
    detail = _flag_text(c.flags)
    if others:
        same = [o for o in others if o is not c and o.path != c.path and _bare_label(o) == (name, detail)]
        if same:
            detail = c.filename
    return name, detail


def _bare_label(c: Candidate) -> tuple[str, str]:
    name = language_name(c.lang) if c.lang else None
    if not name:
        name = c.tag or os.path.splitext(c.filename)[0]
    return name, _flag_text(c.flags)


def as_track(c: Candidate, ident: int) -> Track:
    """The candidate as a Track (for `fset.match_pref`): language + flag text as title."""
    return Track(ident, c.lang, _flag_text(c.flags) or None, None, None, False, c.forced)


def shorten_middle(name: str, n: int = OSD_NAME_MAX) -> str:
    """File names are shortened in the middle past `n` characters (OSD texts)."""
    if len(name) <= n:
        return name
    keep = n - 1
    head = (keep + 1) // 2
    return name[:head] + "\u2026" + name[len(name) - (keep - head):]


def auto_pick(cands: list[Candidate]) -> Candidate | None:
    """Approved auto-select rule for a video WITHOUT embedded subtitles: the one Arabic file, if exactly one
    (not forced). Otherwise None (Off + the 'files found' hint)."""
    ar = [c for c in cands if c.lang and (language_name(c.lang) or "").lower() == "arabic" and not c.forced]
    return ar[0] if len(ar) == 1 else None


def found_hint(cands: list[Candidate]) -> str:
    names: list[str] = []
    for c in cands:
        n = label_parts(c)[0]
        if n not in names:
            names.append(n)
    return "Subtitle files found: " + ", ".join(names) + " \u00b7 J to choose"


# ------------------------------------------------------------------ encoding detection
_REPL = "\ufffd"


def _strict_utf8(data: bytes) -> bool:
    if b"\x00" in data:
        return False                       # NUL is valid UTF-8 but never in subtitle text (UTF-16 ASCII looks like that)
    dec = codecs.getincrementaldecoder("utf-8")()
    try:
        dec.decode(data, final=True)
        return True
    except UnicodeDecodeError:
        return False


def _utf16_plausible(text: str) -> float:
    if not text:
        return 0.0
    ok = 0
    for ch in text:
        o = ord(ch)
        if ch in "\r\n\t" or 0x20 <= o < 0x7F or 0xA0 <= o <= 0x24F or 0x600 <= o <= 0x6FF or 0x2000 <= o <= 0x206F:
            ok += 1
    return ok / len(text)


def _utf16_heuristic(data: bytes) -> str | None:
    """'utf-16le' / 'utf-16be' for BOM-less UTF-16 text, else None."""
    if len(data) < 4:
        return None
    n = len(data) - (len(data) % 2)
    best: tuple[float, str] | None = None
    for enc in ("utf-16le", "utf-16be"):
        try:
            text = data[:n].decode(enc)
        except UnicodeDecodeError:
            continue
        s = _utf16_plausible(text)
        if s >= 0.9 and (best is None or s > best[0]):
            best = (s, enc)
    return best[1] if best else None


def _scoring_text(text: str) -> str:
    """The part of a subtitle text worth counting letters in: dialogue text of ASS lines, no timing lines, no tags
    (headers, style names and `Dialogue: 0,0:00:01.00,...,Default` would drown the real text in ASCII letters)."""
    if "Dialogue:" in text:
        lines = []
        for ln in text.splitlines():
            if ln.startswith("Dialogue:"):
                parts = ln.split(",", 9)
                lines.append(parts[9] if len(parts) > 9 else "")
        text = "\n".join(lines)
    text = re.sub(r"\{[^}]*\}|<[^>]*>", "", text)
    return "\n".join(ln for ln in text.splitlines() if "-->" not in ln)


def arabic_share(text: str) -> tuple[float, int, int]:
    """(share of letters that are in U+0600-06FF, Arabic letters, alef+lam count) of `text`."""
    letters = arabic = al = 0
    for ch in text:
        if ch.isalpha():
            letters += 1
            if "\u0600" <= ch <= "\u06ff":
                arabic += 1
                if ch in "\u0627\u0644":
                    al += 1
    return (arabic / letters if letters else 0.0), arabic, al


def looks_arabic_cp1256(data: bytes) -> bool:
    """True when `data` read as Windows-1256 is MOSTLY Arabic: decoding gives <= 1 % replacement characters, at
    least one non-ASCII byte exists, >= 30 % of the letters are Arabic (U+0600-06FF), and (given >= 12 Arabic
    letters) alef and lam make up >= 12 % of them (rejects Russian / Spanish text that happens to map onto
    Arabic code points)."""
    if not any(b >= 0x80 for b in data):
        return False
    text = data.decode("cp1256", errors="replace")
    if text.count(_REPL) / max(1, len(text)) > ARABIC_MAX_REPLACEMENT:
        return False
    share, arabic, al = arabic_share(_scoring_text(text))
    if share < ARABIC_MIN_SHARE:
        return False
    if arabic >= ALEF_LAM_MIN_LETTERS and al / arabic < ALEF_LAM_MIN_SHARE:
        return False
    return True


def detect_encoding(data: bytes) -> EncodingGuess:
    """Encoding of subtitle bytes, 'Auto' order: UTF-8 -> UTF-16 -> cp1256 (mostly Arabic) -> cp1252 / latin-1."""
    if not data.strip(b"\x00"):
        return EncodingGuess("utf-8", "empty")
    if data.startswith(b"\xef\xbb\xbf"):
        return EncodingGuess("utf-8", "utf8-bom")
    if data.startswith(b"\xff\xfe"):
        return EncodingGuess("utf-16le", "utf16-bom")
    if data.startswith(b"\xfe\xff"):
        return EncodingGuess("utf-16be", "utf16-bom")
    if _strict_utf8(data):
        return EncodingGuess("utf-8", "ascii" if all(b < 0x80 for b in data) else "utf8")
    h = _utf16_heuristic(data)
    if h:
        return EncodingGuess(h, "utf16-heuristic")
    if looks_arabic_cp1256(data):
        return EncodingGuess("cp1256", "arabic-cp1256")
    try:
        data.decode("cp1252")
        return EncodingGuess("cp1252", "legacy-fallback")
    except UnicodeDecodeError:
        return EncodingGuess("latin-1", "legacy-fallback")


def decode_text(data: bytes, enc: str) -> str:
    """Decode with `enc` (a detect_encoding name or a picker name). Never raises: bad bytes become U+FFFD."""
    e = (enc or "utf-8").lower()
    if e in ("utf-8", "utf8"):
        return data.decode("utf-8-sig", errors="replace")
    if e == "utf-16":
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16", errors="replace")
        g = _utf16_heuristic(data)
        return data[: len(data) - len(data) % 2].decode(g or "utf-16le", errors="replace")
    if e in ("utf-16le", "utf-16be"):
        body = data[2:] if data.startswith((b"\xff\xfe", b"\xfe\xff")) else data
        return body[: len(body) - len(body) % 2].decode(e, errors="replace")
    return data.decode(e, errors="replace")


# ------------------------------------------------------------------ content sniffing
SNIFF_OK, SNIFF_EMPTY, SNIFF_NOT = "ok", "empty", "not_subtitle"
_MICRODVD = re.compile(r"^\s*(\{\d+\}\{\d*\}|\[\d+\]\[\d*\])", re.M)
_SUBVIEWER = re.compile(r"\d\d:\d\d:\d\d[.,:]\d+,\d\d:\d\d:\d\d[.,:]\d+")
_VOBSUB_MAGIC = b"\x00\x00\x01\xba"


def sniff_subtitle(data: bytes, ext: str = "") -> str:
    """'ok' | 'empty' | 'not_subtitle' for the bytes of a file named `*.ext` (design 8.11)."""
    ext = ext.lower().lstrip(".")
    if not data.strip(b"\x00 \t\r\n\xef\xbb\xbf\xff\xfe\xfe"):
        return SNIFF_EMPTY
    if ext in ("sub", "idx") and data.startswith(_VOBSUB_MAGIC):
        return SNIFF_OK
    g = detect_encoding(data)
    if g.name not in ("utf-16le", "utf-16be") and b"\x00" in data:
        return SNIFF_NOT                                  # NUL bytes in non-UTF-16 text: binary
    if g.name not in ("utf-16le", "utf-16be"):
        ctrl = sum(1 for b in data[:65536] if b < 9 or (14 <= b < 32 and b != 27))
        if ctrl / max(1, min(len(data), 65536)) > 0.01:
            return SNIFF_NOT
    text = decode_text(data, g.name)
    if not text.strip():
        return SNIFF_EMPTY
    if "-->" in text or "Dialogue:" in text or _MICRODVD.search(text) or _SUBVIEWER.search(text):
        return SNIFF_OK
    if "# VobSub" in text[:200]:
        return SNIFF_OK
    head = text.lstrip()[:2000]
    if head.startswith("WEBVTT") or "[Script Info]" in head or "[Events]" in text:
        return SNIFF_EMPTY                                # a real subtitle header without a single cue
    return SNIFF_NOT


# ------------------------------------------------------------------ preparing a file for mpv
class SubFileError(Exception):
    """kind: 'unreadable' | 'empty' | 'not_subtitle' | 'too_large'"""

    def __init__(self, kind: str, path: str) -> None:
        super().__init__(f"{kind}: {path}")
        self.kind = kind
        self.path = path


class Prepared(NamedTuple):
    load_path: str        # what mpv should open (the original, or the UTF-8 copy in the cache folder)
    encoding: str         # the encoding the text was read with
    converted: bool       # True: load_path is a cache copy
    reason: str


CACHE_KEEP_S = 14 * 86400


def _prune(cache: Path, now: float) -> None:
    try:
        for f in cache.iterdir():
            if f.is_file() and now - f.stat().st_mtime > CACHE_KEEP_S:
                f.unlink()
    except OSError:
        pass


def prepare_subtitle(path: str, enc: str | None, cache_dir: str | Path) -> Prepared:
    """Read `path`, check it is a subtitle, and return what to hand to mpv. UTF-8 files (with or without BOM) are
    used as they are. Everything else (cp1256, UTF-16, ...) is converted ONCE into a UTF-8 copy in `cache_dir`
    (name = hash of path, size, mtime, encoding; extension kept so mpv picks the right parser). The original file
    is only read."""
    enc = (enc or ENC_AUTO).lower()
    try:
        st = os.stat(path)
    except OSError as e:
        raise SubFileError("unreadable", path) from e
    if st.st_size == 0:
        raise SubFileError("empty", path)
    if st.st_size > MAX_BYTES:
        raise SubFileError("too_large", path)
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as e:
        raise SubFileError("unreadable", path) from e
    ext = os.path.splitext(path)[1].lower()
    if len(data) > MAX_BYTES:
        raise SubFileError("too_large", path)
    if ext in (".sub", ".idx") and (data.startswith(_VOBSUB_MAGIC) or b"# VobSub" in data[:200]):
        return Prepared(path, "binary", False, "vobsub")
    verdict = sniff_subtitle(data, ext)
    if verdict == SNIFF_EMPTY:
        raise SubFileError("empty", path)
    if verdict == SNIFF_NOT:
        raise SubFileError("not_subtitle", path)
    if enc == ENC_AUTO:
        g = detect_encoding(data)
        use, reason = g.name, g.reason
    else:
        use, reason = enc, "chosen"
        if use == "utf-8" and not _strict_utf8(data.lstrip(b"\xef\xbb\xbf")):
            reason = "chosen-invalid"
    direct = use == "utf-8" and reason != "chosen-invalid"
    if direct:
        return Prepared(path, "utf-8", False, reason)
    text = decode_text(data, use)
    cache = Path(cache_dir)
    try:
        cache.mkdir(parents=True, exist_ok=True)
        key = hashlib.sha1(f"{norm(path)}|{st.st_size}|{st.st_mtime}|{use}".encode("utf-8")).hexdigest()[:20]
        out = cache / f"{key}{ext}"
        out.write_bytes(text.encode("utf-8"))
        _prune(cache, time.time())
    except OSError as e:
        raise SubFileError("unreadable", path) from e
    return Prepared(str(out), use, True, reason)
