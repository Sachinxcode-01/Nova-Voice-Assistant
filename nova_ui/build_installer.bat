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

REM Optional Authenticode code signing (prevents SmartScreen "Unknown publisher")
REM Set NOVA_SIGN_PFX (+ optional NOVA_SIGN_PASS) OR NOVA_SIGN_THUMBPRINT.
if not defined NOVA_SIGN_TIMESTAMP set "NOVA_SIGN_TIMESTAMP=http://timestamp.digicert.com"
set "SIGN_ARGS="
set "SIGNTOOL="
if defined NOVA_SIGN_PFX set "WANT_SIGN=1"
if defined NOVA_SIGN_THUMBPRINT set "WANT_SIGN=1"
if defined WANT_SIGN (
    where signtool >nul 2>nul && for /f "delims=" %%S in ('where signtool') do if not defined SIGNTOOL set "SIGNTOOL=%%S"
    if defined SIGNTOOL (
        echo Signing uninstaller and installer with Authenticode certificate...
        if defined NOVA_SIGN_PFX (
            if defined NOVA_SIGN_PASS (
                "%ISCC%" /DNOVA_USE_SIGNTOOL=1 "/Snovasign=%SIGNTOOL% sign /f $q%NOVA_SIGN_PFX%$q /p $q%NOVA_SIGN_PASS%$q /fd SHA256 /tr %NOVA_SIGN_TIMESTAMP% /td SHA256 $f" "%NOVA_UI%installer.iss"
            ) else (
                "%ISCC%" /DNOVA_USE_SIGNTOOL=1 "/Snovasign=%SIGNTOOL% sign /f $q%NOVA_SIGN_PFX%$q /fd SHA256 /tr %NOVA_SIGN_TIMESTAMP% /td SHA256 $f" "%NOVA_UI%installer.iss"
            )
        ) else (
            "%ISCC%" /DNOVA_USE_SIGNTOOL=1 "/Snovasign=%SIGNTOOL% sign /sha1 %NOVA_SIGN_THUMBPRINT% /fd SHA256 /tr %NOVA_SIGN_TIMESTAMP% /td SHA256 $f" "%NOVA_UI%installer.iss"
        )
    ) else (
        echo [WARN] Signing env var is set but signtool.exe was not found on PATH. Building unsigned.
        "%ISCC%" "%NOVA_UI%installer.iss"
    )
) else (
    "%ISCC%" "%NOVA_UI%installer.iss"
)
if errorlevel 1 (
    echo [ERROR] Installer compilation failed.
    popd & exit /b 1
)

set "SETUP_EXE=%ROOT%\output\NovaVoiceAssistant-Setup.exe"
if not exist "%SETUP_EXE%" (
    echo [ERROR] Expected installer not found at %SETUP_EXE%
    popd & exit /b 1
)

if defined SIGNTOOL (
    "%SIGNTOOL%" verify /pa "%SETUP_EXE%" >nul 2>nul && echo [OK] Authenticode signature verified. || echo [WARN] Signature verification did not pass (self-signed or missing root?).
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
