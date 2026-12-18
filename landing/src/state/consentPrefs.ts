import { getCookieConsent, setCookieConsent, type CookieConsentState } from '../utils/analytics';

export interface ConsentPreferences {
  essential: true;
  diagnostics: boolean;
  marketing: boolean;
  updatedAt: string | null;
}

export const CONSENT_STORAGE_KEY = 'nova_consent_prefs_v1';

export const DEFAULT_CONSENT_PREFS: ConsentPreferences = {
  essential: true,
  diagnostics: false,
  marketing: false,
  updatedAt: null,
};

export function readConsentPrefs(): ConsentPreferences {
  const cookieState = getCookieConsent();
  try {
    const raw = window.localStorage.getItem(CONSENT_STORAGE_KEY);
    if (!raw) {
      return {
        essential: true,
        diagnostics: cookieState === 'accepted',
        marketing: false,
        updatedAt: cookieState ? new Date().toISOString() : null,
      };
    }
    const parsed = JSON.parse(raw) as Partial<ConsentPreferences>;
    return {
      essential: true,
      diagnostics:
        cookieState !== null ? cookieState === 'accepted' : Boolean(parsed.diagnostics),
      marketing: Boolean(parsed.marketing),
      updatedAt: typeof parsed.updatedAt === 'string' ? parsed.updatedAt : null,
    };
  } catch {
    return {
      ...DEFAULT_CONSENT_PREFS,
      diagnostics: cookieState === 'accepted',
    };
  }
}

export function writeConsentPrefs(
  prefs: Pick<ConsentPreferences, 'diagnostics' | 'marketing'>
): { prefs: ConsentPreferences; cookieState: Exclude<CookieConsentState, null> } {
  const cookieState: Exclude<CookieConsentState, null> = prefs.diagnostics
    ? 'accepted'
    : 'essential';
  setCookieConsent(cookieState);

  const next: ConsentPreferences = {
    essential: true,
    diagnostics: prefs.diagnostics,
    marketing: prefs.marketing,
    updatedAt: new Date().toISOString(),
  };
  try {
    window.localStorage.setItem(CONSENT_STORAGE_KEY, JSON.stringify(next));
  } catch {
    // Storage may be disabled in private browsing; keep in-memory state.
  }
  return { prefs: next, cookieState };
}

export function clearSiteStorage(): void {
  try {
    window.localStorage.removeItem(CONSENT_STORAGE_KEY);
    window.localStorage.removeItem('nova_cookie_consent');
    window.sessionStorage.removeItem('nova_thank_you_receipt');
  } catch {
    // Ignore restricted storage errors.
  }
}
