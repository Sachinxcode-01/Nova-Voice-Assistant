import type { AppRoute } from './routing';

export type CookieConsentState = 'accepted' | 'essential' | null;

export interface AnalyticsEvent {
  name: string;
  props?: Record<string, string | number | boolean>;
  timestamp: string;
}

const CONSENT_STORAGE_KEY = 'nova_cookie_consent';

declare global {
  interface Window {
    dataLayer?: unknown[];
    gtag?: (...args: unknown[]) => void;
    plausible?: (event: string, options?: { props?: Record<string, string | number | boolean> }) => void;
    __novaAnalyticsLog?: AnalyticsEvent[];
  }
}

let initialized = false;

export function getCookieConsent(): CookieConsentState {
  if (typeof window === 'undefined') return null;
  try {
    const raw = window.localStorage.getItem(CONSENT_STORAGE_KEY);
    if (raw === 'accepted' || raw === 'essential') return raw;
  } catch {
    // Storage unavailable in restricted browser contexts
  }
  return null;
}

export function setCookieConsent(state: Exclude<CookieConsentState, null>) {
  try {
    window.localStorage.setItem(CONSENT_STORAGE_KEY, state);
  } catch {
    // Ignore storage errors
  }
  if (state === 'accepted') {
    initAnalytics();
  }
}

function isTrackingAllowed(): boolean {
  if (typeof window === 'undefined') return false;
  if (window.navigator.doNotTrack === '1') return false;
  return getCookieConsent() === 'accepted';
}

export function initAnalytics() {
  if (initialized || !isTrackingAllowed()) return;
  initialized = true;

  if (!window.__novaAnalyticsLog) {
    window.__novaAnalyticsLog = [];
  }

  const gaId = import.meta.env.VITE_GA_MEASUREMENT_ID as string | undefined;
  if (gaId && !document.getElementById('nova-ga-script')) {
    window.dataLayer = window.dataLayer || [];
    window.gtag = (...args: unknown[]) => {
      window.dataLayer?.push(args);
    };
    window.gtag('js', new Date());
    window.gtag('config', gaId, { anonymize_ip: true });

    const script = document.createElement('script');
    script.id = 'nova-ga-script';
    script.async = true;
    script.src = `https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(gaId)}`;
    document.head.appendChild(script);
  }

  const plausibleDomain = import.meta.env.VITE_PLAUSIBLE_DOMAIN as string | undefined;
  if (plausibleDomain && !document.getElementById('nova-plausible-script')) {
    const script = document.createElement('script');
    script.id = 'nova-plausible-script';
    script.defer = true;
    script.setAttribute('data-domain', plausibleDomain);
    script.src = 'https://plausible.io/js/script.js';
    document.head.appendChild(script);
  }
}

export function trackEvent(
  name: string,
  props?: Record<string, string | number | boolean>
) {
  if (!isTrackingAllowed()) return;
  initAnalytics();

  const entry: AnalyticsEvent = {
    name,
    props,
    timestamp: new Date().toISOString(),
  };

  if (!window.__novaAnalyticsLog) {
    window.__novaAnalyticsLog = [];
  }
  window.__novaAnalyticsLog.push(entry);

  if (typeof window.gtag === 'function') {
    window.gtag('event', name, props);
  }
  if (typeof window.plausible === 'function') {
    window.plausible(name, props ? { props } : undefined);
  }
}

export function trackPageView(route: AppRoute) {
  trackEvent('page_view', { route });
}
