# Nova AI (Kotlin) Architecture & Folder Guide

This document defines the clean, feature-and-app folder structure inside `nova_kotlin/app/src/main/kotlin/com/nova/assistant/`.

## Core Principles

1. **AndroidManifest stability** — Core OS entrypoints (`MainActivity`, `NovaApp`, `service/`, `reminders/ReminderReceiver`, `widget/NovaHomeWidget`) stay in their manifest-registered packages so existing installs upgrade seamlessly.
2. **Per-App Automation Modules (`apps/`)** — Complex app-specific workflows (search bars, viewId heuristics, multi-step UI polling, deep-link normalization) live in dedicated controllers under `apps/<app_name>/`.
3. **Self-Contained Security & Verification (`verification/`, `safety/`)** — Face detection, liveness heuristics, Camera2 silent verification, DSP voiceprint extraction, WAV clip playback, and salted SHA-256 PIN hashing live in focused zero-dependency classes.
4. **All Biometrics Stay On-Device** — Photos, face signatures, `.wav` training clips, and intruder snapshots live strictly in `filesDir/owner_verification/` with `android:allowBackup="false"`.

## Folder Map

| Folder | Responsibility |
|---|---|
| `apps/whatsapp/` | `WhatsAppController` — WhatsApp & WA Business detection, `+91` E.164 normalization, Accessibility search, and Send button auto-tap |
| `actions/` | `AndroidActionsController` & `ExtendedDeviceController` — Calling, SMS, Email, Maps, Spotify, YouTube, Instagram, Snapchat, LinkedIn, Telegram, Shopping, System toggles |
| `accessibility/` | `UiTreeExtractor` (exposes `text`, `desc`, `viewId`, `bounds`, `editable`, `clickable`) & `DeviceActionExecutor` |
| `verification/` | `OwnerFaceDetector` (detection + liveness + side-by-side AI compare), `OwnerVoiceDetector` (DSP + WAV writer + waveform), `SilentCameraVerifier` (Camera2), `VoiceClipPlayer` (`MediaPlayer`) |
| `safety/` | `SafetyGuardrail` (sensitive action approvals) & `OwnerSecurityManager` (salted SHA-256 PIN) |
| `data/` | `NovaConfigStore` (KeyStore AES-256-GCM), `NovaHistoryStore` (atomic JSON), `OwnerVerificationStore` (profiles, clips, audit log, lockout) |
| `voice/` | `GeminiLiveEngine` (WebSocket PCM16/24k, hardware AEC, auto voice/camera verification) & `WakeWordListener` |
| `tools/` | `NovaToolExecutor` (routes tool calls & enforces Owner Lock) & `WebIntelligenceTools` |
| `offline/` | `OfflineCommandExecutor` (instant zero-quota local commands including WhatsApp open/search/send) |
| `ui/profile/` | `UserVerificationCard` & `SpeakerVerificationPill` |

## Adding a New App Controller

1. Create `apps/<appname>/<AppName>Controller.kt`.
2. Reuse `NovaAccessibilityService` helpers (`clickByViewId`, `clickMatchingAny`, `inputIntoEditable`, `textOfViewId`).
3. Wire tool routing in `tools/NovaToolExecutor.kt` and declare the tool schema in `voice/GeminiLiveEngine.kt`.
4. Add offline phrasing (if applicable) in `offline/OfflineCommandExecutor.kt` and aliases in `launcher/AppLauncher.kt`.
5. Keep ProGuard rules updated in `app/proguard-rules.pro`.
