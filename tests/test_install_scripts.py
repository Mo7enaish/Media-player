"""Install/uninstall scripts: dry run changes nothing; full cycle against a throwaway registry root + temp Start Menu.
Never touches the real registry or Start Menu (every run passes -RegistryRoot / -StartMenuDir)."""
import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

from hplayer.core.media_ext import MEDIA_EXTS

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
INSTALL = "install_7enaishPlayer.ps1"
UNINSTALL = "uninstall_7enaishPlayer.ps1"
PS = shutil.which("powershell")
pytestmark = pytest.mark.skipif(PS is None, reason="powershell not available")


def ps(args, script=None, command=None):
    cmd = [PS, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    cmd += ["-File", str(SCRIPTS / script), *args] if script else ["-Command", command]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)


@pytest.fixture
def sandbox(tmp_path):
    root = rf"HKCU:\Software\7enaish-test-root-{uuid.uuid4().hex[:8]}\\"
    yield root, tmp_path / "startmenu"
    ps([], command=f"Remove-Item -LiteralPath '{root}' -Recurse -Force -ErrorAction SilentlyContinue")


@pytest.fixture
def fake_exe(tmp_path):
    exe = tmp_path / "app" / "7enaishPlayer.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    return exe


def _exts(script):
    return tuple(re.findall(r"'(\w+)'", re.search(r"\$Exts = @\((.*?)\)", (SCRIPTS / script).read_text(encoding="utf-8"), re.S).group(1)))


def test_ext_list_matches_python():
    assert _exts(INSTALL) == MEDIA_EXTS
    assert _exts(UNINSTALL) == MEDIA_EXTS


def test_default_exe_path_is_the_new_exe():
    assert r"dist\7enaishPlayer\7enaishPlayer.exe" in (SCRIPTS / INSTALL).read_text(encoding="utf-8")


def test_missing_exe_is_a_clear_error(tmp_path):
    r = ps(["-ExePath", str(tmp_path / "nope.exe"), "-DryRun"], INSTALL)
    assert r.returncode != 0 and "not found" in (r.stdout + r.stderr)


def test_dry_run_changes_nothing(sandbox, fake_exe):
    root, sm = sandbox
    for script, extra in ((INSTALL, ["-ExePath", str(fake_exe)]), (UNINSTALL, [])):
        r = ps(["-DryRun", "-RegistryRoot", root, "-StartMenuDir", str(sm), *extra], script)
        assert r.returncode == 0, r.stderr
        assert "[DryRun]" in r.stdout
    assert not sm.exists()
    assert ps([], command=f"Test-Path -LiteralPath '{root}'").stdout.strip() == "False"


def test_install_uninstall_cycle(sandbox, fake_exe):
    root, sm = sandbox
    args = ["-RegistryRoot", root, "-StartMenuDir", str(sm)]
    for _ in range(2):  # second run proves idempotence
        r = ps([*args, "-ExePath", str(fake_exe)], INSTALL)
        assert r.returncode == 0, r.stdout + r.stderr
    assert "set (7enaish.player)" in r.stdout          # AppUserModelID unchanged on purpose
    probe = rf"""
$r='{root}'; $n=$r.TrimEnd('\')
$sh=New-Object -ComObject WScript.Shell; $l=$sh.CreateShortcut('{sm}\7enaish Player.lnk')
[pscustomobject]@{{
 target=$l.TargetPath; icon=$l.IconLocation; desc=$l.Description
 cmd=(Get-ItemProperty "$n\Software\Classes\7enaishPlayer.Media\shell\open\command").'(default)'
 owp=(Get-ItemProperty "$n\Software\Classes\.mkv\OpenWithProgids").PSObject.Properties.Name -contains '7enaishPlayer.Media'
 reg=(Get-ItemProperty "$n\Software\RegisteredApplications").'7enaishPlayer'
 dir=(Get-ItemProperty "$n\Software\Classes\Directory\shell\7enaishPlayer").'(default)'
 dircmd=(Get-ItemProperty "$n\Software\Classes\Directory\shell\7enaishPlayer\command").'(default)'
 friendly=(Get-ItemProperty "$n\Software\Classes\Applications\7enaishPlayer.exe").FriendlyAppName
 supported=(Get-Item "$n\Software\Classes\Applications\7enaishPlayer.exe\SupportedTypes").ValueCount
 fa=(Get-Item "$n\Software\7enaishPlayer\Capabilities\FileAssociations").ValueCount
 capname=(Get-ItemProperty "$n\Software\7enaishPlayer\Capabilities").ApplicationName
}} | ConvertTo-Json
"""
    d = json.loads(ps([], command=probe).stdout)
    assert d["target"] == str(fake_exe) and d["icon"].endswith("7enaish.ico,0") and d["desc"] == "Media player by Henaish"
    assert d["cmd"] == f'"{fake_exe}" "%1"' and d["dircmd"] == d["cmd"]
    assert d["owp"] and d["reg"] == r"Software\7enaishPlayer\Capabilities" and d["dir"] == "Open with 7enaish Player"
    assert d["friendly"] == d["capname"] == "7enaish Player" and d["supported"] == d["fa"] == len(MEDIA_EXTS)

    r = ps(args, UNINSTALL)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (sm / "7enaish Player.lnk").exists()
    left = ps([], command=f"if (Test-Path -LiteralPath '{root}') {{ (Get-ChildItem -LiteralPath '{root}' -Recurse | Measure-Object).Count }} else {{ 0 }}")
    assert left.stdout.strip() == "0"


# ---- legacy "7enaish" registrations ----
LEGACY_SEED = r"""
$n='{root}'.TrimEnd('\')
$mk = {{ param($k) if (-not (Test-Path -LiteralPath "$n\$k")) {{ New-Item -Path "$n\$k" -Force | Out-Null }} }}
& $mk 'Software\Classes\Applications\7enaish.exe\shell\open\command'
& $mk 'Software\Classes\7enaish.Media\shell\open\command'
& $mk 'Software\7enaish\Capabilities\FileAssociations'
& $mk 'Software\RegisteredApplications'
Set-ItemProperty -LiteralPath "$n\Software\RegisteredApplications" -Name '7enaish' -Value 'Software\7enaish\Capabilities'
foreach ($e in 'mkv','mp4') {{ & $mk "Software\Classes\.$e\OpenWithProgids"
  New-ItemProperty -LiteralPath "$n\Software\Classes\.$e\OpenWithProgids" -Name '7enaish.Media' -Value '' -PropertyType String -Force | Out-Null }}
& $mk 'Software\Classes\Directory\shell\7enaish\command'
New-Item -ItemType Directory -Force '{sm}' | Out-Null
New-Item -ItemType File -Force '{sm}\7enaish.lnk' | Out-Null
"""

LEGACY_PROBE = r"""
$n='{root}'.TrimEnd('\'); $c = "$n\Software\Classes"
$owp = {{ param($id) (@('mkv','mp4') | ForEach-Object {{ (Get-ItemProperty "$c\.$_\OpenWithProgids").PSObject.Properties.Name -contains $id }}) }}
[pscustomobject]@{{
 oldApp=(Test-Path -LiteralPath "$c\Applications\7enaish.exe"); oldProg=(Test-Path -LiteralPath "$c\7enaish.Media")
 oldCap=(Test-Path -LiteralPath "$n\Software\7enaish"); oldDir=(Test-Path -LiteralPath "$c\Directory\shell\7enaish")
 oldOwp=((& $owp '7enaish.Media') -contains $true)
 newApp=(Test-Path -LiteralPath "$c\Applications\7enaishPlayer.exe"); newProg=(Test-Path -LiteralPath "$c\7enaishPlayer.Media")
 newDir=(Test-Path -LiteralPath "$c\Directory\shell\7enaishPlayer")
 newOwp=((& $owp '7enaishPlayer.Media') -notcontains $false)
 regNames=((Get-ItemProperty "$n\Software\RegisteredApplications").PSObject.Properties.Name | Where-Object {{ $_ -like '7enaish*' }}) -join ','
 lnks=((Get-ChildItem '{sm}' -Filter *.lnk).Name -join ',')
}} | ConvertTo-Json
"""


def test_install_removes_legacy_entries_and_is_idempotent(sandbox, fake_exe):
    root, sm = sandbox
    seed = ps([], command=LEGACY_SEED.format(root=root, sm=sm))
    assert seed.returncode == 0, seed.stderr
    args = ["-RegistryRoot", root, "-StartMenuDir", str(sm), "-ExePath", str(fake_exe)]
    for _ in range(2):
        r = ps(args, INSTALL)
        assert r.returncode == 0, r.stdout + r.stderr
        d = json.loads(ps([], command=LEGACY_PROBE.format(root=root, sm=sm)).stdout)
        assert not any(d[k] for k in ("oldApp", "oldProg", "oldCap", "oldDir", "oldOwp")), d
        assert d["newApp"] and d["newProg"] and d["newDir"] and d["newOwp"], d
        assert d["regNames"] == "7enaishPlayer" and d["lnks"] == "7enaish Player.lnk", d


def test_uninstall_cleans_legacy_entries_too(sandbox):
    root, sm = sandbox
    assert ps([], command=LEGACY_SEED.format(root=root, sm=sm)).returncode == 0
    r = ps(["-RegistryRoot", root, "-StartMenuDir", str(sm)], UNINSTALL)
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (sm / "7enaish.lnk").exists()
    left = ps([], command=f"if (Test-Path -LiteralPath '{root}') {{ (Get-ChildItem -LiteralPath '{root}' -Recurse | Measure-Object).Count }} else {{ 0 }}")
    assert left.stdout.strip() == "0"
