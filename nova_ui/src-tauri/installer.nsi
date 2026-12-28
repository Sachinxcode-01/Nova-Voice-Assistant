; ============================================================================
;  NovaVoiceAssistant — Fully Standalone All-in-One Windows Installer
;  Bundles:
;    1. Native Tauri v2 desktop app (SolidJS + Three.js + WebGL2 embedded)
;    2. Silent PyInstaller Python backend runtime (zero Python install needed)
;    3. Phase 17/18 assets (icons + activation sound cues)
;  Compiles with: %LOCALAPPDATA%\tauri\NSIS\makensis.exe installer.nsi
; ============================================================================

!include "MUI2.nsh"
!include "LogicLib.nsh"

!define APP_NAME      "NovaVoiceAssistant"
!define APP_DISPLAY   "Nova Voice Assistant"
!define APP_VERSION   "2.3.0"
!define APP_PUBLISHER "Nova"
!define APP_EXE       "NovaVoiceAssistant.exe"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_NAME}"

Name "${APP_DISPLAY} ${APP_VERSION}"
OutFile "..\..\output\NovaVoiceAssistant-Setup-v2.3.0.exe"
InstallDir "$LOCALAPPDATA\Programs\${APP_NAME}"
InstallDirRegKey HKCU "Software\${APP_NAME}" "InstallDir"
RequestExecutionLevel user
SetCompressor /SOLID lzma
Unicode true

!define MUI_ICON "..\..\assets\icon_nova.ico"
!define MUI_UNICON "..\..\assets\icon_nova.ico"
!define MUI_ABORTWARNING

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP_EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "Launch ${APP_DISPLAY} now"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

Section "Nova Desktop App & AI Runtime (required)" SecMain
  SectionIn RO
  SetOutPath "$INSTDIR"

  ; Native Tauri v2 desktop executable (SolidJS + Three.js + WebGL2 embedded)
  File "/oname=${APP_EXE}" "target\release\nova-ultron-desktop.exe"

  ; Standalone silent Python backend runtime (no Python install required on PC)
  SetOutPath "$INSTDIR\backend"
  File /r "..\..\dist\NovaBackend\*.*"

  ; App icon & local audio cues
  SetOutPath "$INSTDIR\assets"
  File "..\..\assets\icon_nova.ico"
  SetOutPath "$INSTDIR\assets\sounds"
  File /r "..\..\assets\sounds\*.*"

  ; Save install location & Add/Remove Programs uninstall metadata
  SetOutPath "$INSTDIR"
  WriteRegStr HKCU "Software\${APP_NAME}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "${APP_DISPLAY}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "${APP_PUBLISHER}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\${APP_EXE}"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1

  ; Start Menu shortcuts
  CreateDirectory "$SMPROGRAMS\${APP_DISPLAY}"
  CreateShortCut "$SMPROGRAMS\${APP_DISPLAY}\${APP_DISPLAY}.lnk" "$INSTDIR\${APP_EXE}"
  CreateShortCut "$SMPROGRAMS\${APP_DISPLAY}\Uninstall ${APP_DISPLAY}.lnk" "$INSTDIR\Uninstall.exe"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
SectionEnd

Section "Desktop Shortcut" SecDesktop
  CreateShortCut "$DESKTOP\${APP_DISPLAY}.lnk" "$INSTDIR\${APP_EXE}"
SectionEnd

Section /o "Start with Windows" SecAutostart
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "NovaUltronAssistant" '"$INSTDIR\${APP_EXE}"'
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} "Native Windows desktop UI, offline wake/clap engine, diagnostics, and full bundled AI backend runtime."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "Creates a shortcut to Nova Voice Assistant on your Desktop."
  !insertmacro MUI_DESCRIPTION_TEXT ${SecAutostart} "Starts Nova silently in the system tray when you sign in to Windows."
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Function .onInit
  ; Ensure Microsoft Edge WebView2 Runtime is available (built into Win11 & updated Win10)
  ReadRegStr $0 HKLM "SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" "pv"
  ${If} $0 == ""
    ReadRegStr $0 HKLM "SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" "pv"
  ${EndIf}
  ${If} $0 == ""
    ReadRegStr $0 HKCU "Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}" "pv"
  ${EndIf}
  ${If} $0 == ""
    MessageBox MB_ICONINFORMATION|MB_YESNO "Microsoft Edge WebView2 Runtime was not detected on this PC (required for the native desktop UI).$\r$\n$\r$\nOpen the official Microsoft WebView2 download page now?" IDNO skip_wv2
    ExecShell "open" "https://developer.microsoft.com/en-us/microsoft-edge/webview2/"
    skip_wv2:
  ${EndIf}
FunctionEnd

Section "Uninstall"
  Delete "$DESKTOP\${APP_DISPLAY}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_DISPLAY}"
  DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "NovaUltronAssistant"
  DeleteRegKey HKCU "${UNINSTALL_KEY}"
  DeleteRegKey HKCU "Software\${APP_NAME}"
  RMDir /r "$INSTDIR\backend"
  RMDir /r "$INSTDIR\assets"
  Delete "$INSTDIR\${APP_EXE}"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
