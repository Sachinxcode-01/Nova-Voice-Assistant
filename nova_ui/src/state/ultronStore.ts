import { createMemo, createSignal } from 'solid-js';
import { listen as tauriEventListen } from '@tauri-apps/api/event';
import { getTauriIpcToken, refreshTauriIpcToken } from '../main';
import {
  Room,
  RoomEvent,
  ParticipantKind,
  type RemoteParticipant,
  type RemoteTrack,
  type TrackPublication,
} from 'livekit-client';
import { extractOrbFrames } from '../lib/orbFrames';
import { computeSpectrum, silentSpectrum, smoothSpectrum, SPECTRUM_BARS } from '../lib/audioSpectrum';
import { estimatePitch, neutralTone, VoiceToneAnalyzer, type VoiceToneState } from '../lib/voiceTone';
import { DEMO_TOUR, resolveOrbState } from '../orb/orbParams';
import type { PresenceState } from '../orb/sharedWebgl';
import {
  DEFAULT_SETTINGS,
  type ApprovalItem,
  type BountyState,
  type ChatThread,
  type ContextSuggestionState,
  type DiagnosticsLogEntry,
  type DiagnosticsLogFile,
  type EffortLevel,
  type ForgedWidget,
  type MapState,
  type ModelOption,
  type OrbState,
  type Phase,
  type PilotState,
  type RagCitation,
  type RagState,
  type RemoteAlertToast,
  type RemoteAuditEntry,
  type RemoteControlStatus,
  type RoutePath,
  type SelfTestState,
  type ShoppingState,
  type SystemStats,
  type ToolFeedItem,
  type TranscriptMessage,
  type UltronSettings,
  type WakeHistoryEntry,
  type WakeSettingsState,
  type WorkspaceTheme,
} from '../types/ultron';

const SETTINGS_KEY = 'ultron.nova.settings.v1';
const CHATS_KEY = 'ultron.nova.chats.v1';
const WS_THEME_KEY = 'ultron.nova.workspaceTheme.v1';

function loadSavedSettings(): UltronSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return { ...DEFAULT_SETTINGS };
    const parsed = JSON.parse(raw) as Partial<UltronSettings>;
    const merged: UltronSettings = { ...DEFAULT_SETTINGS, ...parsed };
    if (!merged.assistantName?.trim()) merged.assistantName = DEFAULT_SETTINGS.assistantName;
    if (!merged.createdBy?.trim()) merged.createdBy = DEFAULT_SETTINGS.createdBy;
    if (!merged.ownerName?.trim()) merged.ownerName = DEFAULT_SETTINGS.ownerName;
    merged.voiceId = 'Leda';
    merged.ttsEngine = 'ultron';
    // Migrate legacy 1.05 / 1.0 defaults (no UI slider) to the calmer 0.9x pace.
    if (
      typeof merged.speakingSpeed !== 'number' ||
      !Number.isFinite(merged.speakingSpeed) ||
      merged.speakingSpeed < 0.75 ||
      merged.speakingSpeed > 1.5 ||
      merged.speakingSpeed === 1.05 ||
      merged.speakingSpeed === 1.0
    ) {
      merged.speakingSpeed = DEFAULT_SETTINGS.speakingSpeed;
    }
    if (!merged.pauseMs || merged.pauseMs < 150) merged.pauseMs = DEFAULT_SETTINGS.pauseMs;
    if (merged.pauseMs > 1500) merged.pauseMs = DEFAULT_SETTINGS.pauseMs;
    if (!merged.micSensitivity || merged.micSensitivity < 1 || merged.micSensitivity > 5) {
      merged.micSensitivity = DEFAULT_SETTINGS.micSensitivity;
    }
    if (!merged.stt || merged.stt === 'browser') {
      merged.stt = 'livekit';
    }
    if (merged.ownerLock && !merged.ownerKey) {
      merged.ownerKey = generateOwnerKey();
    }
    return merged;
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

function generateOwnerKey(): string {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID();
    }
  } catch {
    // ignore
  }
  return `nova-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

function loadSavedChats(): ChatThread[] {
  try {
    const raw = localStorage.getItem(CHATS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed) && parsed.length > 0) return parsed;
    }
  } catch {
    // ignore
  }
  return [
    {
      id: 'thread-1',
      title: 'New Chat',
      updatedAt: Date.now(),
      messages: [],
    },
  ];
}

function loadWsTheme(): WorkspaceTheme {
  const v = localStorage.getItem(WS_THEME_KEY);
  return v === 'light' || v === 'dark' || v === 'system' ? v : 'dark';
}

export interface BackendConfigInfo {
  assistantName?: string;
  creatorName?: string;
  ownerName?: string;
  userName?: string;
  callUser?: string;
  language?: string;
  voice?: string;
  geminiModel?: string;
  visionProvider?: string;
  openrouterModel?: string;
  ollamaHost?: string;
  ollamaModel?: string;
  screenUi?: string;
  notifications?: string;
  replies?: string;
  wakeWord?: boolean;
  bargeIn?: boolean;
  pauseMs?: number;
  ownerLock?: boolean;
  voiceprintEnrolled?: boolean;
  tourDone?: boolean;
}

export interface VoiceprintInfo {
  enrolled: boolean;
  modelReady?: boolean;
  voiceIdActive?: boolean;
  sampleCount: number;
  files: { name: string; bytes: number }[];
  dir: string;
  enrolledAt?: string | null;
  actualName?: string;
  callUser?: string;
}

export interface EnvSourcesInfo {
  google?: string;
  openrouter?: string;
  groq?: string;
  tavily?: string;
  youtube?: string;
  gmail?: string;
  calendar?: string;
  city?: string;
  livekit?: string;
}

export interface UpdateCheckInfo {
  ok: boolean;
  currentVersion: string;
  latestVersion: string;
  updateAvailable: boolean;
  releaseUrl: string;
  downloadUrl?: string;
  releaseName?: string;
}

export interface HealthInfo {
  ok: boolean;
  appVersion?: string;
  hasLiveKit: boolean;
  hasRemoteTokenEndpoint?: boolean;
  url?: string;
  roomName?: string;
  agentName?: string;
  hasGoogleKey: boolean;
  hasOpenRouterKey?: boolean;
  hasGroqKey: boolean;
  hasTavilyKey?: boolean;
  hasYouTubeKey?: boolean;
  hasGmail?: boolean;
  hasCalendarIcs?: boolean;
  homeCity?: string;
  envSources?: EnvSourcesInfo;
  agentRunning: boolean | null;
  agentStatus: string;
  agentError: string | null;
  envPath: string;
  modelName: string;
  uptimeStart: number;
  deviceMode: 'pc' | 'phone-linked' | 'phone-standalone';
  voiceprint?: VoiceprintInfo;
  config?: BackendConfigInfo;
}

export function friendlyErrorMessage(err: unknown): string {
  const raw = String(err ?? '').trim();
  const low = raw.toLowerCase();
  if (!navigator.onLine || /failed to fetch|networkerror|err_internet_disconnected|getaddrinfo|offline|connection refused/.test(low)) {
    return 'You appear to be offline. Check your internet connection or switch Brain Mode to Local (Ollama).';
  }
  if (/api_key_invalid|invalid api key|api key not valid|\b401\b|unauthenticated/.test(low)) {
    return 'Invalid API key. Double-check your GOOGLE_API_KEY (or provider key) in Settings and save again.';
  }
  if (/\b429\b|resource_exhausted|rate limit|quota exceeded|too many requests/.test(low)) {
    return 'Rate limit reached (HTTP 429). Wait a moment or add a fallback key (Groq / OpenRouter) in Settings.';
  }
  if (/notallowederror|permissiondeniederror|permission denied|microphone.*(denied|blocked|unavailable)/.test(low)) {
    return 'Microphone permission is blocked. Allow microphone access in Windows Settings → Privacy → Microphone and in your browser.';
  }
  return raw || 'Something went wrong.';
}

const DEFAULT_HEALTH: HealthInfo = {
  ok: false,
  hasLiveKit: false,
  hasGoogleKey: false,
  hasGroqKey: false,
  agentRunning: null,
  agentStatus: 'connecting',
  agentError: null,
  envPath: '',
  modelName: 'gemini-3.1-flash-live-preview',
  uptimeStart: Date.now(),
  deviceMode: 'pc',
};

const VALID_ROUTES: RoutePath[] = [
  '/',
  '/ultron',
  '/dashboard',
  '/data-sources',
  '/agents',
  '/logs',
  '/settings',
  '/privacy',
  '/get-started',
  '/profile',
];

function isTauriHost(): boolean {
  const w = window as unknown as { __TAURI_INTERNALS__?: unknown };
  return (
    Boolean(w.__TAURI_INTERNALS__) ||
    window.location.protocol === 'tauri:' ||
    window.location.hostname === 'tauri.localhost' ||
    window.location.origin === 'null'
  );
}

function resolveInitialRoute(): RoutePath {
  const p = window.location.pathname as RoutePath;
  if (isTauriHost() && (p === '/' || (p as string) === '/index.html')) {
    return '/ultron';
  }
  return VALID_ROUTES.includes(p) ? p : '/ultron';
}

// Signals
const [route, setRouteSignal] = createSignal<RoutePath>(resolveInitialRoute());
const [settings, setSettingsSignal] = createSignal<UltronSettings>(loadSavedSettings());
const [workspaceTheme, setWorkspaceThemeSignal] = createSignal<WorkspaceTheme>(loadWsTheme());
const [phase, setPhase] = createSignal<Phase>('idle');
const [micOn, setMicOn] = createSignal<boolean>(false);
const [followUpSec, setFollowUpSec] = createSignal<number>(0);
const [heardLive, setHeardLive] = createSignal<string>('');
const [visionOpen, setVisionOpen] = createSignal<boolean>(false);
const [mapsOpen, setMapsOpen] = createSignal<boolean>(false);
const [mapState, setMapState] = createSignal<MapState | null>(null);
const [shoppingOpen, setShoppingOpen] = createSignal<boolean>(false);
const [knowledgeOpen, setKnowledgeOpen] = createSignal<boolean>(false);
const [widgetsOpen, setWidgetsOpen] = createSignal<boolean>(false);
const [forgedWidgets, setForgedWidgets] = createSignal<ForgedWidget[]>([]);
const [ragState, setRagState] = createSignal<RagState>({
  folders: [],
  indexedFiles: 0,
  progress: { indexed: 0, total: 0, status: 'idle', currentFile: '' },
  citations: [],
  lastQuery: '',
});
const [remoteStatus, setRemoteStatus] = createSignal<RemoteControlStatus>({
  running: false,
  telegram: 'offline',
  telegramLabel: 'Offline',
  telegramConfigured: false,
  whatsapp: 'offline',
  whatsappLabel: 'Offline',
  whatsappConfigured: false,
  audit: [],
});
const [remoteAlert, setRemoteAlert] = createSignal<RemoteAlertToast | null>(null);
const [shoppingState, setShoppingState] = createSignal<ShoppingState>({
  query: '',
  stores: ['flipkart', 'amazon', 'ajio'],
  products: [],
  cartItems: [],
  priceWatches: [],
  orders: [],
  lastAlerts: [],
  ts: 0,
});
const [activityOpen, setActivityOpen] = createSignal<boolean>(false);
const [settingsOpen, setSettingsOpen] = createSignal<boolean>(false);
const [missionControlOpen, setMissionControlOpen] = createSignal<boolean>(false);
const [diagnosticsOpen, setDiagnosticsOpen] = createSignal<boolean>(false);
const [wakeState, setWakeState] = createSignal<WakeSettingsState | null>(null);
const [wakeHistory, setWakeHistory] = createSignal<WakeHistoryEntry[]>([]);
const [lastWakeEvent, setLastWakeEvent] = createSignal<WakeHistoryEntry | null>(null);
const [diagnosticsLogs, setDiagnosticsLogs] = createSignal<DiagnosticsLogEntry[]>([]);
const [diagnosticsFiles, setDiagnosticsFiles] = createSignal<DiagnosticsLogFile[]>([]);
const [diagnosticsDir, setDiagnosticsDir] = createSignal<string>('');
const [backendStatus, setBackendStatus] = createSignal<{
  running: boolean;
  healthy: boolean;
  status: string;
  port: number;
  restarts: number;
  last_error?: string | null;
} | null>(null);
const [tourOpen, setTourOpen] = createSignal<boolean>(!loadSavedSettings().tourDone);
const [tourStep, setTourStep] = createSignal<number>(1);
const [supportOpen, setSupportOpen] = createSignal<boolean>(false);
const [commandPaletteOpen, setCommandPaletteOpen] = createSignal<boolean>(false);
const [systemModalOpen, setSystemModalOpen] = createSignal<boolean>(false);

const [amp, setAmp] = createSignal<number>(0);
const [agentBands, setAgentBands] = createSignal<[number, number, number, number]>([0, 0, 0, 0]);
const [micSpectrum, setMicSpectrum] = createSignal<number[]>(silentSpectrum());
const [agentSpectrum, setAgentSpectrum] = createSignal<number[]>(silentSpectrum());
const [userTone, setUserTone] = createSignal<VoiceToneState>(neutralTone());
const [listenLevel, setListenLevel] = createSignal<number>(0);
const [effort, setEffort] = createSignal<EffortLevel>('normal');
const [toolsActive, setToolsActive] = createSignal<number>(0);
const [errorAt, setErrorAt] = createSignal<number>(0);
const [wakeAt, setWakeAt] = createSignal<number>(0);
const [successAt, setSuccessAt] = createSignal<number>(0);
const [demoStateOverride, setDemoStateOverride] = createSignal<OrbState | null>(null);
const [nightMode, setNightMode] = createSignal<boolean>(false);
const [presenceState, setPresenceState] = createSignal<PresenceState>({
  mood: 'neutral',
  intensity: 0,
  night_mode: false,
  nudge_pulse: false,
});
const [nowTick, setNowTick] = createSignal<number>(Date.now());

const [transcript, setTranscript] = createSignal<TranscriptMessage[]>([]);
const [toolFeed, setToolFeed] = createSignal<ToolFeedItem[]>([]);
const [activeTaskText, setActiveTaskText] = createSignal<string>('');
const [stats, setStats] = createSignal<SystemStats>({
  ts: Date.now(),
  psutil: false,
  cpu: null,
  cpu_history: [],
  ram_pct: null,
  ram_used: null,
  ram_total: null,
  uptime_s: null,
  gpu: null,
  health: { overall: 98, brain: 98, voice: 96, tools: 100 },
  first_word_s: null,
});
const [health, setHealth] = createSignal<HealthInfo>(DEFAULT_HEALTH);
const [updateInfo, setUpdateInfo] = createSignal<UpdateCheckInfo | null>(null);
const [selfTest, setSelfTest] = createSignal<SelfTestState>({
  visible: false,
  running: false,
  state: 'idle',
  section: '',
  done: 0,
  total: 0,
  took_s: 0,
  finished_at: 0,
  checks: [],
});
const [bounty, setBounty] = createSignal<BountyState>({
  active: false,
  target: '',
  findings: [],
});
const [pilot, setPilot] = createSignal<PilotState>({
  active: false,
  task: '',
  step: 0,
  statusText: 'ready',
  state: 'ready',
  elapsed_s: 0,
});
const [approvals, setApprovals] = createSignal<ApprovalItem[]>([]);
const [contextSuggestion, setContextSuggestion] = createSignal<ContextSuggestionState | null>(null);

const [chats, setChats] = createSignal<ChatThread[]>(loadSavedChats());
const [activeChatId, setActiveChatId] = createSignal<string>(loadSavedChats()[0]?.id ?? 'thread-1');
const [deepResearch, setDeepResearch] = createSignal<boolean>(false);
const [selectedModel, setSelectedModel] = createSignal<ModelOption>({
  id: 'gemini-3.1-flash-live-preview',
  name: 'Gemini 3.1 Flash Live',
  provider: 'Google',
  kind: 'cloud',
  badge: 'Realtime',
});
const [availableModels] = createSignal<ModelOption[]>([
  { id: 'gemini-3.1-flash-live-preview', name: 'Gemini 3.1 Flash Live', provider: 'Google', kind: 'cloud', badge: 'Realtime' },
  { id: 'gemini-2.5-flash-native-audio-preview-12-2025', name: 'Gemini 2.5 Flash Native Audio', provider: 'Google', kind: 'cloud', badge: 'Legacy' },
  { id: 'gemini-2.5-flash', name: 'Gemini 2.5 Flash Vision', provider: 'Google', kind: 'cloud', badge: 'Fast' },
  { id: 'llama-3.3-70b-versatile', name: 'Llama 3.3 70B (Groq)', provider: 'Groq', kind: 'cloud', badge: 'Code' },
  { id: 'qwen3.5:2b', name: 'Qwen 3.5 2B (Ollama)', provider: 'Ollama', kind: 'installed', badge: 'Local' },
  { id: 'llava:latest', name: 'LLaVA Vision (Ollama)', provider: 'Ollama', kind: 'catalogue', badge: 'Local Vision' },
]);

const [wsConnected, setWsConnected] = createSignal<boolean>(false);
const [livekitConnected, setLivekitConnected] = createSignal<boolean>(false);
const [availableVoices, setAvailableVoices] = createSignal<SpeechSynthesisVoice[]>([]);
const [wrappedStats, setWrappedStats] = createSignal<{ actions: number; days: number }>({
  actions: 0,
  days: 1,
});

// Derived OrbState
const orbState = createMemo<OrbState>(() => {
  const demo = demoStateOverride();
  if (demo) return demo;
  return resolveOrbState({
    now: nowTick(),
    phase: phase(),
    effort: effort(),
    toolsActive: toolsActive(),
    errorAt: errorAt(),
    wakeAt: wakeAt(),
    successAt: successAt(),
    offline: !wsConnected(),
  });
});

// Live WebSocket & Audio objects
let ws: WebSocket | null = null;
let wsReconnectTimer: number | null = null;
let lkRoom: Room | null = null;
let audioCtx: AudioContext | null = null;
let micWorklet: AudioWorkletNode | null = null;
let agentWorklet: AudioWorkletNode | null = null;
let agentAnalyser: AnalyserNode | null = null;
let agentFreqBuf: Uint8Array<ArrayBuffer> | null = null;
let micAnalyser: AnalyserNode | null = null;
let micFreqBuf: Uint8Array<ArrayBuffer> | null = null;
let micTimeBuf: Float32Array<ArrayBuffer> | null = null;
let micSource: MediaStreamAudioSourceNode | null = null;
let micAnalysisRaf: number | null = null;
let lastToneEvalAt = 0;
let lastSentTone = '';
const toneAnalyzer = new VoiceToneAnalyzer();
let micStream: MediaStream | null = null;
let workletLoaded = false;
let localMicLevel = 0;
let localAgentLevel = 0;
let initialized = false;
let activeAgentAudioEl: HTMLAudioElement | null = null;
let speechRec: { stop?: () => void; abort?: () => void } | null = null;
let speechDebounceTimer: number | null = null;
let followUpUntil = 0;
let followUpTimer: number | null = null;
let manualMicActivated = false;
let autoMicAttempted = false;

function getBackendHttpBase(): string {
  if (isTauriHost()) {
    return 'http://127.0.0.1:8787';
  }
  if (window.location.port === '5173') return '';
  return '';
}

let healthTourChecked = false;

export async function fetchHealth(): Promise<HealthInfo | null> {
  try {
    const res = await fetch(`${getBackendHttpBase()}/health`);
    if (!res.ok) return null;
    const data = (await res.json()) as Partial<HealthInfo>;
    setHealth((prev) => ({ ...prev, ...data }));
    const cfg = data.config;
    if (cfg) {
      if (!healthTourChecked) {
        healthTourChecked = true;
        if (cfg.tourDone === false) {
          setTourStep(1);
          setTourOpen(true);
        }
      }
      const cur = settings();
      const patch: Partial<UltronSettings> = {};
      if (!cur.actualName && cfg.userName) patch.actualName = cfg.userName;
      if (cur.callUser === DEFAULT_SETTINGS.callUser && cfg.callUser) patch.callUser = cfg.callUser;
      if (typeof cfg.voiceprintEnrolled === 'boolean' && cfg.voiceprintEnrolled !== cur.voiceprintEnrolled) {
        patch.voiceprintEnrolled = cfg.voiceprintEnrolled;
      }
      if (Object.keys(patch).length > 0) {
        setSettingsSignal((prev) => {
          const next = { ...prev, ...patch };
          try {
            localStorage.setItem(SETTINGS_KEY, JSON.stringify(next));
          } catch { }
          return next;
        });
      }
      if (data.hasLiveKit && !livekitConnected() && !new URLSearchParams(window.location.search).has('noconnect')) {
        void connectLiveKit();
      }
    }
    return health();
  } catch {
    return null;
  }
}

export async function fetchStats(): Promise<SystemStats | null> {
  try {
    const res = await fetch(`${getBackendHttpBase()}/stats`);
    if (!res.ok) return null;
    const s = (await res.json()) as SystemStats;
    setStats((prev) => {
      const hist = [...(prev.cpu_history ?? []), ...(s.cpu !== null ? [s.cpu] : [])].slice(-20);
      return { ...prev, ...s, cpu_history: s.cpu_history ?? hist };
    });
    return stats();
  } catch {
    return null;
  }
}

export async function refreshWindowsEnv(): Promise<HealthInfo | null> {
  try {
    const res = await fetch(`${getBackendHttpBase()}/env/refresh`, { method: 'POST' });
    if (!res.ok) return null;
    const data = (await res.json()) as Partial<HealthInfo>;
    setHealth((prev) => ({ ...prev, ...data }));
    return health();
  } catch {
    return null;
  }
}

export async function openWindowsEnvSettings(): Promise<boolean> {
  try {
    const res = await fetch(`${getBackendHttpBase()}/env/open-windows-settings`, { method: 'POST' });
    return res.ok;
  } catch {
    return false;
  }
}

export async function checkForUpdates(force = false): Promise<UpdateCheckInfo | null> {
  try {
    const qs = force ? '?force=1' : '';
    const res = await fetch(`${getBackendHttpBase()}/update/check${qs}`);
    if (!res.ok) return null;
    const data = (await res.json()) as UpdateCheckInfo;
    setUpdateInfo(data);
    return data;
  } catch {
    return null;
  }
}

export function openTourAtStep(step = 1) {
  setTourStep(step);
  setTourOpen(true);
}

function stopBrowserSpeechRec() {
  if (speechDebounceTimer) {
    window.clearTimeout(speechDebounceTimer);
    speechDebounceTimer = null;
  }
  if (speechRec) {
    try {
      speechRec.stop?.();
    } catch {
      // ignore
    }
    speechRec = null;
  }
}

function startBrowserSpeechRec() {
  stopBrowserSpeechRec();
  if (!micOn() || livekitConnected() || settings().stt !== 'browser') return;
  const w = window as unknown as {
    SpeechRecognition?: new () => any;
    webkitSpeechRecognition?: new () => any;
  };
  const Rec = w.SpeechRecognition || w.webkitSpeechRecognition;
  if (!Rec) return;

  try {
    const rec = new Rec();
    rec.continuous = true;
    rec.interimResults = true;
    rec.lang = settings().lang || 'hi-IN';

    rec.onresult = (event: any) => {
      let interim = '';
      let finalChunk = '';
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const txt = String(event.results[i][0]?.transcript || '');
        if (event.results[i].isFinal) {
          finalChunk += `${txt} `;
        } else {
          interim += txt;
        }
      }

      if (interim.trim()) {
        setHeardLive(interim.trim());
        if (settings().bargeIn && phase() === 'speaking') {
          interruptAssistant();
        }
      }

      const combinedFinal = finalChunk.trim();
      if (!combinedFinal) return;

      if (speechDebounceTimer) window.clearTimeout(speechDebounceTimer);
      const waitMs = Math.max(400, Math.min(3000, settings().pauseMs || 1600));
      speechDebounceTimer = window.setTimeout(() => {
        setHeardLive('');
        let command = combinedFinal;
        const assistantWord = (settings().assistantName || 'Nova').trim().toLowerCase();
        const lower = command.toLowerCase();
        const inFollowUp = Date.now() < followUpUntil;

        if (settings().wakeWord && !inFollowUp && !manualMicActivated) {
          const wakeRegex = new RegExp(`^(?:hey\\s+|ok\\s+)?${assistantWord.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[,\\s:;-]*`, 'i');
          if (!wakeRegex.test(lower) && !lower.includes(assistantWord)) {
            sendWs('ui_event', { action: 'Wake-Word Filter', detail: `Heard "${command}" (ignored — say "${settings().assistantName || 'Nova'}")` });
            return;
          }
          command = command.replace(wakeRegex, '').trim() || command;
        }

        setWakeAt(Date.now());
        followUpUntil = Date.now() + 30_000;
        setFollowUpSec(30);
        if (followUpTimer) window.clearInterval(followUpTimer);
        followUpTimer = window.setInterval(() => {
          const rem = Math.max(0, Math.ceil((followUpUntil - Date.now()) / 1000));
          setFollowUpSec(rem);
          if (rem <= 0 && followUpTimer) {
            window.clearInterval(followUpTimer);
            followUpTimer = null;
          }
        }, 1000);

        sendCommand(command);
      }, Math.min(waitMs, 1800));
    };

    rec.onend = () => {
      speechRec = null;
      if (micOn() && !livekitConnected() && settings().stt === 'browser') {
        window.setTimeout(() => startBrowserSpeechRec(), 250);
      }
    };

    rec.onerror = () => {
      speechRec = null;
    };

    rec.start();
    speechRec = rec;
  } catch {
    speechRec = null;
  }
}

function getWsUrl(): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  if (isTauriHost()) {
    const tok = getTauriIpcToken();
    const qs = tok ? `?ipc_token=${encodeURIComponent(tok)}` : '';
    return `ws://127.0.0.1:8787/ws${qs}`;
  }
  if (window.location.port === '5173') {
    return `${proto}//${window.location.host}/ws`;
  }
  return `${proto}//${window.location.host}/ws`;
}

export function sendWs(type: string, payload: Record<string, unknown> = {}) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    const s = settings();
    ws.send(
      JSON.stringify({
        type,
        ...(s.ownerLock && s.ownerKey ? { ownerKey: s.ownerKey } : {}),
        ...payload,
      }),
    );
  }
}

function connectWebSocket() {
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  try {
    ws = new WebSocket(getWsUrl());
    ws.binaryType = 'arraybuffer';

    ws.onopen = () => {
      setWsConnected(true);
      sendWs('hello', { settings: settings(), route: route() });
    };

    ws.onclose = () => {
      setWsConnected(false);
      if (wsReconnectTimer) window.clearTimeout(wsReconnectTimer);
      wsReconnectTimer = window.setTimeout(connectWebSocket, 1500);
    };

    ws.onerror = () => {
      setWsConnected(false);
    };

    ws.onmessage = (ev) => {
      if (ev.data instanceof ArrayBuffer) {
        const view = new DataView(ev.data);
        if (view.byteLength >= 5) {
          const kind = view.getUint8(0);
          const val = view.getFloat32(1, true);
          if (kind === 0x01) setListenLevel(Math.max(localMicLevel, val));
          if (kind === 0x02) setAmp(Math.max(localAgentLevel, val));
        }
        return;
      }

      try {
        const msg = JSON.parse(String(ev.data)) as Record<string, any>;
        handleBackendMessage(msg);
      } catch {
        // ignore invalid json
      }
    };
  } catch {
    // ignore
  }
}

function handleBackendMessage(msg: Record<string, any>) {
  switch (msg.type) {
    case 'stats': {
      const s = msg.data as SystemStats;
      setStats((prev) => {
        const hist = [...(prev.cpu_history ?? []), ...(s.cpu !== null ? [s.cpu] : [])].slice(-20);
        return { ...prev, ...s, cpu_history: s.cpu_history ?? hist };
      });
      break;
    }
    case 'latency': {
      setStats((prev) => ({
        ...prev,
        first_word_s: typeof msg.response_s === 'number' ? msg.response_s : prev.first_word_s,
        avg_response_s: typeof msg.avg_s === 'number' ? msg.avg_s : prev.avg_response_s,
        model_latency_s: typeof msg.model_s === 'number' ? msg.model_s : prev.model_latency_s,
      }));
      break;
    }
    case 'health': {
      const h = msg.data as Partial<HealthInfo>;
      setHealth((prev) => ({ ...prev, ...h }));
      if (h.hasLiveKit && !livekitConnected() && !new URLSearchParams(window.location.search).has('noconnect')) {
        void connectLiveKit();
      }
      break;
    }
    case 'agent_state': {
      const st = msg.state as Phase;
      if (st) setPhase(st);
      if (msg.effort) setEffort(msg.effort as EffortLevel);
      if (typeof msg.followUpSec === 'number') setFollowUpSec(msg.followUpSec);
      if (typeof msg.heardLive === 'string') setHeardLive(msg.heardLive);
      break;
    }
    case 'wake': {
      setWakeAt(Date.now());
      break;
    }
    case 'transcript': {
      const item = msg.item as TranscriptMessage;
      if (item) pushTranscript(item.who, item.text, item.streaming, item.id);
      break;
    }
    case 'transcript_delta': {
      const id = String(msg.id || '');
      const raw = String(msg.delta || '');
      const clean = extractOrbFrames(raw, (frame) => {
        if (frame.effort) setEffort(frame.effort);
        if (frame.tool === 'start') setToolsActive((n) => n + 1);
        if (frame.tool === 'end') setToolsActive((n) => Math.max(0, n - 1));
        if (frame.error) setErrorAt(Date.now());
      });
      if (clean) {
        appendTranscriptDelta(id, clean, Boolean(msg.done));
      }
      break;
    }
    case 'tool_event': {
      const item = msg.item as ToolFeedItem;
      if (item) {
        setToolFeed((prev) => {
          const idx = prev.findIndex((p) => p.id === item.id);
          if (idx >= 0) {
            const next = [...prev];
            next[idx] = item;
            return next;
          }
          return [item, ...prev].slice(0, 120);
        });
        if (item.status === 'running') {
          setToolsActive((n) => n + 1);
          setActiveTaskText(`${item.name.replace(/_/g, ' ')}…`);
        } else {
          setToolsActive((n) => Math.max(0, n - 1));
          setActiveTaskText('');
          setSuccessAt(Date.now());
          setWrappedStats((w) => ({ ...w, actions: w.actions + 1 }));
        }
      }
      break;
    }
    case 'self_test': {
      setSelfTest(msg.data as SelfTestState);
      break;
    }
    case 'bounty': {
      setBounty(msg.data as BountyState);
      break;
    }
    case 'pilot': {
      setPilot(msg.data as PilotState);
      break;
    }
    case 'approvals': {
      setApprovals((msg.items as ApprovalItem[]) || []);
      break;
    }
    case 'night_mode_state': {
      const st = msg.state as Record<string, unknown> | undefined;
      if (st && typeof st === 'object') {
        setNightMode(Boolean(st.active));
      }
      break;
    }
    case 'nova_presence_state': {
      const nm = Boolean(msg.night_mode);
      setNightMode(nm);
      setPresenceState({
        mood: typeof msg.mood === 'string' ? msg.mood : 'neutral',
        intensity: typeof msg.intensity === 'number' ? Math.max(0, Math.min(1, msg.intensity)) : 0,
        night_mode: nm,
        nudge_pulse: Boolean(msg.nudge_pulse),
      });
      break;
    }
    case 'context_suggestion': {
      const item = msg.item as Record<string, unknown> | undefined;
      if (item && typeof item === 'object') {
        const app = typeof item.app === 'string' ? item.app : '';
        const predictedNext =
          typeof item.predicted_next === 'string' && item.predicted_next.trim()
            ? item.predicted_next.trim()
            : null;
        const suggestions = Array.isArray(item.suggestions)
          ? item.suggestions.filter((s): s is string => typeof s === 'string' && s.trim().length > 0).slice(0, 3)
          : [];
        if (predictedNext || suggestions.length > 0) {
          setContextSuggestion({
            app,
            predictedNext,
            suggestions,
            ts: typeof item.ts === 'number' ? item.ts : Date.now(),
          });
        } else {
          setContextSuggestion(null);
        }
      }
      break;
    }
    case 'map_update': {
      const next = msg as MapState;
      setMapState({ ...next, ts: typeof next.ts === 'number' ? next.ts : Date.now() });
      if (next.autoOpen !== false) {
        setMapsOpen(true);
      }
      break;
    }
    case 'shopping_update': {
      const mode = String(msg.mode || 'search');
      const d = (msg.data && typeof msg.data === 'object' ? msg.data : {}) as Record<string, any>;
      const ts = typeof msg.ts === 'number' ? msg.ts : Date.now();
      setShoppingState((prev) => ({
        ...prev,
        ...(mode === 'search'
          ? {
            query: typeof d.query === 'string' ? d.query : prev.query,
            stores: Array.isArray(d.stores) ? d.stores : prev.stores,
            products: Array.isArray(d.products) ? d.products : prev.products,
          }
          : {}),
        ...(mode === 'cart_added' && Array.isArray(d.cartItems)
          ? { cartItems: d.cartItems }
          : {}),
        ...(mode === 'price_alert'
          ? {
            priceWatches: Array.isArray(d.watches) ? d.watches : prev.priceWatches,
            lastAlerts: Array.isArray(d.alerts) && d.alerts.length > 0 ? d.alerts : prev.lastAlerts,
          }
          : {}),
        ...(mode === 'orders' && Array.isArray(d.orders)
          ? { orders: d.orders }
          : {}),
        ts,
      }));
      if (msg.autoOpen !== false && (mode === 'search' || mode === 'cart_added' || mode === 'orders')) {
        setShoppingOpen(true);
      }
      break;
    }
    case 'rag_update': {
      const mode = String(msg.mode || 'progress');
      if (mode === 'progress') {
        setRagState((prev) => ({
          ...prev,
          progress: {
            indexed: Number(msg.indexed ?? prev.progress.indexed),
            total: Number(msg.total ?? prev.progress.total),
            status: String(msg.status || 'indexing'),
            currentFile: String(msg.currentFile || ''),
          },
        }));
      } else if (mode === 'citations') {
        const citations = Array.isArray(msg.citations) ? (msg.citations as RagCitation[]) : [];
        setRagState((prev) => ({
          ...prev,
          lastQuery: String(msg.query || prev.lastQuery),
          citations,
        }));
        if (citations.length > 0) setKnowledgeOpen(true);
      }
      break;
    }
    case 'widget_update': {
      const mode = String(msg.mode || '');
      const status = msg.status ? (String(msg.status) as ForgedWidget['status']) : undefined;
      if (mode === 'created' && msg.widget && typeof msg.widget === 'object') {
        const created: ForgedWidget = {
          ...(msg.widget as ForgedWidget),
          ...(status ? { status } : {}),
        };
        setForgedWidgets((prev) => [
          created,
          ...prev.filter((w) => w.widget_id !== created.widget_id),
        ]);
      } else if (mode === 'updated' && msg.widget && typeof msg.widget === 'object') {
        const updated: ForgedWidget = {
          ...(msg.widget as ForgedWidget),
          ...(status ? { status } : {}),
        };
        setForgedWidgets((prev) =>
          prev.map((w) => (w.widget_id === updated.widget_id ? { ...w, ...updated } : w)),
        );
      } else if (mode === 'deleted' && msg.widget_id) {
        const id = String(msg.widget_id);
        setForgedWidgets((prev) => prev.filter((w) => w.widget_id !== id));
      }
      break;
    }
    case 'remote_status': {
      if (msg.status && typeof msg.status === 'object') {
        setRemoteStatus(msg.status as RemoteControlStatus);
      }
      break;
    }
    case 'remote_audit': {
      const entry = msg.entry as RemoteAuditEntry | undefined;
      if (entry && typeof entry === 'object') {
        setRemoteStatus((prev) => ({
          ...prev,
          audit: [entry, ...(prev.audit || [])].slice(0, 25),
        }));
      }
      break;
    }
    case 'remote_alert': {
      const toast: RemoteAlertToast = {
        id: String(msg.id || Date.now()),
        channel: String(msg.channel || 'remote'),
        action: String(msg.action || ''),
        summary: String(msg.summary || ''),
        title: String(msg.title || 'Remote Approval Required'),
        message: String(msg.message || msg.summary || ''),
        ts: typeof msg.ts === 'number' ? msg.ts : Date.now(),
      };
      setRemoteAlert(toast);
      window.setTimeout(() => {
        if (remoteAlert()?.id === toast.id) setRemoteAlert(null);
      }, 15000);
      break;
    }
    case 'wrapped': {
      if (msg.data) setWrappedStats(msg.data as { actions: number; days: number });
      break;
    }
    case 'wake_event': {
      const ev = msg.event as WakeHistoryEntry | undefined;
      if (ev && typeof ev === 'object') {
        setLastWakeEvent(ev);
        setWakeHistory((prev) => [ev, ...prev.filter((h) => h.id !== ev.id)].slice(0, 50));
        setWakeAt(Date.now());
        void restoreAndFocusWindow();
        if (ev.command && ev.command.trim()) {
          void sendCommand(ev.command.trim());
        } else if (!micOn()) {
          enableLiveMicrophone(true);
        }
      }
      break;
    }
    case 'wake_state': {
      if (msg.state && typeof msg.state === 'object') {
        setWakeState(msg.state as WakeSettingsState);
      }
      break;
    }
    case 'open_support': {
      setSupportOpen(true);
      break;
    }
    case 'navigate': {
      if (msg.route) navigate(msg.route as RoutePath);
      break;
    }
    case 'tray_toggle': {
      if (msg.key === 'wakeWord') updateSettings({ wakeWord: Boolean(msg.value) });
      if (msg.key === 'privateVoice') {
        updateSettings({ ttsEngine: 'ultron', voiceId: 'Leda' });
      }
      if (msg.key === 'pilot') {
        if (msg.value) startPilot('Interactive desktop control');
        else stopPilot();
      }
      break;
    }
    case 'chat_reply': {
      const threadId = String(msg.threadId || activeChatId());
      const text = String(msg.text || '');
      appendChatMessage(threadId, 'assistant', text);
      break;
    }
    case 'error': {
      setErrorAt(Date.now());
      if (msg.message) pushTranscript('system', friendlyErrorMessage(msg.message));
      break;
    }
  }
}

export function pushTranscript(
  who: 'user' | 'ultron' | 'system',
  rawText: string,
  streaming = false,
  customId?: string,
) {
  const clean = extractOrbFrames(rawText, (frame) => {
    if (frame.effort) setEffort(frame.effort);
    if (frame.tool === 'start') setToolsActive((n) => n + 1);
    if (frame.tool === 'end') setToolsActive((n) => Math.max(0, n - 1));
    if (frame.error) setErrorAt(Date.now());
  });
  if (!clean.trim()) return;
  const id = customId || `msg-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`;
  setTranscript((prev) => {
    const existing = prev.findIndex((m) => m.id === id);
    if (existing >= 0) {
      const next = [...prev];
      next[existing] = { ...next[existing], text: clean, streaming };
      return next;
    }
    const now = Date.now();
    const recentDup = prev.findIndex(
      (m) => m.who === who && m.text.trim() === clean.trim() && now - m.ts < 5000,
    );
    if (recentDup >= 0) {
      const next = [...prev];
      next[recentDup] = { ...next[recentDup], text: clean, streaming };
      return next;
    }
    return [...prev.slice(-80), { id, who, text: clean, ts: now, streaming }];
  });
}

function appendTranscriptDelta(id: string, delta: string, done: boolean) {
  setTranscript((prev) => {
    const idx = prev.findIndex((m) => m.id === id);
    if (idx >= 0) {
      const next = [...prev];
      next[idx] = { ...next[idx], text: next[idx].text + delta, streaming: !done };
      return next;
    }
    return [...prev.slice(-80), { id, who: 'ultron', text: delta, ts: Date.now(), streaming: !done }];
  });
}

async function ensureAudioWorklet(): Promise<AudioContext | null> {
  if (!audioCtx) {
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return null;
    audioCtx = new Ctx();
  }
  if (audioCtx.state === 'suspended') {
    await audioCtx.resume().catch(() => { });
  }
  if (!workletLoaded && audioCtx.audioWorklet) {
    try {
      await audioCtx.audioWorklet.addModule('/audio/rms-worklet.js');
      workletLoaded = true;
    } catch {
      workletLoaded = false;
    }
  }
  return audioCtx;
}

function stopMicAnalysis() {
  if (micAnalysisRaf !== null) {
    cancelAnimationFrame(micAnalysisRaf);
    micAnalysisRaf = null;
  }
  lastToneEvalAt = 0;
  lastSentTone = '';
  toneAnalyzer.reset();
  setMicSpectrum(silentSpectrum());
  setUserTone(neutralTone());
}

function startMicAnalysisLoop(sampleRate: number) {
  if (micAnalysisRaf !== null) cancelAnimationFrame(micAnalysisRaf);
  let prevSpectrum = silentSpectrum();
  const tick = () => {
    const analyser = micAnalyser;
    const freqBuf = micFreqBuf;
    const timeBuf = micTimeBuf;
    if (!analyser || !freqBuf || !timeBuf) {
      micAnalysisRaf = null;
      return;
    }

    analyser.getByteFrequencyData(freqBuf);
    const nextSpectrum = smoothSpectrum(prevSpectrum, computeSpectrum(freqBuf, SPECTRUM_BARS));
    prevSpectrum = nextSpectrum;
    setMicSpectrum(nextSpectrum);

    const now = performance.now();
    if (now - lastToneEvalAt > 90) {
      lastToneEvalAt = now;
      analyser.getFloatTimeDomainData(timeBuf);
      const len = timeBuf.length;
      let sumSq = 0;
      let crossings = 0;
      let prevSign = 0;
      for (let i = 0; i < len; i++) {
        const v = timeBuf[i];
        sumSq += v * v;
        const sign = v >= 0 ? 1 : -1;
        if (prevSign !== 0 && sign !== prevSign) crossings++;
        prevSign = sign;
      }
      const rms = Math.sqrt(sumSq / Math.max(1, len));
      const { pitchHz, clarity } = estimatePitch(timeBuf, sampleRate);
      const zcr = crossings / Math.max(1, len);
      const tone = toneAnalyzer.push({ rms, pitchHz, clarity, zcr }, now);
      setUserTone(tone);
      if (tone.speaking && tone.mood !== lastSentTone) {
        lastSentTone = tone.mood;
        const tonePayload = {
          mood: tone.mood,
          confidence: Math.round(tone.confidence * 100),
          pitchHz: Math.round(tone.pitchHz),
          pitchVar: Math.round(tone.pitchVar * 100) / 100,
          energy: Math.round(tone.energy * 100),
          speechRate: Math.round(tone.speechRate * 100) / 100,
        };
        sendWs('voice_tone', tonePayload);
        if (lkRoom && lkRoom.state === 'connected') {
          try {
            const lp = lkRoom.localParticipant as unknown as {
              publishData?: (d: Uint8Array, o: { reliable: boolean; topic: string }) => Promise<void>;
            };
            lp.publishData?.(
              new TextEncoder().encode(JSON.stringify({ type: 'voice_tone', ...tonePayload })),
              { reliable: false, topic: 'lk.control' },
            );
          } catch {
            // ignore live tone forward errors
          }
        }
      }
    }
    micAnalysisRaf = requestAnimationFrame(tick);
  };
  micAnalysisRaf = requestAnimationFrame(tick);
}

async function attachMicStream(stream: MediaStream) {
  const ctx = await ensureAudioWorklet();
  if (!ctx) return;
  try { micSource?.disconnect(); } catch { }
  try { micWorklet?.disconnect(); } catch { }
  try { micAnalyser?.disconnect(); } catch { }
  micWorklet = null;
  micAnalyser = null;

  const src = ctx.createMediaStreamSource(stream);
  micSource = src;
  if (workletLoaded) {
    micWorklet = new AudioWorkletNode(ctx, 'rms-meter');
    micWorklet.port.onmessage = (ev) => {
      const rms = Number(ev.data?.rms || 0);
      const gain = 2.4 + settings().micSensitivity * 0.6;
      localMicLevel = Math.min(1, rms * gain);
      setListenLevel(localMicLevel);
    };
    src.connect(micWorklet);
  }

  micAnalyser = ctx.createAnalyser();
  micAnalyser.fftSize = 512;
  micAnalyser.smoothingTimeConstant = 0.72;
  micAnalyser.minDecibels = -90;
  micAnalyser.maxDecibels = -10;
  micFreqBuf = new Uint8Array(micAnalyser.frequencyBinCount);
  micTimeBuf = new Float32Array(micAnalyser.fftSize);
  src.connect(micAnalyser);
  startMicAnalysisLoop(ctx.sampleRate);
}

async function attachAgentTrack(track: MediaStreamTrack) {
  const ctx = await ensureAudioWorklet();
  if (!ctx) return;
  const stream = new MediaStream([track]);
  const audioEl = new Audio();
  audioEl.srcObject = stream;
  audioEl.autoplay = true;
  audioEl.preservesPitch = true;
  audioEl.playbackRate = settings().speakingSpeed || 0.9;
  activeAgentAudioEl = audioEl;
  audioEl.play().catch(() => { });

  const src = ctx.createMediaStreamSource(stream);
  if (agentAnalyser) agentAnalyser.disconnect();
  agentAnalyser = ctx.createAnalyser();
  agentAnalyser.fftSize = 512;
  agentAnalyser.smoothingTimeConstant = 0.68;
  agentFreqBuf = new Uint8Array(agentAnalyser.frequencyBinCount);
  src.connect(agentAnalyser);

  if (workletLoaded) {
    if (agentWorklet) agentWorklet.disconnect();
    agentWorklet = new AudioWorkletNode(ctx, 'rms-meter');
    agentWorklet.port.onmessage = (ev) => {
      const rms = Number(ev.data?.rms || 0);
      localAgentLevel = Math.min(1, rms * 4.0);
      setAmp(localAgentLevel);
      const analyser = agentAnalyser;
      const buf = agentFreqBuf;
      if (analyser && buf) {
        analyser.getByteFrequencyData(buf);
        const total = buf.length;
        const fastBand = (p0: number, p1: number) => {
          const a = Math.max(0, Math.floor(total * p0));
          const b = Math.min(total, Math.max(a + 1, Math.floor(total * p1)));
          let s = 0;
          for (let i = a; i < b; i++) s += buf[i];
          return Math.min(1, (s / (b - a) / 255) * 1.45);
        };
        setAgentBands([
          fastBand(0.008, 0.047),
          fastBand(0.047, 0.125),
          fastBand(0.125, 0.281),
          fastBand(0.281, 0.562),
        ]);
        setAgentSpectrum(smoothSpectrum(agentSpectrum(), computeSpectrum(buf, SPECTRUM_BARS)));
      }
      if (localAgentLevel > 0.04 && phase() !== 'speaking') {
        setPhase('speaking');
      }
    };
    src.connect(agentWorklet);
  }
}

function isAgentParticipant(p: RemoteParticipant): boolean {
  return p.kind === ParticipantKind.AGENT || Boolean((p as unknown as { isAgent?: boolean }).isAgent);
}

let lkConnectPromise: Promise<boolean> | null = null;
let lkReconnectTimer: number | null = null;
let lkReconnectAttempts = 0;

export async function connectLiveKit(): Promise<boolean> {
  if (lkRoom && lkRoom.state === 'connected') return true;
  if (lkConnectPromise) return lkConnectPromise;
  lkConnectPromise = (async () => {
    try {
      const base = getBackendHttpBase();
      const urlParams = new URLSearchParams(window.location.search);
      const requestedRoom = (health().roomName || urlParams.get('room') || '').trim();
      const identity = `operator-${Math.random().toString(36).slice(2, 6)}`;
      const roomQuery = requestedRoom ? `room=${encodeURIComponent(requestedRoom)}&` : '';
      const res = await fetch(
        `${base}/token?${roomQuery}identity=${encodeURIComponent(identity)}`,
        { credentials: 'include' },
      );
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({} as { error?: string }));
        if (errBody.error) {
          pushTranscript('system', friendlyErrorMessage(errBody.error));
        }
        return false;
      }
      const data = (await res.json()) as { token?: string; url?: string; room?: string; error?: string };
      if (!data.token || !data.url) {
        if (data.error) pushTranscript('system', friendlyErrorMessage(data.error));
        return false;
      }
      const roomName = (data.room || requestedRoom || 'nova-room').trim();

      const room = new Room({ adaptiveStream: true, dynacast: true });
      lkRoom = room;

      room.on(RoomEvent.ParticipantAttributesChanged, (changed, participant) => {
        if (participant instanceof Object && 'kind' in participant && isAgentParticipant(participant as RemoteParticipant)) {
          if ('lk.agent.state' in changed) {
            const st = changed['lk.agent.state'];
            if (st === 'listening' || st === 'thinking' || st === 'speaking' || st === 'idle') {
              const prev = phase();
              setPhase(st);
              if (st === 'listening' && prev === 'speaking') setSuccessAt(Date.now());
              syncWakeHandoff();
            }
          }
        }
      });

      room.on(RoomEvent.TrackSubscribed, (track: RemoteTrack, _pub: TrackPublication, participant: RemoteParticipant) => {
        if (track.kind === 'audio' && isAgentParticipant(participant)) {
          attachAgentTrack(track.mediaStreamTrack);
        }
      });

      room.on(RoomEvent.TranscriptionReceived, (segments, participant) => {
        const text = segments.map((s) => s.text).join(' ').trim();
        const isFinal = segments.some((s) => s.final);
        if (!text) return;
        const who = participant && !participant.isLocal ? 'ultron' : 'user';
        if (who === 'user' && !isFinal) {
          setHeardLive(text);
        } else {
          if (who === 'user') setHeardLive('');
          pushTranscript(who, text, !isFinal, segments[0]?.id);
        }
      });

      room.on(RoomEvent.ParticipantConnected, (p) => {
        if (isAgentParticipant(p)) {
          sendWs('livekit_state', { state: 'connected', room: roomName, agentJoined: true });
        }
      });

      room.on(RoomEvent.Disconnected, () => {
        setLivekitConnected(false);
        setAmp(0);
        localAgentLevel = 0;
        lkRoom = null;
        setAgentSpectrum(silentSpectrum());
        setAgentBands([0, 0, 0, 0]);
        sendWs('livekit_state', { state: 'disconnected', room: roomName, agentJoined: false });
        if (lkReconnectTimer) window.clearTimeout(lkReconnectTimer);
        if (lkReconnectAttempts < 8) {
          const delay = Math.min(30_000, 2000 * (2 ** lkReconnectAttempts));
          lkReconnectAttempts += 1;
          lkReconnectTimer = window.setTimeout(() => {
            void connectLiveKit();
          }, delay);
        }
      });

      await room.connect(data.url, data.token);
      lkReconnectAttempts = 0;
      setLivekitConnected(true);
      let agentHere = false;
      room.remoteParticipants.forEach((p) => {
        if (isAgentParticipant(p)) {
          agentHere = true;
          const st = p.attributes?.['lk.agent.state'];
          if (st === 'listening' || st === 'thinking' || st === 'speaking') setPhase(st);
          p.audioTrackPublications.forEach((pub) => {
            if (pub.track) attachAgentTrack(pub.track.mediaStreamTrack);
          });
        }
      });
      sendWs('livekit_state', { state: 'connected', room: roomName, agentJoined: agentHere });
      if (micOn() && room.localParticipant) {
        await room.localParticipant.setMicrophoneEnabled(true).catch(() => { });
      } else if (!tourOpen() && !autoMicAttempted && urlParams.get('noconnect') !== '1') {
        autoMicAttempted = true;
        await enableLiveMicrophone(true);
      }
      return true;
    } catch (err) {
      setLivekitConnected(false);
      lkRoom = null;
      setErrorAt(Date.now());
      pushTranscript('system', friendlyErrorMessage(err));
      return false;
    } finally {
      lkConnectPromise = null;
    }
  })();
  return lkConnectPromise;
}

async function enableLiveMicrophone(fromAutoconnect = false): Promise<void> {
  setMicOn(true);
  setPhase('listening');
  setWakeAt(Date.now());
  sendWs('mic_toggle', { enabled: true });

  const lkOk = lkRoom?.state === 'connected' ? true : await connectLiveKit();
  if (!lkOk && settings().stt === 'browser') {
    startBrowserSpeechRec();
  }
  try {
    micStream = await navigator.mediaDevices.getUserMedia({ audio: true });
    await attachMicStream(micStream);
    if (lkOk && lkRoom?.localParticipant) {
      await lkRoom.localParticipant.setMicrophoneEnabled(true);
    }
  } catch (err) {
    if (!fromAutoconnect) {
      setErrorAt(Date.now());
      pushTranscript('system', friendlyErrorMessage(err));
    } else {
      setMicOn(false);
      setPhase('idle');
      sendWs('mic_toggle', { enabled: false });
    }
    sendWs('ui_event', { action: 'Microphone Error', detail: friendlyErrorMessage(err) });
  }
}

export async function toggleMic() {
  const curPhase = phase();
  if (curPhase === 'thinking' || curPhase === 'speaking') {
    interruptAssistant();
    return;
  }

  if (micOn()) {
    manualMicActivated = false;
    setMicOn(false);
    setPhase('idle');
    setListenLevel(0);
    localMicLevel = 0;
    stopMicAnalysis();
    stopBrowserSpeechRec();
    if (lkRoom?.localParticipant) {
      await lkRoom.localParticipant.setMicrophoneEnabled(false).catch(() => { });
    }
    if (micStream) {
      micStream.getTracks().forEach((t) => t.stop());
      micStream = null;
    }
    sendWs('mic_toggle', { enabled: false });
    syncWakeHandoff();
    return;
  }

  manualMicActivated = true;
  await enableLiveMicrophone(false);
  syncWakeHandoff();
}

export function interruptAssistant() {
  setPhase(micOn() ? 'listening' : 'idle');
  setAmp(0);
  setAgentSpectrum(silentSpectrum());
  setAgentBands([0, 0, 0, 0]);
  localAgentLevel = 0;
  sendWs('interrupt');
  if (lkRoom && lkRoom.state === 'connected') {
    try {
      const lp = lkRoom.localParticipant as unknown as {
        publishData?: (d: Uint8Array, o: { reliable: boolean; topic: string }) => Promise<void>;
      };
      lp.publishData?.(new TextEncoder().encode(JSON.stringify({ type: 'interrupt' })), {
        reliable: true,
        topic: 'lk.control',
      });
    } catch {
      // ignore
    }
  }
  if ('speechSynthesis' in window) window.speechSynthesis.cancel();
}

export async function sendCommand(text: string) {
  const trimmed = text.trim();
  if (!trimmed) return;
  const hasLk = Boolean(lkRoom && lkRoom.state === 'connected');
  const hasWs = Boolean(ws && ws.readyState === WebSocket.OPEN);
  if (!hasLk && !hasWs) {
    setErrorAt(Date.now());
    pushTranscript('system', 'Not connected to Nova backend yet — retrying connection...');
    connectWebSocket();
    void connectLiveKit();
    return;
  }
  pushTranscript('user', trimmed);
  setPhase('thinking');

  if (hasLk && lkRoom) {
    try {
      const lp = lkRoom.localParticipant as unknown as {
        sendText?: (t: string, o: { topic: string }) => Promise<void>;
        publishData?: (d: Uint8Array, o: { reliable: boolean; topic: string }) => Promise<void>;
      };
      sendWs('chat_log', { who: 'user', text: trimmed });
      if (typeof lp.sendText === 'function') {
        await lp.sendText(trimmed, { topic: 'lk.chat' });
        return;
      }
      if (typeof lp.publishData === 'function') {
        await lp.publishData(new TextEncoder().encode(JSON.stringify({ type: 'chat', text: trimmed })), {
          reliable: true,
          topic: 'lk.chat',
        });
        return;
      }
    } catch {
      // fall through to WebSocket fallback
    }
  }
  sendWs('chat_send', { text: trimmed, settings: settings() });
}

export function startPilot(task: string) {
  const clean = task.trim() || 'Drive desktop UI';
  setPilot({
    active: true,
    task: clean,
    step: 1,
    statusText: clean.slice(0, 32),
    state: 'busy',
    elapsed_s: 0,
  });
  sendWs('pilot_start', { task: clean });
}

export function stopPilot() {
  setPilot((p) => ({ ...p, active: false, state: 'halt', statusText: 'halted' }));
  sendWs('pilot_stop');
}

export function runSelfTest() {
  sendWs('self_test_run');
}

export function decideApproval(id: string, approved: boolean) {
  setApprovals((prev) => prev.filter((a) => a.id !== id));
  sendWs('approval_decide', { id, approved });
}

export function dismissContextSuggestion() {
  setContextSuggestion(null);
}

export function updateSettings(patch: Partial<UltronSettings>) {
  setSettingsSignal((prev) => {
    const next = { ...prev, ...patch };
    if (next.ownerLock && !next.ownerKey) {
      next.ownerKey = generateOwnerKey();
    }
    if (activeAgentAudioEl && typeof patch.speakingSpeed === 'number') {
      activeAgentAudioEl.preservesPitch = true;
      activeAgentAudioEl.playbackRate = next.speakingSpeed || 0.9;
    }
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(next));
    } catch {
      // ignore
    }
    sendWs('set_settings', { settings: next });
    syncNativeWindow(next);
    if (micOn() && !livekitConnected()) {
      if (next.stt === 'browser') startBrowserSpeechRec();
      else stopBrowserSpeechRec();
    }
    return next;
  });
}

export function resetSettings() {
  const next = { ...DEFAULT_SETTINGS, tourDone: settings().tourDone };
  setSettingsSignal(next);
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(next));
  } catch {
    // ignore
  }
  sendWs('set_settings', { settings: next });
  syncNativeWindow(next);
}

export function setWorkspaceTheme(theme: WorkspaceTheme) {
  const prev = workspaceTheme();
  setWorkspaceThemeSignal(theme);
  try {
    localStorage.setItem(WS_THEME_KEY, theme);
  } catch {
    // ignore
  }
  applyWorkspaceTheme(theme);
  if (prev !== theme) sendWs('ui_event', { action: 'Workspace Theme', detail: `${prev} -> ${theme}` });
}

export function applyWorkspaceTheme(theme: WorkspaceTheme) {
  const resolved =
    theme === 'system'
      ? window.matchMedia('(prefers-color-scheme: dark)').matches
        ? 'dark'
        : 'light'
      : theme;
  document.documentElement.setAttribute('data-workspace-theme', resolved);
  document.documentElement.classList.toggle('dark', resolved === 'dark');
}

export function navigate(nextRoute: RoutePath) {
  const prev = route();
  setRouteSignal(nextRoute);
  if (window.location.pathname !== nextRoute) {
    window.history.pushState({}, '', nextRoute);
  }
  if (prev !== nextRoute) sendWs('ui_event', { action: 'Navigation', detail: `${prev} -> ${nextRoute}` });
}

export function exitVoiceMode() {
  if (micOn()) toggleMic();
  setVisionOpen(false);
  navigate('/');
}

export function exportChatsBackup(): string {
  return JSON.stringify(
    {
      format: 'nova-chat-backup',
      version: 1,
      exportedAt: new Date().toISOString(),
      chats: chats(),
    },
    null,
    2,
  );
}

export function importChatsBackup(
  rawJson: string,
): { ok: true; addedThreads: number; addedMessages: number; totalThreads: number } | { ok: false; error: string } {
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawJson);
  } catch {
    return { ok: false, error: 'Backup file is not valid JSON.' };
  }

  const rawThreads = Array.isArray(parsed)
    ? parsed
    : parsed && typeof parsed === 'object' && Array.isArray((parsed as { chats?: unknown }).chats)
      ? (parsed as { chats: unknown[] }).chats
      : null;

  if (!rawThreads) {
    return { ok: false, error: 'Backup file does not contain a chat list.' };
  }

  const incoming: ChatThread[] = [];
  for (const item of rawThreads) {
    if (!item || typeof item !== 'object') continue;
    const t = item as Partial<ChatThread>;
    if (typeof t.id !== 'string' || !t.id.trim() || !Array.isArray(t.messages)) continue;
    const msgs = t.messages
      .filter(
        (m): m is ChatThread['messages'][number] =>
          !!m &&
          typeof m === 'object' &&
          (m.role === 'user' || m.role === 'assistant') &&
          typeof m.text === 'string',
      )
      .map((m, idx) => ({
        id: typeof m.id === 'string' && m.id.trim() ? m.id : `${t.id}-m-${idx}`,
        role: m.role,
        text: m.text,
        ts: typeof m.ts === 'number' && Number.isFinite(m.ts) ? m.ts : Date.now(),
      }));
    incoming.push({
      id: t.id,
      title: typeof t.title === 'string' && t.title.trim() ? t.title : 'Restored Chat',
      updatedAt: typeof t.updatedAt === 'number' && Number.isFinite(t.updatedAt) ? t.updatedAt : Date.now(),
      messages: msgs,
    });
  }

  if (incoming.length === 0) {
    return { ok: false, error: 'No valid chat threads found in backup.' };
  }

  let addedThreads = 0;
  let addedMessages = 0;
  const byId = new Map<string, ChatThread>(chats().map((t) => [t.id, t]));

  for (const inc of incoming) {
    const existing = byId.get(inc.id);
    if (!existing) {
      byId.set(inc.id, inc);
      addedThreads += 1;
      addedMessages += inc.messages.length;
      continue;
    }
    const seen = new Set(existing.messages.map((m) => m.id));
    const fresh = inc.messages.filter((m) => !seen.has(m.id));
    if (fresh.length > 0) {
      addedMessages += fresh.length;
      byId.set(inc.id, {
        ...existing,
        updatedAt: Math.max(existing.updatedAt, inc.updatedAt),
        messages: [...existing.messages, ...fresh].sort((a, b) => a.ts - b.ts),
      });
    }
  }

  const merged = Array.from(byId.values()).sort((a, b) => b.updatedAt - a.updatedAt);
  try {
    localStorage.setItem(CHATS_KEY, JSON.stringify(merged));
  } catch {
    return { ok: false, error: 'Could not save restored chats to local storage (quota exceeded).' };
  }
  setChats(merged);
  if (!merged.some((t) => t.id === activeChatId()) && merged.length > 0) {
    setActiveChatId(merged[0].id);
  }
  return { ok: true, addedThreads, addedMessages, totalThreads: merged.length };
}

export function createChatThread() {
  const id = `thread-${Date.now()}`;
  const thread: ChatThread = {
    id,
    title: 'New Chat',
    updatedAt: Date.now(),
    messages: [],
  };
  setChats((prev) => {
    const next = [thread, ...prev];
    try { localStorage.setItem(CHATS_KEY, JSON.stringify(next)); } catch { }
    return next;
  });
  setActiveChatId(id);
}

export function appendChatMessage(threadId: string, role: 'user' | 'assistant', text: string) {
  setChats((prev) => {
    const next = prev.map((t) => {
      if (t.id !== threadId) return t;
      const title = t.messages.length === 0 && role === 'user' ? text.slice(0, 36) : t.title;
      return {
        ...t,
        title,
        updatedAt: Date.now(),
        messages: [...t.messages, { id: `m-${Date.now()}`, role, text, ts: Date.now() }],
      };
    });
    try { localStorage.setItem(CHATS_KEY, JSON.stringify(next)); } catch { }
    return next;
  });
}

type TauriWindow = {
  __TAURI_INTERNALS__?: {
    invoke?: (cmd: string, args?: unknown) => Promise<unknown>;
  };
  __TAURI__?: {
    event?: {
      listen?: (event: string, cb: (ev: { payload?: unknown }) => void) => Promise<() => void>;
    };
  };
};

async function tauriInvoke<T = unknown>(cmd: string, args?: unknown): Promise<T | null> {
  try {
    const w = window as unknown as TauriWindow;
    if (w.__TAURI_INTERNALS__?.invoke) {
      return (await w.__TAURI_INTERNALS__.invoke(cmd, args)) as T;
    }
  } catch {
    // running in non-Tauri preview
  }
  return null;
}

export async function restoreAndFocusWindow() {
  await tauriInvoke('restore_and_focus_window');
}

export async function hideToTray() {
  await tauriInvoke('hide_to_tray');
}

export async function refreshBackendStatus() {
  const st = await tauriInvoke<{
    running: boolean;
    healthy: boolean;
    status: string;
    port: number;
    restarts: number;
    last_error?: string | null;
  }>('get_backend_status');
  if (st) setBackendStatus(st);
  return st;
}

export async function restartBackend() {
  const st = await tauriInvoke<{
    running: boolean;
    healthy: boolean;
    status: string;
    port: number;
    restarts: number;
    last_error?: string | null;
  }>('restart_backend');
  if (st) setBackendStatus(st);
  await refreshTauriIpcToken();
  if (ws) {
    try { ws.close(); } catch { }
    ws = null;
  }
  window.setTimeout(() => connectWebSocket(), 1500);
  return st;
}

export async function quitDesktopApp() {
  const res = await tauriInvoke('quit_app');
  if (res === null) {
    try {
      navigator.sendBeacon(`${getBackendHttpBase()}/ui/closing`, '{}');
    } catch {
      // ignore
    }
  }
}

export async function fetchWakeState(): Promise<WakeSettingsState | null> {
  try {
    const res = await fetch(`${getBackendHttpBase()}/wake/state`, { credentials: 'include' });
    if (!res.ok) return null;
    const data = await res.json();
    if (data?.ok) {
      setWakeState(data as WakeSettingsState);
      return data as WakeSettingsState;
    }
  } catch {
    // backend offline
  }
  return null;
}

export async function updateWakeConfig(
  patch: Partial<WakeSettingsState['config']>,
): Promise<WakeSettingsState | null> {
  try {
    const res = await fetch(`${getBackendHttpBase()}/wake/config`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify(patch),
    });
    if (!res.ok) return null;
    const data = await res.json();
    if (data?.ok) {
      setWakeState(data as WakeSettingsState);
      return data as WakeSettingsState;
    }
  } catch {
    // ignore
  }
  return null;
}

let lastWakeHandoffKey = '';

function syncWakeHandoff() {
  const mode: 'active' | 'standby' = micOn() ? 'active' : 'standby';
  const speaking = phase() === 'speaking';
  const key = `${mode}:${speaking ? 1 : 0}`;
  if (key === lastWakeHandoffKey) return;
  lastWakeHandoffKey = key;
  void setWakeHandoff(mode, speaking);
}

export async function setWakeHandoff(mode: 'standby' | 'active', assistantSpeaking?: boolean) {
  try {
    const res = await fetch(`${getBackendHttpBase()}/wake/handoff`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ mode, assistantSpeaking }),
    });
    if (!res.ok) return null;
    const data = await res.json();
    if (data?.ok) setWakeState(data as WakeSettingsState);
    return data;
  } catch {
    return null;
  }
}

export async function fetchWakeHistory(limit = 50): Promise<WakeHistoryEntry[]> {
  try {
    const res = await fetch(`${getBackendHttpBase()}/wake/history?limit=${limit}`, { credentials: 'include' });
    if (!res.ok) return [];
    const data = await res.json();
    if (data?.ok && Array.isArray(data.history)) {
      setWakeHistory(data.history as WakeHistoryEntry[]);
      return data.history as WakeHistoryEntry[];
    }
  } catch {
    // ignore
  }
  return [];
}

export async function clearWakeHistory() {
  try {
    await fetch(`${getBackendHttpBase()}/wake/history/clear`, {
      method: 'POST',
      credentials: 'include',
    });
    setWakeHistory([]);
  } catch {
    // ignore
  }
}

export async function testWakeTrigger(trigger: 'double_clap' | 'single_clap' | 'wake_word' = 'double_clap') {
  try {
    await fetch(`${getBackendHttpBase()}/wake/test`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ trigger }),
    });
  } catch {
    // ignore
  }
}

export async function fetchDiagnosticsLogs(opts: {
  q?: string;
  level?: string;
  source?: string;
  limit?: number;
} = {}): Promise<DiagnosticsLogEntry[]> {
  try {
    const params = new URLSearchParams();
    if (opts.q) params.set('q', opts.q);
    if (opts.level) params.set('level', opts.level);
    if (opts.source) params.set('source', opts.source);
    params.set('limit', String(opts.limit ?? 250));
    const res = await fetch(`${getBackendHttpBase()}/diagnostics/logs?${params.toString()}`, {
      credentials: 'include',
    });
    if (!res.ok) return [];
    const data = await res.json();
    if (data?.ok && Array.isArray(data.logs)) {
      setDiagnosticsLogs(data.logs as DiagnosticsLogEntry[]);
      return data.logs as DiagnosticsLogEntry[];
    }
  } catch {
    // ignore
  }
  return [];
}

export async function fetchDiagnosticsFiles(): Promise<DiagnosticsLogFile[]> {
  try {
    const res = await fetch(`${getBackendHttpBase()}/diagnostics/files`, { credentials: 'include' });
    if (!res.ok) return [];
    const data = await res.json();
    if (data?.ok && Array.isArray(data.files)) {
      setDiagnosticsFiles(data.files as DiagnosticsLogFile[]);
      if (typeof data.logDir === 'string') setDiagnosticsDir(data.logDir);
      return data.files as DiagnosticsLogFile[];
    }
  } catch {
    // ignore
  }
  return [];
}

export async function rotateDiagnosticsLogs() {
  try {
    const res = await fetch(`${getBackendHttpBase()}/diagnostics/rotate`, {
      method: 'POST',
      credentials: 'include',
    });
    if (!res.ok) return false;
    const data = await res.json();
    if (Array.isArray(data?.files)) setDiagnosticsFiles(data.files as DiagnosticsLogFile[]);
    return Boolean(data?.ok);
  } catch {
    return false;
  }
}

async function syncNativeWindow(s: UltronSettings) {
  await tauriInvoke('sync_ui_state', {
    theme: s.theme,
    wakeWord: s.wakeWord,
    pilotActive: pilot().active,
    phase: phase(),
  });
}

export function initUltronApp() {
  if (initialized) return;
  initialized = true;

  applyWorkspaceTheme(workspaceTheme());
  connectWebSocket();
  fetchHealth();
  void fetchWakeState();
  void fetchWakeHistory();
  void refreshBackendStatus();
  void checkForUpdates();

  // Respect OS reduced-motion preference automatically on first boot
  if (typeof window.matchMedia === 'function' && window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    updateSettings({ reducedMotion: true });
  }

  // Listen for native Tauri v2 tray menu & pilot-halt events via @tauri-apps/api/event
  if (isTauriHost()) {
    void tauriEventListen('open-mission-control', () => setMissionControlOpen(true)).catch(() => { });
    void tauriEventListen('open-diagnostics', () => setDiagnosticsOpen(true)).catch(() => { });
    void tauriEventListen('open-support', () => setSupportOpen(true)).catch(() => { });
    void tauriEventListen('pilot-halted', () => stopPilot()).catch(() => { });
    void tauriEventListen<{ key?: string; value?: boolean }>('tray-toggle', (ev) => {
      const key = ev.payload?.key;
      const val = Boolean(ev.payload?.value);
      if (key === 'wakeWord') {
        updateSettings({ wakeWord: val });
        void updateWakeConfig({ enabled: val });
      } else if (key === 'pilot') {
        if (val) startPilot('Interactive desktop control');
        else stopPilot();
      }
    }).catch(() => { });
    void tauriEventListen<string>('tray-mic', (ev) => {
      const id = String(ev.payload || '');
      if (id.startsWith('mic_')) {
        const micId = id.slice(4);
        void updateWakeConfig({ microphone_id: micId === 'default' ? null : micId });
      }
    }).catch(() => { });
  }

  // Periodic clock / priority expiration tick
  window.setInterval(() => setNowTick(Date.now()), 250);

  // Sync SpeechSynthesis voices
  if ('speechSynthesis' in window) {
    const loadVoices = () => {
      const voices = window.speechSynthesis.getVoices().filter((v) => v.lang.startsWith('en') || v.lang.startsWith('hi') || v.lang.startsWith('kn'));
      setAvailableVoices(voices);
    };
    loadVoices();
    window.speechSynthesis.onvoiceschanged = loadVoices;
  }

  // ?orbdemo mode cycling through all 10 states
  const params = new URLSearchParams(window.location.search);
  if (params.has('orbdemo')) {
    let idx = 0;
    const advance = () => {
      const step = DEMO_TOUR[idx % DEMO_TOUR.length];
      setDemoStateOverride(step.state);
      idx++;
      window.setTimeout(advance, step.durationMs);
    };
    advance();
  }

  // ?setup=1 forces first-run wizard immediately
  if (params.get('setup') === '1') {
    setTourStep(1);
    setTourOpen(true);
  }

  // Default to LiveKit Realtime voice immediately after backend health resolves room config
  void (async () => {
    await fetchHealth();
    if (!params.has('noconnect')) {
      const ok = await connectLiveKit();
      if (!ok) {
        window.setTimeout(() => {
          if (!livekitConnected() && !params.has('noconnect')) {
            void connectLiveKit();
          }
        }, 5000);
      }
    }
  })();

  // Notify local desktop bridge only in external browser mode (Tauri handles shutdown via quit_app).
  if (!isTauriHost()) {
    const notifyClosing = () => {
      try {
        navigator.sendBeacon(`${getBackendHttpBase()}/ui/closing`, '{}');
      } catch {
        // ignore
      }
    };
    window.addEventListener('beforeunload', notifyClosing);
    window.addEventListener('pagehide', notifyClosing);
  }

  // Browser history back/forward
  window.addEventListener('popstate', () => {
    const p = window.location.pathname;
    setRouteSignal((p === '/' ? '/' : p) as RoutePath);
  });
}

function setTourOpenTracked(v: boolean) {
  setTourOpen(v);
  if (!v && !micOn() && !autoMicAttempted) {
    autoMicAttempted = true;
    enableLiveMicrophone(true);
  }
}

function setVisionOpenTracked(v: boolean) {
  if (visionOpen() !== v) sendWs('ui_event', { action: 'Vision Panel', detail: v ? 'Opened' : 'Closed' });
  setVisionOpen(v);
}

function setMapsOpenTracked(v: boolean) {
  if (mapsOpen() !== v) sendWs('ui_event', { action: 'Maps Drawer', detail: v ? 'Opened' : 'Closed' });
  setMapsOpen(v);
}

function setShoppingOpenTracked(v: boolean) {
  if (shoppingOpen() !== v) sendWs('ui_event', { action: 'Shopping Drawer', detail: v ? 'Opened' : 'Closed' });
  setShoppingOpen(v);
}

function setKnowledgeOpenTracked(v: boolean) {
  if (knowledgeOpen() !== v) sendWs('ui_event', { action: 'Knowledge Drawer', detail: v ? 'Opened' : 'Closed' });
  setKnowledgeOpen(v);
}

function setWidgetsOpenTracked(v: boolean) {
  if (widgetsOpen() !== v) sendWs('ui_event', { action: 'Widgets Drawer', detail: v ? 'Opened' : 'Closed' });
  setWidgetsOpen(v);
}

function setDeepResearchTracked(v: boolean) {
  if (deepResearch() !== v) sendWs('ui_event', { action: 'Deep Research', detail: v ? 'Enabled' : 'Disabled' });
  setDeepResearch(v);
}

function setSelectedModelTracked(m: ModelOption) {
  if (selectedModel().id !== m.id) {
    sendWs('ui_event', { action: 'Model Switched', detail: `${selectedModel().name} -> ${m.name}` });
  }
  setSelectedModel(m);
}

export const ultronStore = {
  route,
  navigate,
  exitVoiceMode,
  settings,
  updateSettings,
  resetSettings,
  workspaceTheme,
  setWorkspaceTheme,
  phase,
  setPhase,
  micOn,
  toggleMic,
  interruptAssistant,
  followUpSec,
  heardLive,
  visionOpen,
  setVisionOpen: setVisionOpenTracked,
  mapsOpen,
  setMapsOpen: setMapsOpenTracked,
  mapState,
  setMapState,
  shoppingOpen,
  setShoppingOpen: setShoppingOpenTracked,
  shoppingState,
  setShoppingState,
  knowledgeOpen,
  setKnowledgeOpen: setKnowledgeOpenTracked,
  widgetsOpen,
  setWidgetsOpen: setWidgetsOpenTracked,
  forgedWidgets,
  setForgedWidgets,
  ragState,
  setRagState,
  remoteStatus,
  setRemoteStatus,
  remoteAlert,
  setRemoteAlert,
  activityOpen,
  setActivityOpen,
  settingsOpen,
  setSettingsOpen,
  missionControlOpen,
  setMissionControlOpen,
  diagnosticsOpen,
  setDiagnosticsOpen,
  wakeState,
  wakeHistory,
  lastWakeEvent,
  fetchWakeState,
  updateWakeConfig,
  setWakeHandoff,
  fetchWakeHistory,
  clearWakeHistory,
  testWakeTrigger,
  diagnosticsLogs,
  diagnosticsFiles,
  diagnosticsDir,
  fetchDiagnosticsLogs,
  fetchDiagnosticsFiles,
  rotateDiagnosticsLogs,
  backendStatus,
  refreshBackendStatus,
  restartBackend,
  restoreAndFocusWindow,
  hideToTray,
  quitDesktopApp,
  tourOpen,
  setTourOpen: setTourOpenTracked,
  tourStep,
  setTourStep,
  openTourAtStep,
  supportOpen,
  setSupportOpen,
  commandPaletteOpen,
  setCommandPaletteOpen,
  systemModalOpen,
  setSystemModalOpen,
  amp,
  agentBands,
  micSpectrum,
  agentSpectrum,
  userTone,
  listenLevel,
  nightMode,
  presenceState,
  orbState,
  transcript,
  pushTranscript,
  toolFeed,
  activeTaskText,
  stats,
  health,
  updateInfo,
  checkForUpdates,
  friendlyErrorMessage,
  selfTest,
  runSelfTest,
  bounty,
  pilot,
  startPilot,
  stopPilot,
  approvals,
  decideApproval,
  contextSuggestion,
  dismissContextSuggestion,
  chats,
  activeChatId,
  setActiveChatId,
  createChatThread,
  appendChatMessage,
  exportChatsBackup,
  importChatsBackup,
  deepResearch,
  setDeepResearch: setDeepResearchTracked,
  selectedModel,
  setSelectedModel: setSelectedModelTracked,
  availableModels,
  wsConnected,
  livekitConnected,
  availableVoices,
  wrappedStats,
  sendCommand,
  sendWs,
  connectLiveKit,
  fetchHealth,
  fetchStats,
  refreshWindowsEnv,
  openWindowsEnvSettings,
  getBackendHttpBase,
};
