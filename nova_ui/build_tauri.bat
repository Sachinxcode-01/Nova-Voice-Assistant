@echo off
setlocal
cd /d "%~dp0"
echo [1/3] Building SolidJS + Tailwind v4 frontend...
call npm run typecheck
if errorlevel 1 exit /b 1
call npm run build
if errorlevel 1 exit /b 1

echo [2/3] Checking Rust/Tauri toolchain...
where cargo >nul 2>nul
if errorlevel 1 (
  echo Rust/Cargo not found. Install Rustup + MSVC Build Tools to build Tauri v2 native .exe:
  echo   winget install Rustlang.Rustup
  exit /b 1
)

echo [3/3] Building Tauri v2 desktop bundle...
call npm run tauri build
