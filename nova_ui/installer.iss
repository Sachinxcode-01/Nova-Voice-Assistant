; ============================================================================
;  installer.iss  —  Inno Setup script -> NovaAssistant-Setup.exe
; ----------------------------------------------------------------------------
;  Build order:
;     1) run  build.bat   (produces  dist\NovaAssistant\NovaAssistant.exe)
;     2) open THIS file in Inno Setup (https://jrsoftware.org/isdl.php)
;        and click Build,  OR from a terminal:
;          "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" nova_ui\installer.iss
;  Output:  output\NovaAssistant-Setup.exe
;
;  The installed app writes its Chrome profile + logs to
;  %LOCALAPPDATA%\NovaAssistant, never into Program Files, so a standard
;  Program Files install works without runtime write issues.
; ============================================================================

#define MyAppName      "Nova Assistant"
#define MyAppVersion   "5.0"
#define MyAppPublisher "Nova"
#define MyAppExeName   "NovaAssistant.exe"

[Setup]
; A unique AppId keeps upgrades/uninstalls consistent. Keep this GUID stable.
AppId={{7F3A9C21-5E4D-4B8A-9C2F-A1B2C3D4E5F6}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\NovaAssistant
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\output
OutputBaseFilename=NovaAssistant-Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=admin
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
; Installer/uninstaller icon (the exe itself already carries this icon via nova.spec).
SetupIconFile=..\assets\icon_nova.ico

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"
Name: "autostart";  Description: "Start Nova automatically when I sign in"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
; The entire one-folder PyInstaller output.
Source: "..\dist\NovaAssistant\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\{#MyAppName}";              Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Uninstall {#MyAppName}";    Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}";        Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Optional auto-start at login (per-user Run key).
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: string; ValueName: "NovaAssistant"; \
    ValueData: """{app}\{#MyAppExeName}"""; \
    Tasks: autostart; Flags: uninsdeletevalue

[Run]
; Offer to launch immediately after install finishes.
Filename: "{app}\{#MyAppExeName}"; Description: "Launch Nova now"; \
    Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Remove per-user data (chrome profile + logs) on uninstall.
Type: filesandordirs; Name: "{localappdata}\NovaAssistant"
