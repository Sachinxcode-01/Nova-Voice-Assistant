import { Search } from 'lucide-react';
import { GitHubStarButton } from './GitHubStarButton';
import { NovaBrandLogo } from './NovaBrandLogo';
import { trackEvent } from '../utils/analytics';
import { buildRouteHref, type AppRoute } from '../utils/routing';

export interface NavSectionItem {
  id: string;
  label: string;
  hash: string;
}

export const NAV_ITEMS: NavSectionItem[] = [
  { id: 'workflow', label: 'Workflow', hash: '#workflow' },
  { id: 'telemetry', label: 'Architecture', hash: '#telemetry' },
  { id: 'tools', label: 'Tools', hash: '#tools' },
  { id: 'security', label: 'Security', hash: '#security' },
  { id: 'contact', label: 'Contact', hash: '#contact' },
];

interface NavbarProps {
  route: AppRoute;
  onNavigate: (route: AppRoute, hash?: string) => void;
  onSectionClick: (hash: string) => void;
  onOpenSearch?: () => void;
}

export function Navbar({ route, onNavigate, onSectionClick, onOpenSearch }: NavbarProps) {
  return (
    <nav className="hero-nav" aria-label="Primary navigation">
      <a
        href={buildRouteHref('/')}
        className="brand"
        aria-label="Nova Voice Assistant home"
        onClick={(e) => {
          e.preventDefault();
          onNavigate('/');
        }}
      >
        <NovaBrandLogo size={18} />
        <span>Nova</span>
      </a>

      {NAV_ITEMS.map((item) => (
        <a
          key={item.id}
          href={item.hash}
          onClick={(e) => {
            if (route !== '/') {
              e.preventDefault();
            }
            onSectionClick(item.hash);
          }}
        >
          {item.label}
        </a>
      ))}

      <div className="hero-nav__actions">
        <button
          type="button"
          className="nav-search-btn"
          aria-label="Search tools and sections (Ctrl+K)"
          aria-haspopup="dialog"
          onClick={() => {
            trackEvent('command_palette_open', { source: 'navbar' });
            onOpenSearch?.();
          }}
        >
          <Search size={15} strokeWidth={1.9} aria-hidden="true" />
          <span className="nav-search-btn__label">Search</span>
          <kbd className="nav-search-btn__kbd">Ctrl K</kbd>
        </button>
        <GitHubStarButton source="navbar" compact />
        <a
          href="#install"
          className="signin"
          onClick={(e) => {
            if (route !== '/') e.preventDefault();
            onSectionClick('#install');
          }}
        >
          Download<span className="signin__version"> v2.0.0</span>
        </a>
      </div>
    </nav>
  );
}
