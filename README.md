# Nova Voice Assistant

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Built by Sachin**  
A production‑ready Windows real‑time voice, vision, and desktop automation AI assistant powered by LiveKit Agents, Google Gemini 2.5 Flash Native Audio Realtime, Hybrid Screen & Camera Vision, and 242 Windows automation tools — running with a Chrome/Browser UI synchronized with a live emoji diagnostic terminal.

---

## Download Windows Setup App (v2.1)

- **Latest Release:** [NovaVoiceAssistant-Setup.exe](https://github.com/Sachinxcode-01/Nova-Voice-Assistant/releases/latest) (Windows 10 / 11 x64)
- **What's Included:**
  - Bundled `NovaVoiceAssistant.exe` with preconfigured LiveKit Realtime Voice
  - First‑run 6‑step Setup Wizard (name, preferred address, voice, GOOGLE_API_KEY, voiceprint recording)
  - Windows DPAPI encrypted credential vault + NTFS user‑only ACLs
- **SHA‑256 Verification (v2.1):**
  - `NovaVoiceAssistant-Setup.exe`: `E0A8AF2F8DD5FE0FD91ACB1FF2C999A33C6AE3A056CF56A0717EBFC733790418` (149.8 MB)

> After installing, enter your own `GOOGLE_API_KEY` in the first‑run setup wizard (or set it in Windows Environment Variables) and start speaking immediately.

---

## Architecture Overview

- **Hybrid Desktop Runtime (Chrome/Browser UI + Live Terminal)**
  - Launching `NovaVoiceAssistant.exe` opens the audio‑reactive SolidJS + Three.js HUD in Chrome (`--app` mode) alongside a live UTF‑8 terminal console.
  - Real‑time terminal dashboard displays:
    - LiveKit Cloud connection & active room state (`CONNECTED`, `STANDBY`, `AGENT LIVE`)
    - AI model connectivity (`gemini‑2.5‑flash‑native‑audio‑preview‑12‑2025`) & active voice profile (`Charon`, `Aoede`, `Kore`, `Puck`, `Fenrir`, `Zephyr`, `Leda`, `Orus`)
    - Voiceprint enrollment status, microphone state (`🎙️ ON` / `🔇 OFF`), CPU/RAM telemetry, and response latency
    - Spaced conversation turns (`🧑 YOU` / `🤖 NOVA ⚡ latency`), `🛠️ [TOOL]` executions, and live `⚙️ [UI CHANGE]` diffs whenever settings, themes, models, or routes change
  - Closing the Chrome/browser window triggers a clean `/ui/closing` beacon + WebSocket watchdog that automatically shuts down the agent, system tray, bridge server, and terminal.
- **Native Windows Overlays & Tray (nova_ui/win32_overlay.py)**
  - Transparent hardware‑layered floating desktop orb (96x96), top‑center Pilot status pill, Windows System Tray menu, and global `Esc × 2` keyboard hook to halt Pilot Mode immediately.

---

## What Nova Can Do

### 1. Real‑Time Humanlike Voice & Chat
- Bidirectional streaming voice via LiveKit WebRTC + Gemini Native Audio Realtime (`thinking_budget=0`, affective dialog, sliding‑window context compression, barge‑in interruption, and `lk.control` UI interrupt support)
- **Multilingual support:** English (India/UK/US), Hindi, and Hinglish
- Unified Text & Voice Chat with automatic Gemini 2.5 Flash / local Ollama fallback when offline

### 2. First‑Time Setup Wizard & Voiceprint Recording
- 6‑step onboarding (welcome & identity, system check, talking & commands guide, screen layout, voiceprint recording, ready summary)

### 3. Hybrid Screen Vision, Webcam Analysis & Pilot Mode
- Screen Analysis: mss capture + active window title + smart downscaling with Gemini Vision primary, Ollama local fallback, Tesseract OCR fallback
- Live Camera Vision: real‑time webcam frame inspection from UI's Vision drawer
- Pilot Mode: captures live screen context, plans desktop actions, updates Win32 Pilot Pill in real time, supports instant `Esc × 2` cancellation

### 4. 242 Desktop, Developer & Productivity Tools (Tools/)
- **Windows & App Control:** open apps/websites, list/focus/resize windows, keyboard/clipboard automation, mouse/desktop control, smooth scrolling, volume/brightness/system status/weather, power actions, OCR text click/find
- **Developer & VS Code Suite:** VS Code automation, AI code fixer, multi‑file code generator & runner, HTML/CSS/JS website builder
- **Documents & Media:** PDF solver & generator, Excel sheet automation, Word/Excel/PPT/Image‑to‑PDF conversion, screenshot capture, AI image generation, Spotify/YouTube playback, web search & scraping
- **Productivity & Messaging:** Reminders, scheduled tasks, WhatsApp messaging/media, Gmail SMTP email, news headlines, smart clipboard, file search

---

## Security & Privacy Architecture

- **Windows DPAPI Encrypted Secret Vault:** Sensitive API keys encrypted at rest with CryptProtectData bound to the active Windows user account SID
- **User‑Only NTFS ACLs:** Hardens data folder via icacls to prevent access by other local accounts
- **Loopback‑Only Bridge:** Binds strictly to `127.0.0.1` with Host header validation, strict localhost/Tauri Origin allowlisting, `no-store` headers on sensitive endpoints, optional Owner Lock protection
- **Per‑Device Room Isolation:** Generates a per‑machine `device_id` so users sharing a LiveKit backbone connect to private rooms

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
    ├── dist/                  # Built production web bundle (generated via `npm run build`)
    ├── vendor/                # Locally bundled livekit-client UMD script
    ├── token_server.py          # Local aiohttp HTTP + WebSocket bridge & live terminal logger
    ├── nova_launcher.py         # Orchestrator: DPAPI/env load, agent supervisor, tray & browser launch
    ├── security_vault.py        # Windows DPAPI vault & NTFS ACL hardening
    ├── win32_overlay.py         # Win32 layered floating orb, Pilot Pill, tray & Esc×2 hook
    ├── livekit.env.example      # Shared LiveKit backbone template (copy to livekit.env for builds)
    ├── nova.spec                # PyInstaller spec -> NovaVoiceAssistant.exe
    ├── build.bat                # Build frontend + PyInstaller executable
    ├── installer.iss            # Inno Setup 6 script -> NovaVoiceAssistant-Setup.exe
    └── build_installer.bat      # Build installer + SHA‑256 & release manifests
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

1. *(Optional shared LiveKit for end users)* Copy `nova_ui\livekit.env.example` to `nova_ui\livekit.env` and add your LiveKit Cloud URL/key/secret.
2. **Build executable (`dist\NovaVoiceAssistant\NovaVoiceAssistant.exe`):**
   ```bat
   nova_ui\build.bat
   ```
3. **Build Windows Installer (`output\NovaVoiceAssistant-Setup.exe`):**
   Install [Inno Setup 6](https://jrsoftware.org/isdl.php) and run:
   ```bat
   nova_ui\build_installer.bat
   ```

End users only need to run `NovaVoiceAssistant-Setup.exe`, complete the first‑time setup wizard, and supply their own `GOOGLE_API_KEY`.

---

## Animation & Modern Design Assets

- **Icon set:** `assets/icon_nova.ico` (app icon) and `assets\LeePerrySmith.glb`, `assets\sentinel-bust.glb` (Three.js 3D models for UI visualizer)
- **Animation library:** `lucide-solid` (SVG icon set, 500+ icons) integrated via SolidJS + Tailwind
- **3D visualizer:** Three.js scene (`src/orb/`) with audio‑reactive particle system — driven by live mic input and agent audio
- **Audio reactive UI:** Web Audio API peaks + energy rings that sync to voice input and Nova's speech
- **Theme system:** Tailwind v4 dark/light mode with custom crimson/amber accent palette; orbital gyroscope state (standby/listening/thinking/speaking)
- **Splash/loader:** `index.html` preloader with CSS‑animating emoji + Nova word‑mark

> **How to add new icons:** Place SVG files in `nova_ui/public/assets/icons/` and reference via `<LucideIcon name="..." />`.  
> **How to add new 3D assets:** Place `.glb`/`.gltf` in `nova_ui/public/assets/models/` and import in `src/orb/App.tsx`.

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| **OS / Runtime** | Windows 10/11 x64, Python 3.10+ |
| **AI / Voice** | LiveKit Agents, Google Gemini 2.5 Flash Native Audio Realtime, Ollama (local fallback), Tesseract OCR |
| **Frontend** | SolidJS 1.9+, Tailwind CSS v4, Vite 6, Three.js 0.175, lucide-solid icons |
| **Backend** | Python, aiohttp, PyInstaller, Inno Setup 6, Windows DPAPI |
| **Desktop Automation** | 242 tools in `Tools/` (pyautogui, pygetwindow, win32com, mss, pytesseract, etc.) |
| **Media** | WebRTC, Web Audio API, MediaRecorder, Opus/VP8 audio codecs |
| **Packaging** | PyInstaller (one‑folder exe), Inno Setup 6 (installer), `nova.spec` build spec |

---

## About Developer

**Sachin** — AI engineer and indie developer building Nova Voice Assistant as an open‑source personal assistant platform. Focuses on real‑time voice AI, hybrid computer vision, and seamless desktop automation on Windows. Passionate about making local AI assistants feel human‑like, fast, and privacy‑first.  

The project is hosted on GitHub at [Sachinxcode-01/Nova-Voice-Assistant](https://github.com/Sachinxcode-01/Nova-Voice-Assistant). Contributions, bug reports, and feature suggestions are welcome via Pull Requests or Issues.

> **Contact:** GitHub profile — [@Sachinxcode-01](https://github.com/Sachinxcode-01)  
> **License:** MIT — see `LICENSE` for full terms. Third‑party notices in `THIRD_PARTY_LICENSES.md`.

---

## License & Security Notes

- **License:** Released under the MIT License. Third‑party package and tool notices are listed in `THIRD_PARTY_LICENSES.md`.
- **Security Policy:** See `SECURITY.md` for vulnerability reporting and security architecture details.
- Always run `git status` and scan before pushing — `.env`, `nova_ui/livekit.env`, `vault.dpapi`, `voice.json`, and `memory.json` are excluded via `.gitignore`.
- OCR screen‑click automation (`Tools/click_on_text.py`) requires [Tesseract‑OCR](https://github.com/UB-Mannheim/tesseract/wiki) on Windows; hybrid screen analysis works automatically via Gemini Vision or local Ollama.
- The frozen agent may need 1–3 build iterations to include all native modules (opencv, pywin32, pycaw/commands, etc.). If a feature errors with `ModuleNotFoundError`, add the module to `hiddenimports` in `nova.spec` and rebuild.