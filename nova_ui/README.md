# Nova · VADRYK — Voice UI

A luxury, audio-reactive web UI for the existing **Nova 5.0 VADRYK** LiveKit voice agent.
It is a **separate client** that joins Nova's LiveKit room — it does **not** modify, import,
or run any of your agent code (`agent.py`, `Tools/`, `prompts.py` are untouched).

The centrepiece is a gyroscopic 3D orbital core that reacts in real time, wrapped in a
crimson command dashboard (system monitor, voice engine, live session, performance modes):

| State | Look |
|-------|------|
| **Standby** | deep crimson, slow breathing orbit |
| **Listening** | hot crimson/pink; rings expand, wavefronts pulse, bars react to **your mic** |
| **Thinking** | magenta/violet; rings spin with intent, travelling-wave spectrum |
| **Speaking** | warm rose/amber; spectrum + energy rings react to **Nova's audio** |

---

## Files

- `index.html` — the entire UI (Three.js + livekit-client from CDN). Self-contained.
- `token_server.py` — serves the UI and mints LiveKit tokens. Python **standard library only**, zero installs.
- `nova_launcher.py` — the one-click orchestrator: starts the agent + token server and opens Chrome auto-connected. Runs as a plain script today and becomes the `.exe` when frozen.
- `nova.spec` — PyInstaller build spec that produces `NovaAssistant.exe`.
- `build.bat` — builds the exe end-to-end (venv → deps → PyInstaller). **Windows only.**
- `installer.iss` — Inno Setup script that packages the exe into `NovaAssistant-Setup.exe`.
- `README.md` — this file.

---

## Run it (2 terminals)

**1 — start Nova (as you already do):**

```bash
cd ..                 # project root, where agent.py lives
python agent.py dev
```

**2 — start the UI + token server:**

```bash
cd nova_ui
python token_server.py
```

Your browser opens **http://localhost:8787** automatically. Click **Connect**, allow the
microphone, and talk. That's it.

> **Use `http://localhost`, not the `file://` path.** Browsers only grant microphone access
> in a "secure context", and `localhost` counts. Double-clicking `index.html` will load the
> visuals but the mic (and therefore live listening) won't work — use the server.

---

## One click: run everything (no terminals)

Instead of the two terminals above, you can run the launcher — it starts the agent, starts
the token server, and opens Chrome already connected to Nova:

```bash
cd nova_ui
python nova_launcher.py
```

What it does, in order, with no prompts:

1. loads your `.env` (LiveKit + model keys),
2. starts the token/UI server in-process (no browser of its own),
3. starts the Nova agent worker — the same as `python agent.py start` — as a child process
   (its output goes to `%LOCALAPPDATA%\NovaAssistant\logs\agent.log`),
4. finds `chrome.exe` and opens the UI in **app mode** with flags that skip the
   mic-permission prompt and the autoplay block,
5. the UI reads `?autoconnect=1` and connects to Nova automatically, reconnecting if the
   link drops (until you press Disconnect).

Close the Nova window and the agent + server are shut down with it. The launcher never edits
`agent.py` / `prompts.py` / `Tools/` — it runs `agent.py` unmodified via `runpy`.

Room/identity default to `nova-room` / `operator`; override with `NOVA_ROOM` and
`NOVA_IDENTITY` env vars.

### Why Chrome opens without any prompt

The launcher starts Chrome with a dedicated profile and these flags:

- `--app=<url>` — no tabs, no address bar, just the UI.
- `--use-fake-ui-for-media-stream` — auto-accepts the **real** microphone, so no permission
  popup. (It uses your actual mic; "fake-ui" only means the *dialog* is auto-answered.)
- `--autoplay-policy=no-user-gesture-required` — lets Nova's audio play immediately.
- `--user-data-dir=%LOCALAPPDATA%\NovaAssistant\chrome-profile` — isolates these settings
  from your normal Chrome.
- `--no-first-run --no-default-browser-check` — no "make me default" / welcome nags.

If Chrome isn't installed, it falls back to your default browser (which *will* ask for the
mic once).

---

## Build the Windows app (`NovaAssistant.exe`)

> **Must be built on Windows.** PyInstaller cannot cross-compile — a Windows `.exe` has to be
> produced on a Windows machine with your dependencies installed. (This is why I could not
> produce the binary for you here; the steps below do it on your PC.)

```bat
cd nova_ui
build.bat
```

`build.bat` creates a venv, installs `requirements.txt` + PyInstaller, removes any previous
build, and runs `nova.spec`. Result: `dist\NovaAssistant\NovaAssistant.exe` (a one-folder
build — ship the whole `NovaAssistant` folder, or use the installer below). Double-click the
exe and Nova comes up in Chrome, connected.

> **Build only from `nova_ui\nova.spec`.** The root `NovaAssistant.spec` / `agent.spec` are
> deprecated stubs that intentionally abort — an earlier build from the root spec produced a
> broken exe (it froze `agent.py` alone with no UI, token server, `Tools\`, or `.env`
> bundled). `build.bat` always uses the correct spec; if you run PyInstaller by hand, point it
> at `nova_ui\nova.spec`. Delete any old `dist\NovaAssistant` from the bad build first (or just
> run `build.bat`, which now does it for you).

The app icon is taken from `nova_ui\nova.ico` if present, otherwise `assets\icon_nova.ico`
(which exists in this project), so the exe and installer ship with a real icon automatically.

**First run tip:** `nova.spec` defaults to a **console** build so you can see errors on the
first builds. Once it launches cleanly, build the silent, no-window production app with:

```bat
build.bat --silent
```

(equivalently, `set NOVA_CONSOLE=0` before running PyInstaller). No file edits needed — the
spec reads `NOVA_CONSOLE` at build time.

---

## Make the installer (`NovaAssistant-Setup.exe`)

1. Build the exe (above).
2. Install **Inno Setup** (https://jrsoftware.org/isdl.php).
3. Build the installer:

```bat
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" nova_ui\installer.iss
```

Result: `output\NovaAssistant-Setup.exe`. It installs to Program Files, adds Start-Menu (and
optional desktop) shortcuts, offers an **auto-start at login** checkbox, and registers a
proper uninstaller. Per-user data (Chrome profile, logs) lives in
`%LOCALAPPDATA%\NovaAssistant` and is removed on uninstall.

---

## How the live reactivity works

- The token server signs a LiveKit join token with your `LIVEKIT_API_KEY` / `LIVEKIT_API_SECRET`
  (read from the `.env` next to `agent.py`). The secret **never** reaches the browser.
- The UI connects to `LIVEKIT_URL`, publishes your mic, and subscribes to Nova's audio.
- `livekit-agents` publishes the agent's state on the participant attribute
  `lk.agent.state` (`listening` / `thinking` / `speaking`). The UI reads it and switches
  visuals. If your version doesn't publish it, the UI falls back to detecting Nova's audio
  for the speaking state.
- The visualizer taps the real mic and agent audio through the Web Audio API, so the bars,
  energy rings and particles move to actual sound.
- Live captions appear if the agent publishes transcriptions (event **or** text stream).

**Rooms & dispatch:** connect to any room name (default `nova-room`, editable in Settings).
On LiveKit Cloud, a running agent worker is dispatched to new rooms automatically, so Nova
joins the room you open. If Nova doesn't appear, confirm the worker is running and that
agent dispatch is enabled for your project.

---

## Dashboard panels — what's real vs. cosmetic

I'd rather you know exactly what each panel is actually doing.

- **System Monitor (real).** CPU %, per-core clock (GHz), RAM %, uptime and process count come
  from real host telemetry via the server's `/stats` endpoint (backed by `psutil`, which is
  vendored in the repo). GPU util/temp is real **only on NVIDIA** machines with `nvidia-smi`
  on `PATH`; otherwise it shows `n/a`. CPU temperature is frequently unavailable on Windows and
  will show `n/a` — that's an OS/driver limitation, not a bug. If the token server isn't the
  page's origin, the monitor reads from the **Token server URL** in Settings.
- **Voice Engine (real input, honest label).** The circular spikes + waveform are driven by your
  **actual microphone** through the Web Audio API. **Mic boost** scales the *visualization
  sensitivity and core reactivity only* — it does **not** change the audio Nova receives (the
  captured/transmitted signal is untouched). **Audio input source** genuinely switches the mic
  device (`room.switchActiveDevice`) while connected.
- **Live Session (depends on the agent).** Transcripts appear only if your agent publishes
  transcriptions (LiveKit transcription event or `lk.transcription` text stream). The **text
  box** sends a message to the room (`sendText`, topic `lk.chat`); Nova replies by voice, and
  typed input only produces a reply if the agent is set up to read chat. This is honest by
  design — the UI can't invent a text-reply path the backend doesn't expose.
- **Performance modes (cosmetic).** Silent / Balanced / Performance / Turbo scale the
  visualizer's intensity only. They do not change model, latency, or audio quality — they're a
  visual "gain" control, nothing more.

---

## Demo mode (no agent needed)

Click the **demo** button (the clock-arrow icon next to Connect) to cycle Standby → Listening
→ Thinking → Speaking with synthetic audio. Good for showing the interface off without starting
the backend. The Voice Engine panel stays quiet in demo since no mic is attached.

---

## Config

Settings (gear icon) let you set **Room**, **Identity**, and an optional **Token server URL**
(leave blank when opened from this server). Preferences persist in the browser.

Environment overrides for the server: `PORT` (default 8787), `HOST` (default 127.0.0.1),
`TOKEN_TTL` seconds (default 21600), `NO_BROWSER=1` to skip auto-opening.

---

## ⚠ Security & known limitations

Read this before shipping the app to another PC. I'd rather be blunt than have you find these
the hard way.

**Live keys in `.env`.** Your `.env` contains **live** API keys (LiveKit, OpenAI, Anthropic,
Google, Groq, Mistral, NVIDIA, and others) and was shared inside this folder. **Rotate all of
them** and keep `.env` out of any archive or repo. The UI keeps the LiveKit secret server-side,
but the keys in the file are already exposed to anyone who has this folder.

**Production credentials model (LiveKit yours, model keys theirs).** The production build
bundles **only** your shared LiveKit backbone and lets each user bring their own AI model key:

- Put your real LiveKit `URL` / `API_KEY` / `API_SECRET` in **`nova_ui\livekit.env`** before
  building. `nova.spec` bundles *that* file (not the full `.env`), so every user connects
  through your LiveKit project with zero setup.
- Each **user** supplies their own model key (OpenAI / Google / Anthropic / Groq / Mistral /
  NVIDIA — whichever Nova's agent is configured for) on their own machine, either as a Windows
  environment variable or in a `.env` dropped next to the installed `NovaAssistant.exe`.
- Priority is: a real OS environment variable beats every file; a user `.env` next to the exe
  beats the bundled `livekit.env`. So users never override your LiveKit backbone by accident,
  but they always provide their own model usage (and pay for it).

Setting a model key as a Windows environment variable (persists across reboots; open a **new**
terminal afterward):

```bat
setx OPENAI_API_KEY "sk-..."
```

or via *Start → "Edit environment variables for your account" → New*.

**Anyone with the exe can still extract the bundled LiveKit keys.** That's acceptable for a
shared backbone (they can only reach your LiveKit rooms), but rotate them in the LiveKit
dashboard if the exe leaks beyond your intended users. **Never** put model keys in
`livekit.env` — they would ship to everyone.

*Personal single-machine build instead?* If you want one self-contained exe with **all** your
keys inside (extractable), swap the `data(...livekit.env)` line in `nova.spec` back to
`data(os.path.join(ROOT, ".env"))`. There's a note in the spec at that line.

**The frozen agent is the fragile part — expect 1–3 build iterations.** The agent pulls in a
large native stack (opencv, pywin32, pycaw/comtypes, pandas, reportlab, pdfplumber, mss, the
LiveKit + Google realtime plugins, and ~25 `Tools/` modules). PyInstaller can miss modules that
are imported dynamically. If the app starts but a feature errors with `ModuleNotFoundError` (see
`agent.log`), add the named module to `hiddenimports` in `nova.spec` and rebuild. This is normal
for a stack this size; the UI/launcher path is solid, but I can't guarantee every one of the
~180 tools freezes cleanly on the first try — and I **could not test the build here** (no Windows
build machine in this environment), so the first real test is on your PC.

**OCR needs Tesseract installed separately.** `pytesseract` is only a wrapper — it calls the
external **Tesseract-OCR** binary, which pip cannot bundle. On a fresh PC, OCR-based tools
(`read_screen_text`, `click_on_text`, image text extraction) won't work until Tesseract is
installed and on `PATH`. Everything else runs without it.

**Desktop-automation tools assume your PC.** Many tools drive *the machine they run on*
(windows, clipboard, Spotify/WhatsApp apps, screen). On another person's PC they act on *that*
PC and need those apps present. That's inherent to the agent, not the packaging.

**Windows SmartScreen / Authenticode code signing.** Unsigned builds trigger "Unknown publisher"
warnings in SmartScreen. Both `nova_ui\nova.spec` and `nova_ui\build_installer.bat` /
`nova_ui\installer.iss` automatically sign the exe, uninstaller, and installer via `signtool.exe`
when `NOVA_SIGN_PFX` (+ optional `NOVA_SIGN_PASS`) or `NOVA_SIGN_THUMBPRINT` is set in the build
environment (timestamp server configurable via `NOVA_SIGN_TIMESTAMP`).

**Model/network still required.** The app is "zero-setup" for the *user*, not offline — Nova
still needs network access and valid keys to reach LiveKit and the model.

