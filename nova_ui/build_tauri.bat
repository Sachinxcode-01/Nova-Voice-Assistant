@echo off
setlocal
cd /d "%~dp0"

echo [1/4] Typechecking and building SolidJS + Three.js + WebGL2 frontend...
call npm run typecheck
if errorlevel 1 exit /b 1
call npm run build
if errorlevel 1 exit /b 1

echo [2/4] Checking WebView2 Runtime availability...
reg query "HKLM\SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" /v pv >nul 2>nul
if errorlevel 1 (
  echo [WARN] Microsoft Edge WebView2 Runtime not detected locally. Tauri NSIS uses embedBootstrapper to install it automatically for end users.
) else (
  echo [OK] Microsoft Edge WebView2 Runtime detected.
)

echo [3/4] Checking Rust/Cargo toolchain...
where cargo >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Rust/Cargo not found. Install Rustup + MSVC Build Tools to compile NovaVoiceAssistant.exe:
  echo   winget install Rustlang.Rustup
  echo   winget install Microsoft.VisualStudio.2022.BuildTools
  exit /b 1
)

echo [4/4] Building native Tauri v2 desktop application & NSIS installer...
call npm run tauri build
if errorlevel 1 exit /b 1

echo [DONE] Native desktop bundle and installer written to src-tauri\target\release\bundle\
