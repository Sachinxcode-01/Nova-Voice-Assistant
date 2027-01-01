export type OrbPreviewState = 'idle' | 'listen' | 'hard' | 'tool' | 'speak';

export interface OrbStateSpec {
  id: OrbPreviewState;
  label: string;
  telemetry: string;
  morph: number;
  ring: number;
  spin: number;
  ripple: number;
  energy: number;
}

export interface NovaThemeSpec {
  id: string;
  label: string;
  hex: string;
}

export interface TraceStep {
  actor: string;
  detail: string;
  muted?: boolean;
}

export interface PinnedMoment {
  id: string;
  title: string;
  summary: string;
  source: string;
  pipeline: string;
  fallback: string;
  latencyLabel: string;
  controlLabel: string;
}

export interface ToolModuleItem {
  file: string;
  purpose: string;
}

export interface ToolCategory {
  id: string;
  label: string;
  command: string;
  response: string;
  toolCall: string;
  modules: ToolModuleItem[];
}

export interface VoiceProfile {
  name: string;
  character: string;
  languages: string;
  engine: string;
  audioPath: string;
  sampleTranscript: string;
}

export interface SecurityLayer {
  title: string;
  description: string;
  source: string;
}

export const RELEASE_URL =
  'https://github.com/Sachinxcode-01/Nova-Voice-Assistant/releases/latest';
export const DIRECT_INSTALLER_URL =
  'https://github.com/Sachinxcode-01/Nova-Voice-Assistant/releases/latest/download/NovaVoiceAssistant-Setup.exe';
export const INSTALLER_FILENAME = 'NovaVoiceAssistant-Setup.exe';
export const INSTALLER_SIZE_LABEL = '263.5 MB';
export const REPO_URL =
  'https://github.com/Sachinxcode-01/Nova-Voice-Assistant';
export const ANDROID_REPO_URL =
  'https://github.com/Sachinxcode-01/nova-android';
export const ANDROID_RELEASE_URL =
  'https://github.com/Sachinxcode-01/nova-android/releases/latest';
export const ANDROID_APK_URL =
  'https://github.com/Sachinxcode-01/nova-android/releases/download/v2.2.4/Nova-AI-v2.2.4-release.apk';
export const ANDROID_APK_FILENAME = 'Nova-AI-v2.2.4-release.apk';
export const ANDROID_APK_SIZE_LABEL = '96.1 MB';
export const ANDROID_VERSION_LABEL = 'v2.2.4 (build 8)';
export const ANDROID_APK_SHA256 =
  '1C49D6B839723A6EDB781306C5463D94C6D2D116668168B69FFA034EB8476AAC';
export const INSTALLER_SHA256 =
  '5D1DD45E6B5C77C85B35D1075022FF8FE566170C00A6DF655AFB2261B8D14774';
export const APP_EXE_SHA256 =
  'B8C7C3EF23A53FA062AEA882D621D8DFE12F4FACA15A7AAD2B51E194A789A395';
export const CONTACT_EMAIL = 'kalinganavarsachin@gmail.com';
export const CONTACT_MAINTAINER = 'Sachin (Sachinxcode-01)';
export const CONTACT_ISSUES_URL = `${REPO_URL}/issues`;
export const CONTACT_SECURITY_URL = `${REPO_URL}/security/advisories/new`;

export const NOVA_THEMES: NovaThemeSpec[] = [
  { id: 'gold', label: 'Gold', hex: '#ffc247' },
  { id: 'ultron', label: 'Nova red', hex: '#ff2a1f' },
  { id: 'neon', label: 'Neon blue', hex: '#2f9bff' },
  { id: 'arc', label: 'Arc cyan', hex: '#3ee6ff' },
  { id: 'crimson', label: 'Crimson', hex: '#ff4d5e' },
  { id: 'emerald', label: 'Emerald', hex: '#3dffa8' },
  { id: 'violet', label: 'Violet', hex: '#b388ff' },
];

export const ORB_STATES: OrbStateSpec[] = [
  {
    id: 'idle',
    label: 'Standby',
    telemetry: 'state: idle  room: connected  mic: ready',
    morph: 0.0,
    ring: 0.0,
    spin: 0.35,
    ripple: 0.0,
    energy: 0.15,
  },
  {
    id: 'listen',
    label: 'Listening',
    telemetry: 'state: listen  stream: LiveKit WebRTC  barge-in: armed',
    morph: 0.12,
    ring: 0.0,
    spin: 0.55,
    ripple: 1.0,
    energy: 0.4,
  },
  {
    id: 'hard',
    label: 'Reasoning',
    telemetry: 'state: thinking  model: gemini-3.1-flash-live  thinking_budget: 0',
    morph: 0.92,
    ring: 0.2,
    spin: 1.65,
    ripple: 0.2,
    energy: 0.85,
  },
  {
    id: 'tool',
    label: 'Tool call',
    telemetry: 'state: tool  registry: 433 Windows modules  rings: active',
    morph: 0.38,
    ring: 1.0,
    spin: 1.25,
    ripple: 0.15,
    energy: 0.65,
  },
  {
    id: 'speak',
    label: 'Speaking',
    telemetry: 'state: speak  dialog: Native Audio Realtime  turn: live',
    morph: 0.62,
    ring: 0.0,
    spin: 0.85,
    ripple: 0.85,
    energy: 0.72,
  },
];

export const MANUAL_WORKFLOW_STEPS: TraceStep[] = [
  {
    actor: 'Window switch',
    detail: 'Alt-Tab between editor, terminal, PDF reader, and browser tabs to locate context.',
    muted: true,
  },
  {
    actor: 'Clipboard pass',
    detail: 'Copy paths, screenshots, or tables manually before pasting into separate prompts.',
    muted: true,
  },
  {
    actor: 'App automation',
    detail: 'Open Excel, WhatsApp, or email clients one by one and repeat formatting steps.',
    muted: true,
  },
  {
    actor: 'Verification',
    detail: 'Re-check Windows notifications and open windows across multiple monitors.',
    muted: true,
  },
];

export const NOVA_WORKFLOW_STEPS: TraceStep[] = [
  {
    actor: 'Voice input',
    detail: 'Speak in English, Hindi, Hinglish, or Kannada with instant barge-in and emotion/night-mode awareness.',
  },
  {
    actor: 'Screen vision',
    detail: 'screen_analyzer.py captures DPI-aware mss context with OpenRouter/Gemini Vision and Ollama fallback.',
  },
  {
    actor: 'Tool dispatch',
    detail: 'agent.py routes across 433 tools: AI Summarizers, Instagram Voice Control, Live Cricket, Follow Me Handoff, Video/PDF/Excel/Photo/Audio, Antigravity IDE, RAG, Maps, Shopping, Flashcards, and VS Code.',
  },
  {
    actor: 'Live telemetry',
    detail: '7 WebGL2 orb editions, live console panel, safety gate, and HUD drawers log every action.',
  },
];

export const PINNED_MOMENTS: PinnedMoment[] = [
  {
    id: 'voice',
    title: 'Humanlike thinking, native audio & presence',
    summary:
      'Bidirectional streaming voice runs over LiveKit WebRTC and Gemini 3.1 Flash Live with real human thinking & talking context (silent room-reading, natural thinking cadence, organic rhythm, memory weaving, self-repair), real-time emotion tracking, human presence, and automatic Night Mode (22:00–00:00) across English, Hindi/Hinglish, and Kannada.',
    source: 'agent.py  emotion_engine.py  night_mode.py  human_presence.py',
    pipeline: 'LiveKit WebRTC -> Gemini 3.1 Flash Live',
    fallback: 'Ollama + local TTS / instant router',
    latencyLabel: 'Streaming realtime',
    controlLabel: 'Space to toggle mic',
  },
  {
    id: 'vision',
    title: 'Universal AI summarizers, vision & RAG',
    summary:
      'Summarize PDFs (incl. scanned pages), photos, audio, Word, Excel/CSV, PowerPoint, YouTube/local videos, webpages, and code via Gemini with offline fallbacks — plus optional SM-2 spaced-repetition flashcards. Paired with DPI-aware mss vision, local hybrid RAG (FastEmbed + LanceDB), Maps 3D, and Flipkart/Amazon.in/AJIO shopping.',
    source: 'universal_summarizer.py  video_summarizer.py  student_progeess.py  local_rag_tool.py',
    pipeline: 'mss + FastEmbed/LanceDB -> Drawers',
    fallback: 'Ollama vision -> Tesseract OCR',
    latencyLabel: 'DPI-aware + offline RAG',
    controlLabel: 'Vision / Knowledge / Maps / Shop',
  },
  {
    id: 'continuity',
    title: 'Cross-device continuity & remote PC control',
    summary:
      'Pair your phone over local LAN using QR, TLS, SSE, and an offline-ready PWA with per-device revoke and redacted clipboard sync. Or control your PC securely from Telegram and WhatsApp with owner-only whitelists, voice notes, screenshots, and OTP/button safety approvals.',
    source: 'Tools/continuity_bridge.py  Tools/remote_bridge.py  safety_gate.py',
    pipeline: 'LAN TLS/QR PWA + Telegram/WhatsApp',
    fallback: 'Owner whitelist + 4-digit OTP / Allow-Deny',
    latencyLabel: 'Live SSE mirroring',
    controlLabel: 'Esc twice to halt',
  },
  {
    id: 'overlay',
    title: '7 WebGL2 orb editions & safety gate',
    summary:
      'Choose from 7 visualizers (Neural, Classic, Sentinel Humanoid, Aether Matrix, Heart, Quantum Prism, Singularity) paired with a 96x96 Win32 orb, live console panel, pointer ripple overlay, 4 safety modes (dry-run, background, drive, guide), and clean /ui/closing shutdown.',
    source: 'nova_ui/src/orb/  safety_gate.py  nova_ui/win32_overlay.py',
    pipeline: 'Chrome --app HUD + Win32 Tray',
    fallback: 'Global Esc x 2 + 4 safety modes',
    latencyLabel: '7 WebGL2 visualizers',
    controlLabel: 'Clean exit lifecycle',
  },
];

export const TOOL_CATEGORIES: ToolCategory[] = [
  {
    id: 'windows',
    label: 'Windows & Apps',
    command: 'Focus VS Code, dim screen to 40%, and check unread Windows notifications.',
    response: 'Focused Visual Studio Code, lowered display brightness to 40%, and read 2 toast alerts.',
    toolCall: '[TOOL] manage_windows -> time_volume_bright -> notification_monitor',
    modules: [
      { file: 'open_app.py', purpose: 'Launch local Windows applications and URLs' },
      { file: 'manage_windows.py', purpose: 'List, focus, minimize, and resize active windows' },
      { file: 'desktop_control.py', purpose: 'Mouse, keyboard, and desktop automation' },
      { file: 'click_on_text.py', purpose: 'OCR text search and coordinate click via Tesseract' },
      { file: 'notification_monitor.py', purpose: 'Read Windows toast notifications in real time' },
      { file: 'time_volume_bright.py', purpose: 'System volume, brightness, telemetry, and weather' },
    ],
  },
  {
    id: 'dev',
    label: 'Developer & VS Code',
    command: 'Generate the auth helper in src, fix the lint error, and build a preview page.',
    response: 'Wrote the module, patched the syntax error via code_handler, and scaffolded HTML/CSS/JS.',
    toolCall: '[TOOL] vscode_tools -> code_generator -> code_handler -> website_maker',
    modules: [
      { file: 'Tools/vscode_tools.py', purpose: 'Automate VS Code workspace actions and files' },
      { file: 'code_handler.py', purpose: 'Diagnose and repair failing source code' },
      { file: 'code_generator.py', purpose: 'Multi-file code generation and execution' },
      { file: 'website_maker.py', purpose: 'Scaffold multi-file HTML, CSS, and JS sites' },
      { file: 'press_key.py', purpose: 'Clipboard and keyboard shortcut dispatch' },
      { file: 'scroll_content.py', purpose: 'Smooth scrolling inside active editor panes' },
    ],
  },
  {
    id: 'docs',
    label: 'Documents & Media',
    command: 'Summarize page four of the spec PDF and convert the quarterly sheet to PDF.',
    response: 'Extracted section four answers and exported the workbook via document_converter.',
    toolCall: '[TOOL] pdf_reader -> excel_data_entery -> document_converter',
    modules: [
      { file: 'Tools/universal_summarizer.py', purpose: 'AI summarizer for PDF, photo, audio, DOCX, Excel/CSV, PPTX, URL, and code' },
      { file: 'Tools/video_summarizer.py', purpose: 'YouTube & local video AI summarizer with timestamps and offline fallback' },
      { file: 'Tools/student_progeess.py', purpose: 'Topic tracking, DOCX progress reports, and SM-2 spaced-repetition flashcards' },
      { file: 'pdf_reader.py', purpose: 'Solve questions and generate structured PDFs' },
      { file: 'excel_data_entery.py', purpose: 'Read and populate Excel workbook rows' },
      { file: 'document_converter.py', purpose: 'Convert Word, Excel, PowerPoint, and images to PDF' },
      { file: 'screen_short.py', purpose: 'Capture desktop screenshots on demand' },
      { file: 'generate_ai_image.py', purpose: 'Generate visual assets locally or via API' },
      { file: 'youtube_videos.py', purpose: 'Control Spotify and YouTube playback' },
      { file: 'Tools/bytune.py', purpose: 'Control ByTune music playback and search' },
      { file: 'Tools/vlc.py', purpose: 'Control VLC playback, volume, and fullscreen' },
    ],
  },
  {
    id: 'comms',
    label: 'Messaging & Tasks',
    command: 'Remind me at 6 PM to push the build and send the release note on WhatsApp.',
    response: 'Scheduled 18:00 reminder in tools.py hooks and queued the WhatsApp message.',
    toolCall: '[TOOL] reminder -> schedule_task -> send_whatsapp_message',
    modules: [
      { file: 'reminder.py', purpose: 'Create timed desktop reminders' },
      { file: 'schedule_task.py', purpose: 'Register recurring or scheduled local tasks' },
      { file: 'send_whatsapp_message.py', purpose: 'Dispatch WhatsApp text and media messages' },
      { file: 'send_email.py', purpose: 'Send email through Gmail SMTP' },
      { file: 'search_web.py', purpose: 'Web search, scraping, and live news headlines' },
      { file: 'file_searching.py', purpose: 'Locate local files and manage smart clipboard' },
      { file: 'Tools/discord.py', purpose: 'Control Discord mute, deafen, and screen share' },
      { file: 'Tools/telegram.py', purpose: 'Search chats, send messages, and switch chats' },
      { file: 'Tools/loggy3.py', purpose: 'Start and stop Loggy3 screen recording' },
    ],
  },
];

export const WIZARD_STEPS = [
  {
    title: 'Welcome and Identity',
    detail: 'Set your name, preferred form of address, language, voice profile, and encrypted GOOGLE_API_KEY.',
  },
  {
    title: 'Live Laptop and System Check',
    detail: 'Verify CPU, GPU, RAM, disk, battery, microphone, Gemini key, and LiveKit readiness in real time.',
  },
  {
    title: 'Talking and Commands Guide',
    detail: 'Review push-to-talk shortcuts, barge-in voice turns, and natural Windows automation phrasing.',
  },
  {
    title: 'Screen Layout Overview',
    detail: 'Inspect the Neural Orb HUD, transcript feed, Vision drawer, and Pilot status pill.',
  },
  {
    title: 'Real-Time Voiceprint Recording',
    detail: 'Record up to three microphone samples with a live RMS meter and WebM/Opus playback preview.',
  },
  {
    title: 'Ready Summary',
    detail: 'Confirm local DPAPI encryption, rolling memory storage, and enter live voice standby.',
  },
];

export const VOICE_PROFILES: VoiceProfile[] = [
  {
    name: 'Charon',
    character: 'Grounded, calm baritone suited for technical console work.',
    languages: 'English, Hindi, Hinglish, Kannada',
    engine: 'Gemini 3.1 Flash Live',
    audioPath: 'audio/voices/charon.mp3',
    sampleTranscript:
      'Hello, I am Charon. Tell me what to build or debug, and I will handle your Windows workspace cleanly.',
  },
  {
    name: 'Aoede',
    character: 'Warm, clear cadence tuned for long conversational sessions.',
    languages: 'English, Hindi, Hinglish, Kannada',
    engine: 'Gemini 3.1 Flash Live',
    audioPath: 'audio/voices/aoede.mp3',
    sampleTranscript:
      'Hi there, I am Aoede. We can switch smoothly between English, Hindi, and Hinglish whenever you like.',
  },
  {
    name: 'Kore',
    character: 'Crisp, balanced articulation for quick tool feedback.',
    languages: 'English, Hindi, Hinglish, Kannada',
    engine: 'Gemini 3.1 Flash Live',
    audioPath: 'audio/voices/kore.mp3',
    sampleTranscript:
      'Hey, I am Kore. VS Code is focused, screen brightness is at forty percent, and your alerts are ready.',
  },
  {
    name: 'Puck',
    character: 'Upbeat, agile pacing with rapid turn handoff.',
    languages: 'English, Hindi, Hinglish, Kannada',
    engine: 'Gemini 3.1 Flash Live',
    audioPath: 'audio/voices/puck.mp3',
    sampleTranscript:
      'Hey! I am Puck. Just say the word to open apps, read a PDF, or jump straight into your next task.',
  },
  {
    name: 'Fenrir',
    character: 'Deep, direct register built for focused desktop control.',
    languages: 'English, Hindi, Hinglish, Kannada',
    engine: 'Gemini 3.1 Flash Live',
    audioPath: 'audio/voices/fenrir.mp3',
    sampleTranscript:
      'I am Fenrir. Your keys stay in the local DPAPI vault, and every desktop command runs on your mark.',
  },
  {
    name: 'Zephyr',
    character: 'Light, measured tone for quiet reading and summaries.',
    languages: 'English, Hindi, Hinglish, Kannada',
    engine: 'Gemini 3.1 Flash Live',
    audioPath: 'audio/voices/zephyr.mp3',
    sampleTranscript:
      'Hello, I am Zephyr. Ready to read through your documents, check schedules, and keep things calm.',
  },
  {
    name: 'Leda',
    character: 'Default locked voice — even, warm delivery with natural Indian pacing.',
    languages: 'English, Hindi, Hinglish, Kannada',
    engine: 'Gemini 3.1 Flash Live',
    audioPath: 'audio/voices/leda.mp3',
    sampleTranscript:
      'Welcome, I am Leda. Let us walk through voiceprint calibration and get your Nova HUD ready in moments.',
  },
  {
    name: 'Orus',
    character: 'Steady, low-fatigue delivery across extended coding sessions.',
    languages: 'English, Hindi, Hinglish, Kannada',
    engine: 'Gemini 3.1 Flash Live',
    audioPath: 'audio/voices/orus.mp3',
    sampleTranscript:
      'Hi, I am Orus. I will stay concise during long coding sessions and chime in whenever you need a hand.',
  },
];

export const SECURITY_LAYERS: SecurityLayer[] = [
  {
    title: 'Windows DPAPI Vault',
    description:
      'Encrypts GOOGLE_API_KEY, GROQ_API_KEY, and sensitive credentials at rest with CryptProtectData bound to your Windows user SID, automatically migrating legacy plaintext keys.',
    source: 'nova_ui/security_vault.py',
  },
  {
    title: 'User-Only NTFS ACLs',
    description:
      'Hardens %LOCALAPPDATA%\\NovaVoiceAssistant via icacls so other local Windows accounts cannot read vault.dpapi, voiceprints, or memory.json, while logging security events.',
    source: 'logs\\security.log',
  },
  {
    title: 'Loopback Bridge & Safety Gate',
    description:
      'Binds strictly to 127.0.0.1 with Host/Origin checks and no-store headers, while safety_gate.py adds Esc × 2 abort, 4 safety modes (dry-run/background/drive/guide), and remote Allow/Deny or 4-digit OTP approvals.',
    source: 'nova_ui/token_server.py  safety_gate.py',
  },
  {
    title: 'Per-Device Room Isolation',
    description:
      'Generates a unique per-machine device_id (nova-<device_id>) so shared LiveKit Cloud infrastructure isolates every user room without cross-device collisions.',
    source: 'nova_ui/nova_launcher.py',
  },
];
