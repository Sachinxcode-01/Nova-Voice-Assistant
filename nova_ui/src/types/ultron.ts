export type ThemeId =
  | 'ultron'
  | 'neon'
  | 'arc'
  | 'crimson'
  | 'gold'
  | 'emerald'
  | 'violet'
  | 'sapphire'
  | 'solar'
  | 'rose'
  | 'aurora';
export type LookMode = 'orb' | 'humanoid';
export type CoreMode =
  | 'neural'
  | 'classic'
  | 'prism'
  | 'singularity'
  | 'heart'
  | 'aether';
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
  | '/privacy'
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
  { id: 'sapphire', label: 'Quantum sapphire', hex: '#38bdf8' },
  { id: 'solar', label: 'Solar gold', hex: '#f59e0b' },
  { id: 'rose', label: 'Heart rose', hex: '#ff4d8d' },
  { id: 'aurora', label: 'Aurora mint', hex: '#00f5d4' },
];

export interface CoreEditionSpec {
  id: CoreMode;
  tier: string;
  label: string;
  shortLabel: string;
  tagline: string;
  particles: string;
  defaultTheme: ThemeId;
  isNew?: boolean;
  isEmotional?: boolean;
}

export const CORE_EDITIONS: CoreEditionSpec[] = [
  {
    id: 'neural',
    tier: 'BASE',
    label: 'Neural Orb (Classic 3D dust cloud)',
    shortLabel: 'Neural',
    tagline: 'Original red dust cloud & neuron lines',
    particles: '60k+',
    defaultTheme: 'ultron',
  },
  {
    id: 'classic',
    tier: 'LITE',
    label: 'Classic Web (Canvas 2D, lightest)',
    shortLabel: 'Classic',
    tagline: 'Lightweight Fibonacci web, no WebGL',
    particles: '920',
    defaultTheme: 'arc',
  },
  {
    id: 'prism',
    tier: '01',
    label: 'Quantum Prism (Geodesic lattice + glass HUD)',
    shortLabel: 'Prism',
    tagline: 'Obsidian sapphire geodesic core & harmonic rings',
    particles: '65k',
    defaultTheme: 'sapphire',
    isNew: true,
  },
  {
    id: 'singularity',
    tier: '02',
    label: 'Singularity Core (Accretion disk + polar jets)',
    shortLabel: 'Singularity',
    tagline: 'Relativistic molten-gold disk & lensing halo',
    particles: '95k',
    defaultTheme: 'solar',
    isNew: true,
  },
  {
    id: 'heart',
    tier: '03',
    label: 'Heart Edition (Art & Emotional companion)',
    shortLabel: 'Heart ♥',
    tagline: 'Living 3D heart, lub-dub pulse & tone aura',
    particles: '90k',
    defaultTheme: 'rose',
    isNew: true,
    isEmotional: true,
  },
  {
    id: 'aether',
    tier: '04',
    label: 'Aether Matrix (Morphing curl nebula · flagship)',
    shortLabel: 'Aether',
    tagline: 'Sphere/torus/galaxy fluid aurora neural core',
    particles: '130k',
    defaultTheme: 'aurora',
    isNew: true,
  },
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

export interface RagCitation {
  id: string;
  filePath: string;
  fileName: string;
  pageNumber: number;
  chunkIndex: number;
  score: number;
  snippet: string;
}

export interface RagProgress {
  indexed: number;
  total: number;
  status: 'idle' | 'indexing' | 'done' | 'error' | string;
  currentFile?: string;
}

export interface RagState {
  folders: string[];
  indexedFiles: number;
  progress: RagProgress;
  citations: RagCitation[];
  lastQuery: string;
  dbDir?: string;
  embedModel?: string;
}

export interface RemoteAuditEntry {
  ts: number;
  channel: string;
  sender: string;
  action: string;
  status: string;
  detail: string;
}

export interface RemoteControlStatus {
  running: boolean;
  telegram: string;
  telegramLabel: string;
  telegramConfigured: boolean;
  whatsapp: string;
  whatsappLabel: string;
  whatsappConfigured: boolean;
  error?: string;
  audit: RemoteAuditEntry[];
}

export interface RemoteAlertToast {
  id: string;
  channel: string;
  action: string;
  summary: string;
  title: string;
  message: string;
  ts: number;
}

export interface RagCitation {
  id: string;
  filePath: string;
  fileName: string;
  pageNumber: number;
  chunkIndex: number;
  score: number;
  snippet: string;
}

export interface RagProgress {
  indexed: number;
  total: number;
  status: 'idle' | 'indexing' | 'done' | 'error' | string;
  currentFile?: string;
}

export interface RagState {
  folders: string[];
  indexedFiles: number;
  progress: RagProgress;
  citations: RagCitation[];
  lastQuery: string;
  dbDir?: string;
  embedModel?: string;
}

export interface RemoteAuditEntry {
  ts: number;
  channel: string;
  sender: string;
  action: string;
  status: string;
  detail: string;
}

export interface RemoteControlStatus {
  running: boolean;
  telegram: string;
  telegramLabel: string;
  telegramConfigured: boolean;
  whatsapp: string;
  whatsappLabel: string;
  whatsappConfigured: boolean;
  error?: string;
  audit: RemoteAuditEntry[];
}

export interface RemoteAlertToast {
  id: string;
  channel: string;
  action: string;
  summary: string;
  title: string;
  message: string;
  ts: number;
}

export interface UltronSettings {
  assistantName: string;
  theme: ThemeId;
  look: LookMode;
  core: CoreMode;
  brain: 'cloud' | 'local';
  stt: 'livekit' | 'browser' | 'whisper';
  lang: 'hi-IN' | 'kn-IN' | 'en-IN' | 'en-GB' | 'en-US';
  ttsEngine: 'ultron';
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
  lang: 'hi-IN',
  ttsEngine: 'ultron',
  voiceId: 'Leda',
  speakingSpeed: 1.0,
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

export interface RagCitation {
  id: string;
  filePath: string;
  fileName: string;
  pageNumber: number;
  chunkIndex: number;
  score: number;
  snippet: string;
}

export interface RagProgress {
  indexed: number;
  total: number;
  status: 'idle' | 'indexing' | 'done' | 'error' | string;
  currentFile?: string;
}

export interface RagState {
  folders: string[];
  indexedFiles: number;
  progress: RagProgress;
  citations: RagCitation[];
  lastQuery: string;
  dbDir?: string;
  embedModel?: string;
}

export interface RemoteAuditEntry {
  ts: number;
  channel: string;
  sender: string;
  action: string;
  status: string;
  detail: string;
}

export interface RemoteControlStatus {
  running: boolean;
  telegram: string;
  telegramLabel: string;
  telegramConfigured: boolean;
  whatsapp: string;
  whatsappLabel: string;
  whatsappConfigured: boolean;
  error?: string;
  audit: RemoteAuditEntry[];
}

export interface RemoteAlertToast {
  id: string;
  channel: string;
  action: string;
  summary: string;
  title: string;
  message: string;
  ts: number;
}

export interface RagCitation {
  id: string;
  filePath: string;
  fileName: string;
  pageNumber: number;
  chunkIndex: number;
  score: number;
  snippet: string;
}

export interface RagProgress {
  indexed: number;
  total: number;
  status: 'idle' | 'indexing' | 'done' | 'error' | string;
  currentFile?: string;
}

export interface RagState {
  folders: string[];
  indexedFiles: number;
  progress: RagProgress;
  citations: RagCitation[];
  lastQuery: string;
  dbDir?: string;
  embedModel?: string;
}

export interface RemoteAuditEntry {
  ts: number;
  channel: string;
  sender: string;
  action: string;
  status: string;
  detail: string;
}

export interface RemoteControlStatus {
  running: boolean;
  telegram: string;
  telegramLabel: string;
  telegramConfigured: boolean;
  whatsapp: string;
  whatsappLabel: string;
  whatsappConfigured: boolean;
  error?: string;
  audit: RemoteAuditEntry[];
}

export interface RemoteAlertToast {
  id: string;
  channel: string;
  action: string;
  summary: string;
  title: string;
  message: string;
  ts: number;
}

export interface MapLatLng {
  lat: number;
  lng: number;
}

export interface MapPlace {
  id?: string;
  name: string;
  address?: string;
  lat: number | null;
  lng: number | null;
  rating?: number | null;
  ratingCount?: number;
  category?: string;
  openNow?: boolean | null;
  priceLevel?: string;
  mapsUri?: string;
  streetViewUrl?: string;
  vibeSummary?: string;
  detourMinutes?: number;
  corridorKm?: number;
}

export interface MapRouteOption {
  label: string;
  travelMode: string;
  modeLabel: string;
  avoidTolls?: boolean;
  hasTolls?: boolean;
  summary?: string;
  durationSec: number;
  durationText: string;
  staticDurationSec?: number;
  trafficDelayMin?: number;
  distanceMeters: number;
  distanceText: string;
  encodedPolyline?: string;
  polylineSample?: [number, number][];
  start?: MapLatLng | null;
  end?: MapLatLng | null;
}

export interface MapCommuteAlert {
  title: string;
  pillText?: string;
  message: string;
  leaveInMin: number;
}

export interface MapState {
  type?: 'map_update';
  mode: 'places' | 'preview_3d' | 'route';
  title: string;
  subtitle?: string;
  origin?: string;
  destination?: string;
  center?: MapLatLng | null;
  zoom?: number;
  camera?: { range?: number; tilt?: number; heading?: number };
  places?: MapPlace[];
  route?: MapRouteOption | null;
  alternatives?: MapRouteOption[];
  tradeoffs?: string[];
  streetViewUrl?: string;
  deepLink?: string;
  qrTarget?: string;
  qrDataUrl?: string;
  commuteAlert?: MapCommuteAlert | null;
  autoOpen?: boolean;
  ts: number;
}

export interface RagCitation {
  id: string;
  filePath: string;
  fileName: string;
  pageNumber: number;
  chunkIndex: number;
  score: number;
  snippet: string;
}

export interface RagProgress {
  indexed: number;
  total: number;
  status: 'idle' | 'indexing' | 'done' | 'error' | string;
  currentFile?: string;
}

export interface RagState {
  folders: string[];
  indexedFiles: number;
  progress: RagProgress;
  citations: RagCitation[];
  lastQuery: string;
  dbDir?: string;
  embedModel?: string;
}

export interface RemoteAuditEntry {
  ts: number;
  channel: string;
  sender: string;
  action: string;
  status: string;
  detail: string;
}

export interface RemoteControlStatus {
  running: boolean;
  telegram: string;
  telegramLabel: string;
  telegramConfigured: boolean;
  whatsapp: string;
  whatsappLabel: string;
  whatsappConfigured: boolean;
  error?: string;
  audit: RemoteAuditEntry[];
}

export interface RemoteAlertToast {
  id: string;
  channel: string;
  action: string;
  summary: string;
  title: string;
  message: string;
  ts: number;
}

export interface RagCitation {
  id: string;
  filePath: string;
  fileName: string;
  pageNumber: number;
  chunkIndex: number;
  score: number;
  snippet: string;
}

export interface RagProgress {
  indexed: number;
  total: number;
  status: 'idle' | 'indexing' | 'done' | 'error' | string;
  currentFile?: string;
}

export interface RagState {
  folders: string[];
  indexedFiles: number;
  progress: RagProgress;
  citations: RagCitation[];
  lastQuery: string;
  dbDir?: string;
  embedModel?: string;
}

export interface RemoteAuditEntry {
  ts: number;
  channel: string;
  sender: string;
  action: string;
  status: string;
  detail: string;
}

export interface RemoteControlStatus {
  running: boolean;
  telegram: string;
  telegramLabel: string;
  telegramConfigured: boolean;
  whatsapp: string;
  whatsappLabel: string;
  whatsappConfigured: boolean;
  error?: string;
  audit: RemoteAuditEntry[];
}

export interface RemoteAlertToast {
  id: string;
  channel: string;
  action: string;
  summary: string;
  title: string;
  message: string;
  ts: number;
}

export type ShoppingStore = 'flipkart' | 'amazon' | 'ajio';

export interface ShoppingProduct {
  id: string;
  title: string;
  store: ShoppingStore;
  storeLabel?: string;
  price: number | null;
  priceFormatted: string;
  originalPrice?: number | null;
  originalPriceFormatted?: string | null;
  discountPct?: number | null;
  rating?: number | null;
  ratingCount?: number | null;
  deliveryEta?: string;
  imageUrl?: string;
  productUrl: string;
  reviewSummary?: string;
  sizes?: string[];
  isApparel?: boolean;
  inStock?: boolean;
  fallback?: boolean;
}

export interface ShoppingCartItem {
  id?: number;
  productUrl: string;
  store: ShoppingStore;
  title: string;
  price?: number | null;
  priceFormatted?: string;
  size?: string;
  color?: string;
  imageUrl?: string;
  addedTs: number;
}

export interface PriceWatchItem {
  id: number;
  productUrl: string;
  store: ShoppingStore;
  title: string;
  targetPrice: number;
  targetPriceFormatted: string;
  lastPrice?: number | null;
  lastPriceFormatted?: string;
  inStock?: boolean;
  imageUrl?: string;
  active?: boolean;
  alertedAt?: number | null;
  updatedTs?: number;
}

export interface ShoppingOrderUpdate {
  store: ShoppingStore;
  storeLabel: string;
  subject: string;
  status: string;
  eta?: string;
  date?: string;
  snippet?: string;
}

export interface ShoppingState {
  query: string;
  stores: ShoppingStore[];
  products: ShoppingProduct[];
  cartItems: ShoppingCartItem[];
  priceWatches: PriceWatchItem[];
  orders: ShoppingOrderUpdate[];
  lastAlerts: {
    id: number;
    store: ShoppingStore;
    storeLabel: string;
    title: string;
    priceFormatted: string;
    targetPriceFormatted: string;
    reason: string;
    productUrl: string;
  }[];
  ts: number;
}

export interface RagCitation {
  id: string;
  filePath: string;
  fileName: string;
  pageNumber: number;
  chunkIndex: number;
  score: number;
  snippet: string;
}
export interface RagProgress {
  indexed: number;
  total: number;
  status: 'idle' | 'indexing' | 'done' | 'error' | string;
  currentFile?: string;
}

export interface RagState {
  folders: string[];
  indexedFiles: number;
  progress: RagProgress;
  citations: RagCitation[];
  lastQuery: string;
  dbDir?: string;
  embedModel?: string;
}

export interface RemoteAuditEntry {
  ts: number;
  channel: string;
  sender: string;
  action: string;
  status: string;
  detail: string;
}

export interface RemoteControlStatus {
  running: boolean;
  telegram: string;
  telegramLabel: string;
  telegramConfigured: boolean;
  whatsapp: string;
  whatsappLabel: string;
  whatsappConfigured: boolean;
  error?: string;
  audit: RemoteAuditEntry[];
}

export interface RemoteAlertToast {
  id: string;
  channel: string;
  action: string;
  summary: string;
  title: string;
  message: string;
  ts: number;
}


export interface RagCitation {
  id: string;
  filePath: string;
  fileName: string;
  pageNumber: number;
  chunkIndex: number;
  score: number;
  snippet: string;
}

export interface RagProgress {
  indexed: number;
  total: number;
  status: 'idle' | 'indexing' | 'done' | 'error' | string;
  currentFile?: string;
}

export interface RagState {
  folders: string[];
  indexedFiles: number;
  progress: RagProgress;
  citations: RagCitation[];
  lastQuery: string;
  dbDir?: string;
  embedModel?: string;
}

export interface RemoteAuditEntry {
  ts: number;
  channel: string;
  sender: string;
  action: string;
  status: string;
  detail: string;
}

export interface RemoteControlStatus {
  running: boolean;
  telegram: string;
  telegramLabel: string;
  telegramConfigured: boolean;
  whatsapp: string;
  whatsappLabel: string;
  whatsappConfigured: boolean;
  error?: string;
  audit: RemoteAuditEntry[];
}

export interface RemoteAlertToast {
  id: string;
  channel: string;
  action: string;
  summary: string;
  title: string;
  message: string;
  ts: number;
}
