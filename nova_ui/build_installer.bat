@echo off
REM ==========================================================================
REM  build_installer.bat — Build & hash NovaAssistant-Setup.exe (Inno Setup 6)
REM ==========================================================================
setlocal EnableDelayedExpansion

set "NOVA_UI=%~dp0"
pushd "%~dp0.."
set "ROOT=%CD%"

if not exist "%ROOT%\dist\NovaAssistant\NovaAssistant.exe" (
    echo [INFO] dist\NovaAssistant\NovaAssistant.exe not found. Running build.bat --silent first...
    call "%NOVA_UI%build.bat" --silent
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

set "SETUP_EXE=%ROOT%\output\NovaAssistant-Setup.exe"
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

REM Generate SHA-256 verification manifest
powershell -NoProfile -Command "$h = (Get-FileHash -Path '%SETUP_EXE%' -Algorithm SHA256).Hash; $sz = (Get-Item '%SETUP_EXE%').Length; \"$h  NovaAssistant-Setup.exe`r`nBytes: $sz\" | Set-Content -Path '%ROOT%\output\NovaAssistant-Setup.sha256.txt' -Encoding UTF8"

echo(
echo ===========================================================
echo   INSTALLER READY: %SETUP_EXE%
echo   SHA-256 MANIFEST: %ROOT%\output\NovaAssistant-Setup.sha256.txt
echo ===========================================================
type "%ROOT%\output\NovaAssistant-Setup.sha256.txt"
popd
endlocal
