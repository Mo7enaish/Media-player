"""Track labels and cycling (design §2 Audio / Subtitles)."""
from __future__ import annotations

from .types import Track

_LANGS = {
    "ara": "Arabic", "eng": "English", "fre": "French", "fra": "French", "ger": "German",
    "deu": "German", "spa": "Spanish", "ita": "Italian", "jpn": "Japanese", "kor": "Korean",
    "chi": "Chinese", "zho": "Chinese", "rus": "Russian", "por": "Portuguese",
    "tur": "Turkish", "hin": "Hindi", "per": "Persian", "fas": "Persian", "heb": "Hebrew",
    "dut": "Dutch", "nld": "Dutch", "pol": "Polish", "swe": "Swedish", "urd": "Urdu",
    "ukr": "Ukrainian", "gre": "Greek", "ell": "Greek", "tha": "Thai", "vie": "Vietnamese",
    "ind": "Indonesian", "nor": "Norwegian", "dan": "Danish", "fin": "Finnish",
    "cze": "Czech", "ces": "Czech", "hun": "Hungarian", "rum": "Romanian", "ron": "Romanian",
    "ar": "Arabic", "en": "English", "fr": "French", "de": "German", "es": "Spanish",
    "it": "Italian", "ja": "Japanese", "ko": "Korean", "zh": "Chinese", "ru": "Russian",
    "pt": "Portuguese", "tr": "Turkish", "hi": "Hindi", "fa": "Persian", "he": "Hebrew",
    "nl": "Dutch", "pl": "Polish", "sv": "Swedish", "ur": "Urdu",
}
_CODECS = {"eac3": "E-AC3", "truehd": "TrueHD", "dts": "DTS", "opus": "Opus",
           "flac": "FLAC", "aac": "AAC", "ac3": "AC3", "mp3": "MP3", "vorbis": "Vorbis"}
_EM = " \u2014 "


def language_name(code: str | None) -> str | None:
    """'ara' -> 'Arabic'; unknown code returned as given; und/None -> None."""
    if not code:
        return None
    c = code.strip().lower()
    if c in ("und", "unk", "zxx", "mis", "mul"):
        return None
    return _LANGS.get(c, code)


def _join(*parts: str | None) -> str:
    return _EM.join(p for p in parts if p)


def channel_text(ch: str | None) -> str | None:
    """mpv's layout name as shown: known names (mono, stereo, 5.1 ...) as they are; a layout mpv cannot name
    ('unknown2') becomes its channel count ('2ch')."""
    if not ch:
        return None
    c = str(ch).strip()
    if c.lower().startswith("unknown"):
        n = c[len("unknown"):].strip()
        return f"{n}ch" if n.isdigit() else None
    return c


def audio_label(t: Track) -> str:
    """'Arabic — AC3 5.1'."""
    codec = _CODECS.get((t.codec or "").lower(), (t.codec or "").upper() or None)
    detail = " ".join(p for p in (codec, channel_text(t.channels)) if p) or t.title
    label = _join(language_name(t.lang), detail)
    return label or f"Track {t.id}"


def sub_parts(t: Track) -> tuple[str, str | None]:
    """(name, detail) so the UI can show detail in muted text on the right."""
    lang = language_name(t.lang)
    if lang:
        return lang, t.title or None
    if t.title:
        return t.title, None
    return f"Track {t.id}", None


def sub_label(t: Track) -> str:
    """'English — SDH'."""
    return _join(*sub_parts(t))


def cycle_audio(tracks: list[Track], current: int | None) -> int | None:
    """Next audio track id, wrapping. None only if there are no tracks."""
    if not tracks:
        return None
    ids = [t.id for t in tracks]
    if current not in ids:
        return ids[0]
    return ids[(ids.index(current) + 1) % len(ids)]


def cycle_sub(tracks: list[Track], current: int | None) -> int | None:
    """Next subtitle id; after the last track comes Off (None), then the first."""
    if not tracks:
        return None
    ids = [t.id for t in tracks]
    if current is None:
        return ids[0]
    if current not in ids:
        return ids[0]
    i = ids.index(current) + 1
    return ids[i] if i < len(ids) else None
