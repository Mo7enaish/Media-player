"""Shared Arabic test constants, built ONLY from unicode escapes (never type Arabic literally in scripts/tests: editors,
consoles and tool pipes may reorder or mangle RTL text)."""
import os

AR_DIR = "\u0623\u0641\u0644\u0627\u0645 \u0639\u0631\u0628\u064a"          # test_media subfolder (Arabic films)
AR_FILE = "\u0641\u064a\u0644\u0645 1.mkv"                                    # file in it (film 1)
AR_TITLE = "\u0641\u064a\u0644\u0645 1.mkv \u2014 7enaish Player"                    # window title while it plays
AR_TEXT = "\u0645\u0631\u062d\u0628\u0627 \u0628\u0627\u0644\u0639\u0627\u0644\u0645"  # "hello world"
AR_REL = os.path.join("test_media", AR_DIR, AR_FILE)                          # relative to the project root
AR_TITLE_TAG = "\u0623\u063a\u0646\u064a\u0629 \u062c\u0645\u064a\u0644\u0629"                  # an Arabic song title for ID3/Vorbis tag tests

# ---- subtitle fixtures (built from escapes) ----
AR_SENTENCE = "\u0645\u0631\u062d\u0628\u0627 \u0628\u0627\u0644\u0639\u0627\u0644\u0645 \u0647\u0630\u0627 \u0627\u062e\u062a\u0628\u0627\u0631 \u0644\u0644\u062a\u0631\u062c\u0645\u0629"   # "hello world, this is a translation test"
AR_SENTENCE2 = "\u0627\u0644\u0633\u0644\u0627\u0645 \u0639\u0644\u064a\u0643\u0645 \u0648\u0631\u062d\u0645\u0629 \u0627\u0644\u0644\u0647"


def srt(*lines: str, start: float = 1.0, length: float = 3.0, gap: float = 1.0) -> str:
    """An .srt text with one cue per line, each `length` s long, `gap` s apart, the first at `start` s."""
    def ts(t: float) -> str:
        ms = round(t * 1000)
        return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)
    out = []
    t = start
    for i, ln in enumerate(lines, 1):
        out.append(f"{i}\n{ts(t)} --> {ts(t + length)}\n{ln}\n")
        t += length + gap
    return "\n".join(out) + "\n"
