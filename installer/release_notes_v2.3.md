## Nova Voice Assistant v2.3

Major desktop assistant release bundling **433 Windows automation tools** (102 `Tools/*.py` modules), updated SolidJS + WebGL2 UI, hardened security/privacy controls, and verified PyInstaller + Inno Setup 6 packaging. Keeps the single original LiveKit Gemini voice locked to **`Leda`**.

### Highlights since v2.2

**New Tools & Capabilities**
- **Instagram voice control (`Tools/instagram_control.py`):** full voice-driven Instagram actions with `safety_gate` mode guards.
- **Live Cricket (`Tools/live_cricket.py`):** live scores, scorecards, summaries, alert watcher, and bundled `espncricinfo` fallback inside the frozen EXE.
- **Zero-reconnect tool packs & Follow Me handoff (`Tools/tool_packs.py`, `Tools/follow_me.py`):** compact tool mode and seamless phone handoff.
- **Universal & Video AI Summarizers (`Tools/universal_summarizer.py`, `Tools/video_summarizer.py`):** summarize PDF, image, audio, DOCX, Excel, PPTX, URL, text, YouTube, and local videos with flashcard sync.
- **System Settings & Date Calculator (`Tools/system_settings.py`):** Windows system settings controller and accurate date-difference calculation.
- **Live Audio Hub (`Tools/live_audio_hub.py`):** live system/mic audio listener, phone voice PWA tab, and live AI-to-AI chat.
- **Antigravity IDE/App/CLI control (`Tools/antigravity_controller.py`), Widget Forge, Screen Peeler, Smart Dropzone & Wormhole Tunnel.**
- **Student Progress & SM-2 Flashcards (`Tools/student_progeess.py`):** hardened task persistence and `tomorrow` date parsing.

**Humanlike Presence, Realism & Voice Quality**
- Unified `HumanCore` coordinator, prompt budgeter, SQLite WAL hardening, `ProactiveObserver`, and `EpisodicMemory`.
- Procedural sound cues, local Leda filler WAVs, dynamic speaking pace, `group_speaker` with Boss lock & guest privacy shield, banter calibrator, daily rituals, and real-time situational truth verification.
- Updated Voice HUD layout, safety-bar drawer offsets, animated NOVA ASCII console startup, clean aligned turn logs, and leaked tool-tag stripping.

**Reliability, Security & Packaging Fixes**
- Updated `nova_ui/nova.spec` to bundle `espncricinfo` alongside all 102 `Tools/*.py` modules while excluding secrets (`.env`, `livekit.env`, `memory.json`, `voice.json`, `vault.dpapi`, `user_preferences.json`).
- Bumped installer and bridge `APP_VERSION` to `2.3` (`nova_ui/installer.iss`, `nova_ui/token_server.py`).
- Fixed stale assertion in `tests/test_group_speaker.py` to match the shortened `get_time_info` guard message.
- Rebuilt `nova_ui/dist`, `NovaVoiceAssistant.exe`, and `NovaVoiceAssistant-Setup.exe` (`lzma2/max`).

### Verification
- `pytest tests`: **445/445 passed** (`444 passed` full run + `11/11` in `tests/test_group_speaker.py` after assertion fix)
- `ruff check` (`E9,F63,F7,F82`): **All checks passed**
- `nova_ui`: `tsc --noEmit` + `vite build` passed
- `token_server.py` live smoke test: `/health` (`200`, `appVersion: "2.3"`), `/` & `/ultron` (`200`), bad-origin `403`, unauth `/token` `401`
- Bundle secret audit: **0 forbidden files** in `dist/NovaVoiceAssistant`

### Download

| File | Size | SHA-256 |
|---|---|---|
| `NovaVoiceAssistant-Setup.exe` | 198,086,083 bytes (188.9 MB) | `F771881ED6257E9B576412FA909810C38E2C6040023AFD8359DF11174A5BC765` |
| `NovaVoiceAssistant.exe` (inside installer) | 40,047,802 bytes (38.2 MB) | `EEB24439432C9DE120FE92EFCC863BCC74CED68AB96394877BDDD0AA08EC3238` |
| `NovaVoiceAssistant-Setup.sha256.txt` | hash file | SHA-256 verification file |
| `NovaVoiceAssistant-Setup.txt` | release manifest | build manifest |

Verify download integrity in PowerShell:
```powershell
Get-FileHash .\NovaVoiceAssistant-Setup.exe -Algorithm SHA256
```

### Requirements
- Windows 10 or 11 (64-bit)
- `GOOGLE_API_KEY` (entered in the first-run setup wizard or Windows environment variables)
- LiveKit configuration via `LIVEKIT_TOKEN_ENDPOINT` or your own LiveKit keys (`livekit.env` is intentionally not bundled in public builds)
- Optional: Ollama (local AI), Tesseract-OCR (OCR screen clicks), ByTune, Spotify, VLC, Discord, Telegram

### Notes
- The installer is not code-signed yet; Windows SmartScreen may show a warning (**More info -> Run anyway**).
