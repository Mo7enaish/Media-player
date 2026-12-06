<#
.SYNOPSIS
  Removes exactly what install_7enaishPlayer.ps1 created, plus any legacy "7enaish" registrations. Leaves %APPDATA%\7enaish (user data) unless -RemoveUserData.
#>
[CmdletBinding(SupportsShouldProcess, ConfirmImpact = 'High')]
param(
    [switch]$DryRun,
    [switch]$RemoveUserData,
    [Parameter(DontShow)][string]$RegistryRoot = 'HKCU:\',
    [Parameter(DontShow)][string]$StartMenuDir
)
$ErrorActionPreference = 'Stop'
$Exts = @('mkv','mp4','m4v','avi','mov','webm','wmv','flv','ts','m2ts','mpg','mpeg','ogv','3gp',
          'mp3','flac','m4a','aac','ogg','opus','wav','wma','mka','ac3','dts','alac','ape')
$ProgId = '7enaishPlayer.Media'
$IsRealRoot = ($RegistryRoot -eq 'HKCU:\')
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
function IsEmptyKey([string]$p) {
    if (-not (Test-Path -LiteralPath $p)) { return $false }
    $k = Get-Item -LiteralPath $p
    return ($k.SubKeyCount -eq 0 -and $k.ValueCount -eq 0)
}
function RemoveKey([string]$rel) {
    $p = RegPath $rel
    if (Test-Path -LiteralPath $p) { Say "remove key $p"; if (-not $DryRun) { Remove-Item -LiteralPath $p -Recurse -Force } }
}
function PruneIfEmpty([string]$rel) {
    $p = RegPath $rel
    if ($DryRun) { return }
    if (IsEmptyKey $p) { Remove-Item -LiteralPath $p -Force; Write-Verbose "pruned empty key $p" }
}

Write-Host "7enaish Player uninstall (per-user)$(if ($DryRun) {' [DRY RUN - nothing is changed]'})"

if (Test-Path -LiteralPath $LnkPath) { Say "remove file $LnkPath"; if (-not $DryRun) { Remove-Item -LiteralPath $LnkPath -Force } }

RemoveLegacy
RemoveKey 'Software\Classes\Applications\7enaishPlayer.exe'
RemoveKey "Software\Classes\$ProgId"
RemoveKey 'Software\7enaishPlayer'
RemoveKey 'Software\Classes\Directory\shell\7enaishPlayer'

$ra = RegPath 'Software\RegisteredApplications'
if ((Test-Path -LiteralPath $ra) -and ($null -ne (Get-ItemProperty -LiteralPath $ra -Name '7enaishPlayer' -ErrorAction SilentlyContinue))) {
    Say "remove value $ra\7enaishPlayer"
    if (-not $DryRun) { Remove-ItemProperty -LiteralPath $ra -Name '7enaishPlayer' }
}
foreach ($e in $Exts) {
    $p = RegPath "Software\Classes\.$e\OpenWithProgids"
    if ((Test-Path -LiteralPath $p) -and ($null -ne (Get-ItemProperty -LiteralPath $p -Name $ProgId -ErrorAction SilentlyContinue))) {
        Say "remove value $p\$ProgId"
        if (-not $DryRun) { Remove-ItemProperty -LiteralPath $p -Name $ProgId }
    }
    PruneIfEmpty "Software\Classes\.$e\OpenWithProgids"
    PruneIfEmpty "Software\Classes\.$e"
}
if (-not $IsRealRoot) {   # parents we may have created inside a throwaway root
    foreach ($r in 'Software\RegisteredApplications','Software\Classes\Directory\shell','Software\Classes\Directory',
                   'Software\Classes\Applications','Software\Classes','Software') { PruneIfEmpty $r }
}

if ($RemoveUserData) {
    $ud = Join-Path $env:APPDATA '7enaish'
    if ($DryRun) { Write-Host "[DryRun] would remove user data $ud (asks for confirmation)" }
    elseif (Test-Path -LiteralPath $ud) {
        if ($PSCmdlet.ShouldProcess($ud, 'Delete 7enaish Player user data (resume positions, settings)')) { Remove-Item -LiteralPath $ud -Recurse -Force }
    }
} else { Write-Verbose 'User data in %APPDATA%\7enaish kept (use -RemoveUserData to delete).' }

if ($DryRun) { Say 'SHChangeNotify(SHCNE_ASSOCCHANGED) (skipped here: dry run)' }
elseif ($IsRealRoot) {
    Add-Type -TypeDefinition 'using System; using System.Runtime.InteropServices; public static class ShellNotifyU { [DllImport("shell32.dll")] public static extern void SHChangeNotify(int e, uint f, IntPtr a, IntPtr b); }' -ErrorAction SilentlyContinue
    [ShellNotifyU]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
    try { & "$env:windir\System32\ie4uinit.exe" -show } catch { Write-Verbose "ie4uinit failed: $_" }
}
Write-Host 'Done. Only the entries created by install_7enaishPlayer.ps1 (and the legacy 7enaish ones) were removed; user data is untouched unless -RemoveUserData was given.'
