## Nova Voice Assistant 2.2

A major reliability, latency, and desktop media-control release for Windows. Keeps the single original LiveKit Gemini voice locked to **`Leda`**.

### What's updated in v2.2

**Latency, Stability & Honest Timing Fixes**
- Fixed latency reporting in `agent.py` where background noise/echo kept resetting `speech_end` (hiding multi-second delays as `0.1s–0.4s`). Now tracks `user_final_at` on real final transcripts alongside VAD `speech_end`, prints `from_transcript=...` whenever they diverge, and logs stalled/cancelled `thinking` turns.
- Raised mic RMS floor (`0.015` -> `0.025`) to reduce noise/echo resets.
- Tuned VAD and barge-in settings (`START_SENSITIVITY_LOW`, `END_SENSITIVITY_HIGH`, `prefix_padding_ms=120`, default `NOVA_PAUSE_MS=450`, `interruption.min_duration=0.45`) to stop background sounds from cancelling replies and tool calls.
- Kept LiveKit Gemini voice strictly locked to **`Leda`**.

**Full ByTune 1.3.x Control Overhaul (`Tools/bytune.py`)**
- Fixed broken shortcuts — replaced invalid `Ctrl+K`/`Ctrl+L`/`Ctrl+Right`/`Ctrl+Left` with verified ByTune shortcuts:
  - Search: `Ctrl+F` (or `/`) + UIA click on result Play button
  - Play / Pause: state-aware UIA `"Play"`/`"Pause"` check (won't accidentally toggle wrong way), fallback `Space`
  - Next / Skip: `Shift+Right` | Previous: `Shift+Left`
  - Lyrics: `L` | Queue: `Q` | Shuffle: `S` | Repeat: `R` | Mute: `M` | Seek: `Left` / `Right` (±5s)
- Added new voice tools registered in `agent.py`: `bytune_like_song` (toggle heart/like on current song), `bytune_lyrics`, `bytune_toggle_shuffle`, `bytune_toggle_repeat`, `bytune_open_queue`, `bytune_mute`, `bytune_seek`, plus shuffle support in `bytune_play_liked`.
- Added Unicode clipboard paste for Hindi/regional song names and honest status reporting instead of fake success strings.
- Removed hardcoded developer path; dynamically discovers `%LOCALAPPDATA%\Programs\ByTune\ByTune.exe` on any Windows user PC.

**Non-Blocking Media & App Controllers**
- Eliminated blocking `time.sleep()` calls inside `async def` tools across `bytune.py`, `spotify.py`, `vlc.py`, `discord.py`, and `loggy3.py` (using `await asyncio.sleep()` + `await asyncio.to_thread()`), preventing LiveKit `job executor is unresponsive` stalls.
- Reused safe Win32 window activation (handles minimized windows and focus locks).
- Removed hardcoded `C:\Users\kalin\...` paths from `bytune.py`, `loggy3.py`, and `telegram.py`.
- Fixed `vlc_next`/`vlc_previous` (`press('n')`/`press('p')`) and `spotify_pause` window activation.

**Vision, Text Chat & Pilot Model Fixes (404 Fix)**
- Updated deprecated `gemini-2.5-flash` defaults to `gemini-3.5-flash-lite` (with automatic fallback chain: `gemini-3.5-flash-lite` -> `gemini-flash-latest` -> `gemini-3.5-flash`) across:
  - `Tools/screen_analyzer.py` (also fixed misleading error message that blamed missing `GOOGLE_API_KEY` on 404 errors)
  - `Tools/camera_analysis.py`
  - `nova_ui/token_server.py` (text chat, Pilot mode, status default)
  - `Tools/cloud_router.py` (Gemini provider defaults)

**New Features, Vision/Latency Refinements & UI Polish (updated 2026-12-22)**
- **Notification polling stall fix (`Tools/notification_monitor.py`)**: Switched to fast lock-free `wpndatabase.db` SQLite reads first (`~21–58 ms` vs `~24.6 s` with `winrt` + `asyncio.run()`), eliminating worker-thread starvation and repeating `IocpProactor` logs.
- **OpenRouter Vision fix (`Tools/screen_analyzer.py`, `Tools/camera_analysis.py`, `Tools/cloud_router.py`, `nova_ui/token_server.py`)**: Replaced retired `google/gemini-2.5-flash` (404) with `google/gemini-2.5-flash-lite` + fallback chain (`google/gemini-2.5-flash-lite` -> `google/gemini-3.1-flash-lite` -> `google/gemini-3.5-flash-lite`), persistent `httpx` keep-alive client, working-model caching, faster camera warmup (`4 -> 2`), and tighter spoken-response token limits.
- **Latency & warning fixes (`agent.py`)**: Removed unsupported `tool_choice="none"` in idle follow-up calls, cleared stale `speech_end`/`user_final_at`/`generation_at` markers on cancelled turns and gaps `> 15 s`, and tuned `temperature=0.65` / `max_output_tokens=512`.
- **Natural, direct spoken replies (`prompts.py`)**: Removed prompt label priming so intent and tone are processed internally without verbalizing labels like `"Greeting"` or `"Satisfaction"`; expanded `sanitize_spoken_reply()` to strip accidental meta-labels.
- **Faster window focus (`Tools/manage_windows.py`)**: Replaced the slow Alt+Tab loop with direct Win32 restore + Alt-tap + `SetForegroundWindow` and concise English status strings.
- Added browser automation, calendar brief, cloud router, memory bank, local store, PC maintenance, pilot runner, security recon leash, and voice ID modules under `Tools/`.
- Updated SolidJS Workspace & Voice HUD components (including 4 WebGL2 UI editions), `token_server.py`, `nova_launcher.py`, `security_vault.py`, `win32_input.py`, and installer specs.
- Verified SolidJS UI build (`vite build`), TypeScript (`tsc --noEmit`), live `token_server` endpoints, and headless Chrome rendering (`/ultron`, zero console/page errors).

**Tests**
- Added regression tests in `tests/test_bytune_and_vision.py` (OpenRouter defaults/retired-model skip, `sanitize_spoken_reply()` label stripping, fast notification path, `tool_choice` removal).
- Verified `67/67` unit tests passing (`unittest discover -s tests`) and `5/5` production polish tests passing (`tests/test_production_polish.py`).

### Download

| File | Size | SHA-256 |
|---|---|---|
| `NovaVoiceAssistant-Setup.exe` | 214,042,966 bytes (~204.1 MB) | `52DFB44BDAD88A7E6C5C359DAFEBA3AAD57B4A7B070AA639562F31795DB20D75` |
| `NovaVoiceAssistant.exe` (inside installer) | 29,316,358 bytes (~28.0 MB) | `44113C8255295A78A3F97C8492B42245223D8DA0647DFACE11E43DB7BD9F799C` |
| `NovaVoiceAssistant-Setup.sha256.txt` | 117 bytes | hash file |
| `NovaVoiceAssistant-Setup.txt` | 729 bytes | release manifest |

Verify download integrity in Command Prompt or PowerShell:
```powershell
Get-FileHash .\NovaVoiceAssistant-Setup.exe -Algorithm SHA256
```

### Requirements

- Windows 10 or 11 (64-bit)
- Stable internet connection for LiveKit Cloud + Gemini Live voice
- `GOOGLE_API_KEY` set in Windows or entered in the first-run setup wizard (note: new keys work out of the box with `gemini-3.5-flash-lite`)
- Optional apps for voice control: ByTune, Spotify, VLC, Discord, Loggy3, Telegram

### Notes

- The installer is not code-signed yet; Windows SmartScreen may show a warning (**More info -> Run anyway**).
- The shared LiveKit connection config is bundled via `livekit.env`, and the default Gemini Live voice remains locked to **`Leda`**.
- Secrets (`.env`, `nova_ui/livekit.env`) and build outputs (`dist/`, `output/`) are excluded from Git.
