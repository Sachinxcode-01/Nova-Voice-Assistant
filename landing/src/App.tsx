import { useCallback, useEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { useGSAP } from '@gsap/react';
import {
  AudioWaveform,
  Cpu,
  Download,
  ExternalLink,
  FolderKey,
  Layers,
  Loader2,
  Pause,
  Play,
  ShieldCheck,
  Sparkles,
  Terminal,
  Volume2,
} from 'lucide-react';
import { AnimatedHeading } from './components/AnimatedHeading';
import { ContactSection } from './components/ContactSection';
import { CookieBanner } from './components/CookieBanner';
import { Footer } from './components/Footer';
import { InstallerDownloadCard } from './components/InstallerDownloadCard';
import {
  NotFoundPage,
  PrivacyPage,
  TermsPage,
  ThankYouPage,
} from './components/LegalAndSystemPages';
import { LegalHub } from './components/LegalHub';
import { Navbar, NAV_ITEMS } from './components/Navbar';
import { NeuralOrbCanvas } from './components/NeuralOrbCanvas';
import { TelemetryDashboard } from './components/TelemetryDashboard';
import { ToolsCatalogSection } from './components/ToolsCatalogSection';
import { LEGAL_DOCUMENTS } from './data/legalData';
import {
  DIRECT_INSTALLER_URL,
  INSTALLER_FILENAME,
  INSTALLER_SIZE_LABEL,
  MANUAL_WORKFLOW_STEPS,
  NOVA_THEMES,
  NOVA_WORKFLOW_STEPS,
  ORB_STATES,
  REPO_URL,
  SECURITY_LAYERS,
  VOICE_PROFILES,
  WIZARD_STEPS,
  type OrbPreviewState,
} from './data/novaData';
import {
  clearSiteStorage,
  DEFAULT_CONSENT_PREFS,
  readConsentPrefs,
  writeConsentPrefs,
  type ConsentPreferences,
} from './state/consentPrefs';
import {
  getCookieConsent,
  initAnalytics,
  trackEvent,
  trackPageView,
  type CookieConsentState,
} from './utils/analytics';
import {
  applyPageMeta,
  assetUrl,
  buildRouteHref,
  resolveCurrentRoute,
  type AppRoute,
} from './utils/routing';

gsap.registerPlugin(ScrollTrigger, useGSAP);

const SECURITY_ICONS = [ShieldCheck, FolderKey, Terminal, Layers] as const;

export function App() {
  const pageRef = useRef<HTMLDivElement | null>(null);
  const progressRef = useRef<HTMLDivElement | null>(null);
  const comparisonListRef = useRef<HTMLUListElement | null>(null);
  const voiceDetailRef = useRef<HTMLDivElement | null>(null);

  const [route, setRoute] = useState<AppRoute>(() => resolveCurrentRoute());
  const [activeSection, setActiveSection] = useState<string>('workflow');
  const [menuOpen, setMenuOpen] = useState(false);
  const [orbState, setOrbState] = useState<OrbPreviewState>('idle');
  const [orbThemeId, setOrbThemeId] = useState<string>('arc');
  const [orbPaused, setOrbPaused] = useState(false);
  const [comparisonView, setComparisonView] = useState<'nova' | 'manual'>('nova');
  const [activeVoiceName, setActiveVoiceName] = useState<string>(VOICE_PROFILES[0].name);
  const [bannerLoaded, setBannerLoaded] = useState(false);
  const [downloadBusy, setDownloadBusy] = useState(false);
  const [downloadTriggerCount, setDownloadTriggerCount] = useState(0);
  const [consent, setConsent] = useState<CookieConsentState>(() => getCookieConsent());
  const [legalConsentPrefs, setLegalConsentPrefs] = useState<ConsentPreferences>(() =>
    readConsentPrefs()
  );
  const [activeLegalId, setActiveLegalId] = useState<string>(() => {
    const hash = window.location.hash.replace(/^#/, '');
    if (hash.startsWith('legal-')) {
      const candidate = hash.slice('legal-'.length);
      if (LEGAL_DOCUMENTS.some((d) => d.id === candidate)) return candidate;
    }
    return LEGAL_DOCUMENTS[0].id;
  });
  const [cookieDialogOpen, setCookieDialogOpen] = useState<boolean>(
    () => getCookieConsent() === null
  );

  const currentOrbSpec = ORB_STATES.find((s) => s.id === orbState) ?? ORB_STATES[0];
  const currentOrbTheme = NOVA_THEMES.find((t) => t.id === orbThemeId) ?? NOVA_THEMES[3];
  const currentVoice =
    VOICE_PROFILES.find((v) => v.name === activeVoiceName) ?? VOICE_PROFILES[0];

  const comparisonSteps =
    comparisonView === 'nova' ? NOVA_WORKFLOW_STEPS : MANUAL_WORKFLOW_STEPS;

  const bannerWebpSrc = assetUrl('nova-banner.webp');
  const bannerPngSrc = assetUrl('nova-banner.png');

  useEffect(() => {
    if (consent === 'accepted') {
      initAnalytics();
    }
  }, [consent]);

  useEffect(() => {
    applyPageMeta(route);
    trackPageView(route);
  }, [route]);

  useEffect(() => {
    const syncRoute = () => {
      setRoute(resolveCurrentRoute());
      const hash = window.location.hash.replace(/^#/, '');
      if (hash.startsWith('legal-')) {
        const candidate = hash.slice('legal-'.length);
        if (LEGAL_DOCUMENTS.some((d) => d.id === candidate)) {
          setActiveLegalId(candidate);
        }
      }
    };
    window.addEventListener('popstate', syncRoute);
    window.addEventListener('hashchange', syncRoute);
    return () => {
      window.removeEventListener('popstate', syncRoute);
      window.removeEventListener('hashchange', syncRoute);
    };
  }, []);

  useEffect(() => {
    if (route !== '/') return undefined;
    const sectionIds = NAV_ITEMS.map((item) => item.id);
    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setActiveSection(entry.target.id);
          }
        }
      },
      { rootMargin: '-35% 0px -50% 0px', threshold: 0.01 }
    );

    for (const id of sectionIds) {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    }

    return () => observer.disconnect();
  }, [route]);

  const navigate = useCallback(
    (targetRoute: AppRoute, hash?: string) => {
      setMenuOpen(false);
      const nextRoute = targetRoute === '404' ? '/' : targetRoute;
      const href = buildRouteHref(nextRoute) + (hash ?? '');
      if (window.location.protocol === 'file:') {
        window.location.hash = nextRoute === '/' && hash ? hash : `#${nextRoute}`;
      } else {
        window.history.pushState({}, '', href);
      }
      setRoute(targetRoute);

      window.requestAnimationFrame(() => {
        if (hash) {
          const el = document.querySelector(hash);
          if (el) {
            el.scrollIntoView({ behavior: 'smooth' });
            return;
          }
        }
        window.scrollTo({ top: 0, behavior: 'auto' });
      });
    },
    []
  );

  const handleSectionLink = (hash: string) => {
    setMenuOpen(false);
    if (route !== '/') {
      navigate('/', hash);
    }
  };

  useGSAP(
    () => {
      if (route !== '/') return undefined;
      const mm = gsap.matchMedia();

      mm.add('(prefers-reduced-motion: no-preference)', () => {
        if (progressRef.current) {
          gsap.to(progressRef.current, {
            scaleX: 1,
            ease: 'none',
            scrollTrigger: {
              trigger: pageRef.current,
              start: 'top top',
              end: 'bottom bottom',
              scrub: true,
            },
          });
        }

        gsap.from('.js-hero-item', {
          y: 22,
          opacity: 0,
          duration: 0.68,
          stagger: 0.08,
          ease: 'power3.out',
          clearProps: 'transform,opacity',
        });

        const revealSections = gsap.utils.toArray<HTMLElement>('.js-reveal');
        revealSections.forEach((el) => {
          gsap.from(el, {
            y: 26,
            opacity: 0,
            duration: 0.64,
            ease: 'power3.out',
            clearProps: 'transform,opacity',
            scrollTrigger: {
              trigger: el,
              start: 'top 86%',
              once: true,
            },
          });
        });

        const bentoCards = gsap.utils.toArray<HTMLElement>('.js-bento-card');
        if (bentoCards.length) {
          gsap.from(bentoCards, {
            y: 20,
            scale: 0.97,
            opacity: 0,
            duration: 0.5,
            stagger: 0.07,
            ease: 'power2.out',
            clearProps: 'transform,opacity',
            scrollTrigger: {
              trigger: bentoCards[0].parentElement,
              start: 'top 84%',
              once: true,
            },
          });
        }
      });

      return () => mm.revert();
    },
    { scope: pageRef, dependencies: [route] }
  );

  const animatePanelSwap = (el: HTMLElement | null) => {
    if (!el) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    gsap.fromTo(
      el,
      { opacity: 0.35, y: 8 },
      { opacity: 1, y: 0, duration: 0.28, ease: 'power2.out', clearProps: 'transform,opacity' }
    );
  };

  const handleComparisonChange = (view: 'nova' | 'manual') => {
    setComparisonView(view);
    animatePanelSwap(comparisonListRef.current);
    trackEvent('workflow_comparison_toggle', { view });
  };

  const handleVoiceChange = (name: string) => {
    setActiveVoiceName(name);
    animatePanelSwap(voiceDetailRef.current);
    trackEvent('voice_profile_select', { profile: name });
  };

  const handleDownloadIntent = (source: string) => {
    setDownloadBusy(true);
    setDownloadTriggerCount((prev) => prev + 1);
    trackEvent('cta_download_click', { source });
    try {
      window.sessionStorage.setItem(
        'nova_thank_you_receipt',
        JSON.stringify({
          kind: 'download',
          submittedAt: new Date().toISOString(),
        })
      );
    } catch {
      // Ignore storage errors
    }
    if (source !== 'installer-card' && route === '/') {
      const installEl = document.getElementById('install');
      installEl?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    window.setTimeout(() => {
      setDownloadBusy(false);
    }, 1200);
  };

  const handleAcceptCookies = () => {
    const { prefs, cookieState } = writeConsentPrefs({
      diagnostics: true,
      marketing: legalConsentPrefs.marketing,
    });
    setLegalConsentPrefs(prefs);
    setConsent(cookieState);
    setCookieDialogOpen(false);
    trackPageView(route);
  };

  const handleEssentialCookiesOnly = () => {
    const { prefs, cookieState } = writeConsentPrefs({
      diagnostics: false,
      marketing: false,
    });
    setLegalConsentPrefs(prefs);
    setConsent(cookieState);
    setCookieDialogOpen(false);
  };

  const handleSaveLegalConsent = (next: { diagnostics: boolean; marketing: boolean }) => {
    const { prefs, cookieState } = writeConsentPrefs(next);
    setLegalConsentPrefs(prefs);
    setConsent(cookieState);
    setCookieDialogOpen(false);
  };

  const handleClearSiteData = () => {
    clearSiteStorage();
    setLegalConsentPrefs(DEFAULT_CONSENT_PREFS);
    setConsent(null);
  };

  const handleSelectLegalDoc = (id: string, scrollIntoView = false) => {
    setActiveLegalId(id);
    if (route !== '/') {
      navigate('/', '#legal');
      window.requestAnimationFrame(() => {
        if (window.location.protocol !== 'file:' && window.history.replaceState) {
          window.history.replaceState(null, '', `#legal-${id}`);
        }
      });
      return;
    }
    if (window.location.protocol !== 'file:' && window.history.replaceState) {
      window.history.replaceState(null, '', `#legal-${id}`);
    }
    if (scrollIntoView) {
      document.getElementById('legal')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  const showStickyMobileCta = route === '/';

  return (
    <div ref={pageRef} className={showStickyMobileCta ? 'has-mobile-cta' : undefined}>
      {route === '/' && <div ref={progressRef} className="scroll-progress" aria-hidden="true" />}

      <Navbar
        route={route}
        activeSection={activeSection}
        menuOpen={menuOpen}
        onToggleMenu={() => setMenuOpen((prev) => !prev)}
        onNavigate={navigate}
        onSectionClick={handleSectionLink}
      />

      <main id="top">
        {route === '/privacy' && <PrivacyPage onNavigate={navigate} />}
        {route === '/terms' && <TermsPage onNavigate={navigate} />}
        {route === '/thank-you' && <ThankYouPage onNavigate={navigate} />}
        {route === '404' && <NotFoundPage onNavigate={navigate} />}

        {route === '/' && (
          <>
            {/* 1. Modern Split Studio Hero */}
            <section className="hero" aria-labelledby="hero-heading">
              <div className="hero-grid-bg" aria-hidden="true" />
              <div className="container hero-grid">
                <div className="hero-copy">
                  <div className="hero-status-chip js-hero-item">
                    <span className="live-pulse-dot" aria-hidden="true" />
                    <AudioWaveform size={14} strokeWidth={1.9} aria-hidden="true" />
                    <span>Gemini Native Audio · 201 Windows Tools</span>
                  </div>

                  <AnimatedHeading
                    as="h1"
                    id="hero-heading"
                    text="Speak once. Automate Windows."
                    highlightWords={['Automate', 'Windows.']}
                    immediate
                  />

                  <p className="lead js-hero-item">
                    Real-time LiveKit voice, hybrid screen and camera vision, and 201 modular Python tools secured inside a local DPAPI vault.
                  </p>

                  <div className="hero-actions js-hero-item">
                    <a
                      href={DIRECT_INSTALLER_URL}
                      download={INSTALLER_FILENAME}
                      className="btn btn--primary btn--download-pro"
                      aria-busy={downloadBusy}
                      onClick={() => handleDownloadIntent('hero')}
                    >
                      {downloadBusy ? (
                        <Loader2 size={18} strokeWidth={1.85} className="icon-spin" aria-hidden="true" />
                      ) : (
                        <Download size={18} strokeWidth={1.85} aria-hidden="true" />
                      )}
                      <span>
                        {downloadBusy
                          ? 'Starting Setup.exe...'
                          : `Download Setup (${INSTALLER_SIZE_LABEL})`}
                      </span>
                    </a>

                    <a href="#tools" className="btn btn--glass">
                      <Cpu size={17} strokeWidth={1.85} aria-hidden="true" />
                      <span>Explore 201 tools</span>
                    </a>
                  </div>

                  <div className="hero-meta js-hero-item">
                    <div className="hero-meta__card">
                      <span className="hero-meta__label">Release</span>
                      <span className="mono-value">v5.0.0</span>
                    </div>
                    <div className="hero-meta__card">
                      <span className="hero-meta__label">Platform</span>
                      <span className="mono-value">Win 10 / 11 x64</span>
                    </div>
                    <div className="hero-meta__card">
                      <span className="hero-meta__label">Tool Registry</span>
                      <span className="mono-value">201 Modules</span>
                    </div>
                    <div className="hero-meta__card">
                      <span className="hero-meta__label">Maintainer</span>
                      <span className="mono-value">Sachin</span>
                    </div>
                  </div>
                </div>

                {/* Live Interactive Neural Orb Console */}
                <div
                  className="orb-instrument js-hero-item"
                  data-slot="hero-orb"
                  data-kind="product"
                  data-alt="Interactive Nova Neural Orb HUD"
                >
                  <div className="orb-instrument__header">
                    <div className="orb-instrument__title-group">
                      <span className="live-pulse-dot" aria-hidden="true" />
                      <span className="orb-instrument__title">Neural Orb Studio</span>
                    </div>
                    <div className="orb-header-actions">
                      <div
                        className={`eq-bars ${orbPaused ? 'eq-bars--paused' : ''}`}
                        aria-hidden="true"
                      >
                        <span />
                        <span />
                        <span />
                        <span />
                      </div>
                      <button
                        type="button"
                        className="chip-btn"
                        aria-pressed={orbPaused}
                        onClick={() => setOrbPaused((prev) => !prev)}
                      >
                        {orbPaused ? (
                          <Play size={14} strokeWidth={1.85} aria-hidden="true" />
                        ) : (
                          <Pause size={14} strokeWidth={1.85} aria-hidden="true" />
                        )}
                        <span>{orbPaused ? 'Resume' : 'Pause'}</span>
                      </button>
                    </div>
                  </div>

                  <div className="orb-canvas-wrap">
                    <NeuralOrbCanvas
                      orbState={orbState}
                      accentHex={currentOrbTheme.hex}
                      paused={orbPaused}
                    />
                    <div className="orb-readout" role="status" aria-live="polite">
                      <span>{currentOrbSpec.telemetry}</span>
                      <span className="orb-readout__theme" style={{ color: currentOrbTheme.hex }}>
                        {currentOrbTheme.label}
                      </span>
                    </div>
                  </div>

                  <div className="orb-controls">
                    <div className="segmented-row" role="group" aria-label="Orb activity states">
                      {ORB_STATES.map((spec) => (
                        <button
                          key={spec.id}
                          type="button"
                          className="chip-btn"
                          aria-pressed={orbState === spec.id}
                          onClick={() => {
                            setOrbState(spec.id);
                            trackEvent('orb_state_change', { state: spec.id });
                          }}
                        >
                          {spec.label}
                        </button>
                      ))}
                    </div>

                    <div className="theme-swatches" role="group" aria-label="HUD accent themes">
                      {NOVA_THEMES.map((theme) => (
                        <button
                          key={theme.id}
                          type="button"
                          className="swatch-btn"
                          title={theme.label}
                          aria-label={`Select ${theme.label} orb theme`}
                          aria-pressed={orbThemeId === theme.id}
                          onClick={() => {
                            setOrbThemeId(theme.id);
                            trackEvent('orb_theme_change', { theme: theme.id });
                          }}
                        >
                          <span
                            className="swatch-dot"
                            style={{ backgroundColor: theme.hex }}
                            aria-hidden="true"
                          />
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </section>

            {/* 2. Before & After Workflow Comparison */}
            <section id="workflow" className="section section--compact" aria-labelledby="workflow-heading">
              <div className="container split-studio js-reveal">
                <div className="split-studio__intro">
                  <AnimatedHeading
                    as="h2"
                    id="workflow-heading"
                    text="One voice turn replaces window hopping."
                    highlightWords={['voice', 'turn']}
                  />
                  <p className="lead" style={{ marginTop: 'var(--space-md)', color: 'var(--color-muted)' }}>
                    Compare switching apps by hand against routing voice, screen vision, and desktop automation directly through agent.py.
                  </p>
                </div>

                <div className="comparison-panel">
                  <div className="comparison-toggle" role="tablist" aria-label="Workflow comparison mode">
                    <button
                      type="button"
                      role="tab"
                      className="comparison-tab"
                      aria-selected={comparisonView === 'nova'}
                      onClick={() => handleComparisonChange('nova')}
                    >
                      With Nova
                    </button>
                    <button
                      type="button"
                      role="tab"
                      className="comparison-tab"
                      aria-selected={comparisonView === 'manual'}
                      onClick={() => handleComparisonChange('manual')}
                    >
                      Manual desktop
                    </button>
                  </div>

                  <ul ref={comparisonListRef} className="trace-list">
                    {comparisonSteps.map((step) => (
                      <li key={step.actor} className="trace-row">
                        <span
                          className={`trace-row__actor ${step.muted ? 'trace-row__actor--muted' : ''}`}
                        >
                          {step.actor}
                        </span>
                        <span className="trace-row__detail">{step.detail}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            </section>

            {/* 3. Live Operations & Telemetry Dashboard */}
            <TelemetryDashboard />

            {/* 4. Product Architecture Banner Showcase */}
            <section className="section section--compact" aria-labelledby="showcase-heading">
              <div className="container js-reveal">
                <div className="section-head">
                  <AnimatedHeading
                    as="h2"
                    id="showcase-heading"
                    text="Synchronized browser HUD and diagnostic console."
                    highlightWords={['browser', 'HUD']}
                    className="section-head__title"
                  />
                  <p className="section-head__lead lead">
                    Chrome or Edge app mode pairs with a live UTF-8 terminal console logging room state, voice turns, and tool execution.
                  </p>
                </div>

                <figure className="showcase-frame">
                  <div
                    className="showcase-media"
                    data-slot="product-banner"
                    data-kind="product"
                    data-alt="Nova Voice Assistant 16:9 architecture banner"
                  >
                    {!bannerLoaded && (
                      <div className="media-loading" data-keep="true" role="status">
                        <Loader2 size={18} strokeWidth={1.75} className="icon-spin" aria-hidden="true" />
                        <span>Loading architecture preview...</span>
                      </div>
                    )}
                    <picture data-keep="true">
                      <source srcSet={bannerWebpSrc} type="image/webp" />
                      <img
                        src={bannerPngSrc}
                        alt="Nova Voice Assistant Neural Orb, LiveKit Realtime Voice, Gemini Vision, and 201 PC automation tools"
                        width={1344}
                        height={756}
                        loading="lazy"
                        decoding="async"
                        onLoad={() => setBannerLoaded(true)}
                        onError={() => setBannerLoaded(true)}
                      />
                    </picture>
                  </div>
                  <figcaption className="showcase-caption">
                    <div className="showcase-caption__item js-bento-card">
                      <h3>LiveKit Realtime Voice</h3>
                      <p>Bidirectional WebRTC audio with per-device room isolation via device_id.</p>
                    </div>
                    <div className="showcase-caption__item js-bento-card">
                      <h3>Gemini 2.5 Flash Vision</h3>
                      <p>Primary audio and screen analysis with local Ollama fallback when offline.</p>
                    </div>
                    <div className="showcase-caption__item js-bento-card">
                      <h3>DPAPI Credential Vault</h3>
                      <p>Windows user-SID secret encryption paired with strict loopback bridge rules.</p>
                    </div>
                  </figcaption>
                </figure>
              </div>
            </section>

            {/* 5. All 201 Tools Category-Wise Explorer */}
            <ToolsCatalogSection />

            {/* 6. 6-Step Setup Wizard & 8 Voice Profiles */}
            <section className="section" aria-labelledby="onboarding-heading">
              <div className="container voice-grid js-reveal">
                <div>
                  <AnimatedHeading
                    as="h2"
                    id="onboarding-heading"
                    text="Six-step setup and voiceprint calibration."
                    highlightWords={['voiceprint', 'calibration.']}
                  />
                  <ol className="wizard-ol">
                    {WIZARD_STEPS.map((step) => (
                      <li key={step.title} className="wizard-step">
                        <div>
                          <h3>{step.title}</h3>
                          <p>{step.detail}</p>
                        </div>
                      </li>
                    ))}
                  </ol>
                </div>

                <div className="voice-panel">
                  <div className="voice-panel__head">
                    <span className="voice-panel__badge">
                      <Volume2 size={15} strokeWidth={1.85} aria-hidden="true" />
                      <span>Gemini Native Audio</span>
                    </span>
                    <div className="eq-bars" aria-hidden="true">
                      <span />
                      <span />
                      <span />
                      <span />
                    </div>
                  </div>
                  <h3>Eight calibrated voice profiles</h3>
                  <p style={{ color: 'var(--color-muted)' }}>
                    Switch voices and HUD themes live during onboarding or inside the Settings drawer while keeping English, Hindi, and Hinglish active.
                  </p>

                  <div className="voice-pills" role="group" aria-label="Gemini voice profiles">
                    {VOICE_PROFILES.map((profile) => (
                      <button
                        key={profile.name}
                        type="button"
                        className="chip-btn"
                        aria-pressed={activeVoiceName === profile.name}
                        onClick={() => handleVoiceChange(profile.name)}
                      >
                        {profile.name}
                      </button>
                    ))}
                  </div>

                  <div ref={voiceDetailRef} className="voice-detail">
                    <div className="voice-detail__top">
                      <div className="voice-detail__name">{currentVoice.name}</div>
                      <span className="voice-detail__tag">
                        <Sparkles size={13} strokeWidth={1.85} aria-hidden="true" />
                        <span>Active Profile</span>
                      </span>
                    </div>
                    <p>{currentVoice.character}</p>
                    <div className="moment-meta" style={{ marginTop: 'var(--space-xs)' }}>
                      {currentVoice.languages}
                    </div>
                    <div className="moment-meta">{currentVoice.engine}</div>
                  </div>
                </div>
              </div>
            </section>

            {/* 7. Security & Privacy Architecture */}
            <section id="security" className="section section--compact" aria-labelledby="security-heading">
              <div className="container js-reveal">
                <div className="section-head">
                  <AnimatedHeading
                    as="h2"
                    id="security-heading"
                    text="Local DPAPI vault and strict loopback isolation."
                    highlightWords={['DPAPI', 'vault']}
                    className="section-head__title"
                  />
                  <p className="section-head__lead lead">
                    Keys stay encrypted on your Windows account and the local HTTP/WebSocket bridge refuses non-loopback traffic.
                  </p>
                </div>

                <div className="spec-rows">
                  {SECURITY_LAYERS.map((layer, index) => {
                    const Icon = SECURITY_ICONS[index] ?? ShieldCheck;
                    return (
                      <div key={layer.title} className="spec-row js-bento-card">
                        <div className="spec-row__title">
                          <span className="spec-row__icon-wrap">
                            <Icon size={20} strokeWidth={1.8} className="spec-row__icon" aria-hidden="true" />
                          </span>
                          <span>{layer.title}</span>
                        </div>
                        <p className="spec-row__desc">{layer.description}</p>
                        <div className="spec-row__source">{layer.source}</div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </section>

            {/* 8. Download & Checksum Close Band */}
            <section id="install" className="section section--band" aria-labelledby="install-heading">
              <div className="container download-grid js-reveal">
                <div className="hero-copy">
                  <AnimatedHeading
                    as="h2"
                    id="install-heading"
                    text="Install Nova Voice Assistant v5.0.0 on Windows."
                    highlightWords={['v5.0.0', 'Windows.']}
                  />
                  <p className="lead" style={{ color: 'var(--color-ink-2)' }}>
                    Run the signed setup wizard, store your GOOGLE_API_KEY in the DPAPI vault, and launch hands-free automation immediately.
                  </p>

                  <dl className="req-list">
                    <div className="req-item">
                      <dt>Operating system</dt>
                      <dd>Windows 10 / 11 x64</dd>
                    </div>
                    <div className="req-item">
                      <dt>Installer package</dt>
                      <dd>NovaVoiceAssistant-Setup.exe</dd>
                    </div>
                    <div className="req-item">
                      <dt>Source runtime</dt>
                      <dd>Python 3.10+, Node.js 18+</dd>
                    </div>
                    <div className="req-item">
                      <dt>Optional local AI / OCR</dt>
                      <dd>Ollama and Tesseract-OCR</dd>
                    </div>
                  </dl>

                  <div className="hero-actions">
                    <a
                      href={DIRECT_INSTALLER_URL}
                      download={INSTALLER_FILENAME}
                      className="btn btn--primary btn--download-pro"
                      aria-busy={downloadBusy}
                      onClick={() => handleDownloadIntent('install-band')}
                    >
                      {downloadBusy ? (
                        <Loader2 size={18} strokeWidth={1.85} className="icon-spin" aria-hidden="true" />
                      ) : (
                        <Download size={18} strokeWidth={1.85} aria-hidden="true" />
                      )}
                      <span>
                        {downloadBusy ? 'Downloading v5.0.0...' : `Download ${INSTALLER_FILENAME}`}
                      </span>
                    </a>
                    <a
                      href={REPO_URL}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn--glass"
                    >
                      <ExternalLink size={18} strokeWidth={1.85} aria-hidden="true" />
                      <span>View source on GitHub</span>
                    </a>
                  </div>
                </div>

                <InstallerDownloadCard
                  externalTriggerCount={downloadTriggerCount}
                  onDownloadStart={(src) => trackEvent('cta_download_click', { source: src })}
                  onNavigate={navigate}
                />
              </div>
            </section>

            {/* 9. Direct Contact & Support Form */}
            <ContactSection onNavigate={navigate} />

            {/* 10. Legal, GDPR & Compliance Suite (01–15) */}
            <LegalHub
              activeDocId={activeLegalId}
              onSelectDoc={(id) => handleSelectLegalDoc(id, false)}
              consent={legalConsentPrefs}
              onSaveConsent={handleSaveLegalConsent}
              onClearSiteData={handleClearSiteData}
            />
          </>
        )}
      </main>

      <Footer
        onNavigate={navigate}
        onSectionLink={handleSectionLink}
        onOpenCookies={() => setCookieDialogOpen(true)}
        onSelectLegalDoc={handleSelectLegalDoc}
      />

      {showStickyMobileCta && (
        <div className="mobile-sticky-cta" role="region" aria-label="Sticky download action">
          <div className="mobile-sticky-cta__meta">
            <span className="mobile-sticky-cta__title">Nova v5.0.0</span>
            <span className="mobile-sticky-cta__sub">201 Tools · Win x64</span>
          </div>
          <a
            href={DIRECT_INSTALLER_URL}
            download={INSTALLER_FILENAME}
            className="btn btn--primary btn--quiet btn--download-pro"
            aria-busy={downloadBusy}
            onClick={() => handleDownloadIntent('sticky-mobile')}
          >
            {downloadBusy ? (
              <Loader2 size={16} strokeWidth={1.85} className="icon-spin" aria-hidden="true" />
            ) : (
              <Download size={16} strokeWidth={1.85} aria-hidden="true" />
            )}
            <span>{downloadBusy ? 'Starting...' : 'Download Setup'}</span>
          </a>
        </div>
      )}

      <CookieBanner
        open={cookieDialogOpen}
        consent={consent}
        onAccept={handleAcceptCookies}
        onEssentialOnly={handleEssentialCookiesOnly}
        onManage={() => {
          setCookieDialogOpen(false);
          handleSelectLegalDoc('cookie-consent', true);
        }}
        onNavigate={navigate}
      />
    </div>
  );
}

export default App;
