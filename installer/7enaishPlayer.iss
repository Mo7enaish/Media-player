; 7enaish Player installer (Inno Setup 6), per-user, no admin.
;
; Build:
;   1. .venv\Scripts\pyinstaller hplayer.spec --noconfirm        -> dist\7enaishPlayer\7enaishPlayer.exe
;   2. .venv\Scripts\python scripts\make_iss_extensions.py        -> installer\generated.iss (version + file types)
;   3. ISCC.exe installer\7enaishPlayer.iss                       -> dist\installer\7enaishPlayer-Setup.exe
; The version can be overridden:  ISCC.exe /DAppVersion=1.2.3 installer\7enaishPlayer.iss
;
; File associations are registered as "Open with" candidates only (like scripts\install_7enaishPlayer.ps1); the
; installer never takes over a default (Windows protects UserChoice). The user data folder %APPDATA%\7enaish is
; deliberately NOT touched by the uninstaller (resume positions and settings survive a reinstall).

#include "generated.iss"

#define AppName "7enaish Player"
#define AppPublisher "Henaish"
#define AppExe "7enaishPlayer.exe"

[Setup]
; Fixed GUID: identifies this app for upgrades / uninstall. Never change it.
AppId={{6F0E7C1A-3B52-4D8E-9A41-7E4A15D0C7B9}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
VersionInfoVersion={#AppVersion}.0
VersionInfoCompany={#AppPublisher}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} Setup
AppCopyright=(c) {#AppPublisher}
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\dist\installer
OutputBaseFilename=7enaishPlayer-Setup
SetupIconFile=..\hplayer\assets\icons\app\7enaish.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
ChangesAssociations=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\7enaishPlayer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; AppUserModelID stays "7enaish.player" (main.py) so the taskbar grouping and existing pins keep working.
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "7enaish.player"; Comment: "Media player by {#AppPublisher}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; AppUserModelID: "7enaish.player"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[InstallDelete]
; Legacy "7enaish" Start Menu shortcut (before the rename)
Type: files; Name: "{userprograms}\7enaish.lnk"

; [Registry] (file types, Capabilities, ProgID, folder entry) comes from generated.iss. The legacy "7enaish"
; registrations are removed in the [Code] section below, on install and on uninstall.

[Code]
const
  LegacyProgId = '7enaish.Media';

{ Removes everything the pre-rename "7enaish" build registered, so "Open with" never lists two entries.
  Used on install (before the new registrations are written) and on uninstall. }
procedure RemoveLegacyRegistrations;
var
  Rest, Ext: String;
  P: Integer;
begin
  RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\Applications\7enaish.exe');
  RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\' + LegacyProgId);
  RegDeleteKeyIncludingSubkeys(HKCU, 'Software\7enaish');
  RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\Directory\shell\7enaish');
  RegDeleteValue(HKCU, 'Software\RegisteredApplications', '7enaish');
  Rest := '{#ExtList}';
  while Rest <> '' do
  begin
    P := Pos(',', Rest);
    if P = 0 then
    begin
      Ext := Rest;
      Rest := '';
    end else
    begin
      Ext := Copy(Rest, 1, P - 1);
      Rest := Copy(Rest, P + 1, Length(Rest));
    end;
    RegDeleteValue(HKCU, 'Software\Classes\.' + Ext + '\OpenWithProgids', LegacyProgId);
  end;
  DeleteFile(ExpandConstant('{userprograms}\7enaish.lnk'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then
    RemoveLegacyRegistrations;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RemoveLegacyRegistrations;
  { %APPDATA%\7enaish (resume positions, settings) is kept on purpose. }
end;
