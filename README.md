<p align="center">
  <img src="assets/nova_banner_16x9.png" alt="Nova Voice Assistant 16:9 Banner" width="100%" />
</p>

# Nova Voice Assistant (`NovaVoiceAssistant`)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Built by Sachin**

A production-ready **Windows real-time voice, vision, and desktop automation AI assistant** powered by **LiveKit Agents**, **Google Gemini 2.5 Flash Native Audio Realtime**, **Hybrid Screen & Camera Vision**, and **242 Windows automation tools** — running with a **Chrome / Browser App UI** synchronized with a **live emoji diagnostic terminal**.

---

## Download Windows Setup App (`v2.1`)

- **Latest Release:** [`NovaVoiceAssistant-Setup.exe`](https://github.com/Sachinxcode-01/Nova-Voice-Assistant/releases/latest) (Windows 10 / 11 x64)
- **What's Included:**
  - Bundled `NovaVoiceAssistant.exe` with preconfigured **LiveKit Realtime Voice** (`wss://nova-iezs0u48.livekit.cloud` shared room isolation via per-PC `device_id`)
  - First-run 6-step Setup Wizard (name, preferred address, voice, `GOOGLE_API_KEY`, real-time voiceprint recording)
  - Windows **DPAPI** encrypted credential vault + NTFS user-only ACLs
- **SHA-256 Verification (`v2.1`):**
  - `NovaVoiceAssistant-Setup.exe`: `E0A8AF2F8DD5FE0FD91ACB1FF2C999A33C6AE3A056CF56A0717EBFC733790418` (149.8 MB)

> After installing, enter your own `GOOGLE_API_KEY` in the first-run setup wizard (or set it in Windows Environment Variables) and start speaking immediately.

---

## Architecture Overview

- **Hybrid Desktop Runtime (`Chrome / Browser UI` + `Live Terminal`)**
  - Launching `NovaVoiceAssistant.exe` opens the audio-reactive SolidJS + Three.js HUD in Chrome (`--app` mode) or Microsoft Edge alongside a live UTF-8 terminal console.
  - Real-time terminal dashboard displays:
    - LiveKit Cloud connection & active room state (`CONNECTED`, `STANDBY`, `AGENT LIVE`)
    - AI model connectivity (`gemini-2.5-flash-native-audio-preview-12-2025`) & active voice profile (`Charon`, `Aoede`, `Kore`, `Puck`, `Fenrir`, `Zephyr`, `Leda`, `Orus`)
    - Voiceprint enrollment status, microphone state (`🎙️ ON` / `🔇 OFF`), CPU/RAM telemetry, and response latency
    - Spaced conversation turns (`🧑 YOU` / `🤖 NOVA ⚡ latency`), `🛠️ [TOOL]` executions, and live `⚙️ [UI CHANGE]` diffs whenever settings, themes, models, or routes change
  - Closing the Chrome/browser window triggers a clean `/ui/closing` beacon + WebSocket watchdog that automatically shuts down the agent, system tray, bridge server, and terminal.
- **Native Windows Overlays & Tray (`nova_ui/win32_overlay.py`)**
  - Transparent hardware-layered floating desktop orb (`96x96`), top-center Pilot status pill, Windows System Tray menu, and global `Esc × 2` keyboard hook to halt Pilot Mode immediately.

---

## What Nova Can Do

### 1. Real-Time Humanlike Voice & Chat
- Bidirectional streaming voice via **LiveKit WebRTC** + **Gemini Native Audio Realtime** (`thinking_budget=0`, affective dialog, sliding-window context compression, barge-in interruption, and `lk.control` UI interrupt support).
- **Multilingual support:** English (India/UK/US), Hindi, and Hinglish.
- **Unified Text & Voice Chat:** LiveKit `lk.chat` primary messaging with automatic Gemini 2.5 Flash / local Ollama tool-calling fallback (`_make_text_tools`) when offline or in workspace chat.
- **Rolling Conversation Memory (`memory.json`):** Stores recent turns in `%LOCALAPPDATA%\NovaVoiceAssistant\memory.json` so conversations remain context-aware without prompt bloat.

### 2. First-Time Setup Wizard & Voiceprint Recording
- Automatically launches the 6-step onboarding wizard (`--first-run` on installer finish or first launch before `setup_complete`):
  1. **Welcome & Identity:** Save user name, preferred form of address (`sir`, `boss`, name, etc.), language, voice profile, and `GOOGLE_API_KEY` (encrypted into the DPAPI vault).
  2. **Live Laptop & System Check:** Real-time CPU, GPU, RAM, disk, battery, microphone, Gemini key, and LiveKit readiness readout.
  3. **Talking & Commands Guide** & **4. Screen Layout Overview**
  5. **Real-Time Voiceprint Recording:** Records up to 3 microphone voice samples with a live RMS volume meter (`MediaRecorder` WebM/Opus + Web Audio `AnalyserNode`), playback preview, and enrollment to `%LOCALAPPDATA%\NovaVoiceAssistant\voiceprint`.
  6. **Ready Summary**

### 3. Hybrid Screen Vision, Webcam Analysis & Pilot Mode
- **Screen Analysis (`Tools/screen_analyzer.py`):** DPI-aware `mss` capture + active window title (`pygetwindow`) + smart downscaling with **Gemini 2.5 Flash Vision** primary, automatic **Ollama** (`qwen3.5:2b` / `llava`) local fallback, and **Tesseract OCR** fallback.
- **Live Camera Vision (`Tools/camera_analysis.py`):** Real-time webcam frame inspection from the UI's Vision drawer.
- **Pilot Mode:** Captures live screen context, plans desktop actions with Gemini function calling, updates the Win32 Pilot Pill in real time, and supports instant `Esc × 2` cancellation.

### 4. 242 Desktop, Developer & Productivity Tools (`Tools/`)
- **Windows & App Control:** Open apps/websites (`open_app.py`), list/focus/resize windows (`manage_windows.py`), keyboard/clipboard automation (`press_key.py`), mouse/desktop control (`desktop_control.py`), smooth scrolling (`scroll_content.py`), volume/brightness/system status/weather (`time_volume_bright.py`), power actions (`system_power_action.py`), OCR text click/find (`click_on_text.py`), Windows toast notification reader (`notification_monitor.py`).
- **Developer & VS Code Suite:** Full VS Code automation (`Tools/vscode_tools.py`), AI code fixer (`code_handler.py`), multi-file code generator & runner (`code_generator.py`), multi-file HTML/CSS/JS website builder (`website_maker.py`).
- **Documents & Media:** PDF question solver & generator (`pdf_reader.py`), Excel sheet automation (`excel_data_entery.py`), Word/Excel/PPT/Image-to-PDF conversion (`document_converter.py`), screenshot capture (`screen_short.py`), AI image generation (`generate_ai_image.py`), Spotify/YouTube playback (`youtube_videos.py`), web search & scraping (`search_web.py`, `webScrping.py`).
- **Productivity & Messaging:** Reminders (`reminder.py`), scheduled tasks (`schedule_task.py`), WhatsApp messaging/media (`send_whatsapp_message.py`, `send_media_whatsapp.py`), Gmail SMTP email (`send_email.py`), news headlines (`news_provider.py`), smart clipboard, and file search (`file_searching.py`).

---

## Security & Privacy Architecture

- **Windows DPAPI Encrypted Secret Vault (`nova_ui/security_vault.py`):** Sensitive API keys (`GOOGLE_API_KEY`, `GROQ_API_KEY`, etc.) are encrypted at rest with `CryptProtectData` bound to the active Windows user account SID (`%LOCALAPPDATA%\NovaVoiceAssistant\vault.dpapi`), migrating legacy plaintext secrets automatically.
- **User-Only NTFS ACLs:** Hardens `%LOCALAPPDATA%\NovaVoiceAssistant` via `icacls` to prevent access by other local accounts, and records security events in `logs\security.log`.
- **Loopback-Only Bridge (`nova_ui/token_server.py`):** Binds strictly to `127.0.0.1` with Host header validation, strict localhost/Tauri Origin allowlisting, `no-store` headers on sensitive endpoints, and optional **Owner Lock** (`X-Nova-Owner-Key`) to protect settings and agent restarts.
- **Per-Device Room Isolation:** Generates a per-machine `device_id` (`nova-<device_id>`) so users sharing a LiveKit backbone connect to private rooms without colliding.

---

## Project Structure

```text
.
├── agent.py                     # LiveKit Agents worker (242 tools, Native Audio, event bridge)
├── prompts.py                   # Humanlike conversational prompt builder & rolling memory loader
├── tools.py                     # Shared runtime hooks for reminders & scheduled tasks
├── requirements.txt             # Python dependencies
├── .env.example                 # Local development environment template
├── assets/                      # Icons, sounds, and 16:9 GitHub README banner
├── Tools/                       # 40+ modular tool files (200+ desktop, vision & VS Code tools)
└── nova_ui/
    ├── src/                     # SolidJS + Tailwind v4 + Three.js + LiveKit frontend
    ├── dist/                    # Built production web bundle (generated via `npm run build`)
    ├── vendor/                  # Locally bundled livekit-client UMD script
    ├── token_server.py          # Local aiohttp HTTP + WebSocket bridge & live terminal logger
    ├── nova_launcher.py         # Orchestrator: DPAPI/env load, agent supervisor, tray & browser launch
    ├── security_vault.py        # Windows DPAPI vault & NTFS ACL hardening
    ├── win32_overlay.py         # Win32 layered floating orb, Pilot Pill, tray & Esc×2 hook
    ├── livekit.env.example      # Shared LiveKit backbone template (copy to livekit.env for builds)
    ├── nova.spec                # PyInstaller spec -> NovaVoiceAssistant.exe
    ├── build.bat                # Build frontend + PyInstaller executable
    ├── installer.iss            # Inno Setup 6 script -> NovaVoiceAssistant-Setup.exe
    └── build_installer.bat      # Build installer + SHA-256 & release manifests
```

---

## Quick Start (From Source)

1. **Install prerequisites:** Python 3.10+ (Windows 10/11 x64) and Node.js 18+.
2. **Create `.venv` and install Python dependencies:**
   ```bat
   py -3.10 -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. **Build the UI bundle:**
   ```bat
   cd nova_ui
   npm ci
   npm run build
   cd ..
   ```
4. **Configure environment variables:**
   ```bat
   copy .env.example .env
   ```
   Fill in your `GOOGLE_API_KEY`, `LIVEKIT_URL`, `LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET` in `.env` (never commit `.env`).
5. **Run Nova:**
   ```bat
   .venv\Scripts\python.exe nova_ui\nova_launcher.py
   ```

---

## Building the Windows Executable & Installer

1. *(Optional shared LiveKit for end users)* Copy `nova_ui\livekit.env.example` to `nova_ui\livekit.env` and add your LiveKit Cloud URL/key/secret (`nova_ui\livekit.env` is gitignored — never put `GOOGLE_API_KEY` or other AI model keys inside it).
2. **Build executable (`dist\NovaVoiceAssistant\NovaVoiceAssistant.exe`):**
   ```bat
   nova_ui\build.bat
   ```
3. **Build Windows Installer (`output\NovaVoiceAssistant-Setup.exe`):**
   Install [Inno Setup 6](https://jrsoftware.org/isdl.php) and run:
   ```bat
   nova_ui\build_installer.bat
   ```
   End users only need to run `NovaVoiceAssistant-Setup.exe`, complete the first-time setup wizard, and supply their own `GOOGLE_API_KEY` in Windows Environment Variables or UI Settings.

---

## License & Security Notes

- **License:** Released under the [MIT License](LICENSE). Third-party package and tool notices are listed in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
- **Security Policy:** See [SECURITY.md](SECURITY.md) for vulnerability reporting and security architecture details.
- Always run `git status` and scan before pushing — `.env`, `nova_ui/livekit.env`, `vault.dpapi`, `voice.json`, and `memory.json` are excluded via `.gitignore`.
- OCR screen-click automation (`Tools/click_on_text.py`) requires [Tesseract-OCR](https://github.com/UB-Mannheim/tesseract/wiki) on Windows; hybrid screen analysis (`Tools/screen_analyzer.py`) works automatically via Gemini Vision or local Ollama.
