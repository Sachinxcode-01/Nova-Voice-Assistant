## Nova Voice Assistant 2.1

A fast, natural voice assistant for Windows. It listens to your tone, answers quickly, and controls your desktop apps by voice.

### What's new in v2.1

**Safety & Speed Upgrades**
- Added global safety gate with double-Esc abort and drive-mode takeover.
- Added instant command router with zero-LLM fast path (~20ms).
- Moved standalone `nova/` package into `Tools/nova/` with shared Win32 polling helper.
- Balanced voice latency values to avoid premature cutoff for slow speakers (250 ms default pause threshold).
- Optimized STT pipeline: VAD filter, word timestamps disabled, beam_size=1 for lower latency.

**Voice & Conversation**
- Idle follow-up: Nova asks a natural question when you stay quiet.
- Instant stop: say "stop" to interrupt Nova instantly.
- Live microphone spectrum display in console.
- Gemini link recovery for dropped connections.
- Affective dialog: Nova hears your tone and matches emotion.

**Desktop Controllers**
- ByTune, VLC, Discord, Loggy3, Telegram controllers.
- Improved YouTube media search.
- VS Code full automation suite (60+ tools).

**Installer**
- Installs to `C:\Program Files\Nova Voice Assistant`.
- Adds Start Menu entry and optional desktop shortcut.
- Adds uninstall entry in Windows Settings.
- Offers to launch the app after install.

### Download

| File | Size | SHA256 |
|---|---|---|
| `NovaVoiceAssistant-Setup.exe` | 157,077,948 bytes (149.8 MB) | `E0A8AF2F8DD5FE0FD91ACB1FF2C999A33C6AE3A056CF56A0717EBFC733790418` |
| `NovaVoiceAssistant-Setup.sha256.txt` | 65 bytes | hash file |

To check the file: run `certutil -hashfile NovaVoiceAssistant-Setup.exe SHA256` in Command Prompt.

### Requirements

- Windows 10 or 11 (64-bit)
- `GOOGLE_API_KEY` environment variable. Set it in Windows, or enter it in the first-run wizard.
- Apps you want to control by voice: Spotify, ByTune, VLC, Discord, Loggy3, Telegram. Install them first.
- Optional: Google Chrome. The interface opens in Chrome app mode.

### First run

- The wizard opens in Chrome or in your web browser.
- The wizard sets up your voiceprint and voice settings.
- The terminal shows live status, chats, and tool calls.

### Uninstall

Open **Settings > Apps > Installed apps**, find **Nova Voice Assistant**, and click **Uninstall**. Or run the uninstaller in `C:\Program Files\Nova Voice Assistant`.

### Notes

- The installer is not code-signed yet. Windows SmartScreen may show a warning. Click **More info > Run anyway** if you trust the file.
- The shared LiveKit server is bundled. The default voice is Gemini Native Audio (Leda).