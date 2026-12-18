import { Cookie } from 'lucide-react';
import { buildRouteHref, type AppRoute } from '../utils/routing';
import type { CookieConsentState } from '../utils/analytics';

interface CookieBannerProps {
  open: boolean;
  consent: CookieConsentState;
  onAccept: () => void;
  onEssentialOnly: () => void;
  onManage: () => void;
  onNavigate: (route: AppRoute, hash?: string) => void;
}

export function CookieBanner({
  open,
  consent,
  onAccept,
  onEssentialOnly,
  onManage,
  onNavigate,
}: CookieBannerProps) {
  if (!open) return null;

  return (
    <aside
      className="cookie-banner"
      role="dialog"
      aria-label="Cookie and analytics preferences"
      aria-live="polite"
    >
      <div className="cookie-banner__body">
        <div className="cookie-banner__title">
          <Cookie size={16} strokeWidth={1.75} aria-hidden="true" />
          <span>Cookie &amp; Analytics Preferences</span>
          {consent && (
            <span className="cookie-badge">
              Current: {consent === 'accepted' ? 'Analytics enabled' : 'Essential only'}
            </span>
          )}
        </div>
        <p className="cookie-banner__text">
          We store only your consent choice by default. Allow optional privacy-safe analytics to help measure documentation and installer clicks. See our{' '}
          <a
            href={buildRouteHref('/privacy')}
            onClick={(e) => {
              e.preventDefault();
              onNavigate('/privacy');
            }}
          >
            Privacy Policy
          </a>
          .
        </p>
      </div>
      <div className="cookie-banner__actions">
        <button type="button" className="btn btn--quiet" onClick={onManage}>
          Manage (04)
        </button>
        <button type="button" className="btn btn--quiet" onClick={onEssentialOnly}>
          Essential only
        </button>
        <button type="button" className="btn btn--primary btn--quiet" onClick={onAccept}>
          Accept analytics
        </button>
      </div>
    </aside>
  );
}
