"""Unicode smoke test of the source app: `python main.py <Arabic path> --selftest <dir>` (same check as
scripts/smoke_exe.py --source). Takes ~6 s (it really starts the app and plays for 4 s)."""
import pytest

from hplayer.paths import dll_dirs
from scripts import smoke_exe

pytestmark = pytest.mark.slow


@pytest.mark.skipif(not any((d / "libmpv-2.dll").exists() for d in dll_dirs()), reason="libmpv-2.dll missing")
@pytest.mark.skipif(not smoke_exe.media_path().is_file(), reason="Arabic-named test media missing")
def test_source_app_unicode_path_selftest():
    ok, lines = smoke_exe.run_smoke(source=True)
    assert ok, "\n".join(lines)
