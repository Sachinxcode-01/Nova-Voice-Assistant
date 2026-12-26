import { useState } from 'react';
import {
  ArrowRight,
  ArrowUpRight,
  Bell,
  Check,
  Copy,
  Cpu,
  Download,
  Eye,
  KeyRound,
  Layers,
  Mic,
  PhoneCall,
  ScanFace,
  ShieldCheck,
  Smartphone,
  Sparkles,
  Wrench,
} from 'lucide-react';
import {
  ANDROID_APK_FILENAME,
  ANDROID_APK_SIZE_LABEL,
  ANDROID_APK_URL,
  ANDROID_RELEASE_URL,
  ANDROID_VERSION_LABEL,
  REPO_URL,
} from '../data/novaData';
import { trackEvent } from '../utils/analytics';
import { AnimatedHeading } from './AnimatedHeading';

interface MobileRoadmapSectionProps {
  onRequestNotify?: () => void;
}

type MobileTabId = 'features' | 'setup' | 'security';

const MOBILE_PILLARS = [
  {
    icon: Mic,
    title: 'Gemini Live voice, wake word & 6 orb editions',
    detail:
      'Two-way Gemini Live (Leda) audio with hardware echo cancellation, optional offline Vosk "Hey Nova" wake detection, floating overlay orb, Home Screen widget, and Quick Settings tile.',
  },
  {
    icon: ScanFace,
    title: 'On-device Owner Face, Voice & PIN verification',
    detail:
      'Continuous speaker voiceprint checks, silent Camera2 front-cam verification with liveness heuristics, multi-user profiles, intruder snapshots, and Relaxed / Balanced / Strict security modes.',
  },
  {
    icon: Wrench,
    title: '100+ Android tools & app automation',
    detail:
      'WhatsApp search, +91 normalization & auto-send, call pick/reject/missed-call follow-up, Help Nova SOS, routines, cricket live alerts, shopping, media, and Accessibility UI actions behind SafetyGuardrail.',
  },
] as const;

const MOBILE_PROCESS_STEPS = [
  {
    step: '01',
    tag: 'Voice & Wake',
    title: 'Speak from anywhere on Android',
    detail:
      'Trigger Nova via the main orb, floating overlay over any app, Quick Settings tile, "Ask Nova" widget, or steady 16 kHz "Hey Nova" wake listening (offline Vosk or VAD + Gemini confirm).',
  },
  {
    step: '02',
    tag: 'Owner ID',
    title: 'Silent Face & Voice verification',
    detail:
      'Matches the active speaker voiceprint continuously during voice sessions. Unknown speakers trigger a non-disruptive Camera2 check with liveness heuristics and a 12s cooldown.',
  },
  {
    step: '03',
    tag: 'AI Brain',
    title: 'Gemini Live + multi-provider failover',
    detail:
      'Streams bidirectional WebSocket audio (gemini-3.8-live / Leda) with AEC, NoiseSuppressor, emotion & night-mode presence, plus Gemini -> OpenRouter -> Groq text/vision failover.',
  },
  {
    step: '04',
    tag: 'Action & Guardrail',
    title: 'Execute safely across apps & OS',
    detail:
      'Routes through NovaToolExecutor and OfflineCommandExecutor for WhatsApp, calls, SMS, media, settings, and Accessibility taps. Sensitive actions pause for Allow/Deny; hold Vol Down 1.5s to stop.',
  },
] as const;

const MOBILE_FEATURE_GROUPS = [
  {
    icon: Mic,
    title: 'Voice, Wake & Emotions',
    badge: 'Live Audio',
    items: [
      'Gemini Live WebSocket (Leda) with natural barge-in and AEC',
      'Optional ~36 MB offline Vosk "Hey Nova" wake model',
      'EmotionEngine, quiet check-ins, Night Mode & banter modes',
      'English, Hindi, Hinglish & 9 spoken Kannada dialect styles',
    ],
  },
  {
    icon: Eye,
    title: 'Vision, Chat & Cricket',
    badge: 'AI & Data',
    items: [
      'Ask About This Screen: 720p Accessibility capture + Vision summary',
      'Token-streaming chat with Markdown, code copy & OpenUI cards',
      'Live cricket scores, fixtures, news & 2-min background alerts',
      'Local history, memories, notes & AlarmManager reminders',
    ],
  },
  {
    icon: PhoneCall,
    title: 'Calls, Alerts & SOS',
    badge: 'Safety',
    items: [
      'Caller announcements, Pick / Reject / Quick-SMS & missed-call follow-up',
      'Smart notification reader (headphones-only option) & inline replies',
      'Help Nova SOS: trusted SMS trigger replies with location, battery & callback',
      'Emergency Stop anytime by holding Volume Down for 1.5 seconds',
    ],
  },
  {
    icon: Layers,
    title: 'WhatsApp, Apps & Routines',
    badge: 'Automation',
    items: [
      'WhatsApp & WA Business search, +91 E.164 normalization & auto-send',
      'Built-in Good Morning, Focus, Sleep & Battery Rescue routines',
      'Custom multi-step routines + zero-quota offline command fallback',
      'Fuzzy launcher for Spotify, YouTube, Instagram, Telegram & shopping apps',
    ],
  },
  {
    icon: Sparkles,
    title: '6 Orb Editions & Overlay',
    badge: 'Compose UI',
    items: [
      'Neural Nebula, Quantum Prism, Singularity, Heart Pulse, Aether & Sentinel',
      'Draggable glassmorphic floating orb with snap-to-edge & quick menu',
      'Quick Settings tile + Home Screen "Ask Nova" widget',
      'Built-in interactive "How Nova Works" guide for 14 feature modules',
    ],
  },
  {
    icon: Bell,
    title: 'Optional Cloud Backend',
    badge: 'FastAPI',
    items: [
      'Google Sign-In via Android Credential Manager (nova_backend/)',
      'Authenticated LiveKit JWT minting & AI proxy (Gemini / OpenRouter / Groq)',
      'Deployable via Render blueprint, Railway, Fly.io, or Docker',
      'Direct API-key mode also works standalone without a backend',
    ],
  },
] as const;

const MOBILE_SETUP_STEPS = [
  {
    num: '01',
    title: 'Configure SDK & build APK',
    detail:
      'Open nova_kotlin/ with JDK 17+ and Android SDK 35 (minSdk 30, Android 11+), point local.properties to your SDK, and build the debug or signed release APK.',
  },
  {
    num: '02',
    title: 'Install & grant core permissions',
    detail:
      'Allow Microphone, Camera (face check), Display Over Other Apps (floating orb), Contacts, and Notifications on your Android 11+ phone.',
  },
  {
    num: '03',
    title: 'Enable Accessibility Service',
    detail:
      'Turn on Nova AI under Accessibility for WhatsApp in-app search, auto-send, screen summaries, and quick toggles (Android 13+: Allow restricted settings first).',
  },
  {
    num: '04',
    title: 'Add API key & enroll Owner ID',
    detail:
      'Paste your Google API key in Settings -> Keys (AES-256-GCM KeyStore). Optionally enroll a face photo, playable 3.5s WAV voice sample, and 4-6 digit PIN.',
  },
] as const;

const MOBILE_BUILD_COMMANDS = `cd nova_kotlin
.\\gradlew.bat assembleDebug
# Output: nova_kotlin/app/build/outputs/apk/debug/app-debug.apk

# Release APK (requires key.properties; strips LiveKit secrets):
.\\gradlew.bat assembleRelease`;

const MOBILE_SECURITY_SPECS = [
  {
    title: 'Android KeyStore AES-256-GCM',
    detail:
      'API keys are encrypted at rest inside NovaConfigStore using hardware-backed Android KeyStore AES-256-GCM. Release builds automatically strip private LiveKit credentials.',
    source: 'data/NovaConfigStore.kt  app/build.gradle.kts',
  },
  {
    title: '100% Local Biometric Artifacts',
    detail:
      'Face signatures, reference photos, 3.5s .wav voice training clips, and intruder snapshots stay under filesDir/owner_verification/ with android:allowBackup="false". Nothing leaves the phone unless you tap AI Verify.',
    source: 'verification/  data/OwnerVerificationStore.kt',
  },
  {
    title: 'Salted SHA-256 PIN & Lockout',
    detail:
      'Optional 4-6 digit Owner PINs are stored strictly as salted SHA-256 hashes. Three failed verification attempts trigger a 60-second temporary security lockout.',
    source: 'safety/OwnerSecurityManager.kt',
  },
  {
    title: 'Three Modes & Safety Guardrails',
    detail:
      'Switch between Relaxed, Balanced, and Strict Owner modes. Financial, calling, messaging, and checkout actions pause behind explicit Allow/Deny prompts, with Volume Down (1.5s) emergency abort.',
    source: 'safety/SafetyGuardrail.kt',
  },
] as const;

const MOBILE_SPECS = [
  { label: 'Platform', value: 'Android 11+ (API 30-35)' },
  { label: 'Stack', value: 'Kotlin + Jetpack Compose' },
  { label: 'App version', value: ANDROID_VERSION_LABEL },
  { label: 'APK size', value: ANDROID_APK_SIZE_LABEL },
] as const;

export function MobileRoadmapSection({ onRequestNotify }: MobileRoadmapSectionProps) {
  const [activeTab, setActiveTab] = useState<MobileTabId>('features');
  const [copiedCmd, setCopiedCmd] = useState(false);

  const handleTabChange = (tab: MobileTabId) => {
    setActiveTab(tab);
    trackEvent('mobile_section_tab', { tab });
  };

  const handleCopyBuild = async () => {
    try {
      await navigator.clipboard.writeText(MOBILE_BUILD_COMMANDS);
      setCopiedCmd(true);
      trackEvent('mobile_build_cmd_copy');
      window.setTimeout(() => setCopiedCmd(false), 1800);
    } catch {
      // Clipboard may be unavailable in restricted contexts
    }
  };

  return (
    <section
      id="mobile"
      className="section section--compact"
      aria-labelledby="mobile-heading"
    >
      <div className="container js-reveal">
        {/* Top split: Overview + Interactive-style Device Preview */}
        <div className="mobile-roadmap-grid">
          <div className="mobile-roadmap-copy">
            <div className="mobile-status-pill">
              <span className="mobile-status-pill__dot mobile-status-pill__dot--live" aria-hidden="true" />
              <Smartphone size={14} strokeWidth={1.85} aria-hidden="true" />
              <span>Android App · Kotlin + Compose · v2.2.3</span>
            </div>

            <h2 id="mobile-heading" className="mobile-roadmap-title">
              <span className="head-mute">Nova for Mobile,</span>
              {' '}built for Android.
            </h2>

            <p className="lead mobile-roadmap-lead">
              A native Kotlin and Jetpack Compose voice assistant bringing Gemini Live audio, on-device Owner Face &amp; Voice ID, floating orb overlays, WhatsApp automation, and 100+ Android tools right to your phone.
            </p>

            <ul className="mobile-pillar-list">
              {MOBILE_PILLARS.map((item) => {
                const Icon = item.icon;
                return (
                  <li key={item.title} className="mobile-pillar-row">
                    <span className="mobile-pillar-row__icon" aria-hidden="true">
                      <Icon size={16} strokeWidth={1.85} />
                    </span>
                    <div>
                      <h3 className="mobile-pillar-row__title">{item.title}</h3>
                      <p className="mobile-pillar-row__desc">{item.detail}</p>
                    </div>
                  </li>
                );
              })}
            </ul>

            <dl className="mobile-specs-strip">
              {MOBILE_SPECS.map((spec) => (
                <div key={spec.label} className="mobile-spec-chip">
                  <dt>{spec.label}</dt>
                  <dd>{spec.value}</dd>
                </div>
              ))}
            </dl>

            <div className="mobile-roadmap-actions">
              <a
                href={ANDROID_APK_URL}
                download={ANDROID_APK_FILENAME}
                className="btn btn--primary"
                onClick={() => trackEvent('mobile_apk_download', { version: 'v2.2.3' })}
              >
                <Download size={15} strokeWidth={2} aria-hidden="true" />
                <span>Download APK ({ANDROID_APK_SIZE_LABEL})</span>
              </a>
              <a
                href={ANDROID_RELEASE_URL}
                target="_blank"
                rel="noopener noreferrer"
                className="btn"
                onClick={() => trackEvent('mobile_release_click')}
              >
                <span>Release notes</span>
                <ArrowUpRight size={15} strokeWidth={2} aria-hidden="true" />
              </a>
              <a
                href={`${REPO_URL}/tree/main/nova_kotlin`}
                target="_blank"
                rel="noopener noreferrer"
                className="btn"
                onClick={() => trackEvent('mobile_source_click')}
              >
                <span>Explore Android source</span>
                <ArrowUpRight size={15} strokeWidth={2} aria-hidden="true" />
              </a>
              <a
                href="#contact"
                className="btn"
                onClick={() => {
                  trackEvent('mobile_roadmap_feedback_click');
                  onRequestNotify?.();
                }}
              >
                <span>Feedback</span>
                <ArrowRight size={15} strokeWidth={2} aria-hidden="true" />
              </a>
            </div>
          </div>

          {/* Android App Overview Phone Mockup */}
          <div className="mobile-concept-card" aria-label="Nova Android app preview">
            <div className="mobile-concept-card__head">
              <span className="mobile-concept-card__label">nova_kotlin · Android 11+</span>
              <span className="mobile-concept-card__badge">v2.2.3 · Latest</span>
            </div>

            <div className="mobile-phone-frame">
              <div className="mobile-phone-notch" aria-hidden="true" />
              <div className="mobile-phone-screen">
                <div className="mobile-phone-top">
                  <span className="mobile-phone-brand">Nova AI</span>
                  <span className="mobile-phone-state">Leda · Live</span>
                </div>

                <div className="mobile-phone-orb-shell" aria-hidden="true">
                  <div className="mobile-phone-orb-ring" />
                  <div className="mobile-phone-orb-core" />
                  <div className="eq-bars eq-bars--light">
                    <span />
                    <span />
                    <span />
                    <span />
                  </div>
                </div>

                <div className="mobile-phone-prompt">
                  <span className="mobile-phone-prompt__tag">Voice &rarr; Verified Action</span>
                  <p>&ldquo;Send WhatsApp to Rahul: I&rsquo;ll reach in 10 min&rdquo;</p>
                </div>

                <div className="mobile-phone-mini-grid">
                  <span>6 Orb Editions</span>
                  <span>Owner Face ID</span>
                  <span>Offline Wake</span>
                  <span>100+ Tools</span>
                </div>

                <div className="mobile-platform-pills">
                  <span className="mobile-platform-chip mobile-platform-chip--active">
                    <span>Android</span>
                    <span className="mobile-platform-chip__status">API 30-35</span>
                  </span>
                  <span className="mobile-platform-chip">
                    <span>iOS</span>
                    <span className="mobile-platform-chip__status">Planned</span>
                  </span>
                </div>
              </div>
            </div>

            <div className="mobile-concept-card__foot">
              <span>Built with Kotlin, Compose &amp; LiveKit SDK</span>
              <span>AES-256-GCM local keys</span>
            </div>
          </div>
        </div>

        {/* 4-Stage Android Process Pipeline */}
        <div className="mobile-subsection">
          <div className="mobile-subsection__head">
            <AnimatedHeading
              as="h3"
              id="mobile-process-heading"
              text="How Nova Mobile works, step by step."
              className="mobile-subsection__title"
            />
            <p className="mobile-subsection__lead">
              Every voice turn moves through four local-first stages from wake detection to guarded Android action execution.
            </p>
          </div>

          <div className="mobile-process-grid" role="list" aria-label="Nova Mobile 4-stage workflow">
            {MOBILE_PROCESS_STEPS.map((stage) => (
              <article key={stage.step} className="process-card" role="listitem">
                <div className="process-card__top">
                  <span className="process-card__step">{stage.step}</span>
                  <span className="process-card__tag">{stage.tag}</span>
                </div>
                <h4 className="process-card__title">{stage.title}</h4>
                <p className="process-card__detail">{stage.detail}</p>
              </article>
            ))}
          </div>
        </div>

        {/* Interactive Mobile Details Tabs: Features / Setup / Security */}
        <div className="mobile-subsection mobile-tabs-panel">
          <div className="mobile-tabs-header">
            <div>
              <h3 className="mobile-subsection__title">Inside Nova Android</h3>
              <p className="mobile-subsection__lead">
                Inspect built-in modules, local APK setup steps, and on-device security guarantees.
              </p>
            </div>
            <div className="comparison-toggle" role="tablist" aria-label="Nova Android details">
              <button
                type="button"
                role="tab"
                id="mobile-tab-features"
                aria-selected={activeTab === 'features'}
                aria-controls="mobile-panel-features"
                className="comparison-tab"
                onClick={() => handleTabChange('features')}
              >
                <Cpu size={14} strokeWidth={1.85} aria-hidden="true" />
                <span>Features</span>
              </button>
              <button
                type="button"
                role="tab"
                id="mobile-tab-setup"
                aria-selected={activeTab === 'setup'}
                aria-controls="mobile-panel-setup"
                className="comparison-tab"
                onClick={() => handleTabChange('setup')}
              >
                <KeyRound size={14} strokeWidth={1.85} aria-hidden="true" />
                <span>Setup &amp; Build</span>
              </button>
              <button
                type="button"
                role="tab"
                id="mobile-tab-security"
                aria-selected={activeTab === 'security'}
                aria-controls="mobile-panel-security"
                className="comparison-tab"
                onClick={() => handleTabChange('security')}
              >
                <ShieldCheck size={14} strokeWidth={1.85} aria-hidden="true" />
                <span>Security</span>
              </button>
            </div>
          </div>

          {activeTab === 'features' && (
            <div
              id="mobile-panel-features"
              role="tabpanel"
              aria-labelledby="mobile-tab-features"
              className="mobile-feature-grid"
            >
              {MOBILE_FEATURE_GROUPS.map((group) => {
                const Icon = group.icon;
                return (
                  <article key={group.title} className="mobile-feature-card">
                    <div className="mobile-feature-card__head">
                      <span className="mobile-pillar-row__icon" aria-hidden="true">
                        <Icon size={16} strokeWidth={1.85} />
                      </span>
                      <span className="process-card__tag">{group.badge}</span>
                    </div>
                    <h4 className="mobile-feature-card__title">{group.title}</h4>
                    <ul className="mobile-feature-card__list">
                      {group.items.map((line) => (
                        <li key={line}>{line}</li>
                      ))}
                    </ul>
                  </article>
                );
              })}
            </div>
          )}

          {activeTab === 'setup' && (
            <div
              id="mobile-panel-setup"
              role="tabpanel"
              aria-labelledby="mobile-tab-setup"
              className="mobile-setup-layout"
            >
              <ol className="mobile-setup-steps">
                {MOBILE_SETUP_STEPS.map((step) => (
                  <li key={step.num} className="mobile-setup-step">
                    <span className="process-card__step">{step.num}</span>
                    <div>
                      <h4 className="process-card__title">{step.title}</h4>
                      <p className="process-card__detail">{step.detail}</p>
                    </div>
                  </li>
                ))}
              </ol>

              <div className="mobile-code-card">
                <div className="mobile-code-card__head">
                  <span>Build from source (PowerShell)</span>
                  <button
                    type="button"
                    className="mobile-copy-btn"
                    onClick={handleCopyBuild}
                  >
                    {copiedCmd ? (
                      <>
                        <Check size={13} strokeWidth={2} aria-hidden="true" />
                        <span>Copied</span>
                      </>
                    ) : (
                      <>
                        <Copy size={13} strokeWidth={2} aria-hidden="true" />
                        <span>Copy</span>
                      </>
                    )}
                  </button>
                </div>
                <pre className="mobile-code-block">
                  <code>{MOBILE_BUILD_COMMANDS}</code>
                </pre>
                <p className="mobile-code-card__note">
                  Requires JDK 17+, Android SDK 35, and your own Google API key (or optional deployed <code>nova_backend/</code> HTTPS endpoint for Google Sign-In). Prefer ready-to-install? Use the direct <code>{ANDROID_APK_FILENAME}</code> download button above.
                </p>
              </div>
            </div>
          )}

          {activeTab === 'security' && (
            <div
              id="mobile-panel-security"
              role="tabpanel"
              aria-labelledby="mobile-tab-security"
              className="mobile-security-grid"
            >
              {MOBILE_SECURITY_SPECS.map((item) => (
                <article key={item.title} className="mobile-feature-card">
                  <h4 className="mobile-feature-card__title">{item.title}</h4>
                  <p className="process-card__detail">{item.detail}</p>
                  <span className="mobile-security-source">{item.source}</span>
                </article>
              ))}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
