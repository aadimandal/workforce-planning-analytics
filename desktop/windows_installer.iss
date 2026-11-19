; Inno Setup script - invoked by build_windows.ps1 with /DAppVersion /DSourceDir /DOutputDir.
#define AppName "Sogility Staffing Planner"
#ifndef AppVersion
  #define AppVersion "23.0.0"
#endif

[Setup]
AppId={{8F4E2B57-3C1A-4D7E-9B62-5A0C1E7D9F31}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Sogility
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=Sogility-Staffing-Planner-{#AppVersion}-Setup
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

; Saved plans live in %LOCALAPPDATA%\Sogility Staffing Planner and are kept on uninstall.
