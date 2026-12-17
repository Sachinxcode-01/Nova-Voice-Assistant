# Nova 5.0 · VADRYK — Real-Time Desktop AI Assistant

A production-ready Windows desktop AI assistant powered by **LiveKit Agents**, **Gemini Native Audio Realtime**, **Hybrid Screen Vision (Gemini Vision + Local Ollama + OCR)**, and **200+ desktop automation tools**, wrapped in an audio-reactive 3D desktop interface.

---

## Key Capabilities

- **Natural Real-Time Voice & Text Conversation**
  - Uses `gemini-2.5-flash-native-audio-preview-12-2025` over WebRTC (LiveKit) with `thinking_budget=0`, affective dialog, sliding-window context compression, and fast turn detection / barge-in interruptions.
  - Supports seamless **voice + typed chat (`lk.chat`)** in English, Hindi, Hinglish, and multiple regional languages.
  - Compact rolling memory (`memory.json`) keeps recent context fast without prompt bloat.
- **Hybrid Real-Time Screen Analysis (`Tools/screen_analyzer.py`)**
  - DPI-accurate capture via `mss` + active window detection (`pygetwindow`) + smart downscaling.
  - **Auto Vision Routing**: fast **Gemini 2.5 Flash Vision** primary path, automatic **Local Ollama** (`qwen3.5:2b`, `llava`, etc.) fallback for offline/local use, and **Tesseract OCR** fallback.
  - Triggerable **by voice** ("look at my screen", "check for errors on screen", "read the screen") OR **one-click** from the Desktop UI's **Analyze Screen** button (renders a live preview + analysis card).
- **200+ Desktop, Developer & Productivity Tools (`Tools/`)**
  - Window management, app launching, keyboard/scroll/OCR-click automation
  - VS Code controller (file editing, symbol search, terminal commands, git operations)
  - Code fixer, code generator, website maker, PDF question solver, Excel automation, Word/Excel/PPT/Image-to-PDF conversion
  - Reminders, scheduled tasks, Windows toast notification announcements, Spotify/YouTube playback, volume/brightness control, web search, WhatsApp & Email integration
- **Zero-Terminal Desktop App (`nova_ui/`)**
  - Bundles Three.js & `livekit-client` locally (`nova_ui/vendor/`) — no external CDN dependency at startup.
  - Built-in **Assistant & API Setup** drawer lets end users enter their `GOOGLE_API_KEY`, voice (`Charon`, `Puck`, `Aoede`, `Kore`, `Fenrir`, `Zephyr`), language, and vision engine inside the app (`%LOCALAPPDATA%\NovaAssistant\.env`).
  - Launches in native desktop app mode using Chrome or Microsoft Edge (built into Windows 10/11).

---

## Project Structure

```text
.
├── agent.py                 # LiveKit Realtime agent entrypoint & background supervisors
├── prompts.py               # Conversational persona & compact rolling memory loader
├── tools.py                 # Shared runtime registry for reminders & scheduled tasks
├── requirements.txt         # Python dependencies
├── .env.example             # Environment variable template
├── assets/                  # App icons & audio assets
├── Tools/                   # Modular desktop, vision, developer & productivity tools
└── nova_ui/
    ├── index.html           # Audio-reactive 3D orbital UI + Setup & Screen Vision controls
    ├── token_server.py      # Local HTTP bridge: UI, vendor assets, LiveKit JWT, /stats, /config, /analyze-screen
    ├── nova_launcher.py     # One-click orchestrator & agent worker supervisor
    ├── nova.spec            # PyInstaller production one-folder spec
    ├── build.bat            # Windows automated build script
    ├── installer.iss        # Inno Setup Windows installer script
    ├── livekit.env          # Shared LiveKit backbone template for production builds
    └── vendor/              # Locally bundled three.min.js & livekit-client.umd.min.js
```

---

## Quick Start (Development)

1. **Create & activate virtual environment**
   ```bat
   py -3.10 -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. **Configure credentials**
   ```bat
   copy .env.example .env
   ```
   Fill in `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, and `GOOGLE_API_KEY` (plus optional `GROQ_API_KEY` for code/PDF/website tools).
3. **Launch the desktop app**
   ```bat
   python nova_ui\nova_launcher.py
   ```
   *(Or run `python agent.py dev` and `python nova_ui\token_server.py` in two terminals.)*

---

## Building the Production Desktop App (for Sharing with Others)

1. *(Optional)* If you want recipients to connect through your shared LiveKit room without creating their own LiveKit account, put your `LIVEKIT_URL`, `LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET` into `nova_ui\livekit.env` (never put `GOOGLE_API_KEY` or `GROQ_API_KEY` in `livekit.env`, and never commit filled keys to Git).
2. **Build the silent production executable:**
   ```bat
   cd nova_ui
   build.bat --silent
   ```
   Output: `dist\NovaAssistant\NovaAssistant.exe`
3. **Optional: Create a Windows Installer (`NovaAssistant-Setup.exe`):**
   Install [Inno Setup 6](https://jrsoftware.org/isdl.php) and run:
   ```bat
   "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" nova_ui\installer.iss
   ```
   Output: `output\NovaAssistant-Setup.exe`
4. **How recipients use it:**
   - Run `NovaAssistant.exe` (or install via `NovaAssistant-Setup.exe`).
   - On first launch, the in-app **Nova Control & Setup** modal prompts for their `GOOGLE_API_KEY` (and optional name/voice/vision settings), saves it to `%LOCALAPPDATA%\NovaAssistant\.env`, and starts Nova automatically.

---

## Security Notes

- Never commit `.env`, `voice.json`, `memory.json`, or filled `nova_ui/livekit.env` files.
- Rotate any previously exposed API keys before distributing builds.
- Local OCR-click tools (`Tools/click_on_text.py`) require external [Tesseract-OCR](https://github.com/UB-Mannheim/tesseract/wiki) on Windows (`C:\Program Files\Tesseract-OCR\tesseract.exe`), while `analyze_screen` works out of the box via Gemini Vision or Ollama.
