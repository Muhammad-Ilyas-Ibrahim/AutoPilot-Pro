; Inno Setup script for the Windows installer.
;
; Built by tools/build.py after PyInstaller, which passes:
;   /DAppVersion=1.2.0  /DAppVersionNum=1.2.0.0  /DSourceDir=<dist\AutoPilotPro>
;   /DOutputDir=<dist>  /DIconFile=<build\app.ico>
;
; Installs per user by default (no admin prompt) into %LOCALAPPDATA%\Programs\AutoPilot Pro;
; the wizard offers "install for all users" too. User data in %APPDATA%\AutoPilotPro is kept
; on uninstall so workflows survive reinstalls and upgrades.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppVersionNum
  #define AppVersionNum "0.0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\AutoPilotPro"
#endif
#ifndef OutputDir
  #define OutputDir "..\dist"
#endif
#ifndef IconFile
  #define IconFile "..\build\app.ico"
#endif

#define AppName "AutoPilot Pro"
#define AppExe "AutoPilotPro.exe"

[Setup]
; Never change AppId: it is how upgrades find the existing installation.
AppId={{6F1C2B9E-4A7D-4E3B-9C51-8D2F7A0B3E64}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
VersionInfoVersion={#AppVersionNum}
VersionInfoProductName={#AppName}
VersionInfoDescription={#AppName} Setup
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=AutoPilotPro-{#AppVersion}-win64-setup
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardStyle=modern
Compression=lzma2/ultra64
SolidCompression=yes
; Closes a running AutoPilot Pro before files are replaced (upgrade / uninstall).
CloseApplications=force
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Remove files of the previous version so stale libraries never linger after an upgrade.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  { The app registers itself to start at login (Settings / startup schedules). }
  if CurUninstallStep = usPostUninstall then
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Run', 'AutoPilotPro');
end;
