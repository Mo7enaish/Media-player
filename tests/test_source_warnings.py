"""The app's own sources compile without SyntaxWarning / DeprecationWarning (e.g. an invalid escape sequence such as "\/")."""
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted(p for p in list((ROOT / "hplayer").rglob("*.py")) + [ROOT / "main.py"] if "__pycache__" not in p.parts)


@pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(ROOT)))
def test_source_compiles_without_warnings(path):
    src = path.read_text(encoding="utf-8")
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        compile(src, str(path), "exec")
