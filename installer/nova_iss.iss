; Inno Setup Script for Nova Voice Assistant
; Generates: ..\output\NovaVoiceAssistant-Setup.exe

[Setup]
AppName=Nova Voice Assistant
AppVersion=2.1
AppPublisher=Sachinxcode
AppPublisherURL=https://github.com/Sachinxcode-01/Nova-Voice-Assistant
DefaultDirName={autopf}\Nova Voice Assistant
DefaultGroupName=Nova Voice Assistant
UninstallDisplayIcon={app}\NovaVoiceAssistant.exe
Compression=lzma
SolidCompression=yes
OutputDir=..\output
OutputBaseFilename=NovaVoiceAssistant-Setup
DisableProgramGroupPage=yes

; Optional Authenticode signing (pass /DNOVA_USE_SIGNTOOL=1 /Snovasign="..." to ISCC.exe)
#ifdef NOVA_USE_SIGNTOOL
SignTool=novasign
SignedUninstaller=yes
#endif

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"

[Files]
Source: "..\dist\NovaVoiceAssistant\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\Nova Voice Assistant"; Filename: "{app}\NovaVoiceAssistant.exe"
Name: "{autodesktop}\Nova Voice Assistant"; Filename: "{app}\NovaVoiceAssistant.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NovaVoiceAssistant.exe"; Description: "Launch Nova Voice Assistant"; Flags: nowait postinstall skipifsilent
