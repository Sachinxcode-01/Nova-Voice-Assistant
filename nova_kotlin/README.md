<p align="center">
  <img src="docs/assets/nova_banner.jpg" alt="Nova AI — Autonomous Android Voice Assistant" width="100%" />
</p>

<h1 align="center">Nova AI — Android (Kotlin + Jetpack Compose)</h1>

<p align="center">
  Real-time voice, vision, on-device Face & Voice ID, and autonomous Android device control powered by <strong>Gemini Live</strong>, <strong>OpenRouter</strong>, <strong>Groq</strong>, and <strong>LiveKit</strong>.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Android%2011%2B%20(API%2030–35)-38BDF8?style=flat-square" alt="Android" />
  <img src="https://img.shields.io/badge/Language-Kotlin%20%2B%20Compose-7F52FF?style=flat-square" alt="Kotlin" />
  <img src="https://img.shields.io/badge/Voice-Gemini%20Live%20(Leda)-22C55E?style=flat-square" alt="Gemini Live" />
  <img src="https://img.shields.io/badge/Security-AES--256--GCM%20%2B%20Owner%20ID-F59E0B?style=flat-square" alt="Security" />
</p>

---

## How It Works

<p align="center">
  <img src="docs/assets/nova_workflow.jpg" alt="Nova AI 4-Stage Workflow: Voice & Wake → Owner Face/Voice ID → Gemini Live Brain → Android Actions" width="100%" />
</p>

1. **Voice & Wake** — Speak naturally via the live audio-reactive orb, floating overlay, Quick Settings tile, home-screen widget, or optional `"Hey Nova"` wake listener.
2. **Owner Face & Voice ID** — Nova checks the active speaker's voiceprint continuously while listening. If a non-owner or unknown voice speaks, **Silent Camera2 auto-verification** snaps an upright front-camera frame, runs lightweight liveness/anti-spoof checks, and updates speaker permissions & alerts.
3. **Gemini Live Brain** — Bidirectional WebSocket voice (`gemini-3.8-live` / `Leda` voice) with hardware Acoustic Echo Cancellation (AEC), multi-provider text/vision failover (Gemini → OpenRouter → Groq), emotional presence, night mode, and OpenUI rich cards.
4. **Android Actions** — Executes app intents, WhatsApp contact search + auto-send, calls, SMS, Spotify, YouTube, Instagram, Telegram, LinkedIn, Snapchat, shopping apps, reminders, notes, system toggles, and Accessibility UI actions behind `SafetyGuardrail`.

---

## Key Features

### Owner Verification, Face & Voice Security
- **Trained Profile Photo & Voice Preview** — Upload a photo from Gallery or snap a selfie in **Settings → General**, record 3.5s voice training samples (multiple samples merge for higher accuracy), and **play back** the saved `.wav` training clip with a live waveform preview right inside the card.
- **Automatic Non-Owner Camera Check** — When a guest or unknown voice talks during a live session, `SilentCameraVerifier` (Camera2 front sensor, no disruptive full-screen launch) automatically checks the face against enrolled profiles with a 12s cooldown.
- **Multi-User Profiles** — Add family members or friends with their own photo, playable trained voice clip, and instant manual switcher.
- **Liveness / Anti-Spoof Heuristics** — Rejects dark, flat low-contrast, or blurry screen-replay frames using Laplacian edge variance & dynamic range checks.
- **Optional Vision AI Double-Check** — **AI Verify** stitches your enrolled reference photo and live check side-by-side and verifies identity via Gemini/OpenRouter/Groq Vision.
- **Intruder Snapshots & Failed-Attempt Lockout** — Unknown speaker frames are saved locally (`last_unknown.jpg`) for review; 3 consecutive failures trigger a 60-second temporary security lockout.
- **Owner Security PIN** — Optional 4–6 digit numeric PIN stored strictly as a **salted SHA-256 hash** to unlock Owner Lock or override lockout immediately.
- **3 Security Levels**:
  - `Relaxed` — Informs Nova who is speaking; no hard blocks
  - `Balanced` — Auto camera-checks non-owners and protects private memories & notes
  - `Strict` — Also blocks calls, SMS, WhatsApp messages, and shopping checkouts until Owner verifies via face or PIN

> **Privacy note:** Photos, face signatures, WAV training clips, voiceprints, and intruder snapshots are stored **100% locally** under `filesDir/owner_verification/` (`android:allowBackup="false"`). Nothing leaves the device unless you explicitly press **AI Verify** (using your own API key). Tapping **Clear All Local Data** wipes everything cleanly.

### WhatsApp & App Automation
- **Fixed WhatsApp Search & Auto-Send (`apps/whatsapp/WhatsAppController.kt`)**:
  - Normalizes 10-digit Indian numbers to E.164 (`91XXXXXXXXXX`) for `api.whatsapp.com` deep links
  - Supports both **WhatsApp** (`com.whatsapp`) and **WhatsApp Business** (`com.whatsapp.w4b`)
  - Searches contacts inside WhatsApp by `viewId` + text fallback when no phone number is resolved
  - Polls and **taps the Send button automatically** via Accessibility instead of leaving messages unsent in the compose box
- **Apps & OS Controls** — Fuzzy app launcher (`insta`, `wa`, `gpay`, `ytm`, `tg`, `files`, `keep`, `amazon`, `flipkart`, `myntra`, `meesho`, `jiomart`, etc.), Calling, SMS, Email, Maps, Spotify, YouTube, Instagram, Snapchat, LinkedIn, Telegram, Gallery, File Manager, Screen/Audio Recorder, System Toggles (Wi-Fi, Hotspot, Data, Bluetooth, Torch, DND, Dark Mode, Lock), and Offline Command fallback.
- **Safety Guardrail & Emergency Stop** — Financial, banking, order checkout, message, and call actions trigger confirmation prompts. Hold **Volume Down for 1.5s** anytime for `NOVA_EMERGENCY_STOP`.

---

## Project & Folder Structure

```text
nova_kotlin/
├── README.md                          # Project overview, setup, workflow & architecture
├── docs/
│   ├── ARCHITECTURE.md                # Clean feature/app folder guide & extension checklist
│   └── assets/
│       ├── nova_banner.jpg            # 16:9 README hero banner
│       └── nova_workflow.jpg          # 16:9 4-stage workflow diagram
└── app/src/main/kotlin/com/nova/assistant/
    ├── MainActivity.kt                # App entry, navigation & lifecycle sync
    ├── NovaApp.kt                     # Initializes stores & notification channel
    ├── apps/                          # App-specific automation controllers
    │   └── whatsapp/
    │       └── WhatsAppController.kt  # Search, +91 normalization, auto-send, WA Business fallback
    ├── actions/                       # Cross-app Android & extended device controllers
    ├── accessibility/                 # UI tree extraction (with viewId) & gesture/text executor
    ├── ai/                            # Multi-provider AI client (Gemini, OpenRouter, Groq)
    ├── camera/                        # Torch, camera launch & bitmap JPEG encoding
    ├── core/                          # Shared Orb/UI state & NovaSystemPrompt builder
    ├── data/                          # Encrypted ConfigStore, HistoryStore & OwnerVerificationStore
    ├── intelligence/                  # EmotionEngine, HumanPresence, NightMode & RoastManager
    ├── launcher/                      # Fuzzy app launcher & shorthand alias map
    ├── livekit/                       # LiveKit WebRTC room manager & JWT generator
    ├── notifications/                 # Smart notification reader (headphones-only option)
    ├── offline/                       # Zero-quota offline command executor
    ├── permissions/                   # Runtime & special permission checker
    ├── reminders/                     # AlarmManager reminder scheduler & receiver
    ├── routines/                      # Morning, Focus, Sleep & Battery rescue routines
    ├── safety/                        # SafetyGuardrail & salted SHA-256 OwnerSecurityManager
    ├── service/                       # Foreground Orb, Accessibility, Notif Listener & QS Tile
    ├── tools/                         # Central NovaToolExecutor & WebIntelligenceTools
    ├── verification/                  # Face ID, Liveness, Voiceprint DSP, WAV Player, Silent Camera2
    ├── vision/                        # Accessibility 720p screenshot capture
    ├── voice/                         # Gemini Live WebSocket engine & Wake Word listener
    ├── widget/                        # Android Home Screen "Ask Nova" widget
    └── ui/                            # Jetpack Compose screens grouped by feature
        ├── components/                # NovaOrb (6 editions) & glow buttons
        ├── history/                   # History, Notes, Memories & Reminders
        ├── legal/                     # Privacy, Terms, Guide & Open Source credits
        ├── main/                      # Voice Home, Nova AI Chat & Settings tabs
        ├── onboarding/                # Permissions & setup wizard
        ├── openui/                    # Interactive OpenUI card renderer
        ├── profile/                   # UserVerificationCard & SpeakerVerificationPill
        ├── shadcn/                    # Flat zinc-dark design system primitives
        ├── splash/                    # Launch splash screen
        ├── theme/                     # ShadcnTokens & color themes
        └── vision/                    # Vision & screen control dashboard
```

---

## Setup Guide

### Prerequisites
- **Android Studio** (or JDK 17+) & **Android SDK 35** (`minSdk = 30`, Android 11+)
- **Google Gemini API key** (required for direct Gemini Live voice & vision)
- *(Optional)* **OpenRouter** / **Groq** API keys or a deployed `nova_backend/` HTTPS endpoint

### 1. Configure Local SDK & Build
Ensure `nova_kotlin/local.properties` points to your Android SDK:
```properties
sdk.dir=C:\\Users\\<you>\\AppData\\Local\\Android\\Sdk
```

Build the debug APK:
```powershell
cd nova_kotlin
.\gradlew.bat assembleDebug
```
Output APK:
```text
nova_kotlin/app/build/outputs/apk/debug/app-debug.apk
```

Build a release APK (requires `key.properties` + keystore; LiveKit secrets are stripped automatically from release builds):
```powershell
.\gradlew.bat assembleRelease
```

### 2. First-Run App Setup (On Phone)
1. Install `app-debug.apk` on your Android 11+ phone.
2. Grant **Core Permissions**: Microphone, Camera (for auto face verification), Display Over Other Apps (floating orb), Contacts (for calling & WhatsApp lookup), and Notifications.
3. Enable **Accessibility Service → Nova AI** *(required for WhatsApp in-app search, auto-send, Quick Settings toggles, and screen reading)*.
   - On Android 13+ sideloaded APKs: **App Info → ⋮ → Allow restricted settings** first.
4. Open **Settings → Keys** and paste your **Google API Key** (encrypted on-device via Android KeyStore AES-256-GCM).
5. Open **Settings → General → Owner Verification & Security**:
   - Upload a clear face photo or snap a **Selfie**
   - Tap **Train Voice** and speak clearly for 3.5 seconds (play back the saved waveform clip to verify!)
   - *(Optional)* Set a 4–6 digit **Owner Security PIN** and pick `Relaxed`, `Balanced`, or `Strict` mode.

### 3. Example Voice & Offline Commands
| Command | What Nova Does |
|---|---|
| `"Open WhatsApp"` | Launches WhatsApp (or WhatsApp Business) |
| `"Search Rahul on WhatsApp"` | Opens WhatsApp, focuses search bar & filters chats |
| `"Send WhatsApp message to Rahul saying I'll reach in 10 min"` | Normalizes phone or searches chat, fills message & taps Send |
| `"Who am I?"` / `"Am I verified?"` | Calls `check_speaker_status` and reports live owner/guest ID |
| `"Turn on hotspot"` / `"Lock screen"` | Toggles Quick Settings tile or locks via Accessibility |
| `"Play Believer on Spotify"` | Deep-links straight to Spotify search |
| `"Search sneakers on Flipkart"` | Opens Flipkart search results |

---

## Security & Privacy Notes

- **API keys** are encrypted at rest with Android KeyStore **AES-256-GCM**.
- **Owner PINs** are stored as **salted SHA-256 hashes** (never plaintext).
- **Biometric note:** The built-in face (`FaceDetector` + normalized 16×16 crop/histogram + heuristic liveness) and DSP voiceprint matchers are **fast, zero-dependency convenience verification layers**, not cryptographic hardware biometrics (like Class 3 StrongBox Face ID). Use **Strict** mode with a PIN or **AI Verify** when stronger verification is needed.
- **Release hygiene:** Never commit `local.properties`, `key.properties`, `*.jks`, `.env`, or `livekit.env`.
