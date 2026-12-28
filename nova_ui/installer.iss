; ============================================================================
;  installer.iss  —  Professional Windows Installer -> NovaVoiceAssistant-Setup.exe
; ----------------------------------------------------------------------------
;  Build via:
;     nova_ui\build_installer.bat
;  or:
;     "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" nova_ui\installer.iss
;  Output:
;     output\NovaVoiceAssistant-Setup.exe
; ============================================================================

#define MyAppName      "NovaVoiceAssistant"
#define MyAppShortName "NovaVoiceAssistant"
#define MyAppVersion   "2.3"
#define MyAppPublisher "Nova"
#define MyAppURL       "https://github.com/Sachinxcode-01"
#define MyAppExeName   "NovaVoiceAssistant.exe"

[Setup]
; Keep AppId stable across upgrades.
AppId={{7F3A9C21-5E4D-4B8A-9C2F-A1B2C3D4E5F6}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}

; Version metadata stamped onto Setup EXE
VersionInfoVersion=2.3.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoDescription={#MyAppName} Windows Installer

; Modern dual-mode install: per-user (no UAC needed) OR all-users admin dialog
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\NovaVoiceAssistant
DefaultGroupName={#MyAppShortName}
AllowNoIcons=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no

; Safe running-instance detection & upgrades
AppMutex=NovaVoiceAssistantAppMutex
SetupMutex=NovaVoiceAssistantSetupMutex
CloseApplications=yes
CloseApplicationsFilter=*.exe
RestartApplications=yes
MinVersion=10.0

; Output & compression (strong lossless LZMA2 solid compression, fast compile)
OutputDir=..\output
OutputBaseFilename=NovaVoiceAssistant-Setup
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes

; Modern visual presentation & security disclosure
WizardStyle=modern
WizardSizePercent=115
SetupIconFile=..\assets\icon_nova.ico
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
InfoBeforeFile=SECURITY_NOTICE.txt

; Optional Authenticode code signing (prevents SmartScreen "Unknown publisher").
; Enabled automatically by build_installer.bat when NOVA_SIGN_PFX or NOVA_SIGN_THUMBPRINT is set.
; Manual example:
;   ISCC.exe /DNOVA_USE_SIGNTOOL=1 /Snovasign="signtool.exe sign /f cert.pfx /p pass /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 $f" nova_ui\installer.iss
#ifdef NOVA_USE_SIGNTOOL
SignTool=novasign
SignedUninstaller=yes
#endif

ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "autostart";   Description: "Start Nova automatically when I sign in to Windows"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\NovaVoiceAssistant\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\{#MyAppName}";             Filename: "{app}\{#MyAppExeName}"; Comment: "Launch NovaVoiceAssistant"
Name: "{group}\User Data & Security Logs"; Filename: "{localappdata}\NovaVoiceAssistant"; Comment: "Open encrypted vault, logs, and profile folder"
Name: "{group}\Uninstall {#MyAppShortName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppShortName}";  Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; Comment: "Launch NovaVoiceAssistant"

[Registry]
; Optional per-user auto-start at sign-in (no admin elevation required)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: string; ValueName: "NovaVoiceAssistant"; \
    ValueData: """{app}\{#MyAppExeName}"""; \
    Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\{#MyAppExeName}"; Parameters: "--first-run"; Description: "Launch {#MyAppName} setup wizard now"; \
    Flags: nowait postinstall skipifsilent

[Code]
function IsWebView2Installed(): Boolean;
var
  Ver: string;
begin
  Result :=
    RegQueryStringValue(HKLM64, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Ver) or
    RegQueryStringValue(HKLM,   'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Ver) or
    RegQueryStringValue(HKCU,   'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', Ver);
end;

function InitializeSetup(): Boolean;
begin
  Result := True;
  if not IsWebView2Installed() then
  begin
    if MsgBox('NovaVoiceAssistant uses the Microsoft Edge WebView2 Runtime for its native desktop UI, which was not detected on this PC.' + #13#10 +
              'Continue installation anyway? (Install WebView2 from Microsoft if the window does not open.)',
              mbInformation, MB_YESNO or MB_DEFBUTTON1) = IDNO then
    begin
      Result := False;
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: string;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\NovaVoiceAssistant');
    if DirExists(DataDir) then
    begin
      if (not UninstallSilent) and
         (MsgBox('Do you also want to remove your encrypted API key vault, voiceprints, conversation memory, and logs from:' + #13#10 + DataDir + '?',
                 mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES) then
      begin
        DelTree(DataDir, True, True, True);
      end;
    end;
  end;
end;
