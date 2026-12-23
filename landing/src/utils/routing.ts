export type AppRoute = '/' | '/privacy' | '/terms' | '/thank-you' | '404';

export interface PageMetaSpec {
  title: string;
  description: string;
  robots: string;
}

const SITE_CANONICAL_BASE = 'https://sachinxcode-01.github.io/Nova-Voice-Assistant';

function detectBasePrefix(): string {
  if (typeof window === 'undefined') return '';
  if (window.location.pathname.startsWith('/Nova-Voice-Assistant')) {
    return '/Nova-Voice-Assistant';
  }
  return '';
}

const BASE_PREFIX = detectBasePrefix();
const INITIAL_ASSET_BASE =
  typeof window !== 'undefined' && window.location.protocol === 'file:'
    ? new URL('.', window.location.href).href
    : `${BASE_PREFIX}/`;

export function assetUrl(filename: string): string {
  const clean = filename.replace(/^\.?\//, '');
  return `${INITIAL_ASSET_BASE}${clean}`;
}

export function resolveRoute(pathname: string): AppRoute {
  let clean = pathname;
  if (BASE_PREFIX && clean.startsWith(BASE_PREFIX)) {
    clean = clean.slice(BASE_PREFIX.length);
  }
  clean = clean.replace(/\/+$/, '') || '/';
  if (clean === '/index.html') return '/';
  if (clean === '/' || clean === '/privacy' || clean === '/terms' || clean === '/thank-you') {
    return clean;
  }
  return '404';
}

export function buildRouteHref(route: Exclude<AppRoute, '404'>): string {
  if (typeof window !== 'undefined' && window.location.protocol === 'file:') {
    return `#${route}`;
  }
  return `${BASE_PREFIX}${route === '/' ? '/' : route}`;
}

export function resolveCurrentRoute(): AppRoute {
  if (typeof window === 'undefined') return '/';
  if (window.location.protocol === 'file:' && window.location.hash.startsWith('#/')) {
    return resolveRoute(window.location.hash.slice(1));
  }
  return resolveRoute(window.location.pathname);
}

export const PAGE_META: Record<AppRoute, PageMetaSpec> = {
  '/': {
    title: 'Nova Voice Assistant: Real-Time Windows Voice, Vision & Desktop Automation',
    description:
      'Real-time Gemini 3.1 Live voice, emotion engine, hybrid vision, local RAG, continuity bridge, and 375 Windows desktop tools secured by a local DPAPI vault.',
    robots: 'index, follow',
  },
  '/privacy': {
    title: 'Privacy Policy — Nova Voice Assistant',
    description:
      'How Nova Voice Assistant protects credentials with Windows DPAPI encryption, user-only NTFS ACLs, loopback isolation, and optional website analytics.',
    robots: 'index, follow',
  },
  '/terms': {
    title: 'Terms & Conditions — Nova Voice Assistant',
    description:
      'MIT license terms, acceptable desktop automation usage, API key responsibility, and warranty notice for Nova Voice Assistant v2.1.',
    robots: 'index, follow',
  },
  '/thank-you': {
    title: 'Thank You — Nova Voice Assistant',
    description:
      'Confirmation and next steps for your Nova Voice Assistant inquiry or Windows v2.1 setup installer download.',
    robots: 'noindex, follow',
  },
  '404': {
    title: '404 — Page Not Found | Nova Voice Assistant',
    description:
      'The requested Nova Voice Assistant page could not be found. Return home to download v2.1 or inspect the 375 Windows automation tools.',
    robots: 'noindex, follow',
  },
};

function upsertMeta(attrName: 'name' | 'property', key: string, content: string) {
  let el = document.head.querySelector<HTMLMetaElement>(`meta[${attrName}="${key}"]`);
  if (!el) {
    el = document.createElement('meta');
    el.setAttribute(attrName, key);
    document.head.appendChild(el);
  }
  el.setAttribute('content', content);
}

export function applyPageMeta(route: AppRoute) {
  const meta = PAGE_META[route];
  document.title = meta.title;
  upsertMeta('name', 'description', meta.description);
  upsertMeta('name', 'robots', meta.robots);
  upsertMeta('property', 'og:title', meta.title);
  upsertMeta('property', 'og:description', meta.description);
  upsertMeta('name', 'twitter:title', meta.title);
  upsertMeta('name', 'twitter:description', meta.description);

  const canonicalPath = route === '404' ? '/' : route;
  const fullUrl = `${SITE_CANONICAL_BASE}${canonicalPath === '/' ? '/' : canonicalPath}`;
  upsertMeta('property', 'og:url', fullUrl);

  const canonicalLink = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
  if (canonicalLink) {
    canonicalLink.href = fullUrl;
  }
}
