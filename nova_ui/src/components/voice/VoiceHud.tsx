import {
  Activity,
  BookOpen,
  Crosshair,
  Eye,
  History,
  LayoutGrid,
  MapPin,
  Mic,
  MicOff,
  Settings2,
  ShoppingBag,
  Sparkles,
  Square,
  Terminal,
  X,
} from 'lucide-solid';
import {
  For,
  Show,
  createEffect,
  createMemo,
  createSignal,
  onCleanup,
  onMount,
} from 'solid-js';
import { getThemeHex } from '../../lib/theme';
import { AetherMatrixOrb } from '../../orb/AetherMatrixOrb';
import { ClassicOrb } from '../../orb/ClassicOrb';
import { HeartEditionOrb } from '../../orb/HeartEditionOrb';
import { NeuralOrbRenderer } from '../../orb/NeuralOrb';
import { QuantumPrismOrb } from '../../orb/QuantumPrismOrb';
import { SentinelHumanoidRenderer } from '../../orb/SentinelHumanoid';
import { SingularityOrb } from '../../orb/SingularityOrb';
import { PresenceBodyController } from '../../orb/presenceBody';
import type { OrbEngine } from '../../orb/sharedWebgl';
import { ultronStore } from '../../state/ultronStore';
import { CORE_EDITIONS, type CoreMode } from '../../types/ultron';
import { KnowledgeDrawer } from '../KnowledgeDrawer';
import { MapsDrawer } from '../MapsDrawer';
import { ShoppingDrawer } from '../ShoppingDrawer';
import { WidgetForgeDrawer } from '../WidgetForgeDrawer';
import { ActivityDrawer } from './ActivityDrawer';
import { DiagnosticsPanel } from './DiagnosticsPanel';
import { MissionControlDrawer } from './MissionControlDrawer';
import { RemoteControlBadge } from './RemoteControlWidget';
import { SettingsDrawer } from './SettingsDrawer';
import { SupportModal } from './SupportModal';
import { UltronTour } from './UltronTour';
import { VisionMode } from './VisionMode';

function formatClock(d: Date): { hm: string; date: string } {
  const hh = String(d.getHours()).padStart(2, '0');
  const mm = String(d.getMinutes()).padStart(2, '0');
  const days = ['SUN', 'MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
  const months = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'];
  return {
    hm: `${hh}:${mm}`,
    date: `${days[d.getDay()]}, ${d.getDate()} ${months[d.getMonth()]}`,
  };
}

function formatUptime(sec: number | null | undefined, wsConnected: boolean): string {
  if (!wsConnected && sec == null) return 'connecting…';
  if (sec == null) return '0s';
  if (sec < 60) return `${sec}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  if (m < 60) return `${m}m ${s}s`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

function formatAgo(ts: number, now: number): string {
  const s = Math.max(0, Math.floor((now - ts) / 1000));
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  return `${Math.floor(m / 60)}h ago`;
}

function formatGb(bytes: number | null | undefined): string {
  if (!bytes) return '0.0';
  return (bytes / (1024 ** 3)).toFixed(1);
}

export function VoiceHud() {
  const [clockNow, setClockNow] = createSignal(new Date());
  const [splashDone, setSplashDone] = createSignal(false);
  const [foldTranscript, setFoldTranscript] = createSignal(false);
  const [foldSystem, setFoldSystem] = createSignal(false);
  const [foldNow, setFoldNow] = createSignal(false);
  const [foldTest, setFoldTest] = createSignal(false);
  const [foldHunt, setFoldHunt] = createSignal(false);
  const [updateDismissed, setUpdateDismissed] = createSignal(false);

  let orbCanvasRef: HTMLCanvasElement | undefined;
  let orbCanvasUsed = false;
  const [humanoidCanvas, setHumanoidCanvas] = createSignal<HTMLCanvasElement | undefined>();
  let orbRenderer: OrbEngine | null = null;
  let activeOrbCore: CoreMode | null = null;
  let humanoidRenderer: SentinelHumanoidRenderer | null = null;
  let coreButtonRef: HTMLButtonElement | undefined;
  const orbBody = new PresenceBodyController();
  let lastPhaseForNod = ultronStore.phase();

  const replaceOrbCanvas = (): HTMLCanvasElement | undefined => {
    if (!orbCanvasRef) return undefined;
    const next = document.createElement('canvas');
    next.className = orbCanvasRef.className;
    orbCanvasRef.replaceWith(next);
    orbCanvasRef = next;
    return next;
  };

  const disposeOrb = () => {
    orbRenderer?.dispose();
    orbRenderer = null;
    activeOrbCore = null;
  };

  let logScrollRef: HTMLDivElement | undefined;

  onMount(() => {
    const tClock = window.setInterval(() => setClockNow(new Date()), 1000);
    const tSplash = window.setTimeout(() => setSplashDone(true), 2700);

    const isInteractiveTarget = (el: EventTarget | null): boolean => {
      if (!(el instanceof HTMLElement)) return false;
      if (el.isContentEditable) return true;
      return Boolean(
        el.closest(
          'input, textarea, select, button, a[href], summary, [contenteditable="true"], [role="button"], [role="tab"], [role="link"], [role="checkbox"], [role="switch"], [role="menuitem"]',
        ),
      );
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        if (ultronStore.visionOpen()) {
          ultronStore.setVisionOpen(false);
          return;
        }
        if (ultronStore.mapsOpen()) {
          ultronStore.setMapsOpen(false);
          return;
        }
        if (ultronStore.shoppingOpen()) {
          ultronStore.setShoppingOpen(false);
          return;
        }
        if (ultronStore.knowledgeOpen()) {
          ultronStore.setKnowledgeOpen(false);
          return;
        }
        if (ultronStore.widgetsOpen()) {
          ultronStore.setWidgetsOpen(false);
          return;
        }
        if (ultronStore.settingsOpen()) {
          ultronStore.setSettingsOpen(false);
          return;
        }
        if (ultronStore.missionControlOpen()) {
          ultronStore.setMissionControlOpen(false);
          return;
        }
        if (ultronStore.diagnosticsOpen()) {
          ultronStore.setDiagnosticsOpen(false);
          return;
        }
        if (ultronStore.activityOpen()) {
          ultronStore.setActivityOpen(false);
          return;
        }
        if (ultronStore.supportOpen()) {
          ultronStore.setSupportOpen(false);
          return;
        }
        if (ultronStore.tourOpen()) {
          ultronStore.updateSettings({ tourDone: true });
          ultronStore.setTourOpen(false);
          return;
        }
        ultronStore.exitVoiceMode();
        return;
      }

      const fromInteractive =
        isInteractiveTarget(e.target) || isInteractiveTarget(document.activeElement);
      if (
        e.code === 'Space' &&
        !fromInteractive &&
        !ultronStore.tourOpen() &&
        !ultronStore.supportOpen()
      ) {
        e.preventDefault();
        ultronStore.toggleMic();
      }
    };

    window.addEventListener('keydown', onKeyDown);
    const onGlobalPointerMove = (e: PointerEvent) => {
      const nx = (e.clientX / Math.max(1, window.innerWidth)) * 2 - 1;
      const ny = (e.clientY / Math.max(1, window.innerHeight)) * 2 - 1;
      orbBody.setPointer(nx, ny);
      humanoidRenderer?.setPointer(nx, ny);
    };
    const onGlobalPointerLeave = () => {
      orbBody.resetPointer();
      humanoidRenderer?.setPointer(0, 0);
    };
    window.addEventListener('pointermove', onGlobalPointerMove, { passive: true });
    window.addEventListener('pointerleave', onGlobalPointerLeave);

    let bodyRaf = 0;
    const stepBody = (nowMs: number) => {
      const sample = orbBody.step(nowMs);
      if (coreButtonRef) {
        const px = (sample.posX / 0.15) * 8;
        const py = (-sample.posY / 0.15) * 8;
        const degY = (sample.rotY * 180) / Math.PI * 0.6;
        const degX = (-sample.rotX * 180) / Math.PI * 0.6;
        const scale = sample.nodScale + sample.nudgePulse * 0.04;
        coreButtonRef.style.transform =
          `perspective(900px) rotateY(${degY.toFixed(2)}deg) rotateX(${degX.toFixed(2)}deg) ` +
          `translate3d(${px.toFixed(1)}px, ${py.toFixed(1)}px, 0) scale(${scale.toFixed(3)})`;
      }
      bodyRaf = requestAnimationFrame(stepBody);
    };
    bodyRaf = requestAnimationFrame(stepBody);

    onCleanup(() => {
      cancelAnimationFrame(bodyRaf);
      window.clearInterval(tClock);
      window.clearTimeout(tSplash);
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener('pointermove', onGlobalPointerMove);
      window.removeEventListener('pointerleave', onGlobalPointerLeave);
      disposeOrb();
      humanoidRenderer?.dispose();
    });
  });

  // Mount/switch Orb editions (Neural, Classic, Prism, Singularity, Heart, Aether) vs Humanoid
  createEffect(() => {
    const look = ultronStore.settings().look;
    const core = ultronStore.settings().core;
    const hex = getThemeHex(ultronStore.settings().theme);

    if (look === 'humanoid') {
      document.title = 'Nova · Sentinel Mode';
      disposeOrb();
      const canvasEl = humanoidCanvas();
      if (canvasEl && canvasEl.isConnected && !humanoidRenderer) {
        humanoidRenderer = new SentinelHumanoidRenderer(canvasEl);
      }
      humanoidRenderer?.setAccentHex(hex);
    } else {
      const editionSpec = CORE_EDITIONS.find((e) => e.id === core);
      document.title =
        core === 'heart'
          ? 'N·O·V·A — Heart Edition ♥'
          : editionSpec?.isNew
            ? `N·O·V·A — ${editionSpec.shortLabel} Edition`
            : 'N·O·V·A — Nova Voice Assistant';
      humanoidRenderer?.dispose();
      humanoidRenderer = null;
      if (!orbCanvasRef) return;

      if (!orbRenderer || activeOrbCore !== core) {
        disposeOrb();
        const canvas = orbCanvasUsed ? replaceOrbCanvas() : orbCanvasRef;
        if (!canvas) return;
        orbCanvasUsed = true;
        switch (core) {
          case 'prism':
            orbRenderer = new QuantumPrismOrb(canvas);
            break;
          case 'singularity':
            orbRenderer = new SingularityOrb(canvas);
            break;
          case 'heart':
            orbRenderer = new HeartEditionOrb(canvas);
            break;
          case 'aether':
            orbRenderer = new AetherMatrixOrb(canvas);
            break;
          case 'classic':
            orbRenderer = new ClassicOrb(canvas, true);
            break;
          case 'neural':
          default:
            orbRenderer = new NeuralOrbRenderer(canvas);
            break;
        }
        activeOrbCore = core;
      }
      orbRenderer.setAccentHex(hex);
    }
  });

  // Push live orb state, audio levels, bands & emotional voice tone at 60fps reactivity
  createEffect(() => {
    const st = ultronStore.orbState();
    const ph = ultronStore.phase();
    const amp = ultronStore.amp();
    const listen = ultronStore.listenLevel();
    const bands = ultronStore.agentBands();
    const tone = ultronStore.userTone();
    const presence = ultronStore.presenceState();
    if (ph === 'listening' && lastPhaseForNod !== 'listening') {
      orbBody.triggerSpeechOnsetNod();
    }
    lastPhaseForNod = ph;
    orbBody.setPresence(presence);
    orbRenderer?.setState(st);
    orbRenderer?.setAudio(amp, listen);
    orbRenderer?.setAudioBands?.(bands);
    orbRenderer?.setTone?.(tone);
    orbRenderer?.setPresence?.(presence);
    orbRenderer?.setGraphics?.({
      quality: ultronStore.settings().graphicsQuality,
      adaptiveResolution: ultronStore.settings().adaptiveResolution,
      powerSaving: ultronStore.settings().powerSaving,
      reducedMotion: ultronStore.settings().reducedMotion,
    });
    humanoidRenderer?.setPhase(ph);
    humanoidRenderer?.setAudio(amp, listen);
    humanoidRenderer?.setAudioBands(bands);
    humanoidRenderer?.setPresence(presence);
  });

  const activeEdition = createMemo(() => {
    const core = ultronStore.settings().core;
    return CORE_EDITIONS.find((e) => e.id === core) ?? CORE_EDITIONS[0];
  });

  const switchEdition = (core: CoreMode) => {
    const spec = CORE_EDITIONS.find((e) => e.id === core);
    ultronStore.updateSettings({
      look: 'orb',
      core,
      ...(spec ? { theme: spec.defaultTheme } : {}),
    });
  };

  const heartWhisper = createMemo(() => {
    const tone = ultronStore.userTone();
    const ph = ultronStore.phase();
    if (tone.speaking && tone.confidence > 0.3) {
      const map: Record<string, string> = {
        calm: 'Feeling calm with you. Take your time.',
        happy: 'I love that warm energy in your voice.',
        excited: 'Your excitement lights up the room!',
        stressed: 'Breathe easy — I am right here to help.',
        sad: 'I am listening gently. You are not alone.',
        angry: 'I hear you. Let us solve this together.',
        confused: 'No worries — let us figure it out step by step.',
        anxious: 'Slow down a moment, I have got your back.',
        surprised: 'Whoa — tell me everything!',
      };
      return map[tone.mood] ?? 'I am listening closely with you.';
    }
    if (ph === 'speaking') return 'Speaking to you with warmth ♥';
    if (ph === 'listening') return 'Listening softly… speak whenever you are ready.';
    if (ph === 'thinking') return 'Holding that thought carefully…';
    return 'Heart Edition · Here whenever you need me ♥';
  });

  // Auto-scroll transcript
  createEffect(() => {
    ultronStore.transcript();
    if (logScrollRef) {
      logScrollRef.scrollTop = logScrollRef.scrollHeight;
    }
  });

  const clock = createMemo(() => formatClock(clockNow()));

  const assistantName = createMemo(() => (ultronStore.settings().assistantName || 'Nova').trim() || 'Nova');
  const spacedBrand = createMemo(() => assistantName().toUpperCase().split('').join('·'));
  const creatorName = createMemo(() => (ultronStore.settings().createdBy || 'Sachin').trim() || 'Sachin');
  const ownerName = createMemo(() => (ultronStore.settings().ownerName || creatorName()).trim() || 'Sachin');

  const subtitleText = createMemo(() => {
    const dm = ultronStore.health().deviceMode;
    if (dm === 'phone-linked') return `Phone · linked to PC · Built by ${creatorName()}`;
    if (dm === 'phone-standalone') return `Phone · standalone · Built by ${creatorName()}`;
    return `${assistantName()} Voice Assistant · Built by ${creatorName()}`;
  });

  const statusText = createMemo(() => {
    const ph = ultronStore.phase();
    const wake = ultronStore.settings().wakeWord;
    const fup = ultronStore.followUpSec();
    const st = ultronStore.orbState();
    if (st === 'error') return 'Error';
    if (st === 'wake') return 'Awakening';
    if (st === 'offline') return 'Offline · Standby';
    if (ph === 'listening') {
      if (fup > 0) return `Listening · follow-up ${fup}s`;
      if (wake && !ultronStore.micOn()) return 'Listening (Wake Word)';
      if (wake && ultronStore.micOn()) return `Listening for “${assistantName()}”`;
      return 'Listening';
    }
    if (ph === 'thinking') {
      return st === 'tool' ? 'Executing' : 'Thinking';
    }
    if (ph === 'speaking') return 'Speaking';
    return wake ? 'Standby' : 'Standby · Wake word off';
  });

  const lastNonSystemSummary = createMemo(() => {
    const msgs = ultronStore.transcript().filter((m) => m.who !== 'system');
    const last = msgs[msgs.length - 1];
    return last ? last.text : 'No messages yet';
  });

  const cpuSparkPoints = createMemo(() => {
    const hist = ultronStore.stats().cpu_history ?? [];
    if (hist.length === 0) return '0,9 39,9';
    const step = 39 / Math.max(1, hist.length - 1);
    return hist
      .map((v, i) => `${(i * step).toFixed(1)},${(9 - (Math.min(100, Math.max(0, v)) / 100) * 8).toFixed(1)}`)
      .join(' ');
  });

  const healthScores = createMemo(() => ultronStore.stats().health ?? { overall: 98, brain: 98, voice: 96, tools: 100 });
  const ringCircumference = 2 * Math.PI * 25;

  const modelLabel = createMemo(() => {
    const s = ultronStore.settings();
    const h = ultronStore.health();
    if (s.brain === 'local') return 'Local only';
    if (h.modelName) return h.modelName.replace(/-native-audio.*/, '');
    return 'Cloud · auto-fallback';
  });

  const earsLabel = createMemo(() => {
    const s = ultronStore.settings();
    if (ultronStore.livekitConnected() || s.stt === 'livekit') return 'LiveKit · Realtime';
    return s.stt === 'whisper' ? 'Whisper · local' : `Browser · ${s.lang}`;
  });

  const voiceLabel = createMemo(() => 'LiveKit · Leda');

  const selfTestVisible = createMemo(() => {
    const st = ultronStore.selfTest();
    if (st.running || st.visible) return true;
    return st.finished_at > 0 && Date.now() - st.finished_at < 3600_000;
  });

  const togglePilot = () => {
    if (ultronStore.pilot().active) {
      ultronStore.stopPilot();
    } else {
      ultronStore.startPilot('Desktop control');
    }
  };

  const isBusy = () => ultronStore.phase() === 'thinking' || ultronStore.phase() === 'speaking';

  const handleOrbPointerMove = (e: PointerEvent) => {
    const el = e.currentTarget as HTMLElement | null;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const dx = e.clientX - (rect.left + rect.width / 2);
    const dy = e.clientY - (rect.top + rect.height / 2);
    const maxR = Math.max(120, Math.min(rect.width, rect.height) * 0.75);
    const dist = Math.hypot(dx, dy);
    const prox = Math.max(0, Math.min(1, 1 - dist / maxR));
    const maxShift = 8;
    const lx = dist > 0 ? (dx / dist) * prox * maxShift : 0;
    const ly = dist > 0 ? (dy / dist) * prox * maxShift : 0;
    el.style.setProperty('--orb-lean-x', `${lx.toFixed(1)}px`);
    el.style.setProperty('--orb-lean-y', `${ly.toFixed(1)}px`);
    el.style.setProperty('--orb-hover', prox.toFixed(2));
  };

  const handleOrbPointerLeave = (e: PointerEvent) => {
    const el = e.currentTarget as HTMLElement | null;
    if (!el) return;
    el.style.setProperty('--orb-lean-x', '0px');
    el.style.setProperty('--orb-lean-y', '0px');
    el.style.setProperty('--orb-hover', '0');
  };

  return (
    <div
      class="jv"
      classList={{ 'jv-humanoid': ultronStore.settings().look === 'humanoid' }}
      data-theme={ultronStore.settings().theme}
      data-edition={ultronStore.settings().look === 'orb' ? ultronStore.settings().core : 'humanoid'}
      data-night={ultronStore.nightMode() ? 'true' : undefined}
      data-reduced-motion={ultronStore.settings().reducedMotion ? 'true' : undefined}
    >
      <div class="jv-grid" />

      {/* Humanoid fullscreen Three.js canvas */}
      <Show when={ultronStore.settings().look === 'humanoid'}>
        <canvas
          id="stage"
          ref={(el) => setHumanoidCanvas(el)}
          class="jv-humanoid-canvas"
        />
      </Show>

      {/* Startup Splash Overlay */}
      <Show when={!splashDone()}>
        <div class="jv-splash" aria-hidden="true">
          <div class="jv-splash-title">{spacedBrand()}</div>
          <div class="jv-splash-sub">{`${assistantName()} Voice Assistant · Built by ${creatorName()}`}</div>
          <div class="jv-splash-link">{`Creator & Owner · ${ownerName()}`}</div>
        </div>
      </Show>

      {/* Top Header Bar */}
      <header class="jv-top">
        <div class="jv-brand">
          <div class="jv-title">{spacedBrand()}</div>
          <div class="jv-sub">
            {subtitleText()}
            <Show when={ultronStore.settings().look === 'orb' && activeEdition().isNew}>
              <span class="jv-ed-meta">
                {`${activeEdition().tier} · ${activeEdition().shortLabel} · ${activeEdition().particles}`}
              </span>
            </Show>
          </div>
        </div>

        <div class="jv-top-right">
          <RemoteControlBadge />

          <div class="jv-clock">
            <span class="jv-clock-time">{clock().hm}</span>
            <span class="jv-clock-date">{clock().date}</span>
          </div>

          <button
            type="button"
            class="jv-icon"
            classList={{ 'jv-icon-on': ultronStore.visionOpen() }}
            aria-label={ultronStore.visionOpen() ? 'Exit vision mode' : 'Vision mode'}
            title={`Vision mode: show ${assistantName()} anything through your webcam`}
            onClick={() => ultronStore.setVisionOpen(!ultronStore.visionOpen())}
          >
            <Eye size={18} />
          </button>

          <button
            type="button"
            class="jv-icon"
            classList={{ 'jv-icon-on': ultronStore.mapsOpen() }}
            aria-label={ultronStore.mapsOpen() ? 'Close maps drawer' : 'Open maps drawer'}
            title="Maps, 3D previews, live traffic routes & phone QR handoff"
            onClick={() => ultronStore.setMapsOpen(!ultronStore.mapsOpen())}
          >
            <MapPin size={18} />
          </button>

          <button
            type="button"
            class="jv-icon"
            classList={{ 'jv-icon-on': ultronStore.shoppingOpen() }}
            aria-label={ultronStore.shoppingOpen() ? 'Close shopping drawer' : 'Open shopping drawer'}
            title="Shopping Co-Pilot: compare Flipkart, Amazon.in & AJIO"
            onClick={() => ultronStore.setShoppingOpen(!ultronStore.shoppingOpen())}
          >
            <ShoppingBag size={18} />
          </button>

          <button
            type="button"
            class="jv-icon"
            classList={{ 'jv-icon-on': ultronStore.knowledgeOpen() }}
            aria-label={ultronStore.knowledgeOpen() ? 'Close knowledge drawer' : 'Open knowledge drawer'}
            title="Knowledge Base: Local RAG Document & Codebase Search"
            onClick={() => ultronStore.setKnowledgeOpen(!ultronStore.knowledgeOpen())}
          >
            <BookOpen size={18} />
          </button>

          <button
            type="button"
            class="jv-icon"
            classList={{ 'jv-icon-on': ultronStore.widgetsOpen() }}
            aria-label={ultronStore.widgetsOpen() ? 'Close widgets drawer' : 'Open widgets drawer'}
            title="Widgets: view, reopen & delete forged micro-widgets"
            onClick={() => ultronStore.setWidgetsOpen(!ultronStore.widgetsOpen())}
          >
            <LayoutGrid size={18} />
          </button>

          <button
            type="button"
            class="jv-icon"
            classList={{ 'jv-icon-on': ultronStore.missionControlOpen() }}
            aria-label="Mission Control"
            title="Mission Control: agents, wake & clap, GPU & power"
            onClick={() => ultronStore.setMissionControlOpen(!ultronStore.missionControlOpen())}
          >
            <Activity size={18} />
          </button>

          <button
            type="button"
            class="jv-icon"
            classList={{ 'jv-icon-on': ultronStore.diagnosticsOpen() }}
            aria-label="Diagnostics and Logs"
            title="Diagnostics: real-time searchable redacted logs"
            onClick={() => ultronStore.setDiagnosticsOpen(!ultronStore.diagnosticsOpen())}
          >
            <Terminal size={18} />
          </button>

          <button
            type="button"
            class="jv-icon"
            classList={{ 'jv-icon-on': ultronStore.activityOpen() }}
            aria-label="Activity log"
            title={`Everything ${assistantName()} did`}
            onClick={() => ultronStore.setActivityOpen(true)}
          >
            <History size={18} />
          </button>

          <button
            type="button"
            class="jv-icon"
            classList={{ 'jv-icon-on': ultronStore.settingsOpen() }}
            aria-label="Settings"
            onClick={() => ultronStore.setSettingsOpen(true)}
          >
            <Settings2 size={18} />
          </button>

          <button
            type="button"
            class="jv-icon"
            aria-label="Exit voice mode (Esc)"
            onClick={() => ultronStore.exitVoiceMode()}
          >
            <X size={18} />
          </button>
        </div>
      </header>

      {/* Main Stage */}
      <main class="jv-stage">
        {/* Left Panel — Transcript */}
        <section class="jv-panel jv-log" classList={{ folded: foldTranscript() }}>
          <button type="button" class="jv-fold" onClick={() => setFoldTranscript((v) => !v)}>
            <span class="jv-fold-title">Transcript</span>
            <Show when={foldTranscript()}>
              <span class="jv-sum">{lastNonSystemSummary()}</span>
            </Show>
          </button>
          <div class="jv-fold-body">
            <div class="jv-fold-inner">
              <div class="jv-fold-content">
                <div class="jv-log-scroll" ref={logScrollRef}>
                  <Show
                    when={ultronStore.transcript().length > 0}
                    fallback={
                      <div class="jv-empty-hint">
                        Press Space or tap the core, then speak. You can also type below.
                      </div>
                    }
                  >
                    <For each={ultronStore.transcript()}>
                      {(msg) => (
                        <div>
                          <div class={`jv-msg-who ${msg.who}`}>
                            {msg.who === 'user' ? 'You' : msg.who === 'ultron' ? assistantName() : 'System'}
                          </div>
                          <div class="jv-msg-body">
                            <Show
                              when={msg.streaming && !msg.text}
                              fallback={msg.text}
                            >
                              <span class="jv-dots">
                                <span>·</span>
                                <span>·</span>
                                <span>·</span>
                              </span>
                            </Show>
                          </div>
                        </div>
                      )}
                    </For>
                  </Show>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Center Stage — Concentric Rings, Core Orb & Mode Controls */}
        <div
          class="jv-core-wrap"
          onPointerMove={handleOrbPointerMove}
          onPointerLeave={handleOrbPointerLeave}
        >
          <button
            ref={coreButtonRef}
            type="button"
            class="jv-core"
            classList={{
              active: ultronStore.phase() !== 'idle',
              thinking: ultronStore.phase() === 'thinking',
            }}
            aria-label="Toggle microphone or interrupt"
            onClick={() => ultronStore.toggleMic()}
          >
            <svg class="jv-rings" viewBox="0 0 400 400" aria-hidden="true">
              <circle class="r1" cx="200" cy="200" r="192" stroke-width="9" stroke-dasharray="1.4 5.3" opacity="0.55" />
              <circle class="r1" cx="200" cy="200" r="192" stroke-width="16" stroke-dasharray="2.5 98" />
              <circle class="r2" cx="200" cy="200" r="172" stroke-width="2.5" stroke-dasharray="290 70" />
              <circle class="r3" cx="200" cy="200" r="156" stroke-width="7" stroke-dasharray="38 13" opacity="0.3" />
              <circle class="r4" cx="200" cy="200" r="140" stroke-width="1.5" stroke-dasharray="210 230" />
              <circle class="r5" cx="200" cy="200" r="124" stroke-width="3" stroke-dasharray="60 120" opacity="0.8" />
              <circle cx="200" cy="200" r="112" stroke-width="1" opacity="0.5" />
              <circle class="jv-spin" cx="200" cy="200" r="132" stroke-width="4" stroke-dasharray="90 740" />
            </svg>
            <canvas ref={orbCanvasRef} class="jv-core-canvas" />
          </button>

          <div class="jv-status">
            <span class="jv-status-dot" />
            <span>{statusText()}</span>
          </div>

          <Show when={ultronStore.settings().look === 'orb' && ultronStore.settings().core === 'heart'}>
            <div class="jv-heart-whisper">{heartWhisper()}</div>
          </Show>

          <div class="jv-editions" role="tablist" aria-label="UI Editions">
            <For each={CORE_EDITIONS}>
              {(ed) => {
                const isSelected = () =>
                  ultronStore.settings().look === 'orb' && ultronStore.settings().core === ed.id;
                const dotHex = getThemeHex(ed.defaultTheme);
                return (
                  <button
                    type="button"
                    role="tab"
                    aria-selected={isSelected()}
                    class="jv-ed-btn"
                    classList={{ on: isSelected() }}
                    title={`${ed.tagline} (${ed.particles} particles)`}
                    onClick={() => switchEdition(ed.id)}
                  >
                    <span class="jv-ed-dot" style={{ background: dotHex, color: dotHex }} />
                    <Show when={ed.isNew}>
                      <span class="jv-ed-tier">{ed.tier}</span>
                    </Show>
                    <span>{ed.shortLabel}</span>
                  </button>
                );
              }}
            </For>
          </div>

          <div class="jv-mode-pills">
            <button
              type="button"
              class="jv-pill-btn"
              classList={{ on: ultronStore.visionOpen() }}
              onClick={() => ultronStore.setVisionOpen(!ultronStore.visionOpen())}
            >
              <Eye size={14} />
              <span>{ultronStore.visionOpen() ? 'Exit vision' : 'Vision mode'}</span>
            </button>

            <button
              type="button"
              class="jv-pill-btn jv-pilot-desktop-only"
              classList={{ on: ultronStore.pilot().active }}
              title={`Pilot mode: tell ${assistantName()} what to do and it drives your mouse and keyboard. Esc twice stops it.`}
              onClick={togglePilot}
            >
              <Crosshair size={14} />
              <span>
                {ultronStore.pilot().active
                  ? `Pilot · ${ultronStore.pilot().task.slice(0, 28)}`
                  : 'Pilot mode'}
              </span>
            </button>
          </div>

          <Show
            when={(() => {
              const ctx = ultronStore.contextSuggestion();
              if (!ctx) return null;
              const items: { text: string; isNext: boolean }[] = [];
              if (ctx.predictedNext) items.push({ text: ctx.predictedNext, isNext: true });
              for (const s of ctx.suggestions) {
                if (s !== ctx.predictedNext && items.length < 3) {
                  items.push({ text: s, isNext: false });
                }
              }
              return items.length > 0 ? { app: ctx.app, items } : null;
            })()}
          >
            {(ctx) => (
              <div class="jv-suggestions" aria-label="Suggested next actions">
                <For each={ctx().items}>
                  {(entry) => (
                    <button
                      type="button"
                      class="jv-suggest-chip"
                      classList={{ 'is-next': entry.isNext }}
                      title={
                        ctx().app && ctx().app !== 'unknown'
                          ? `Learned for ${ctx().app}`
                          : 'Learned from your recent commands'
                      }
                      onClick={() => {
                        ultronStore.dismissContextSuggestion();
                        void ultronStore.sendCommand(entry.text);
                      }}
                    >
                      <Show when={entry.isNext}>
                        <Sparkles size={11} />
                      </Show>
                      <span>{entry.text}</span>
                    </button>
                  )}
                </For>
                <button
                  type="button"
                  class="jv-suggest-dismiss"
                  aria-label="Dismiss suggestions"
                  title="Dismiss"
                  onClick={() => ultronStore.dismissContextSuggestion()}
                >
                  <X size={12} />
                </button>
              </div>
            )}
          </Show>

          <div class="jv-live" aria-live="polite">
            <Show when={ultronStore.heardLive()}>
              {`“${ultronStore.heardLive()}”`}
            </Show>
          </div>

          <Show when={ultronStore.userTone().speaking}>
            <div class="jv-tone-chip">
              <span
                class="jv-tone-dot"
                style={{
                  background: ultronStore.userTone().color,
                  'box-shadow': `0 0 10px ${ultronStore.userTone().color}`,
                }}
              />
              <span>
                {`Voice tone · ${ultronStore.userTone().label} ${Math.round(ultronStore.userTone().confidence * 100)}%`}
              </span>
            </div>
          </Show>
        </div>

        {/* Right Panel Stack */}
        <aside class="jv-right">
          {/* Card 1 — System */}
          <section class="jv-panel jv-sys" classList={{ folded: foldSystem() }}>
            <button type="button" class="jv-fold" onClick={() => setFoldSystem((v) => !v)}>
              <span class="jv-fold-title">System</span>
              <Show when={foldSystem()}>
                <div class="jv-sum jv-mini-bars">
                  <div class="jv-mini-bar">
                    <span>CPU</span>
                    <div class="jv-mini-track">
                      <div
                        class="jv-mini-fill"
                        classList={{ 'jv-hot': (ultronStore.stats().cpu ?? 0) > 85 }}
                        style={{ width: `${Math.min(100, ultronStore.stats().cpu ?? 0)}%` }}
                      />
                    </div>
                  </div>
                  <div class="jv-mini-bar">
                    <span>RAM</span>
                    <div class="jv-mini-track">
                      <div
                        class="jv-mini-fill"
                        classList={{ 'jv-hot': (ultronStore.stats().ram_pct ?? 0) > 85 }}
                        style={{ width: `${Math.min(100, ultronStore.stats().ram_pct ?? 0)}%` }}
                      />
                    </div>
                  </div>
                  <Show when={ultronStore.stats().gpu}>
                    <div class="jv-mini-bar">
                      <span>GPU</span>
                      <div class="jv-mini-track">
                        <div
                          class="jv-mini-fill"
                          classList={{ 'jv-hot': (ultronStore.stats().gpu?.util ?? 0) > 85 }}
                          style={{ width: `${Math.min(100, ultronStore.stats().gpu?.util ?? 0)}%` }}
                        />
                      </div>
                    </div>
                  </Show>
                </div>
              </Show>
            </button>

            <div class="jv-fold-body">
              <div class="jv-fold-inner">
                <div class="jv-fold-content">
                  <div class="jv-meters">
                    <div classList={{ 'jv-hot': (ultronStore.stats().cpu ?? 0) > 85 }}>
                      <div class="jv-meter-head">
                        <span>CPU</span>
                        <span class="jv-meter-val">
                          <svg class="jv-spark" viewBox="0 0 39 10" aria-hidden="true">
                            <polyline
                              fill="none"
                              stroke="currentColor"
                              stroke-width="1.3"
                              points={cpuSparkPoints()}
                            />
                          </svg>
                          <strong>{ultronStore.stats().cpu != null ? `${Math.round(ultronStore.stats().cpu!)}%` : '—'}</strong>
                        </span>
                      </div>
                      <div class="jv-meter-track">
                        <div
                          class="jv-meter-fill"
                          style={{ width: `${Math.min(100, ultronStore.stats().cpu ?? 0)}%` }}
                        />
                      </div>
                    </div>

                    <div classList={{ 'jv-hot': (ultronStore.stats().ram_pct ?? 0) > 85 }}>
                      <div class="jv-meter-head">
                        <span>RAM</span>
                        <strong class="jv-meter-val">
                          {ultronStore.stats().ram_total
                            ? `${formatGb(ultronStore.stats().ram_used)} / ${formatGb(ultronStore.stats().ram_total)} GB`
                            : '—'}
                        </strong>
                      </div>
                      <div class="jv-meter-track">
                        <div
                          class="jv-meter-fill"
                          style={{ width: `${Math.min(100, ultronStore.stats().ram_pct ?? 0)}%` }}
                        />
                      </div>
                    </div>

                    <Show when={ultronStore.stats().gpu}>
                      {(gpu) => (
                        <>
                          <div classList={{ 'jv-hot': (gpu().util ?? 0) > 85 }}>
                            <div class="jv-meter-head">
                              <span>GPU</span>
                              <strong class="jv-meter-val">
                                {gpu().util != null ? `${Math.round(gpu().util!)}%` : '—'}
                              </strong>
                            </div>
                            <div class="jv-meter-track">
                              <div
                                class="jv-meter-fill"
                                style={{ width: `${Math.min(100, gpu().util ?? 0)}%` }}
                              />
                            </div>
                          </div>
                          <Show when={gpu().mem_total}>
                            <div
                              classList={{
                                'jv-hot': ((gpu().mem_used ?? 0) / Math.max(1, gpu().mem_total ?? 1)) * 100 > 85,
                              }}
                            >
                              <div class="jv-meter-head">
                                <span>VRAM</span>
                                <strong class="jv-meter-val">
                                  {`${((gpu().mem_used ?? 0) / 1024).toFixed(1)} / ${((gpu().mem_total ?? 0) / 1024).toFixed(1)} GB`}
                                </strong>
                              </div>
                              <div class="jv-meter-track">
                                <div
                                  class="jv-meter-fill"
                                  style={{
                                    width: `${Math.min(100, ((gpu().mem_used ?? 0) / Math.max(1, gpu().mem_total ?? 1)) * 100)}%`,
                                  }}
                                />
                              </div>
                            </div>
                          </Show>
                        </>
                      )}
                    </Show>
                  </div>

                  {/* Health Check */}
                  <div class="jv-health">
                    <div class="jv-ring-wrap">
                      <svg width="64" height="64" viewBox="0 0 64 64">
                        <circle
                          cx="32"
                          cy="32"
                          r="25"
                          fill="none"
                          stroke="rgba(255,255,255,0.1)"
                          stroke-width="5"
                        />
                        <circle
                          cx="32"
                          cy="32"
                          r="25"
                          fill="none"
                          stroke={healthScores().overall < 60 ? '#ffcf6b' : 'var(--acc)'}
                          stroke-width="5"
                          stroke-linecap="round"
                          stroke-dasharray={`${ringCircumference}`}
                          stroke-dashoffset={`${ringCircumference * (1 - healthScores().overall / 100)}`}
                          transform="rotate(-90 32 32)"
                        />
                      </svg>
                      <div class="jv-ring-center">
                        <span class="jv-ring-pct">{healthScores().overall}%</span>
                        <span class="jv-ring-lbl">health</span>
                      </div>
                    </div>

                    <div class="jv-health-sub">
                      <For
                        each={[
                          { label: 'Brain', val: healthScores().brain },
                          { label: 'Voice', val: healthScores().voice },
                          { label: 'Tools', val: healthScores().tools },
                        ]}
                      >
                        {(item) => (
                          <div classList={{ 'jv-hot': item.val < 30 }}>
                            <div class="jv-meter-head" style={{ 'margin-bottom': '2px' }}>
                              <span>{item.label}</span>
                              <span class="jv-meter-val">{item.val}%</span>
                            </div>
                            <div class="jv-meter-track" style={{ height: '4px' }}>
                              <div class="jv-meter-fill" style={{ width: `${item.val}%` }} />
                            </div>
                          </div>
                        )}
                      </For>
                    </div>
                  </div>

                  <dl class="jv-dl">
                    <dt>Model</dt>
                    <dd title={modelLabel()}>{modelLabel()}</dd>

                    <Show when={ultronStore.stats().gpu?.name}>
                      <dt>Graphics</dt>
                      <dd title={ultronStore.stats().gpu?.name ?? ''}>{ultronStore.stats().gpu?.name}</dd>
                    </Show>

                    <dt>Speed</dt>
                    <dd
                      title={
                        ultronStore.stats().model_latency_s != null
                          ? `Model TTFT: ${ultronStore.stats().model_latency_s!.toFixed(2)}s · Conversational target: ≤0.80s`
                          : 'Conversational target: ≤0.80s (Google Live benchmark)'
                      }
                    >
                      {!ultronStore.wsConnected()
                        ? 'connecting…'
                        : ultronStore.stats().first_word_s != null
                          ? ultronStore.stats().avg_response_s != null
                            ? `${ultronStore.stats().first_word_s!.toFixed(2)}s (avg ${ultronStore.stats().avg_response_s!.toFixed(2)}s)`
                            : `${ultronStore.stats().first_word_s!.toFixed(2)}s response`
                          : 'no reply yet'}
                    </dd>

                    <dt>Ears</dt>
                    <dd>{earsLabel()}</dd>

                    <dt>Voice</dt>
                    <dd>{voiceLabel()}</dd>

                    <dt>Uptime</dt>
                    <dd>{formatUptime(ultronStore.stats().uptime_s, ultronStore.wsConnected())}</dd>

                    <dt>Network</dt>
                    <dd>
                      {ultronStore.stats().network?.online === false
                        ? 'Offline'
                        : ultronStore.stats().network?.rx_kbps != null
                          ? `↓ ${ultronStore.stats().network!.rx_kbps} / ↑ ${ultronStore.stats().network!.tx_kbps ?? 0} KB/s`
                          : ultronStore.wsConnected()
                            ? 'Online'
                            : 'Connecting…'}
                    </dd>

                    <dt>Battery</dt>
                    <dd>
                      {ultronStore.stats().device?.batteryPct != null
                        ? `${Math.round(ultronStore.stats().device!.batteryPct!)}%${ultronStore.stats().device?.batteryPlugged ? ' ⚡' : ''}`
                        : 'AC Power'}
                    </dd>

                    <dt>Mic / Wake</dt>
                    <dd>
                      {ultronStore.stats().microphone?.privacyPaused
                        ? 'Privacy paused'
                        : ultronStore.micOn()
                          ? 'Active'
                          : ultronStore.stats().microphone?.capturing
                            ? `Standby (${ultronStore.stats().microphone?.clapMode || 'double'})`
                            : 'Muted'}
                    </dd>

                    <dt>Tasks</dt>
                    <dd>{ultronStore.stats().active_tasks ?? 0} active</dd>
                  </dl>
                </div>
              </div>
            </div>
          </section>

          {/* Card 2 — Now */}
          <section class="jv-panel jv-now" classList={{ folded: foldNow() }}>
            <button type="button" class="jv-fold" onClick={() => setFoldNow((v) => !v)}>
              <span class="jv-fold-title">Now</span>
              <span class="jv-sum">
                <span class="jv-pulse" classList={{ on: ultronStore.phase() !== 'idle' }} />
                <span>{statusText()}</span>
              </span>
            </button>
            <div class="jv-fold-body">
              <div class="jv-fold-inner">
                <div class="jv-fold-content">
                  <Show when={ultronStore.activeTaskText()}>
                    <div class="jv-activity">{ultronStore.activeTaskText()}</div>
                  </Show>
                  <Show
                    when={ultronStore.toolFeed().length > 0}
                    fallback={
                      <div class="jv-empty-hint">Nothing yet. Ask me to do something.</div>
                    }
                  >
                    <div class="jv-feed">
                      <For each={ultronStore.toolFeed().slice(0, 6)}>
                        {(item) => (
                          <div class="jv-feed-item">
                            <div class="jv-feed-head">
                              <span>{item.name.replace(/_/g, ' ')}</span>
                              <span class="jv-feed-time">{formatAgo(item.ts, clockNow().getTime())}</span>
                            </div>
                            <div class="jv-feed-snip">{item.result || item.args}</div>
                          </div>
                        )}
                      </For>
                    </div>
                  </Show>
                </div>
              </div>
            </div>
          </section>

          {/* Card 3 — Self test */}
          <Show when={selfTestVisible()}>
            <section class="jv-panel jv-test" classList={{ folded: foldTest() }}>
              <button type="button" class="jv-fold" onClick={() => setFoldTest((v) => !v)}>
                <span class="jv-fold-title">Self test</span>
                <span class="jv-sum">
                  {ultronStore.selfTest().running
                    ? `${ultronStore.selfTest().done} / ${ultronStore.selfTest().total} · ${ultronStore.selfTest().section}`
                    : `${ultronStore.selfTest().state} · ${ultronStore.selfTest().done} checks · ${ultronStore.selfTest().took_s} s`}
                </span>
              </button>
              <div class="jv-fold-body">
                <div class="jv-fold-inner">
                  <div class="jv-fold-content">
                    <div class="jv-meter-head">
                      <span>
                        {ultronStore.selfTest().running
                          ? `Running · ${ultronStore.selfTest().section}`
                          : `Done · ${ultronStore.selfTest().state}`}
                      </span>
                      <span>
                        {ultronStore.selfTest().done}/{ultronStore.selfTest().total}
                      </span>
                    </div>
                    <div class="jv-meter-track">
                      <div
                        class="jv-meter-fill"
                        style={{
                          width: `${ultronStore.selfTest().total > 0
                            ? (ultronStore.selfTest().done / ultronStore.selfTest().total) * 100
                            : 0
                            }%`,
                        }}
                      />
                    </div>
                    <div class="jv-checks">
                      <For each={ultronStore.selfTest().checks}>
                        {(chk) => (
                          <div class="jv-check-pill" title={chk.detail || chk.name}>
                            <span class={chk.ok ? 'jv-check-ok' : 'jv-check-bad'}>
                              {chk.ok ? '✓' : '✗'}
                            </span>
                            <span>{chk.name}</span>
                          </div>
                        )}
                      </For>
                    </div>
                  </div>
                </div>
              </div>
            </section>
          </Show>

          {/* Card 4 — Hunt · <target> */}
          <Show when={ultronStore.bounty().active || ultronStore.bounty().findings.length > 0}>
            <section class="jv-panel jv-bounty" classList={{ folded: foldHunt() }}>
              <button type="button" class="jv-fold" onClick={() => setFoldHunt((v) => !v)}>
                <span class="jv-fold-title">{`Hunt · ${ultronStore.bounty().target || 'target'}`}</span>
                <Show when={foldHunt()}>
                  <span class="jv-sum">{`${ultronStore.bounty().findings.length} findings`}</span>
                </Show>
              </button>
              <div class="jv-fold-body">
                <div class="jv-fold-inner">
                  <div class="jv-fold-content">
                    <Show
                      when={ultronStore.bounty().findings.length > 0}
                      fallback={<div class="jv-empty-hint">No findings yet</div>}
                    >
                      <div class="jv-sev-row">
                        <For each={['critical', 'high', 'medium', 'low', 'info'] as const}>
                          {(sev) => {
                            const count = () =>
                              ultronStore.bounty().findings.filter((f) => f.severity === sev).length;
                            return (
                              <Show when={count() > 0}>
                                <span class={`jv-sev-badge jv-sev-${sev}`}>
                                  {count()} {sev}
                                </span>
                              </Show>
                            );
                          }}
                        </For>
                      </div>
                      <For each={ultronStore.bounty().findings.slice(0, 8)}>
                        {(f) => (
                          <div class="jv-finding-row">
                            <span class={`jv-finding-dot jv-sev-${f.severity}`} style={{ background: 'currentColor' }} />
                            <span style={{ flex: '1', overflow: 'hidden', 'text-overflow': 'ellipsis', 'white-space': 'nowrap' }}>
                              {f.title}
                            </span>
                            <span style={{ color: 'var(--muted)', 'font-size': '11px' }}>{f.target}</span>
                          </div>
                        )}
                      </For>
                    </Show>
                  </div>
                </div>
              </div>
            </section>
          </Show>
        </aside>
      </main>

      {/* Bottom Centered Mic Control */}
      <div class="jv-bar">
        <button
          type="button"
          class="jv-mic"
          classList={{ on: ultronStore.micOn() || isBusy() }}
          aria-label={isBusy() ? 'Stop' : ultronStore.micOn() ? 'Mute microphone' : 'Start microphone'}
          title={isBusy() ? 'Stop' : ultronStore.micOn() ? 'Microphone on — click to turn off' : 'Microphone off — click to turn on'}
          onClick={() => ultronStore.toggleMic()}
        >
          <Show
            when={!isBusy()}
            fallback={<Square size={20} />}
          >
            <Show when={ultronStore.micOn()} fallback={<MicOff size={20} />}>
              <Mic size={20} />
            </Show>
          </Show>
        </button>
      </div>

      {/* Overlays, Drawers & Modals */}
      <Show when={ultronStore.updateInfo()?.updateAvailable && !updateDismissed()}>
        <div
          role="status"
          style={{
            position: 'fixed',
            bottom: '76px',
            left: '50%',
            transform: 'translateX(-50%)',
            'z-index': 40,
            display: 'flex',
            'align-items': 'center',
            gap: '10px',
            padding: '8px 14px',
            'border-radius': '999px',
            border: '1px solid var(--acc)',
            background: 'rgba(12, 12, 16, 0.92)',
            color: 'var(--text)',
            'font-size': '12.5px',
            'box-shadow': '0 10px 30px rgba(0,0,0,0.45)',
          }}
        >
          <span>{`Update available: v${ultronStore.updateInfo()!.latestVersion}`}</span>
          <a
            href={ultronStore.updateInfo()!.downloadUrl || ultronStore.updateInfo()!.releaseUrl}
            target="_blank"
            rel="noreferrer"
            style={{
              padding: '4px 10px',
              'border-radius': '999px',
              background: 'var(--acc)',
              color: '#070203',
              'font-weight': 700,
              'text-decoration': 'none',
              'font-size': '11.5px',
            }}
          >
            Download
          </a>
          <button
            type="button"
            aria-label="Dismiss update notification"
            onClick={() => setUpdateDismissed(true)}
            style={{
              background: 'none',
              border: 'none',
              color: 'var(--muted)',
              cursor: 'pointer',
              display: 'inline-flex',
              padding: '2px',
            }}
          >
            <X size={14} />
          </button>
        </div>
      </Show>
      <Show when={ultronStore.visionOpen()}>
        <VisionMode />
      </Show>
      <Show when={ultronStore.mapsOpen()}>
        <MapsDrawer />
      </Show>
      <Show when={ultronStore.remoteAlert()}>
        {(alert) => (
          <div
            role="alert"
            style={{
              position: 'fixed',
              top: 'calc(var(--nova-safety-h, 0px) + 70px)',
              right: '20px',
              'z-index': 60,
              display: 'flex',
              'align-items': 'flex-start',
              gap: '10px',
              'max-width': '360px',
              padding: '12px 14px',
              'border-radius': '12px',
              border: '1px solid rgba(251, 191, 36, 0.55)',
              background: 'rgba(20, 6, 8, 0.96)',
              color: '#ffe8e4',
              'box-shadow': '0 14px 36px rgba(0,0,0,0.55)',
              'font-size': '12px',
            }}
          >
            <div style={{ flex: 1 }}>
              <div style={{ 'font-weight': 700, color: '#fbbf24', 'margin-bottom': '2px' }}>
                {alert().title}
              </div>
              <div style={{ color: 'var(--muted)' }}>{alert().message}</div>
            </div>
            <button
              type="button"
              aria-label="Dismiss remote alert"
              onClick={() => ultronStore.setRemoteAlert(null)}
              style={{
                background: 'none',
                border: 'none',
                color: 'var(--muted)',
                cursor: 'pointer',
              }}
            >
              <X size={14} />
            </button>
          </div>
        )}
      </Show>
      <Show when={ultronStore.knowledgeOpen()}>
        <KnowledgeDrawer />
      </Show>
      <Show when={ultronStore.shoppingOpen()}>
        <ShoppingDrawer />
      </Show>
      <Show when={ultronStore.widgetsOpen()}>
        <WidgetForgeDrawer />
      </Show>
      <Show when={ultronStore.missionControlOpen()}>
        <MissionControlDrawer />
      </Show>
      <Show when={ultronStore.diagnosticsOpen()}>
        <DiagnosticsPanel />
      </Show>
      <Show when={ultronStore.activityOpen()}>
        <ActivityDrawer />
      </Show>
      <Show when={ultronStore.settingsOpen()}>
        <SettingsDrawer />
      </Show>
      <Show when={ultronStore.tourOpen()}>
        <UltronTour />
      </Show>
      <Show when={ultronStore.supportOpen()}>
        <SupportModal />
      </Show>
    </div>
  );
}
