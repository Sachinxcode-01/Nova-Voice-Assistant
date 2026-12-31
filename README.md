# Nova Voice Assistant

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**Built by Sachin**  
A production‑ready Windows real‑time voice, vision, and desktop automation AI assistant powered by LiveKit Agents, Google Gemini 3.1 Flash Live Realtime, Hybrid Screen & Camera Vision, Emotion & Presence Intelligence, Local Hybrid RAG, Cross‑Device Continuity, and **512 Windows automation tools** — running with a Chrome/Browser UI (7 WebGL2 orb editions) synchronized with a live diagnostic console.

---

## Download Windows Setup App (v2.3)

- **Latest Release:** [NovaVoiceAssistant-Setup.exe](https://github.com/Sachinxcode-01/Nova-Voice-Assistant/releases/latest) (Windows 10 / 11 x64)
- **What's Included:**
  - Bundled `NovaVoiceAssistant.exe` with preconfigured LiveKit Realtime Voice
  - First‑run 6‑step Setup Wizard (name, preferred address, voice, GOOGLE_API_KEY, voiceprint recording)
  - Windows DPAPI encrypted credential vault + NTFS user‑only ACLs
- **SHA‑256 Verification (v2.3):**
  - `NovaVoiceAssistant-Setup.exe`: `F771881ED6257E9B576412FA909810C38E2C6040023AFD8359DF11174A5BC765` (188.9 MB)

> After installing, enter your own `GOOGLE_API_KEY` in the first‑run setup wizard (or set it in Windows Environment Variables) and start speaking immediately.

---

## Architecture Overview

- **Hybrid Desktop Runtime (Chrome/Browser UI + Live Terminal)**
  - Launching `NovaVoiceAssistant.exe` opens the audio‑reactive SolidJS + Three.js/WebGL2 HUD in Chrome (`--app` mode) with **7 selectable visualizers** (`NeuralOrb`, `ClassicOrb`, `SentinelHumanoid`, `AetherMatrixOrb`, `HeartEditionOrb`, `QuantumPrismOrb`, `SingularityOrb`) alongside a live console panel and UTF‑8 diagnostic terminal.
  - Real‑time terminal dashboard displays:
    - LiveKit Cloud connection & active room state (`CONNECTED`, `STANDBY`, `AGENT LIVE`)
    - AI model connectivity (`gemini-3.1-flash-live-preview`, overridable via `NOVA_GEMINI_MODEL`) & locked voice profile (`Leda` via LiveKit Gemini Realtime — Indian delivery)
    - Voiceprint / Voice ID enrollment status, microphone state (`🎙️ ON` / `🔇 OFF`), CPU/RAM telemetry, and response latency
    - Spaced conversation turns (`🧑 YOU` / `🤖 NOVA ⚡ latency`), `🛠️ [TOOL]` executions, and live `⚙️ [UI CHANGE]` diffs whenever settings, themes, models, or routes change
  - Integrated interactive HUD drawers: **KnowledgeDrawer** (Local RAG search), **MapsDrawer** (Google Maps & 3D flyovers), **ShoppingDrawer** (Flipkart/Amazon.in/AJIO co-pilot), **SettingsDrawer**, and **RemoteControlWidget** (Telegram/WhatsApp bridge status).
  - Closing the Chrome/browser window triggers a clean `/ui/closing` beacon + WebSocket watchdog that automatically shuts down the agent, system tray, bridge server, and terminal.
- **Native Windows Overlays, Pointer Ripple & Safety Gate (`nova_ui/win32_overlay.py`, `safety_gate.py`)**
  - Transparent hardware‑layered floating desktop orb (96×96), top‑center Pilot status pill, karaoke lyric overlay, visual pointer ripple overlay, Windows System Tray menu, and global `Esc × 2` kill switch.
  - **4 Safety Gate modes** (`dry-run`, `background`, `drive`, `guide`): moving the mouse or typing in `drive` mode hands control back immediately, and high‑risk actions require voice/UI Allow‑Deny confirmation (or 4‑digit OTP remotely).

---

## What Nova Can Do

### 1. Real‑Time Humanlike Voice, Emotion & Presence
- Bidirectional streaming voice via LiveKit WebRTC + **Gemini 3.1 Flash Live** (`gemini-3.1-flash-live-preview`, affective dialog, barge‑in interruption, `lk.control` UI interrupt support, and fast `instant_router.py` shortcut routing)
- **Multilingual support:** English (India/UK/US), Hindi, Hinglish, and Kannada (Romanized + native Devanagari/Kannada scripts)
- **Human Emotion Engine (`Tools/emotion_engine.py`):** combines verbal cues, live UI `VoiceToneAnalyzer` acoustic telemetry (pitch, energy, rate), and mic RMS fallback to track mood intensity, trajectory, and 45‑minute emotional continuity in `nova.db` (zero extra API calls)
- **Human Presence (`Tools/human_presence.py`):** time‑aware greetings (first‑of‑day, reconnect, away 24h+), interruption resume (`"where were we?"`), frustration repair detection, natural day‑rhythm tone shifts, evening recap (after 21:30), milestone follow‑ups, and vibe/inside‑joke memory
- **Intelligent Night Mode (`Tools/night_mode.py`):** automatic quiet schedule **22:00–00:00** (configurable via `NOVA_NIGHT_START` / `NOVA_NIGHT_END`), voice/text overrides (`on`, `off`, `auto`, `status`) across EN/HI/KN, calming delivery steering, and automatic morning/day restoration
- **Unified Text & Voice Chat** with automatic OpenRouter / Gemini / local Ollama fallback when offline

### 2. First‑Time Setup Wizard, Voiceprint & Speaker Voice ID
- 6‑step onboarding (welcome & identity, system check, talking & commands guide, screen layout, voiceprint recording, ready summary)
- **Owner Voice ID (`Tools/voice_id.py`):** local WeSpeaker ResNet34 ONNX (`voxceleb_resnet34_LM.onnx`) verification with `voice_id_status` and `forget_my_voice` (safely allows all speakers if unconfigured so Nova never goes deaf)

### 3. Hybrid Screen Vision, Webcam Analysis & Pilot Mode
- **Screen Analysis:** DPI‑aware `mss` capture + active window title + smart downscaling with **OpenRouter (`google/gemini-2.5-flash-lite`) / Gemini Vision** primary, local **Ollama** fallback, and **Tesseract OCR** fallback
- **Live Camera Vision:** real‑time webcam frame inspection from the UI's Vision drawer
- **Freefall‑style UIA & Pilot Mode:** low‑level Win32 mouse/keyboard/UIA element inspection (`click_at`, `move_cursor`, `drag_mouse`, `type_text`, `inspect_active_window`, `get_cursor_and_displays`), pointer ripple overlay, closed‑loop verification, live Pilot Pill, and instant `Esc × 2` cancellation

### 4. Cross‑Device Continuity Bridge & Remote PC Control
- **Local LAN Continuity Bridge (`Tools/continuity_bridge.py`):** QR‑paired, TLS‑secured, SSE‑powered offline‑friendly phone/tablet **PWA** with per‑device revoke, secret‑redacted clipboard sync, bidirectional URL/text/file handoff, Privacy‑Shield screenshot sharing, remote PC controls, and live status/notification mirroring
- **Telegram & WhatsApp Remote Control (`Tools/remote_bridge.py`):** owner‑only whitelist with redacted SQLite `remote_audit` log, Gemini 2.5 Flash command routing, voice‑note transcription (Gemini API + Whisper fallback), instant screenshot/webcam capture, remote file fetch (< 45 MB), and `safety_gate` interactive approvals (Telegram Approve/Deny buttons, WhatsApp 4‑digit OTP)

### 5. Local Hybrid RAG, Maps & E‑Commerce Co‑Pilot
- **Local Hybrid RAG Search (`Tools/local_rag_tool.py`):** PyMuPDF + `python-docx` + UTF‑8 code/markdown extraction, **FastEmbed ONNX** (`BAAI/bge-small-en-v1.5`), **LanceDB** vector + BM25 hybrid search, `watchdog` live auto‑indexing, and 100% offline Ollama/extractive summarization (`KnowledgeDrawer`)
- **Google Maps Multimodal (`Tools/google_maps_tool.py`):** Places API (New) vibe summaries, photorealistic **3D destination flyovers** (`MapsDrawer`), Routes API v2 traffic/toll briefings, along‑route detour search, proactive Calendar‑to‑Commute alerts, QR SVG & WhatsApp route handoff
- **E‑Commerce Shopping Co‑Pilot (`Tools/ecommerce_tool.py`):** parallel search across **Flipkart, Amazon.in & AJIO** (`ShoppingDrawer`), Playwright add‑to‑cart with strict checkout/payment blocks, SQLite price‑drop watchlist, `shop_from_screen` visual search, and read‑only Gmail IMAP order/shipping/refund digest

### 6. Singing Engine, Audio Studio, Companion & Friend Roasting
- **Singing Engine & Audio Studio (`singing_engine.py`, `Tools/audio_studio.py`, `Tools/sing_song.py`):** local/Spotify/YouTube discovery, time‑synced `.lrc` lyrics + live karaoke overlay, AI song covers (audio‑separator + RVC v2) & custom lyrics (ACE‑Step 1.5 / Bark fallback), SHA‑256 song cache, real‑time regional translator, meeting summarizer, story/PDF narrator, and procedural offline focus soundscapes (rain, brown noise, café hum, soft pad)
- **Companion, Routines & Banter (`Tools/companion_tools.py`, `Tools/roast_friend.py`):** mood‑aware check‑ins, voice macros/routines, interactive language/interview coach, and situational, opt‑out‑respecting friend roasting with anti‑repetition memory

### 7. 512 Desktop, Developer, Document & Security Tools (`Tools/`)
- **Windows, UIA & Power Control:** open apps/websites, list/focus/resize windows, mouse/keyboard/UIA hooks, smooth scrolling, volume/brightness/system status/weather, power actions, OCR text click/find, clipboard history, IDE error watcher, reminder history, morning brief & calendar
- **Developer Mode & VS Code Suite:** one‑command `turn_on_developer_mode`, 75+ VS Code editor/Git/terminal/debug/refactor tools, AI code fixer, multi‑file code generator & runner, HTML/CSS/JS website builder
- **Complete PDF Suite (31+ tools, `Tools/pdf_suite.py`):** iLovePDF‑style local tools — merge, split, compress, Office↔PDF, edit, sign, watermark, rotate, HTML/scan→PDF, unlock/protect, organize, PDF/A, repair, page numbers, OCR, compare, redact, crop, forms, summarize, translate, PDF→Markdown, plus Excel automation
- **Video & Audio Converter Suite (`Tools/media_suite.py`, `Tools/youtube_videos.py`):** FFmpeg video/audio conversion, GIF, compress, trim, merge, mute/replace/mix audio, frame extraction, slideshows, resize/rotate/speed, subtitles, media info, batch convert, and YouTube download/info
- **GitHub Profile & Dev Standup (`Tools/github_profile.py`, `Tools/standup.py`):** daily commit-streak tracking & reminders (GraphQL 365-day calendar with public-events fallback), top-language learning suggestions, recent activity summaries, pending PR/issue alerts (with background watcher), PR diff & CI check summaries, preview-first `safety_gate`-guarded issue drafts, offline SVG contribution-heatmap widget, morning-brief integration, and Yesterday/Today/Blockers daily standups
- **Advanced Vision (`Tools/camera_analysis.py`, `Tools/screen_analyzer.py`):** webcam `deep_object_analysis` (identity, care instructions, usage tips, safety notes), `analyze_screen_code` (bugs, optimizations, refactoring), `understand_screen_context` (element relationships & read-only automation plans), `pin_analysis_as_widget`, and `execute_screen_step` (preview + `safety_gate` confirmation)
- **Productivity & Personal Vaults:** Focus/Pomodoro coach (`Tools/focus_timer.py` + countdown widget), expense & safe CSV logger (`Tools/expense_tracker.py`), daily habit streaks + 7-day grid widget (`Tools/habit_streak.py`), secret-blocking snippet vault (`Tools/snippet_vault.py`), read-later bookmarks (`Tools/bookmark_vault.py`), mood voice journal (`Tools/voice_journal.py`), AST-safe quick calc/unit/FX converter (`Tools/quick_calc.py`), weekly review dashboard (`Tools/weekly_review.py`), and env/health doctor (`Tools/env_doctor.py`)
- **Media, Messaging & Security:** Spotify, **ByTune** (15 controls), VLC, Discord, Telegram, Loggy3 recording, WhatsApp messaging/media, Gmail IMAP/SMTP (read & draft‑confirm), Playwright browser control, PC maintenance (app usage, temp clean, startup apps, health check), and strictly scoped **security recon** (`recon_scope`, `recon_scan`, `recon_report`)

---

## End-User Setup: Required vs Recommended vs Optional Keys

In the Windows app, open **Settings → API Keys & Integrations** to save keys securely into your Windows DPAPI-encrypted vault (or set them in `.env` when running from source).

| Tier | Variable | Purpose |
|------|----------|---------|
| **Required** | `GOOGLE_API_KEY` | LiveKit Gemini Realtime voice (`Leda`), chat, and vision |
| **Required** | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` *(or `LIVEKIT_TOKEN_ENDPOINT`)* | Real-time WebRTC room backbone (for production builds, prefer `LIVEKIT_TOKEN_ENDPOINT` so `LIVEKIT_API_SECRET` is never shipped on user PCs) |
| **Recommended** | `GROQ_API_KEY` | Fast fallback brain for coding, text reasoning, and PDF tools |
| **Recommended** | `TAVILY_API_KEY` | Higher-quality web search (falls back to DuckDuckGo automatically) |
| **Recommended** | `NOVA_HOME_CITY` | Default city for weather & morning brief (e.g. `Pune`) |
| **Optional** | `OPENROUTER_API_KEY` | Extra vision/LLM fallback (falls back to Gemini / local Ollama) |
| **Optional** | `YOUTUBE_API_KEY` | Richer YouTube search metadata |
| **Optional** | `CRICKETDATA_API_KEY` | Live cricket scores, scorecards, match summaries & alerts (`cricketdata.org`) |
| **Optional** | `GMAIL_ID` + `APP_PASS` *(or `GMAIL_ADDRESS` + `GMAIL_APP_PASSWORD`)* | Read unread mail & draft-confirm send via Gmail — **use a Google App Password**, never your main Gmail password |
| **Optional** | `GOOGLE_CALENDAR_ICS` | Private Google Calendar `.ics` feed (supports recurring events) |
| **Optional** | `DEEPSEEK_API_KEY`, `ZAI_API_KEY`, `MINIMAX_API_KEY`, `ATLASCLOUD_API_KEY` | Additional text/reasoning failover providers |
| **Optional** | `GITHUB_USERNAME`, `GITHUB_TOKEN` | GitHub profile analysis, full-year GraphQL streaks, PR/CI summaries & watcher alerts |
| **Optional** | `BYTUNE_EXE_PATH` | Override path to `ByTune.exe` if installed outside standard folders |

---

## Security & Privacy: What Stays Local vs What Leaves Your PC

- **Stays local on your PC (`%LOCALAPPDATA%\NovaVoiceAssistant`):**
  - API keys encrypted at rest via **Windows DPAPI** (`vault.dpapi`), protected with user-only NTFS ACLs.
  - Conversation memory, reminders, and redacted action logs (`nova.db`, `memory.json`).
  - Voiceprint recordings (`voiceprint/`) and the SHA-256-verified speaker model (`voiceid/voxceleb_resnet34_LM.onnx`) + embedding (`owner.npy`).
  - Loopback-only local bridge (`127.0.0.1`) with Host/Origin validation and `no-store` cache headers.
  - Diagnostics export (**Settings → Export Redacted Diagnostics (.zip)**) runs `Tools.nova_store.redact()` to strip API keys, passwords, OTPs, tokens, and card numbers.
- **Leaves your PC only when invoked:**
  - Live voice audio streams to **LiveKit Cloud** / **Google Gemini Realtime** when the microphone is active.
  - Screen captures, webcam frames, or text prompts go only to the AI provider you configured (or stay fully local if using **Ollama**).
  - Web search, weather, calendar `.ics`, Gmail IMAP/SMTP, and GitHub Releases update checks contact only their respective services.

---

## Project Structure

```text
.
├── agent.py                     # LiveKit Agents worker (512 tools, Gemini 3.1 Live, event bridge)
├── prompts.py                   # Humanlike prompt builder, emotion/presence/night-mode injection
├── instant_router.py            # Fast local shortcut router for common voice intents
├── safety_gate.py               # Global Esc×2 abort, 4 safety modes, confirmation & OTP gate
├── singing_engine.py            # AI song covers, custom singing, LRC sync & SHA-256 cache
├── tools.py                     # Shared runtime hooks for reminders & scheduled tasks
├── requirements.txt             # Python dependencies
├── .env.example                 # Local development environment template
├── assets/                      # Icons, sounds, and 16:9 GitHub README banner
├── Tools/                       # 70+ modular tool files (PDF, Media, RAG, Maps, Shop, Continuity, etc.)
└── nova_ui/
    ├── src/                     # SolidJS + Tailwind v4 + Three.js/WebGL2 (7 orb editions) + drawers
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

- **Animated poster:** `assets/nova_poster.html` — a 16:9 green HTML poster with live animation, icons, features, how-it-works, and install steps. Open it in any browser; it uses `assets/nova_banner_16x9.png`.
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
| **AI / Voice** | LiveKit Agents, Google Gemini 3.1 Flash Live (`gemini-3.1-flash-live-preview`), OpenRouter Vision, Ollama (local fallback), Tesseract OCR, FastEmbed ONNX + LanceDB (Local RAG), WeSpeaker ResNet34 (Voice ID) |
| **Frontend** | SolidJS 1.9+, Tailwind CSS v4, Vite 6, Three.js 0.175 + 7 WebGL2 orb editions, lucide-solid icons |
| **Backend** | Python, aiohttp, PyInstaller, Inno Setup 6, Windows DPAPI, SQLite (`nova.db`) |
| **Desktop Automation** | 512 tools in `Tools/` (pyautogui, pygetwindow, UIA, win32com, mss, pytesseract, PyMuPDF, FFmpeg, Playwright, httpx) |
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