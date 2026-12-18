import { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { useGSAP } from '@gsap/react';
import {
  Download,
  FolderKey,
  Layers,
  Loader2,
  ShieldCheck,
  Sparkles,
  Terminal,
  Volume2,
} from 'lucide-react';
import { AnimatedHeading } from './components/AnimatedHeading';
import { ContactSection } from './components/ContactSection';
import { CookieBanner } from './components/CookieBanner';
import { DotMatrixHandsCanvas } from './components/DotMatrixHandsCanvas';
import { Footer } from './components/Footer';
import { GitHubStarButton } from './components/GitHubStarButton';
import { InstallerDownloadCard } from './components/InstallerDownloadCard';
import { MobileRoadmapSection } from './components/MobileRoadmapSection';
import {
  NotFoundPage,
  PrivacyPage,
  TermsPage,
  ThankYouPage,
} from './components/LegalAndSystemPages';
import { Navbar } from './components/Navbar';
import { SetupAndUsageSection } from './components/SetupAndUsageSection';
import { TelemetryDashboard } from './components/TelemetryDashboard';
import { LEGAL_DOCUMENTS } from './data/legalData';
import type { AssistantToolItem } from './data/tools201Data';

const ToolsCatalogSection = lazy(() =>
  import('./components/ToolsCatalogSection').then((m) => ({ default: m.ToolsCatalogSection }))
);
const LegalHub = lazy(() =>
  import('./components/LegalHub').then((m) => ({ default: m.LegalHub }))
);
const CommandPaletteModal = lazy(() =>
  import('./components/CommandPaletteModal').then((m) => ({ default: m.CommandPaletteModal }))
);

import {
  DIRECT_INSTALLER_URL,
  INSTALLER_FILENAME,
  INSTALLER_SIZE_LABEL,
  MANUAL_WORKFLOW_STEPS,
  NOVA_WORKFLOW_STEPS,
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
  const simTimersRef = useRef<number[]>([]);

  const [route, setRoute] = useState<AppRoute>(() => resolveCurrentRoute());
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [focusedTool, setFocusedTool] = useState<AssistantToolItem | null>(null);
  const [simulatedLabel, setSimulatedLabel] = useState<string>('');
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
  const [cookieDialogOpen, setCookieDialogOpen] = useState<boolean>(false);

  useEffect(() => {
    if (consent !== null || route !== '/') return undefined;
    const onScrollShowConsent = () => {
      if (window.scrollY > 240) {
        setCookieDialogOpen(true);
        window.removeEventListener('scroll', onScrollShowConsent);
      }
    };
    window.addEventListener('scroll', onScrollShowConsent, { passive: true });
    return () => window.removeEventListener('scroll', onScrollShowConsent);
  }, [consent, route]);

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
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      simTimersRef.current.forEach((id) => window.clearTimeout(id));
    };
  }, []);

  const navigate = useCallback((targetRoute: AppRoute, hash?: string) => {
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
  }, []);

  const handleSimulateTool = useCallback((tool: AssistantToolItem) => {
    simTimersRef.current.forEach((id) => window.clearTimeout(id));
    simTimersRef.current = [];
    setOrbPaused(false);
    setSimulatedLabel(`${tool.name}()`);
    document.getElementById('telemetry')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    setOrbState('listen');
    const t1 = window.setTimeout(() => setOrbState('hard'), 650);
    const t2 = window.setTimeout(() => setOrbState('tool'), 1350);
    const t3 = window.setTimeout(() => setOrbState('speak'), 2250);
    const t4 = window.setTimeout(() => setSimulatedLabel(''), 4200);
    simTimersRef.current = [t1, t2, t3, t4];
  }, []);

  const handleSelectToolFromPalette = useCallback(
    (tool: AssistantToolItem) => {
      setFocusedTool(tool);
      if (route !== '/') {
        navigate('/', '#tools');
      } else {
        document.getElementById('tools')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    },
    [navigate, route]
  );

  const handleSectionLink = (hash: string) => {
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

        const heroBadges = gsap.utils.toArray<HTMLElement>('.logos span');
        if (heroBadges.length > 0) {
          gsap.from(heroBadges, {
            y: 12,
            opacity: 0,
            duration: 0.5,
            stagger: 0.055,
            delay: 0.15,
            ease: 'power3.out',
            clearProps: 'transform,opacity',
          });
        }

        const revealSections = gsap.utils.toArray<HTMLElement>('.js-reveal');
        revealSections.forEach((el) => {
          gsap.from(el, {
            y: 22,
            opacity: 0,
            duration: 0.6,
            ease: 'power3.out',
            clearProps: 'transform,opacity',
            scrollTrigger: {
              trigger: el,
              start: 'top 86%',
              once: true,
            },
          });
        });

        const staggerGroups = [
          { parent: '.studio-split', items: '> *', stagger: 0.1, y: 20 },
          { parent: '.showcase-caption', items: '.showcase-caption__item', stagger: 0.08, y: 18 },
          { parent: '.wizard-ol', items: '.wizard-step', stagger: 0.06, y: 14 },
          { parent: '.spec-rows', items: '.spec-row', stagger: 0.08, y: 18 },
          { parent: '.req-list', items: '.req-item', stagger: 0.06, y: 14 },
          { parent: '.mobile-pillar-list', items: '.mobile-pillar-row', stagger: 0.07, y: 14 },
          { parent: '.process-cards-grid', items: '.process-card', stagger: 0.07, y: 16 },
          { parent: '.usage-controls-grid', items: '.usage-card', stagger: 0.06, y: 14 },
        ];

        staggerGroups.forEach(({ parent, items, stagger, y }) => {
          const container = document.querySelector<HTMLElement>(parent);
          if (!container) return;
          const targets =
            items === '> *'
              ? Array.from(container.children)
              : Array.from(container.querySelectorAll<HTMLElement>(items));
          if (targets.length === 0) return;

          gsap.from(targets, {
            y,
            opacity: 0,
            duration: 0.52,
            stagger,
            ease: 'power3.out',
            clearProps: 'transform,opacity',
            scrollTrigger: {
              trigger: container,
              start: 'top 84%',
              once: true,
            },
          });
        });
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
      { opacity: 0.4, y: 8 },
      { opacity: 1, y: 0, duration: 0.25, ease: 'power2.out', clearProps: 'transform,opacity' }
    );
    const rows = el.querySelectorAll('.trace-row');
    if (rows.length > 0) {
      gsap.fromTo(
        rows,
        { opacity: 0, x: -6 },
        {
          opacity: 1,
          x: 0,
          duration: 0.28,
          stagger: 0.04,
          ease: 'power2.out',
          clearProps: 'transform,opacity',
        }
      );
    }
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
      <a href="#top" className="skip-link">
        Skip to main content
      </a>
      {route === '/' && <div ref={progressRef} className="scroll-progress" aria-hidden="true" />}

      {route !== '/' && (
        <header className="subpage-header">
          <Navbar
            route={route}
            onNavigate={navigate}
            onSectionClick={handleSectionLink}
          />
        </header>
      )}

      <main id="top">
        {route === '/privacy' && <PrivacyPage onNavigate={navigate} />}
        {route === '/terms' && <TermsPage onNavigate={navigate} />}
        {route === '/thank-you' && <ThankYouPage onNavigate={navigate} />}
        {route === '404' && <NotFoundPage onNavigate={navigate} />}

        {route === '/' && (
          <>
            {/* 1. Kindred Dot-Matrix Hands Hero (exact layout, palette, typography & rainbow-underglow CTA with Nova content) */}
            <section className="hero" aria-labelledby="hero-heading">
              <DotMatrixHandsCanvas />

              <Navbar
                route={route}
                onNavigate={navigate}
                onSectionClick={handleSectionLink}
              />

              <div className="copy">
                <h1 id="hero-heading">
                  <span className="g">Reconnecting</span>
                  Voice &amp; Windows.
                </h1>
                <p>
                  Real-time Gemini voice, screen vision, and 201 desktop tools built to feel effortless.
                </p>
                <div className="cta">
                  <a
                    href={DIRECT_INSTALLER_URL}
                    download={INSTALLER_FILENAME}
                    aria-busy={downloadBusy}
                    onClick={() => handleDownloadIntent('hero')}
                  >
                    {downloadBusy ? 'Starting Setup...' : 'Download Nova v5.0.0'}
                  </a>
                </div>
              </div>

              <div className="logos" aria-label="Nova core runtime stack">
                <span>
                  <svg viewBox="0 0 20 20" aria-hidden="true">
                    <path d="M3 15c0-7 5-12 14-12-1 9-6 14-13 13l-1 2-2-1z" />
                  </svg>
                  Gemini Live
                </span>
                <span>
                  <svg viewBox="0 0 20 20" aria-hidden="true">
                    <path d="M10 1l8 4.5v9L10 19l-8-4.5v-9zM10 6l-4 2.3v4.4L10 15l4-2.3V8.3z" />
                  </svg>
                  LiveKit WebRTC
                </span>
                <span>
                  <svg viewBox="0 0 20 20" aria-hidden="true">
                    <path d="M1 5q4.5-3 9 0t9 0v3q-4.5 3-9 0t-9 0zm0 7q4.5-3 9 0t9 0v3q-4.5 3-9 0t-9 0z" />
                  </svg>
                  201 Tools
                </span>
                <span>
                  <svg viewBox="0 0 20 20" aria-hidden="true">
                    <path d="M10 1a9 9 0 110 18 9 9 0 010-18zm0 3a6 6 0 100 12 6 6 0 000-12zm0 3a3 3 0 110 6 3 3 0 010-6z" />
                  </svg>
                  Screen Vision
                </span>
                <span>
                  <svg viewBox="0 0 20 20" aria-hidden="true">
                    <path d="M1 17L7 6l3 5 3-7 6 13z" />
                  </svg>
                  DPAPI Vault
                </span>
                <span>
                  <svg viewBox="0 0 20 20" aria-hidden="true">
                    <path d="M10 1l9 4-9 4-9-4zm-9 8l9 4 9-4v3l-9 4-9-4zm0 5l9 4 9-4v2l-9 4-9-4z" />
                  </svg>
                  Ollama Local
                </span>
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
                  />
                  <p className="lead" style={{ marginTop: 'var(--space-md)', color: 'var(--color-muted)' }}>
                    Compare switching apps manually against routing voice, screen vision, and desktop control through agent.py.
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

            {/* 3. Live Neural Orb Studio & Architecture */}
            <TelemetryDashboard
              orbState={orbState}
              orbThemeId={orbThemeId}
              orbPaused={orbPaused}
              simulatedLabel={simulatedLabel}
              onChangeOrbState={setOrbState}
              onChangeOrbTheme={setOrbThemeId}
              onToggleOrbPaused={() => setOrbPaused((p) => !p)}
            />

            {/* 4. Product Architecture Banner Showcase */}
            <section className="section section--compact" aria-labelledby="showcase-heading">
              <div className="container js-reveal">
                <div className="section-head">
                  <AnimatedHeading
                    as="h2"
                    id="showcase-heading"
                    text="Synchronized browser HUD and diagnostic console."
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
                    <div className="showcase-caption__item">
                      <h3>LiveKit Realtime Voice</h3>
                      <p>Bidirectional WebRTC audio with per-device room isolation via device_id.</p>
                    </div>
                    <div className="showcase-caption__item">
                      <h3>Gemini 2.5 Flash Vision</h3>
                      <p>Primary audio and screen analysis with local Ollama fallback when offline.</p>
                    </div>
                    <div className="showcase-caption__item">
                      <h3>DPAPI Credential Vault</h3>
                      <p>Windows user-SID secret encryption paired with strict loopback bridge rules.</p>
                    </div>
                  </figcaption>
                </figure>
              </div>
            </section>

            {/* 5. All 201 Tools Category-Wise Explorer */}
            <Suspense
              fallback={
                <section id="tools" className="section section--compact">
                  <div className="container">
                    <p className="lead">Loading 201 assistant tools...</p>
                  </div>
                </section>
              }
            >
              <ToolsCatalogSection
                focusedTool={focusedTool}
                onSimulateTool={handleSimulateTool}
              />
            </Suspense>

            {/* 6. 6-Step Setup Wizard & 8 Voice Profiles */}
            <section className="section" aria-labelledby="onboarding-heading">
              <div className="container voice-grid js-reveal">
                <div>
                  <AnimatedHeading
                    as="h2"
                    id="onboarding-heading"
                    text="Six-step setup and voiceprint calibration."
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

            {/* 6.5. How to Set Up, Process & Use Nova */}
            <SetupAndUsageSection
              onDownloadStart={(src) => handleDownloadIntent(src)}
            />

            {/* 7. Security & Privacy Architecture */}
            <section id="security" className="section section--compact" aria-labelledby="security-heading">
              <div className="container js-reveal">
                <div className="section-head">
                  <AnimatedHeading
                    as="h2"
                    id="security-heading"
                    text="Local DPAPI vault and strict loopback isolation."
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
                      <div key={layer.title} className="spec-row">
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
                    <span className="cta">
                      <a
                        href={DIRECT_INSTALLER_URL}
                        download={INSTALLER_FILENAME}
                        aria-busy={downloadBusy}
                        onClick={() => handleDownloadIntent('install-band')}
                      >
                        {downloadBusy ? 'Downloading v5.0.0...' : `Download ${INSTALLER_FILENAME}`}
                      </a>
                    </span>
                    <GitHubStarButton source="install-band" />
                  </div>
                </div>

                <InstallerDownloadCard
                  externalTriggerCount={downloadTriggerCount}
                  onDownloadStart={(src) => trackEvent('cta_download_click', { source: src })}
                  onNavigate={navigate}
                />
              </div>
            </section>

            {/* 8b. Nova for Mobile (Coming Soon — Scope & Timeline TBD) */}
            <MobileRoadmapSection />

            {/* 9. Direct Contact & Support Form */}
            <ContactSection onNavigate={navigate} />

            {/* 10. Legal, GDPR & Compliance Suite (01–15) */}
            <Suspense
              fallback={
                <section id="legal" className="section section--compact">
                  <div className="container">
                    <p className="lead">Loading legal documentation...</p>
                  </div>
                </section>
              }
            >
              <LegalHub
                activeDocId={activeLegalId}
                onSelectDoc={(id) => handleSelectLegalDoc(id, false)}
                consent={legalConsentPrefs}
                onSaveConsent={handleSaveLegalConsent}
                onClearSiteData={handleClearSiteData}
              />
            </Suspense>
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
            <span className="mobile-sticky-cta__sub">{INSTALLER_SIZE_LABEL} · Win x64</span>
          </div>
          <a
            href={DIRECT_INSTALLER_URL}
            download={INSTALLER_FILENAME}
            className="btn btn--primary btn--quiet"
            aria-busy={downloadBusy}
            onClick={() => handleDownloadIntent('sticky-mobile')}
          >
            {downloadBusy ? (
              <Loader2 size={15} strokeWidth={1.85} className="icon-spin" aria-hidden="true" />
            ) : (
              <Download size={15} strokeWidth={1.85} aria-hidden="true" />
            )}
            <span>{downloadBusy ? 'Starting...' : 'Download'}</span>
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

      <Suspense fallback={null}>
        <CommandPaletteModal
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          onSelectTool={handleSelectToolFromPalette}
          onSelectSection={(hash) => {
            if (route !== '/') navigate('/', hash);
            else document.querySelector(hash)?.scrollIntoView({ behavior: 'smooth' });
          }}
        />
      </Suspense>
    </div>
  );
}

export default App;
