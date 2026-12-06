r"""Unicode smoke test of the packaged app (or, with --source, of `python main.py`).

Opens test_media\<Arabic folder>\<Arabic film 1>.mkv (path built from unicode escapes in tests/arabic.py) with
`--selftest <tempdir> --selftest-secs 4`, reads selftest.json (UTF-8) and checks the window title, play state,
frozen flag, assets, fonts and that the hardware-decoder field is reported. Output is ascii()-escaped so a
console that mis-renders RTL text can never garble the report. Exit code 0 = PASS, 1 = FAIL.

Run after every rebuild:  .venv\Scripts\python scripts\smoke_exe.py          (dist\7enaishPlayer\7enaishPlayer.exe)
                          .venv\Scripts\python scripts\smoke_exe.py --source (python main.py)
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tests.arabic import AR_REL, AR_TITLE  # noqa: E402

EXE = ROOT / "dist" / "7enaishPlayer" / "7enaishPlayer.exe"
SECS = 4


def media_path() -> Path:
    return ROOT / AR_REL


def run_smoke(source: bool = False, secs: float = SECS, timeout: float = 90.0) -> tuple[bool, list[str]]:
    """Returns (ok, ascii-safe report lines)."""
    lines: list[str] = []
    media = media_path()
    if not media.is_file():
        return False, [f"FAIL: media missing: {ascii(str(media))}"]
    if source:
        cmd = [sys.executable, str(ROOT / "main.py")]
        cwd = ROOT
    else:
        if not EXE.is_file():
            return False, [f"FAIL: exe missing: {ascii(str(EXE))} (build it first)"]
        cmd = [str(EXE)]
        cwd = EXE.parent
    with tempfile.TemporaryDirectory() as td:
        # an argument LIST: Python hands CreateProcessW a wide-char command line, and both the exe and
        # `python main.py` read it back wide (sys.argv), so the Arabic path arrives intact.
        cmd += [str(media), "--selftest", td, "--selftest-secs", str(secs)]
        lines.append("cmd: " + ascii(cmd))
        try:
            r = subprocess.run(cmd, cwd=str(cwd), capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return False, lines + ["FAIL: timed out"]
        lines.append(f"exit code: {r.returncode}")
        jf = Path(td) / "selftest.json"
        if not jf.is_file():
            tail = (r.stderr or b"")[-600:].decode("utf-8", "replace")
            return False, lines + ["FAIL: selftest.json not written", "stderr tail: " + ascii(tail)]
        facts = json.loads(jf.read_text(encoding="utf-8"))
    info = facts.get("info") or {}
    lines.append("title: " + ascii(facts.get("title")))
    lines.append("state: " + ascii(facts.get("state")))
    lines.append("hwdec-current: " + ascii(info.get("hwdec-current")))
    checks = {
        "title": facts.get("title") == AR_TITLE,
        "state PLAYING": "PLAYING" in str(facts.get("state")),
        "frozen": facts.get("frozen") is (not source),
        "assets_ok": facts.get("assets_ok") is True,
        "sora": facts.get("sora") is True,
        "naskh": facts.get("naskh") is True,
        "hwdec printed": bool(info.get("hwdec-current")),
    }
    for k, v in checks.items():
        lines.append(f"  {'ok  ' if v else 'FAIL'} {k}")
    return all(checks.values()) and r.returncode == 0, lines


def main(argv: list[str]) -> int:
    ok, lines = run_smoke(source="--source" in argv)
    for ln in lines:
        print(ln)
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
