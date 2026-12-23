param(
    [Parameter(Mandatory = $true)][string]$SetupExe,
    [Parameter(Mandatory = $true)][string]$AppExe,
    [Parameter(Mandatory = $true)][string]$OutDir
)

$ErrorActionPreference = 'Stop'
$h = (Get-FileHash -Path $SetupExe -Algorithm SHA256).Hash
$sz = (Get-Item -Path $SetupExe).Length
$exeH = (Get-FileHash -Path $AppExe -Algorithm SHA256).Hash
$exeSz = (Get-Item -Path $AppExe).Length
$builtAt = (Get-Item -Path $SetupExe).LastWriteTime.ToString('yyyy-MM-dd HH:mm:ss zzz')

"$h  NovaVoiceAssistant-Setup.exe`r`nBytes: $sz" |
    Set-Content -Path (Join-Path $OutDir 'NovaVoiceAssistant-Setup.sha256.txt') -Encoding UTF8

@"
NovaVoiceAssistant Windows Installer Release Manifest
================================================
Installer         : NovaVoiceAssistant-Setup.exe
Installer SHA-256 : $h
Installer Size    : $sz bytes
Application EXE   : NovaVoiceAssistant.exe
App EXE SHA-256   : $exeH
App EXE Size      : $exeSz bytes
Built At          : $builtAt
Runtime Mode      : Chrome/Browser UI + Live Terminal Logs (Chats, Tools, Stats, Errors)
Voice             : Locked to single LiveKit Gemini voice (Leda)
Requirements      : Windows 10/11 x64, GOOGLE_API_KEY + LIVEKIT_TOKEN_ENDPOINT (or user LiveKit keys)
"@ | Set-Content -Path (Join-Path $OutDir 'NovaVoiceAssistant-Setup.txt') -Encoding UTF8
