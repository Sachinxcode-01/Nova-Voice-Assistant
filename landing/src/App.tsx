import { useCallback, useEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { useGSAP } from '@gsap/react';
import {
  Check,
  Copy,
  Download,
  ExternalLink,
  FolderKey,
  Layers,
  Loader2,
  Menu,
  Mic,
  Pause,
  Play,
  ShieldCheck,
  Terminal,
  X,
} from 'lucide-react';
import { NeuralOrbCanvas } from './components/NeuralOrbCanvas';
import { ContactSection } from './components/ContactSection';
import { CookieBanner } from './components/CookieBanner';
import { LegalHub } from './components/LegalHub';
import {
  NotFoundPage,
  PrivacyPage,
  TermsPage,
  ThankYouPage,
} from './components/LegalAndSystemPages';
import { LEGAL_DOCUMENTS } from './data/legalData';
import {
  clearSiteStorage,
  DEFAULT_CONSENT_PREFS,
  readConsentPrefs,
  writeConsentPrefs,
  type ConsentPreferences,
} from './state/consentPrefs';
import {
  CONTACT_EMAIL,
  INSTALLER_SHA256,
  MANUAL_WORKFLOW_STEPS,
  NOVA_THEMES,
  NOVA_WORKFLOW_STEPS,
  ORB_STATES,
  PINNED_MOMENTS,
  RELEASE_URL,
  REPO_URL,
  SECURITY_LAYERS,
  TOOL_CATEGORIES,
  VOICE_PROFILES,
  WIZARD_STEPS,
  type OrbPreviewState,
} from './data/novaData';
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
  const toolPanelRef = useRef<HTMLDivElement | null>(null);
  const voiceDetailRef = useRef<HTMLDivElement | null>(null);

  const [route, setRoute] = useState<AppRoute>(() => resolveCurrentRoute());
  const [menuOpen, setMenuOpen] = useState(false);
  const [orbState, setOrbState] = useState<OrbPreviewState>('idle');
  const [orbThemeId, setOrbThemeId] = useState<string>('gold');
  const [orbPaused, setOrbPaused] = useState(false);
  const [comparisonView, setComparisonView] = useState<'nova' | 'manual'>('nova');
  const [activeMomentIdx, setActiveMomentIdx] = useState(0);
  const [activeToolId, setActiveToolId] = useState<string>(TOOL_CATEGORIES[0].id);
  const [activeVoiceName, setActiveVoiceName] = useState<string>(VOICE_PROFILES[0].name);
  const [copiedHash, setCopiedHash] = useState(false);
  const [bannerLoaded, setBannerLoaded] = useState(false);
  const [downloadBusy, setDownloadBusy] = useState(false);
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
  const currentOrbTheme = NOVA_THEMES.find((t) => t.id === orbThemeId) ?? NOVA_THEMES[0];
  const currentMoment = PINNED_MOMENTS[activeMomentIdx] ?? PINNED_MOMENTS[0];
  const currentToolCategory =
    TOOL_CATEGORIES.find((cat) => cat.id === activeToolId) ?? TOOL_CATEGORIES[0];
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
          y: 18,
          opacity: 0,
          duration: 0.65,
          stagger: 0.08,
          ease: 'power3.out',
          clearProps: 'transform,opacity',
        });

        const revealSections = gsap.utils.toArray<HTMLElement>('.js-reveal');
        revealSections.forEach((el) => {
          gsap.from(el, {
            y: 24,
            opacity: 0,
            duration: 0.6,
            ease: 'power3.out',
            clearProps: 'transform,opacity',
            scrollTrigger: {
              trigger: el,
              start: 'top 84%',
              once: true,
            },
          });
        });

        const momentNodes = gsap.utils.toArray<HTMLElement>('.js-moment');
        momentNodes.forEach((node, idx) => {
          ScrollTrigger.create({
            trigger: node,
            start: 'top 52%',
            end: 'bottom 48%',
            onEnter: () => setActiveMomentIdx(idx),
            onEnterBack: () => setActiveMomentIdx(idx),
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
      { opacity: 0.35, y: 8 },
      { opacity: 1, y: 0, duration: 0.28, ease: 'power2.out', clearProps: 'transform,opacity' }
    );
  };

  const handleComparisonChange = (view: 'nova' | 'manual') => {
    setComparisonView(view);
    animatePanelSwap(comparisonListRef.current);
    trackEvent('workflow_comparison_toggle', { view });
  };

  const handleToolCategoryChange = (id: string) => {
    setActiveToolId(id);
    animatePanelSwap(toolPanelRef.current);
    trackEvent('tool_category_select', { category: id });
  };

  const handleVoiceChange = (name: string) => {
    setActiveVoiceName(name);
    animatePanelSwap(voiceDetailRef.current);
    trackEvent('voice_profile_select', { profile: name });
  };

  const handleCopySha256 = async () => {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(INSTALLER_SHA256);
        setCopiedHash(true);
        trackEvent('sha256_copy');
        window.setTimeout(() => setCopiedHash(false), 2400);
      }
    } catch {
      setCopiedHash(false);
    }
  };

  const handleDownloadIntent = (source: string) => {
    setDownloadBusy(true);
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
    window.setTimeout(() => {
      setDownloadBusy(false);
      navigate('/thank-you');
    }, 350);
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

      <header className="site-header">
        <div className="container site-nav">
          <a
            href={buildRouteHref('/')}
            className="brand-link"
            aria-label="Nova Voice Assistant home"
            onClick={(e) => {
              e.preventDefault();
              navigate('/');
            }}
          >
            <span className="brand-mark" aria-hidden="true">
              <Mic size={16} strokeWidth={1.75} />
            </span>
            <span>Nova</span>
          </a>

          <nav aria-label="Primary navigation">
            <ul className={`nav-links ${menuOpen ? 'nav-links--open' : ''}`}>
              <li>
                <a href="#workflow" onClick={() => handleSectionLink('#workflow')}>
                  Workflow
                </a>
              </li>
              <li>
                <a href="#architecture" onClick={() => handleSectionLink('#architecture')}>
                  Architecture
                </a>
              </li>
              <li>
                <a href="#tools" onClick={() => handleSectionLink('#tools')}>
                  Tools
                </a>
              </li>
              <li>
                <a href="#security" onClick={() => handleSectionLink('#security')}>
                  Security
                </a>
              </li>
              <li>
                <a href="#install" onClick={() => handleSectionLink('#install')}>
                  Install
                </a>
              </li>
              <li>
                <a href="#contact" onClick={() => handleSectionLink('#contact')}>
                  Contact
                </a>
              </li>
              <li>
                <a href="#legal" onClick={() => handleSectionLink('#legal')}>
                  Legal
                </a>
              </li>
            </ul>
          </nav>

          <div className="nav-actions">
            <a
              href="#install"
              className="btn btn--quiet"
              onClick={() => handleSectionLink('#install')}
            >
              Download v5.0.0
            </a>
            <button
              type="button"
              className="nav-toggle"
              aria-label={menuOpen ? 'Close navigation menu' : 'Open navigation menu'}
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen((prev) => !prev)}
            >
              {menuOpen ? <X size={20} strokeWidth={1.75} /> : <Menu size={20} strokeWidth={1.75} />}
            </button>
          </div>
        </div>
      </header>

      <main id="top">
        {route === '/privacy' && <PrivacyPage onNavigate={navigate} />}
        {route === '/terms' && <TermsPage onNavigate={navigate} />}
        {route === '/thank-you' && <ThankYouPage onNavigate={navigate} />}
        {route === '404' && <NotFoundPage onNavigate={navigate} />}

        {route === '/' && (
          <>
            {/* Section 1: Settled Split Studio Hero (CTA above the fold) */}
            <section className="hero" aria-labelledby="hero-heading">
              <div className="container hero-grid">
                <div className="hero-copy">
                  <h1 id="hero-heading" className="js-hero-item">
                    Speak once. Control Windows.
                  </h1>
                  <p className="lead js-hero-item">
                    Real-time Gemini voice, screen vision, and 201 Windows desktop tools.
                  </p>
                  <div className="hero-actions js-hero-item">
                    <a
                      href={RELEASE_URL}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn--primary"
                      aria-busy={downloadBusy}
                      onClick={() => handleDownloadIntent('hero')}
                    >
                      {downloadBusy ? (
                        <Loader2 size={18} strokeWidth={1.75} className="icon-spin" aria-hidden="true" />
                      ) : (
                        <Download size={18} strokeWidth={1.75} aria-hidden="true" />
                      )}
                      <span>{downloadBusy ? 'Preparing setup...' : 'Download Windows Setup'}</span>
                    </a>
                    <a href="#tools" className="btn">
                      <span>Inspect 201 tools</span>
                    </a>
                  </div>
                  <div className="hero-meta js-hero-item">
                    <span className="hero-meta__item">
                      <span>Release</span>
                      <span className="mono-value">v5.0.0</span>
                    </span>
                    <span className="hero-meta__item">
                      <span>Platform</span>
                      <span className="mono-value">Windows 10 / 11 x64</span>
                    </span>
                    <span className="hero-meta__item">
                      <span>Built by</span>
                      <span className="mono-value">Sachin</span>
                    </span>
                  </div>
                </div>

                <div
                  className="orb-instrument js-hero-item"
                  data-slot="hero-orb"
                  data-kind="product"
                  data-alt="Interactive Nova Neural Orb HUD"
                >
                  <div className="orb-instrument__header">
                    <span className="orb-instrument__title">Neural Orb Instrument</span>
                    <button
                      type="button"
                      className="chip-btn"
                      aria-pressed={orbPaused}
                      onClick={() => setOrbPaused((prev) => !prev)}
                    >
                      {orbPaused ? (
                        <Play size={14} strokeWidth={1.75} aria-hidden="true" />
                      ) : (
                        <Pause size={14} strokeWidth={1.75} aria-hidden="true" />
                      )}
                      <span>{orbPaused ? 'Resume' : 'Pause'}</span>
                    </button>
                  </div>

                  <div className="orb-canvas-wrap">
                    <NeuralOrbCanvas
                      orbState={orbState}
                      accentHex={currentOrbTheme.hex}
                      paused={orbPaused}
                    />
                    <div className="orb-readout" role="status" aria-live="polite">
                      <span>{currentOrbSpec.telemetry}</span>
                      <span>{currentOrbTheme.label}</span>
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

            {/* Section 2: Before & After Workflow Comparison */}
            <section id="workflow" className="section section--compact" aria-labelledby="workflow-heading">
              <div className="container split-studio js-reveal">
                <div>
                  <h2 id="workflow-heading">One turn replaces window hopping.</h2>
                  <p className="lead" style={{ marginTop: 'var(--space-md)', color: 'var(--color-muted)' }}>
                    Compare switching apps by hand against routing voice, vision, and desktop control through agent.py.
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

            {/* Section 3: Product Banner Showcase (Compressed WebP + loading skeleton + alt text) */}
            <section className="section section--compact" aria-labelledby="showcase-heading">
              <div className="container js-reveal">
                <div className="section-head">
                  <h2 id="showcase-heading" className="section-head__title">
                    Synchronized browser HUD and live diagnostic terminal.
                  </h2>
                  <p className="section-head__lead lead">
                    Chrome or Edge app mode pairs with a live UTF-8 terminal console showing room state, latency, and tool executions.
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
                        alt="Nova Voice Assistant Neural Orb, LiveKit Realtime Voice, Gemini Vision, and 200+ PC automation tools"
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

            {/* Section 4: Pinned Architecture Stack */}
            <section id="architecture" className="section" aria-labelledby="arch-heading">
              <div className="container js-reveal">
                <div className="section-head">
                  <h2 id="arch-heading" className="section-head__title">
                    Built for live Windows desktop execution.
                  </h2>
                  <p className="section-head__lead lead">
                    Select any runtime layer or scroll through the sequence to inspect the underlying Nova modules.
                  </p>
                </div>

                <div className="pinned-layout">
                  <aside className="pinned-sticky" aria-label="Active runtime architecture detail">
                    <div className="pinned-screen-header">
                      <span className="pinned-screen-title">{currentMoment.title}</span>
                    </div>
                    <div className="pinned-screen-code">{currentMoment.source}</div>
                    <div className="pinned-telemetry">
                      <div className="telemetry-cell">
                        <span className="telemetry-cell__label">Primary path</span>
                        <span className="telemetry-cell__value">{currentMoment.pipeline}</span>
                      </div>
                      <div className="telemetry-cell">
                        <span className="telemetry-cell__label">Safety fallback</span>
                        <span className="telemetry-cell__value">{currentMoment.fallback}</span>
                      </div>
                      <div className="telemetry-cell">
                        <span className="telemetry-cell__label">Runtime surface</span>
                        <span className="telemetry-cell__value">{currentMoment.latencyLabel}</span>
                      </div>
                      <div className="telemetry-cell">
                        <span className="telemetry-cell__label">Operator control</span>
                        <span className="telemetry-cell__value">{currentMoment.controlLabel}</span>
                      </div>
                    </div>
                  </aside>

                  <div className="moment-list">
                    {PINNED_MOMENTS.map((moment, idx) => (
                      <article
                        key={moment.id}
                        className={`moment-item js-moment ${
                          activeMomentIdx === idx ? 'moment-item--active' : ''
                        }`}
                        onClick={() => setActiveMomentIdx(idx)}
                      >
                        <h3>{moment.title}</h3>
                        <p>{moment.summary}</p>
                        <div className="moment-meta">{moment.source}</div>
                      </article>
                    ))}
                  </div>
                </div>
              </div>
            </section>

            {/* Section 5: 201 Tools Interactive Switcher */}
            <section id="tools" className="section section--compact" aria-labelledby="tools-heading">
              <div className="container js-reveal">
                <div className="section-head">
                  <h2 id="tools-heading" className="section-head__title">
                    201 automation tools across four desktop suites.
                  </h2>
                  <p className="section-head__lead lead">
                    Every command dispatches directly into modular Python handlers inside the Tools directory.
                  </p>
                </div>

                <div className="tool-switcher">
                  <div className="tool-tabs" role="tablist" aria-label="Nova tool suites">
                    {TOOL_CATEGORIES.map((category) => (
                      <button
                        key={category.id}
                        type="button"
                        role="tab"
                        className="chip-btn"
                        aria-selected={activeToolId === category.id}
                        onClick={() => handleToolCategoryChange(category.id)}
                      >
                        {category.label}
                      </button>
                    ))}
                  </div>

                  <div ref={toolPanelRef} className="tool-body" role="tabpanel">
                    <div className="tool-modules">
                      {currentToolCategory.modules.map((mod) => (
                        <div key={mod.file} className="tool-module-row">
                          <span className="tool-module-file">{mod.file}</span>
                          <span className="tool-module-desc">{mod.purpose}</span>
                        </div>
                      ))}
                    </div>

                    <div className="terminal-well" aria-label="Simulated terminal dispatch log">
                      <div className="terminal-line">
                        <span className="terminal-line__tag">You</span>
                        <span>{currentToolCategory.command}</span>
                      </div>
                      <div className="terminal-line">
                        <span className="terminal-line__tag terminal-line__tag--live">Tool</span>
                        <span>{currentToolCategory.toolCall}</span>
                      </div>
                      <div className="terminal-line">
                        <span className="terminal-line__tag">Nova</span>
                        <span>{currentToolCategory.response}</span>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </section>

            {/* Section 6: 6-Step Setup Wizard & 8 Voice Profiles */}
            <section className="section" aria-labelledby="onboarding-heading">
              <div className="container voice-grid js-reveal">
                <div>
                  <h2 id="onboarding-heading" style={{ marginBottom: 'var(--space-lg)' }}>
                    Six-step setup and voiceprint calibration.
                  </h2>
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
                  <h3>Eight Gemini Native Audio voice profiles</h3>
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
                    <div className="voice-detail__name">{currentVoice.name}</div>
                    <p>{currentVoice.character}</p>
                    <div className="moment-meta" style={{ marginTop: 'var(--space-xs)' }}>
                      {currentVoice.languages}
                    </div>
                    <div className="moment-meta">{currentVoice.engine}</div>
                  </div>
                </div>
              </div>
            </section>

            {/* Section 7: Security & Privacy Architecture */}
            <section id="security" className="section section--compact" aria-labelledby="security-heading">
              <div className="container js-reveal">
                <div className="section-head">
                  <h2 id="security-heading" className="section-head__title">
                    Local DPAPI vault and strict loopback isolation.
                  </h2>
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
                          <Icon size={20} strokeWidth={1.75} className="spec-row__icon" aria-hidden="true" />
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

            {/* Section 8: Download & Checksum Close Band */}
            <section id="install" className="section section--band" aria-labelledby="install-heading">
              <div className="container download-grid js-reveal">
                <div className="hero-copy">
                  <h2 id="install-heading">Install Nova Voice Assistant v5.0.0 on Windows.</h2>
                  <p className="lead" style={{ color: 'var(--color-ink-2)' }}>
                    Run the signed setup wizard, enter your own GOOGLE_API_KEY into the DPAPI vault, and start speaking immediately.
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
                      href={RELEASE_URL}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn--primary"
                      aria-busy={downloadBusy}
                      onClick={() => handleDownloadIntent('install-band')}
                    >
                      {downloadBusy ? (
                        <Loader2 size={18} strokeWidth={1.75} className="icon-spin" aria-hidden="true" />
                      ) : (
                        <Download size={18} strokeWidth={1.75} aria-hidden="true" />
                      )}
                      <span>{downloadBusy ? 'Preparing v5.0.0...' : 'Download v5.0.0'}</span>
                    </a>
                    <a
                      href={REPO_URL}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn"
                    >
                      <ExternalLink size={18} strokeWidth={1.75} aria-hidden="true" />
                      <span>View source on GitHub</span>
                    </a>
                  </div>
                </div>

                <div className="checksum-box">
                  <h3>SHA-256 verification</h3>
                  <p style={{ fontSize: 'var(--text-sm)', color: 'var(--color-muted)' }}>
                    Verify NovaVoiceAssistant-Setup.exe (v5.0.0) before running the Windows installer.
                  </p>
                  <code className="checksum-hash">{INSTALLER_SHA256}</code>
                  <button type="button" className="btn btn--quiet" onClick={handleCopySha256}>
                    {copiedHash ? (
                      <Check size={16} strokeWidth={1.75} aria-hidden="true" />
                    ) : (
                      <Copy size={16} strokeWidth={1.75} aria-hidden="true" />
                    )}
                    <span>{copiedHash ? 'Copied' : 'Copy SHA-256'}</span>
                  </button>
                </div>
              </div>
            </section>

            {/* Section 9: Direct Contact & Support Form */}
            <ContactSection onNavigate={navigate} />

            {/* Section 10: Legal, GDPR & Compliance Suite (01–15) */}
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

      <footer className="site-footer">
        <div className="container">
          <div className="footer-statement">
            Built by Sachin for Windows desktop control.
          </div>

          <nav className="footer-legal-nav" aria-label="Legal and compliance directory">
            <div className="footer-legal-head">
              <span>Legal &amp; Compliance Suite (01–15)</span>
              <button
                type="button"
                className="footer-cookie-trigger"
                onClick={() => setCookieDialogOpen(true)}
              >
                Cookie preferences
              </button>
            </div>
            <ul className="footer-legal-grid">
              {LEGAL_DOCUMENTS.map((doc) => (
                <li key={doc.id}>
                  <a
                    href={`#legal-${doc.id}`}
                    onClick={(e) => {
                      e.preventDefault();
                      handleSelectLegalDoc(doc.id, true);
                    }}
                  >
                    <span className="footer-legal-num">{doc.number}</span>
                    <span>{doc.title}</span>
                  </a>
                </li>
              ))}
            </ul>
          </nav>
          <div className="footer-bar">
            <span>
              Nova Voice Assistant v5.0.0 ·{' '}
              <a href={`mailto:${CONTACT_EMAIL}`} className="footer-email">
                {CONTACT_EMAIL}
              </a>
            </span>
            <ul className="footer-links">
              <li>
                <a href="#workflow" onClick={() => handleSectionLink('#workflow')}>
                  Workflow
                </a>
              </li>
              <li>
                <a href="#tools" onClick={() => handleSectionLink('#tools')}>
                  Tools
                </a>
              </li>
              <li>
                <a
                  href={buildRouteHref('/privacy')}
                  onClick={(e) => {
                    e.preventDefault();
                    navigate('/privacy');
                  }}
                >
                  Privacy Policy
                </a>
              </li>
              <li>
                <a
                  href={buildRouteHref('/terms')}
                  onClick={(e) => {
                    e.preventDefault();
                    navigate('/terms');
                  }}
                >
                  Terms &amp; Conditions
                </a>
              </li>
              <li>
                <button
                  type="button"
                  className="footer-link-btn"
                  onClick={() => setCookieDialogOpen(true)}
                >
                  Cookie settings
                </button>
              </li>
              <li>
                <a href={REPO_URL} target="_blank" rel="noopener noreferrer">
                  GitHub
                </a>
              </li>
            </ul>
          </div>
        </div>
      </footer>

      {showStickyMobileCta && (
        <div className="mobile-sticky-cta" role="region" aria-label="Sticky download action">
          <div className="mobile-sticky-cta__meta">
            <span className="mobile-sticky-cta__title">Nova v5.0.0</span>
            <span className="mobile-sticky-cta__sub">Windows 10 / 11 x64</span>
          </div>
          <a
            href={RELEASE_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="btn btn--primary btn--quiet"
            aria-busy={downloadBusy}
            onClick={() => handleDownloadIntent('sticky-mobile')}
          >
            {downloadBusy ? (
              <Loader2 size={16} strokeWidth={1.75} className="icon-spin" aria-hidden="true" />
            ) : (
              <Download size={16} strokeWidth={1.75} aria-hidden="true" />
            )}
            <span>{downloadBusy ? 'Preparing...' : 'Download Setup'}</span>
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
