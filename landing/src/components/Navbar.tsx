import { Download, Menu, Sparkles, X } from 'lucide-react';
import { NovaBrandLogo } from './NovaBrandLogo';
import { buildRouteHref, type AppRoute } from '../utils/routing';

export interface NavSectionItem {
  id: string;
  label: string;
  hash: string;
}

export const NAV_ITEMS: NavSectionItem[] = [
  { id: 'workflow', label: 'Workflow', hash: '#workflow' },
  { id: 'telemetry', label: 'Dashboard', hash: '#telemetry' },
  { id: 'tools', label: '201 Tools', hash: '#tools' },
  { id: 'security', label: 'Security', hash: '#security' },
  { id: 'install', label: 'Install', hash: '#install' },
  { id: 'contact', label: 'Contact', hash: '#contact' },
  { id: 'legal', label: 'Legal', hash: '#legal' },
];

interface NavbarProps {
  route: AppRoute;
  activeSection: string;
  menuOpen: boolean;
  onToggleMenu: () => void;
  onNavigate: (route: AppRoute, hash?: string) => void;
  onSectionClick: (hash: string) => void;
}

export function Navbar({
  route,
  activeSection,
  menuOpen,
  onToggleMenu,
  onNavigate,
  onSectionClick,
}: NavbarProps) {
  return (
    <header className="site-header">
      <div className="container site-nav-shell">
        <div className="site-nav">
          <a
            href={buildRouteHref('/')}
            className="brand-link"
            aria-label="Nova Voice Assistant home"
            onClick={(e) => {
              e.preventDefault();
              onNavigate('/');
            }}
          >
            <NovaBrandLogo size={34} />
            <span className="brand-wordmark">
              <span className="brand-name">Nova</span>
              <span className="brand-sub">Voice OS v5.0.0</span>
            </span>
          </a>

          <nav aria-label="Primary navigation" className="nav-desktop">
            <ul className="nav-links">
              {NAV_ITEMS.map((item) => {
                const isActive = route === '/' && activeSection === item.id;
                return (
                  <li key={item.id}>
                    <a
                      href={item.hash}
                      className={`nav-pill-link ${isActive ? 'nav-pill-link--active' : ''}`}
                      onClick={(e) => {
                        if (route !== '/') {
                          e.preventDefault();
                        }
                        onSectionClick(item.hash);
                      }}
                    >
                      <span>{item.label}</span>
                      {item.id === 'tools' && (
                        <span className="nav-count-badge">201</span>
                      )}
                    </a>
                  </li>
                );
              })}
            </ul>
          </nav>

          <div className="nav-actions">
            <a
              href="#tools"
              className="nav-status-pill"
              onClick={(e) => {
                if (route !== '/') e.preventDefault();
                onSectionClick('#tools');
              }}
            >
              <span className="live-pulse-dot" aria-hidden="true" />
              <Sparkles size={13} strokeWidth={2} aria-hidden="true" />
              <span>201 Modules</span>
            </a>

            <a
              href="#install"
              className="btn btn--primary btn--nav-cta"
              onClick={(e) => {
                if (route !== '/') e.preventDefault();
                onSectionClick('#install');
              }}
            >
              <Download size={15} strokeWidth={2} aria-hidden="true" />
              <span>Get v5.0.0</span>
            </a>

            <button
              type="button"
              className="nav-toggle"
              aria-label={menuOpen ? 'Close navigation menu' : 'Open navigation menu'}
              aria-expanded={menuOpen}
              onClick={onToggleMenu}
            >
              {menuOpen ? <X size={20} strokeWidth={1.75} /> : <Menu size={20} strokeWidth={1.75} />}
            </button>
          </div>
        </div>

        {menuOpen && (
          <nav className="nav-mobile-drawer" aria-label="Mobile navigation">
            <ul className="nav-mobile-list">
              {NAV_ITEMS.map((item) => (
                <li key={item.id}>
                  <a
                    href={item.hash}
                    className={`nav-mobile-link ${
                      route === '/' && activeSection === item.id ? 'nav-mobile-link--active' : ''
                    }`}
                    onClick={(e) => {
                      if (route !== '/') e.preventDefault();
                      onSectionClick(item.hash);
                    }}
                  >
                    <span>{item.label}</span>
                    {item.id === 'tools' && <span className="nav-count-badge">201</span>}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
        )}
      </div>
    </header>
  );
}
