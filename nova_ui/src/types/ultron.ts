export type ThemeId = 'ultron' | 'neon' | 'arc' | 'crimson' | 'gold' | 'emerald' | 'violet';
export type LookMode = 'orb' | 'humanoid';
export type CoreMode = 'neural' | 'classic';
export type OrbState =
  | 'idle'
  | 'wake'
  | 'listen'
  | 'easy'
  | 'normal'
  | 'hard'
  | 'tool'
  | 'speak'
  | 'success'
  | 'error';

export type Phase = 'idle' | 'listening' | 'thinking' | 'speaking';
export type EffortLevel = 'easy' | 'normal' | 'hard';
export type WorkspaceTheme = 'light' | 'dark' | 'system';
export type RoutePath =
  | '/'
  | '/ultron'
  | '/dashboard'
  | '/data-sources'
  | '/agents'
  | '/logs'
  | '/settings'
  | '/get-started'
  | '/profile';

export interface ThemeSpec {
  id: ThemeId;
  label: string;
  hex: string;
}

export const THEMES: ThemeSpec[] = [
  { id: 'ultron', label: 'Nova red', hex: '#ff2a1f' },
  { id: 'neon', label: 'Neon blue', hex: '#2f9bff' },
  { id: 'arc', label: 'Arc cyan', hex: '#3ee6ff' },
  { id: 'crimson', label: 'Crimson', hex: '#ff4d5e' },
  { id: 'gold', label: 'Gold', hex: '#ffc247' },
  { id: 'emerald', label: 'Emerald', hex: '#3dffa8' },
  { id: 'violet', label: 'Violet', hex: '#b388ff' },
];

export interface TranscriptMessage {
  id: string;
  who: 'user' | 'ultron' | 'system';
  text: string;
  ts: number;
  streaming?: boolean;
}

export interface ToolFeedItem {
  id: string;
  name: string;
  args: string;
  result: string;
  ts: number;
  channel: string;
  status: 'running' | 'done' | 'error';
}

export interface SystemDeviceInfo {
  hostname?: string;
  osName?: string;
  osVersion?: string;
  arch?: string;
  cpuName?: string;
  cpuPhysical?: number | null;
  cpuLogical?: number | null;
  cpuFreqMhz?: number | null;
  cpuMaxMhz?: number | null;
  diskPct?: number | null;
  diskUsed?: number | null;
  diskTotal?: number | null;
  batteryPct?: number | null;
  batteryPlugged?: boolean | null;
  localDate?: string;
  localTime?: string;
  localTimeIso?: string;
  timezone?: string;
}

export interface SystemStats {
  ts: number;
  psutil: boolean;
  cpu: number | null;
  cpu_cores?: number[] | null;
  cpu_history?: number[];
  ram_pct: number | null;
  ram_used: number | null;
  ram_total: number | null;
  uptime_s: number | null;
  gpu: {
    util: number | null;
    mem_used: number | null;
    mem_total: number | null;
    temp: number | null;
    name: string | null;
  } | null;
  device?: SystemDeviceInfo;
  health?: {
    overall: number;
    brain: number;
    voice: number;
    tools: number;
  };
  first_word_s?: number | null;
  avg_response_s?: number | null;
  model_latency_s?: number | null;
}

export interface SelfTestCheck {
  name: string;
  ok: boolean;
  detail?: string;
}

export interface SelfTestState {
  visible: boolean;
  running: boolean;
  state: string;
  section: string;
  done: number;
  total: number;
  took_s: number;
  finished_at: number;
  checks: SelfTestCheck[];
}

export type FindingSeverity = 'critical' | 'high' | 'medium' | 'low' | 'info';

export interface BountyFinding {
  id: string;
  severity: FindingSeverity;
  title: string;
  target: string;
}

export interface BountyState {
  active: boolean;
  target: string;
  findings: BountyFinding[];
}

export interface PilotState {
  active: boolean;
  task: string;
  step: number;
  statusText: string;
  state: 'ready' | 'busy' | 'done' | 'halt';
  elapsed_s: number;
}

export interface ApprovalItem {
  id: string;
  risk: 'Trivial' | 'Low' | 'Medium' | 'High';
  tool: string;
  summary: string;
  ts: number;
}

export interface UltronSettings {
  assistantName: string;
  theme: ThemeId;
  look: LookMode;
  core: CoreMode;
  brain: 'cloud' | 'local';
  stt: 'livekit' | 'browser' | 'whisper';
  lang: 'en-IN' | 'en-GB' | 'en-US' | 'hi-IN';
  ttsEngine: 'ultron' | 'browser' | 'kokoro';
  voiceId: string;
  speakingSpeed: number;
  replies: 'short' | 'detailed';
  actualName: string;
  callUser: string;
  createdBy: string;
  ownerName: string;
  pauseMs: number;
  bargeIn: boolean;
  micSensitivity: number;
  wakeWord: boolean;
  ownerLock: boolean;
  ownerKey: string;
  phonePcAddress: string;
  phonePairingKey: string;
  phoneCloudUrl: string;
  phoneCloudKey: string;
  phoneCloudModel: string;
  phoneLinked: boolean;
  supporterName: string;
  supporterKey: string;
  tourDone: boolean;
  voiceprintEnrolled: boolean;
}

export const DEFAULT_SETTINGS: UltronSettings = {
  assistantName: 'Nova',
  theme: 'ultron',
  look: 'orb',
  core: 'neural',
  brain: 'cloud',
  stt: 'livekit',
  lang: 'en-IN',
  ttsEngine: 'ultron',
  voiceId: 'Leda',
  speakingSpeed: 1.05,
  replies: 'short',
  actualName: '',
  callUser: 'sir',
  createdBy: 'Sachin',
  ownerName: 'Sachin',
  pauseMs: 300,
  bargeIn: true,
  micSensitivity: 3,
  wakeWord: true,
  ownerLock: false,
  ownerKey: '',
  phonePcAddress: '',
  phonePairingKey: '',
  phoneCloudUrl: '',
  phoneCloudKey: '',
  phoneCloudModel: '',
  phoneLinked: false,
  supporterName: '',
  supporterKey: '',
  tourDone: false,
  voiceprintEnrolled: false,
};

export interface ChatThread {
  id: string;
  title: string;
  updatedAt: number;
  messages: { id: string; role: 'user' | 'assistant'; text: string; ts: number }[];
}

export interface ModelOption {
  id: string;
  name: string;
  provider: string;
  kind: 'installed' | 'catalogue' | 'cloud';
  badge?: string;
}

export interface ContextSuggestionState {
  app: string;
  predictedNext: string | null;
  suggestions: string[];
  ts: number;
}
