; Inno Setup Script for Nova Voice Assistant
; Generates: NovaVoiceAssistant-Setup.exe

[Setup]
; Basic info
AppName=Nova Voice Assistant
AppVersion=2.1
; AppPublisher=Sachinxcode
; AppPublisherURL=https://github.com/Sachinxcode-01/Nova-Voice-Assistant
; DefaultAppDirectory={reg:HKLM\Software\Microsoft\Windows\CurrentVersion\Uninstall\DisplayName}
Uninstallable=yes
; Allow to uninstall from Control Panel

; Visual settings
Icon=Extracted\dist\NovaVoiceAssistant.exe
; DefaultIcon=Extracted\dist\NovaVoiceAssistant.exe
Compression=lzma
SolidCompression=yes

; Windows edition options
SetupIconFile=Extracted\dist\NovaVoiceAssistant.exe
; Support PIN disabled

; Languages
LanguagesInstallable=english
LangString=enWelcome "Nova Voice Assistant - Installation Wizard"
LangString=enFinished "Installation Completed"

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
Name: "english"
LangString: enWelcome "Nova Voice Assistant Installation Wizard"
LangString: enFinished "Installation Completed"

[Tasks]
Name: "desktopicon"; Description: "{cml enCreateDesktopIcon}"; Flags: checked

[Files]
; Source files - copy from dist folder
Source: "Extracted\dist\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs
; Source: "Extracted\requirements.txt"; DestDir: "{app}"; Flags: ignore

; Create Start Menu folder
Source: "Extracted\dist\NovaVoiceAssistant.exe"; DestDir: "{app}"; Flags: ignore

; Desktop shortcut (optional)
Source: "Extracted\dist\NovaVoiceAssistant.exe"; DestDir: "{user desktop}"; Flags: shortcut

; Add a shortcut in Start Menu
Source: "Extracted\dist\NovaVoiceAssistant.exe"; DestDir: "{common program menu}\Nova Voice Assistant"; Flags: shortcut

[Registry]
; Add uninstall entry
Root: "HKLM"; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\Nova Voice Assistant"; ValueType: string; ValueName: "DisplayIcon"; Data: "{app}\NovaVoiceAssistant.exe"
ValueName: "DisplayName"; Data: "Nova Voice Assistant"
ValueName: "DisplayVersion"; Data: "2.1"
ValueName: "UninstallString"; Data: '"{uninstallexe}" / uninstall'

[Run]
; Run application after installation
Filename: "{app}\NovaVoiceAssistant.exe"; Description: "{cml enFinished}"; Flags: nowait skipifsignificant

[Tasks]
Name: "desktopicon"; Description: "{cml enCreateDesktopIcon}"; Flags: checked

; --- Custom messages ---
[Code]
function CurStepChanged(CurStep: integer): integer;
begin
  case CurStep of
    ssSetup:
      begin
        { Nothing }
    ssFinished:
      begin
        { Nothing }
      end;
  end;
  Result := 0;
end;

end.