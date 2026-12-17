@echo off
REM ==========================================================================
REM  build_installer.bat - Build and hash NovaVoiceAssistant-Setup.exe (Inno Setup 6)
REM ==========================================================================
setlocal EnableDelayedExpansion

set "NOVA_UI=%~dp0"
pushd "%~dp0.."
set "ROOT=%CD%"

if not exist "%ROOT%\dist\NovaVoiceAssistant\NovaVoiceAssistant.exe" (
    echo [INFO] dist\NovaVoiceAssistant\NovaVoiceAssistant.exe not found. Running build.bat first...
    call "%NOVA_UI%build.bat"
    if errorlevel 1 ( popd & exit /b 1 )
)

set "ISCC="
for %%P in (
    "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
    "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
    "%ProgramFiles%\Inno Setup 6\ISCC.exe"
) do (
    if exist %%P set "ISCC=%%~P"
)
if not defined ISCC (
    where ISCC >nul 2>nul && for /f "delims=" %%I in ('where ISCC') do set "ISCC=%%I"
)

if not defined ISCC (
    echo [ERROR] Inno Setup 6 ^(ISCC.exe^) not found. Install from https://jrsoftware.org/isdl.php
    popd & exit /b 1
)

echo Using Inno Setup: %ISCC%
"%ISCC%" "%NOVA_UI%installer.iss"
if errorlevel 1 (
    echo [ERROR] Installer compilation failed.
    popd & exit /b 1
)

set "SETUP_EXE=%ROOT%\output\NovaVoiceAssistant-Setup.exe"
if not exist "%SETUP_EXE%" (
    echo [ERROR] Expected installer not found at %SETUP_EXE%
    popd & exit /b 1
)

REM Optional Authenticode code signing if NOVA_SIGN_PFX is set
if defined NOVA_SIGN_PFX (
    where signtool >nul 2>nul
    if not errorlevel 1 (
        echo Signing installer with Authenticode certificate...
        if defined NOVA_SIGN_PASS (
            signtool sign /f "%NOVA_SIGN_PFX%" /p "%NOVA_SIGN_PASS%" /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 "%SETUP_EXE%"
        ) else (
            signtool sign /f "%NOVA_SIGN_PFX%" /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 "%SETUP_EXE%"
        )
    ) else (
        echo [WARN] NOVA_SIGN_PFX is set but signtool.exe was not found on PATH.
    )
)

REM Generate SHA-256 verification manifest and setup release manifest (.txt)
powershell -NoProfile -Command "$h = (Get-FileHash -Path '%SETUP_EXE%' -Algorithm SHA256).Hash; $sz = (Get-Item '%SETUP_EXE%').Length; $exeH = (Get-FileHash -Path '%ROOT%\dist\NovaVoiceAssistant\NovaVoiceAssistant.exe' -Algorithm SHA256).Hash; \"$h  NovaVoiceAssistant-Setup.exe`r`nBytes: $sz\" | Set-Content -Path '%ROOT%\output\NovaVoiceAssistant-Setup.sha256.txt' -Encoding UTF8; \"NovaVoiceAssistant Windows Installer Release Manifest`r`n================================================`r`nInstaller : NovaVoiceAssistant-Setup.exe`r`nInstaller SHA-256 : $h`r`nInstaller Size    : $sz bytes`r`nApplication EXE   : NovaVoiceAssistant.exe`r`nApp EXE SHA-256   : $exeH`r`nRuntime Mode      : Chrome/Browser UI + Live Terminal Logs (Chats, Tools, Stats, Errors)`r`nSecurity          : Windows DPAPI Secret Vault, NTFS ACLs, Strict Loopback CORS/Origin/Host, Owner Lock`r`nRequirements      : Windows 10/11 x64, GOOGLE_API_KEY (and optional LIVEKIT_* for voice)`r`n\" | Set-Content -Path '%ROOT%\output\NovaVoiceAssistant-Setup.txt' -Encoding UTF8"

echo(
echo ===========================================================
echo   INSTALLER READY: %SETUP_EXE%
echo   MANIFEST (.txt): %ROOT%\output\NovaVoiceAssistant-Setup.txt
echo   SHA-256 MANIFEST: %ROOT%\output\NovaVoiceAssistant-Setup.sha256.txt
echo ===========================================================
type "%ROOT%\output\NovaVoiceAssistant-Setup.txt"
popd
endlocal
