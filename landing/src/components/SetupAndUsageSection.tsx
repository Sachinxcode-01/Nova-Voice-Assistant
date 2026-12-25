import { useRef, useState } from 'react';
import gsap from 'gsap';
import {
  Check,
  Copy,
  Download,
  Eye,
  Keyboard,
  Layers,
  Mic,
  ShieldAlert,
  Terminal,
} from 'lucide-react';
import {
  DIRECT_INSTALLER_URL,
  INSTALLER_FILENAME,
  INSTALLER_SIZE_LABEL,
} from '../data/novaData';
import { trackEvent } from '../utils/analytics';
import { AnimatedHeading } from './AnimatedHeading';

interface SetupAndUsageSectionProps {
  onDownloadStart?: (source: string) => void;
}

const INSTALLER_SETUP_STEPS = [
  {
    num: '01',
    title: 'Download & verify setup',
    detail: `Run ${INSTALLER_FILENAME} (${INSTALLER_SIZE_LABEL}, Windows 10/11 x64) and optionally check its SHA-256 hash below.`,
  },
  {
    num: '02',
    title: 'Complete first-run wizard',
    detail: 'Launching Nova starts the 6-step onboarding flow: set your name, form of address, language, and voice profile.',
  },
  {
    num: '03',
    title: 'Store API key & voiceprint',
    detail: 'Your GOOGLE_API_KEY is encrypted into vault.dpapi via Windows DPAPI, and up to 3 mic samples enroll your voiceprint.',
  },
  {
    num: '04',
    title: 'Enter live standby',
    detail: 'Nova opens the browser HUD in Chrome or Edge app mode alongside the live UTF-8 diagnostic terminal and tray orb.',
  },
] as const;

const SOURCE_SETUP_STEPS = [
  {
    num: '01',
    title: 'Create Python 3.10+ venv',
    detail: 'Set up an isolated virtual environment and install dependencies from requirements.txt.',
  },
  {
    num: '02',
    title: 'Build SolidJS UI bundle',
    detail: 'Install Node.js 18+ packages inside nova_ui and generate the production dist bundle.',
  },
  {
    num: '03',
    title: 'Configure .env secrets',
    detail: 'Copy .env.example to .env and add GOOGLE_API_KEY, LIVEKIT_URL, LIVEKIT_API_KEY, and LIVEKIT_API_SECRET.',
  },
  {
    num: '04',
    title: 'Launch nova_launcher.py',
    detail: 'Starts the DPAPI/env loader, local loopback bridge, LiveKit agent worker, Win32 tray, and browser HUD.',
  },
] as const;

const SOURCE_COMMANDS = `py -3.10 -m venv .venv
.venv\\Scripts\\activate
pip install -r requirements.txt
cd nova_ui && npm ci && npm run build && cd ..
copy .env.example .env
.venv\\Scripts\\python.exe nova_ui\\nova_launcher.py`;

const PROCESS_PIPELINE = [
  {
    step: '01',
    tag: 'Capture & Room',
    title: 'LiveKit WebRTC + Screen Context',
    detail:
      'Mic audio streams over LiveKit (per-PC nova-<device_id> room) or text via lk.chat, while mss captures DPI-aware screen frames on demand.',
  },
  {
    step: '02',
    tag: 'Reasoning & Presence',
    title: 'Gemini 3.1 Live + Emotion Engine',
    detail:
      'agent.py runs Gemini 3.1 Flash Live with emotion tracking, human presence, intelligent Night Mode (22:00–00:00), and local Ollama fallback.',
  },
  {
    step: '03',
    tag: 'Tool Dispatch',
    title: '433 Modular Windows Tools',
    detail:
      'Dispatches verified calls across 14 suites (AI Summarizers for video/PDF/photo/audio/DOCX/Excel, SM-2 Flashcards, Antigravity IDE/CLI, RAG, Maps, Shopping, Continuity, Remote, Singing, VS Code) with live console diffs.',
  },
  {
    step: '04',
    tag: 'Response & Lifecycle',
    title: 'Instant Barge-In & Clean Exit',
    detail:
      'Replies in English, Hindi, Hinglish, or Kannada with mid-turn interruption; closing the HUD triggers /ui/closing to stop all services cleanly.',
  },
] as const;

const USAGE_CONTROLS = [
  {
    icon: Mic,
    keybind: 'Space',
    title: 'Toggle mic & barge-in',
    detail: 'Press Space to mute/unmute voice input, or speak anytime to interrupt Nova mid-sentence.',
  },
  {
    icon: ShieldAlert,
    keybind: 'Esc × 2',
    title: 'Halt Pilot Mode immediately',
    detail: 'A global Win32 hook cancels automated mouse and keyboard actions the instant you press Escape twice.',
  },
  {
    icon: Eye,
    keybind: 'Vision Drawer',
    title: 'Screen & webcam analysis',
    detail: 'Ask about your active window or open the Vision drawer to inspect live screen or camera frames.',
  },
  {
    icon: Layers,
    keybind: 'Settings / Tray',
    title: 'Switch orb editions & modes',
    detail: 'Swap between 7 WebGL2 orb editions, 8 voices, Night Mode, 4 safety modes, or Knowledge/Maps/Shop drawers.',
  },
] as const;

const SAMPLE_PROMPTS = [
  {
    category: 'Presence & Night Mode',
    prompt: 'Turn on Night Mode, run my evening recap, and play a soft rain soundscape.',
  },
  {
    category: 'Docs, Media & RAG',
    prompt: 'Merge these PDFs, convert the demo video to MP3, and search my notes for billing rules.',
  },
  {
    category: 'Continuity & Remote',
    prompt: 'Start the continuity bridge, send this screenshot to my phone, and check Telegram remote status.',
  },
] as const;

export function SetupAndUsageSection({ onDownloadStart }: SetupAndUsageSectionProps) {
  const [setupMode, setSetupMode] = useState<'installer' | 'source'>('installer');
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [copiedPrompt, setCopiedPrompt] = useState<string | null>(null);
  const stepsRef = useRef<HTMLDivElement | null>(null);

  const activeSteps =
    setupMode === 'installer' ? INSTALLER_SETUP_STEPS : SOURCE_SETUP_STEPS;

  const handleModeChange = (mode: 'installer' | 'source') => {
    setSetupMode(mode);
    trackEvent('setup_guide_tab', { mode });
    if (
      stepsRef.current &&
      !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      gsap.fromTo(
        stepsRef.current,
        { opacity: 0.45, y: 6 },
        { opacity: 1, y: 0, duration: 0.25, ease: 'power2.out', clearProps: 'transform,opacity' }
      );
    }
  };

  const handleCopyCommands = async () => {
    try {
      await navigator.clipboard?.writeText(SOURCE_COMMANDS);
      setCopiedCmd(true);
      trackEvent('setup_copy_source_commands');
      window.setTimeout(() => setCopiedCmd(false), 2000);
    } catch {
      setCopiedCmd(false);
    }
  };

  const handleCopyPrompt = async (prompt: string) => {
    try {
      await navigator.clipboard?.writeText(prompt);
      setCopiedPrompt(prompt);
      window.setTimeout(() => setCopiedPrompt(null), 1800);
    } catch {
      setCopiedPrompt(null);
    }
  };

  return (
    <section
      id="setup"
      className="section section--compact"
      aria-labelledby="setup-heading"
    >
      <div className="container js-reveal">
        <div className="section-head">
          <AnimatedHeading
            as="h2"
            id="setup-heading"
            text="How to set up, process, and use Nova."
            className="section-head__title"
          />
          <p className="section-head__lead lead">
            Install in minutes with the Windows wizard or run from Python source, then follow the runtime process and everyday voice controls.
          </p>
        </div>

        <div className="guide-grid">
          {/* 1. How to Set Up */}
          <div className="guide-panel">
            <div className="guide-panel__head">
              <div>
                <span className="guide-kicker">01 · How to set up</span>
                <h3 className="guide-panel__title">Choose your installation path</h3>
              </div>

              <div className="comparison-toggle" role="tablist" aria-label="Setup method">
                <button
                  type="button"
                  role="tab"
                  className="comparison-tab"
                  aria-selected={setupMode === 'installer'}
                  onClick={() => handleModeChange('installer')}
                >
                  Windows Setup
                </button>
                <button
                  type="button"
                  role="tab"
                  className="comparison-tab"
                  aria-selected={setupMode === 'source'}
                  onClick={() => handleModeChange('source')}
                >
                  From Source
                </button>
              </div>
            </div>

            <div ref={stepsRef} className="guide-steps-list" role="tabpanel">
              {activeSteps.map((step) => (
                <div key={step.num} className="guide-step-row">
                  <span className="guide-step-row__num">{step.num}</span>
                  <div>
                    <h4 className="guide-step-row__title">{step.title}</h4>
                    <p className="guide-step-row__detail">{step.detail}</p>
                  </div>
                </div>
              ))}
            </div>

            {setupMode === 'installer' ? (
              <div className="guide-action-bar">
                <a
                  href={DIRECT_INSTALLER_URL}
                  download={INSTALLER_FILENAME}
                  className="btn btn--primary btn--quiet"
                  onClick={() => onDownloadStart?.('setup-guide')}
                >
                  <Download size={14} strokeWidth={1.9} aria-hidden="true" />
                  <span>Download {INSTALLER_FILENAME}</span>
                </a>
                <span className="guide-action-note">
                  End users only need a GOOGLE_API_KEY
                </span>
              </div>
            ) : (
              <div className="guide-code-box">
                <div className="guide-code-box__head">
                  <span className="guide-code-box__label">
                    <Terminal size={13} strokeWidth={1.85} aria-hidden="true" />
                    <span>Windows Command Prompt / PowerShell</span>
                  </span>
                  <button
                    type="button"
                    className="chip-btn"
                    onClick={handleCopyCommands}
                  >
                    {copiedCmd ? (
                      <Check size={13} strokeWidth={1.9} aria-hidden="true" />
                    ) : (
                      <Copy size={13} strokeWidth={1.85} aria-hidden="true" />
                    )}
                    <span>{copiedCmd ? 'Copied' : 'Copy commands'}</span>
                  </button>
                </div>
                <pre className="guide-code-box__pre">
                  <code>{SOURCE_COMMANDS}</code>
                </pre>
              </div>
            )}
          </div>

          {/* 2. How It Processes */}
          <div className="guide-panel">
            <div className="guide-panel__head">
              <div>
                <span className="guide-kicker">02 · How it processes</span>
                <h3 className="guide-panel__title">End-to-end runtime pipeline</h3>
              </div>
            </div>

            <div className="process-cards-grid">
              {PROCESS_PIPELINE.map((item) => (
                <div key={item.step} className="process-card">
                  <div className="process-card__top">
                    <span className="process-card__step">{item.step}</span>
                    <span className="process-card__tag">{item.tag}</span>
                  </div>
                  <h4 className="process-card__title">{item.title}</h4>
                  <p className="process-card__detail">{item.detail}</p>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* 3. How to Use */}
        <div className="usage-band">
          <div className="usage-band__head">
            <div>
              <span className="guide-kicker">03 · How to use</span>
              <h3 className="guide-panel__title">Controls, safety shortcuts &amp; sample voice commands</h3>
            </div>
            <span className="usage-band__hint">
              <Keyboard size={14} strokeWidth={1.85} aria-hidden="true" />
              <span>English, Hindi, Hinglish &amp; Kannada active</span>
            </span>
          </div>

          <div className="usage-controls-grid">
            {USAGE_CONTROLS.map((ctrl) => {
              const Icon = ctrl.icon;
              return (
                <div key={ctrl.title} className="usage-card">
                  <div className="usage-card__top">
                    <span className="usage-card__icon">
                      <Icon size={16} strokeWidth={1.85} aria-hidden="true" />
                    </span>
                    <kbd className="usage-card__kbd">{ctrl.keybind}</kbd>
                  </div>
                  <h4 className="usage-card__title">{ctrl.title}</h4>
                  <p className="usage-card__detail">{ctrl.detail}</p>
                </div>
              );
            })}
          </div>

          <div className="usage-prompts-row">
            {SAMPLE_PROMPTS.map((item) => {
              const isCopied = copiedPrompt === item.prompt;
              return (
                <button
                  key={item.category}
                  type="button"
                  className="usage-prompt-btn"
                  onClick={() => handleCopyPrompt(item.prompt)}
                >
                  <div className="usage-prompt-btn__top">
                    <span className="usage-prompt-btn__cat">{item.category}</span>
                    <span className="usage-prompt-btn__copy">
                      {isCopied ? (
                        <Check size={13} strokeWidth={2} aria-hidden="true" />
                      ) : (
                        <Copy size={13} strokeWidth={1.8} aria-hidden="true" />
                      )}
                      <span>{isCopied ? 'Copied' : 'Copy prompt'}</span>
                    </span>
                  </div>
                  <span className="usage-prompt-btn__text">&ldquo;{item.prompt}&rdquo;</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
