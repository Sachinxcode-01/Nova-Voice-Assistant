import { GitHubStarButton } from './GitHubStarButton';
import { NovaBrandLogo } from './NovaBrandLogo';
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
}

export function Navbar({ route, onNavigate, onSectionClick }: NavbarProps) {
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
        <GitHubStarButton source="navbar" compact />
        <a
          href="#install"
          className="signin"
          onClick={(e) => {
            if (route !== '/') e.preventDefault();
            onSectionClick('#install');
          }}
        >
          Download v5.0.0
        </a>
      </div>
    </nav>
  );
}
