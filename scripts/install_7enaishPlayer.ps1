<#
.SYNOPSIS
  Per-user install of 7enaish Player (by Henaish): Start Menu shortcut (Windows Search), Open with, Default apps entry, folder context entry.
.DESCRIPTION
  No admin needed. Writes only to HKCU and the current user's Start Menu. Idempotent: re-run after every rebuild.
  FIRST removes the old "7enaish" registrations (Start Menu 7enaish.lnk, Applications\7enaish.exe, ProgID 7enaish.Media,
  Capabilities / RegisteredApplications "7enaish", Directory\shell\7enaish) so "Open with" never lists two entries.
  Does NOT write UserChoice or take over default associations (Windows protects those); pick 7enaish Player as default
  yourself in Settings > Apps > Default apps.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\install_7enaishPlayer.ps1 -DryRun
#>
[CmdletBinding()]
param(
    [string]$ExePath,
    [switch]$DryRun,
    [Parameter(DontShow)][string]$RegistryRoot = 'HKCU:\',
    [Parameter(DontShow)][string]$StartMenuDir
)
$ErrorActionPreference = 'Stop'

# Keep in sync with hplayer\core\media_ext.py (tests/test_install_scripts.py checks this).
$Exts = @('mkv','mp4','m4v','avi','mov','webm','wmv','flv','ts','m2ts','mpg','mpeg','ogv','3gp',
          'mp3','flac','m4a','aac','ogg','opus','wav','wma','mka','ac3','dts','alac','ape')
$ProgId = '7enaishPlayer.Media'
$Aumid  = '7enaish.player'
$IsRealRoot = ($RegistryRoot -eq 'HKCU:\')

if (-not $ExePath) { $ExePath = Join-Path $PSScriptRoot '..\dist\7enaishPlayer\7enaishPlayer.exe' }
if (-not (Test-Path -LiteralPath $ExePath -PathType Leaf)) {
    throw "7enaishPlayer.exe not found at '$ExePath'. Build it first (pyinstaller hplayer.spec --noconfirm) or pass -ExePath."
}
$Exe = (Resolve-Path -LiteralPath $ExePath).Path
$Ico = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\hplayer\assets\icons\app\7enaish.ico'))
if (-not (Test-Path -LiteralPath $Ico)) { Write-Warning "Icon not found: $Ico (shortcut will use the exe icon)"; $Ico = $Exe }
if (-not $StartMenuDir) { $StartMenuDir = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs' }
$LnkPath = Join-Path $StartMenuDir '7enaish Player.lnk'

function RegPath([string]$rel) { $RegistryRoot.TrimEnd('\') + '\' + $rel }
function Say([string]$m) { if ($DryRun) { Write-Host "[DryRun] $m" } else { Write-Verbose $m } }
# ---- legacy "7enaish" registrations (before the rename to 7enaish Player) ----
$LegacyProgId = '7enaish.Media'
function RemoveLegacy {
    $lnk = Join-Path $StartMenuDir '7enaish.lnk'
    if (Test-Path -LiteralPath $lnk) { Say "remove legacy shortcut $lnk"; if (-not $DryRun) { Remove-Item -LiteralPath $lnk -Force } }
    foreach ($k in 'Software\Classes\Applications\7enaish.exe', "Software\Classes\$LegacyProgId", 'Software\7enaish',
                   'Software\Classes\Directory\shell\7enaish') {
        $p = RegPath $k
        if (Test-Path -LiteralPath $p) { Say "remove legacy key $p"; if (-not $DryRun) { Remove-Item -LiteralPath $p -Recurse -Force } }
    }
    $ra = RegPath 'Software\RegisteredApplications'
    if ((Test-Path -LiteralPath $ra) -and ($null -ne (Get-ItemProperty -LiteralPath $ra -Name '7enaish' -ErrorAction SilentlyContinue))) {
        Say "remove legacy value $ra\7enaish"
        if (-not $DryRun) { Remove-ItemProperty -LiteralPath $ra -Name '7enaish' }
    }
    foreach ($e in $Exts) {
        $p = RegPath "Software\Classes\.$e\OpenWithProgids"
        if ((Test-Path -LiteralPath $p) -and ($null -ne (Get-ItemProperty -LiteralPath $p -Name $LegacyProgId -ErrorAction SilentlyContinue))) {
            Say "remove legacy value $p\$LegacyProgId"
            if (-not $DryRun) { Remove-ItemProperty -LiteralPath $p -Name $LegacyProgId }
        }
    }
}
function SetKey([string]$rel, [hashtable]$values) {
    $p = RegPath $rel
    Say "key  $p"
    foreach ($k in $values.Keys) { Say "  set '$k' = '$($values[$k])'" }
    if ($DryRun) { return }
    if (-not (Test-Path -LiteralPath $p)) { New-Item -Path $p -Force | Out-Null }
    foreach ($k in $values.Keys) {
        $n = if ($k -eq '') { '(default)' } else { $k }
        Set-ItemProperty -LiteralPath $p -Name $n -Value $values[$k] -Type String
    }
}

# ---- AppUserModel.ID on the .lnk through IPropertyStore ----
$propCode = @'
using System;
using System.Runtime.InteropServices;
public static class ShortcutProps {
    [StructLayout(LayoutKind.Sequential, Pack = 4)] struct PROPERTYKEY { public Guid fmtid; public uint pid; }
    [StructLayout(LayoutKind.Sequential)] struct PROPVARIANT { public ushort vt, r1, r2, r3; public IntPtr p; public IntPtr p2; }
    [ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IPropertyStore {
        uint GetCount(out uint c);
        uint GetAt(uint i, out PROPERTYKEY k);
        uint GetValue(ref PROPERTYKEY k, out PROPVARIANT v);
        uint SetValue(ref PROPERTYKEY k, ref PROPVARIANT v);
        uint Commit();
    }
    [DllImport("shell32.dll", CharSet = CharSet.Unicode)]
    static extern int SHGetPropertyStoreFromParsingName(string path, IntPtr bc, int flags, ref Guid riid, out IPropertyStore ps);
    [DllImport("ole32.dll")] static extern int PropVariantClear(ref PROPVARIANT v);
    static PROPERTYKEY Key() { PROPERTYKEY k; k.fmtid = new Guid("9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"); k.pid = 5; return k; }
    static IPropertyStore Open(string path) {
        Guid iid = new Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"); IPropertyStore ps;
        int hr = SHGetPropertyStoreFromParsingName(path, IntPtr.Zero, 2 /*GPS_READWRITE*/, ref iid, out ps);
        if (hr != 0) Marshal.ThrowExceptionForHR(hr);
        return ps;
    }
    public static void SetAumid(string lnk, string id) {
        IPropertyStore ps = Open(lnk); PROPERTYKEY k = Key(); PROPVARIANT v = new PROPVARIANT();
        v.vt = 31; /*VT_LPWSTR*/ v.p = Marshal.StringToCoTaskMemUni(id);
        try { uint hr = ps.SetValue(ref k, ref v); if (hr != 0) Marshal.ThrowExceptionForHR((int)hr);
              hr = ps.Commit(); if (hr != 0) Marshal.ThrowExceptionForHR((int)hr); }
        finally { PropVariantClear(ref v); Marshal.ReleaseComObject(ps); }
    }
    public static string GetAumid(string lnk) {
        IPropertyStore ps = Open(lnk); PROPERTYKEY k = Key(); PROPVARIANT v;
        try { ps.GetValue(ref k, out v); string s = v.vt == 31 ? Marshal.PtrToStringUni(v.p) : null; PropVariantClear(ref v); return s; }
        finally { Marshal.ReleaseComObject(ps); }
    }
}
'@
$notifyCode = @'
using System; using System.Runtime.InteropServices;
public static class ShellNotify { [DllImport("shell32.dll")] public static extern void SHChangeNotify(int e, uint f, IntPtr a, IntPtr b); }
'@

Write-Host "7enaish Player install (per-user)$(if ($DryRun) {' [DRY RUN - nothing is changed]'})"
Write-Host "  exe : $Exe"
Write-Host "  icon: $Ico"
Write-Host "  root: $RegistryRoot   start menu: $StartMenuDir"
$exeQ = '"' + $Exe + '"'
$aumidResult = if ($DryRun) { 'would be set' } else { 'not attempted' }

# 0. Old 7enaish registrations first (no duplicate Open with entries)
RemoveLegacy

# 1. Start Menu shortcut
Say "shortcut $LnkPath -> $Exe (icon $Ico, desc 'Media player by Henaish', AppUserModelID $Aumid)"
if (-not $DryRun) {
    if (-not (Test-Path -LiteralPath $StartMenuDir)) { New-Item -ItemType Directory -Path $StartMenuDir -Force | Out-Null }
    $sh = New-Object -ComObject WScript.Shell
    $lnk = $sh.CreateShortcut($LnkPath)
    $lnk.TargetPath = $Exe
    $lnk.WorkingDirectory = Split-Path -Parent $Exe
    $lnk.IconLocation = "$Ico,0"
    $lnk.Description = 'Media player by Henaish'
    $lnk.Save()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($sh)
    try {
        if (-not ('ShortcutProps' -as [type])) { Add-Type -TypeDefinition $propCode }
        [ShortcutProps]::SetAumid($LnkPath, $Aumid)
        $got = [ShortcutProps]::GetAumid($LnkPath)
        $aumidResult = if ($got -eq $Aumid) { "set ($Aumid)" } else { "FAILED read-back ('$got')" }
    } catch { $aumidResult = "FAILED: $($_.Exception.Message)"; Write-Warning "AppUserModel.ID not set: $($_.Exception.Message)" }
} else { Say "set System.AppUserModel.ID via IPropertyStore" }

# 2. App registration (Applications\7enaishPlayer.exe)
$app = 'Software\Classes\Applications\7enaishPlayer.exe'
SetKey $app @{ 'FriendlyAppName' = '7enaish Player' }
SetKey "$app\shell\open\command" @{ '' = "$exeQ `"%1`"" }
SetKey "$app\DefaultIcon" @{ '' = "$Exe,0" }
SetKey "$app\SupportedTypes" @{}
foreach ($e in $Exts) { SetKey "$app\SupportedTypes" @{ ".$e" = '' } }

# 3. Capabilities + RegisteredApplications (Settings > Default apps)
$cap = 'Software\7enaishPlayer\Capabilities'
SetKey $cap @{ 'ApplicationName' = '7enaish Player'; 'ApplicationDescription' = 'Media player by Henaish'; 'ApplicationIcon' = "$Exe,0" }
$fa = @{}; foreach ($e in $Exts) { $fa[".$e"] = $ProgId }
SetKey "$cap\FileAssociations" $fa
SetKey 'Software\RegisteredApplications' @{ '7enaishPlayer' = 'Software\7enaishPlayer\Capabilities' }

# 4. ProgID + Open with lists
$pid_ = "Software\Classes\$ProgId"
SetKey $pid_ @{ '' = '7enaish Player media file' }
SetKey "$pid_\DefaultIcon" @{ '' = "$Exe,0" }
SetKey "$pid_\shell\open\command" @{ '' = "$exeQ `"%1`"" }
foreach ($e in $Exts) {
    $p = RegPath "Software\Classes\.$e\OpenWithProgids"
    Say "key  $p  (empty value '$ProgId')"
    if (-not $DryRun) {
        if (-not (Test-Path -LiteralPath $p)) { New-Item -Path $p -Force | Out-Null }
        New-ItemProperty -LiteralPath $p -Name $ProgId -Value '' -PropertyType String -Force | Out-Null
    }
}

# 5. Folder context entry
$dir = 'Software\Classes\Directory\shell\7enaishPlayer'
SetKey $dir @{ '' = 'Open with 7enaish Player'; 'Icon' = "$Exe,0" }
SetKey "$dir\command" @{ '' = "$exeQ `"%1`"" }

# 6. Refresh
if ($DryRun) {
    Say 'SHChangeNotify(SHCNE_ASSOCCHANGED) and ie4uinit.exe -show (skipped here: dry run)'
} elseif (-not $IsRealRoot) {
    Write-Verbose 'Test registry root: skipping SHChangeNotify / ie4uinit.'
} else {
    if (-not ('ShellNotify' -as [type])) { Add-Type -TypeDefinition $notifyCode }
    [ShellNotify]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)   # SHCNE_ASSOCCHANGED
    try { & "$env:windir\System32\ie4uinit.exe" -show } catch { Write-Verbose "ie4uinit failed: $_" }
}

Write-Host ''
Write-Host 'Summary'
Write-Host "  Start Menu shortcut : $LnkPath"
Write-Host "  AppUserModel.ID     : $aumidResult"
Write-Host "  Registered          : Applications\7enaishPlayer.exe, Capabilities, RegisteredApplications, ProgID $ProgId, $($Exts.Count) extensions (Open with), Directory\shell\7enaishPlayer"
Write-Host '  NOT done on purpose : no UserChoice / default-association takeover (Windows protects it).'
Write-Host '                        Set 7enaish Player as default yourself: Settings > Apps > Default apps > 7enaish Player.'
if (-not $DryRun) {
    Write-Host 'Verify: press the Win key and type 7enaish; right-click a video > Open with; right-click a folder > Open with 7enaish Player.'
    Write-Host 'If an old (floppy) icon is still cached: sign out/in or restart explorer.exe (Stop-Process -Name explorer).'
}
