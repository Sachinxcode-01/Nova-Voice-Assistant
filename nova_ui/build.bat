@echo off
REM ==========================================================================
REM  build.bat  -  build NovaVoiceAssistant.exe (one-folder) with PyInstaller
REM  Run this on WINDOWS (PyInstaller can't cross-compile). Double-click it,
REM  or run it from a terminal. It works from the project root automatically.
REM ==========================================================================
setlocal EnableDelayedExpansion

set "NOVA_UI=%~dp0"
REM project root = parent of nova_ui\
pushd "%~dp0.."
set "ROOT=%CD%"

REM --- optional silent (production) build:  build.bat --silent ----------------
set "BUILD_KIND=console (shows a window; use for first runs / debugging)"
if /I "%~1"=="--silent" ( set "NOVA_CONSOLE=0" & set "BUILD_KIND=silent production (no console window)" )
if /I "%~1"=="/silent"  ( set "NOVA_CONSOLE=0" & set "BUILD_KIND=silent production (no console window)" )

echo(
echo ===========================================================
echo   Building NovaVoiceAssistant.exe
echo   root : %ROOT%
echo   mode : %BUILD_KIND%
echo ===========================================================
echo(

REM --- find a Python launcher -------------------------------------------------
where py >nul 2>nul && (set "PY=py") || (set "PY=python")
%PY% --version >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python not found on PATH. Install Python 3.10-3.12 and retry.
    popd & exit /b 1
)

REM --- virtual environment ----------------------------------------------------
if not exist "%ROOT%\.venv\Scripts\python.exe" (
    echo Creating virtual environment .venv ...
    %PY% -m venv "%ROOT%\.venv"
    if errorlevel 1 ( echo [ERROR] venv creation failed. & popd & exit /b 1 )
)
call "%ROOT%\.venv\Scripts\activate.bat"

REM --- dependencies -----------------------------------------------------------
echo Installing dependencies (this can take a while the first time) ...
python -m pip install --upgrade pip
python -m pip install -r "%ROOT%\requirements.txt"
if errorlevel 1 ( echo [ERROR] dependency install failed. & popd & exit /b 1 )
python -m pip install pyinstaller
if errorlevel 1 ( echo [ERROR] pyinstaller install failed. & popd & exit /b 1 )

REM --- build frontend (if npm is available) -----------------------------------
if exist "%NOVA_UI%package.json" (
    where npm >nul 2>nul
    if not errorlevel 1 (
        echo Building SolidJS UI in nova_ui\dist ...
        pushd "%NOVA_UI%"
        if not exist "node_modules" call npm ci
        call npm run build
        if errorlevel 1 ( popd & popd & exit /b 1 )
        popd
    )
)

REM --- clean any previous (possibly broken) build so nothing stale ships -----
if exist "%ROOT%\dist\NovaVoiceAssistant" (
    echo Removing previous build at %ROOT%\dist\NovaVoiceAssistant ...
    rmdir /s /q "%ROOT%\dist\NovaVoiceAssistant"
)

REM --- build ------------------------------------------------------------------
echo(
echo Running PyInstaller ...
pyinstaller "%NOVA_UI%nova.spec" --noconfirm --clean
if errorlevel 1 (
    echo(
    echo [ERROR] PyInstaller build failed. See the log above.
    echo         Most failures here are missing hidden imports - add the module
    echo         name to hiddenimports in nova_ui\nova.spec and rebuild.
    popd & exit /b 1
)

echo(
echo ===========================================================
echo   DONE.  ->  %ROOT%\dist\NovaVoiceAssistant\NovaVoiceAssistant.exe
echo   Test it by double-clicking that exe. Agent logs:
echo     %%LOCALAPPDATA%%\NovaVoiceAssistant\logs\agent.log
echo ===========================================================
popd
endlocal
