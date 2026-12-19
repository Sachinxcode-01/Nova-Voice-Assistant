## Nova Voice Assistant 2.0.0

A fast, natural voice assistant for Windows. It listens to your tone, answers quickly, and controls your desktop apps by voice.

### What's new

**Faster answers**
- Response pause cut from 450 ms to 300 ms.
- Silence wait cut to 150-800 ms.

**More human conversation**
- The agent hears your tone and matches it (affective dialog).
- 10 voice moods: neutral, calm, happy, excited, angry, stressed, sad, confused, surprised, and anxious.

**New desktop controllers**
- ByTune (8 tools)
- VLC (9 tools)
- Discord (5 tools)
- Loggy3 (5 tools)
- Telegram (12 tools)
- Improved YouTube media search

**Installer**
- Installs to `C:\Program Files\Nova Voice Assistant`.
- Adds a Start Menu entry.
- Adds an optional desktop shortcut.
- Adds an uninstall entry in Windows Settings.
- Offers to launch the app after install.

### Download

| File | Size | SHA256 |
|---|---|---|
| `NovaVoiceAssistant-Setup.exe` | 127,841,965 bytes | `0648E52125388370F5632882EBEF41921861DBC8F4B0284EC722B725040BD531` |
| `NovaVoiceAssistant-Setup.sha256.txt` | 65 bytes | hash file |
| `NovaVoiceAssistant-Setup.txt` | 1,516 bytes | release manifest |

To check the file: run `certutil -hashfile NovaVoiceAssistant-Setup.exe SHA256` in Command Prompt. It must match the hash above.

### Requirements

- Windows 10 or 11 (64-bit)
- `GOOGLE_API_KEY` environment variable. Set it in Windows, or enter it in the first-run wizard.
- Apps you want to control by voice: Spotify, ByTune, VLC, Discord, Loggy3, Telegram. Install them first.
- Optional: Google Chrome. The interface opens in Chrome app mode.

### How to install

1. Download `NovaVoiceAssistant-Setup.exe`.
2. Check the SHA256 hash (see above).
3. Double-click the file.
4. Click **Yes** when Windows asks for permission.
5. Follow the wizard. Keep the desktop shortcut box checked if you want a shortcut.
6. Click **Finish**. The app starts.
7. On first run, enter your `GOOGLE_API_KEY` in the wizard, or set it as a Windows environment variable before you start the app.
8. Allow microphone access when Windows asks.

### First run

- The wizard opens in Chrome or in your web browser.
- The wizard sets up your voiceprint and voice settings.
- The terminal shows live status, chats, and tool calls.

### Uninstall

Open **Settings > Apps > Installed apps**, find **Nova Voice Assistant**, and click **Uninstall**. Or run the uninstaller in `C:\Program Files\Nova Voice Assistant`.

### Notes

- The installer is not code-signed yet. Windows SmartScreen may show a warning. Click **More info > Run anyway** if you trust the file.
- The shared LiveKit server is bundled. The default voice is Gemini Native Audio (Charon).
