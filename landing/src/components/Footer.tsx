import { ArrowUpRight, Mail, ShieldCheck } from 'lucide-react';
import { LEGAL_DOCUMENTS } from '../data/legalData';
import {
  CONTACT_EMAIL,
  CONTACT_ISSUES_URL,
  CONTACT_SECURITY_URL,
  DIRECT_INSTALLER_URL,
  INSTALLER_FILENAME,
} from '../data/novaData';
import { buildRouteHref, type AppRoute } from '../utils/routing';
import { GitHubStarButton } from './GitHubStarButton';
import { NovaBrandLogo } from './NovaBrandLogo';

interface FooterProps {
  onNavigate: (route: AppRoute, hash?: string) => void;
  onSectionLink: (hash: string) => void;
  onOpenCookies: () => void;
  onSelectLegalDoc: (id: string, scrollIntoView: boolean) => void;
}

export function Footer({
  onNavigate,
  onSectionLink,
  onOpenCookies,
  onSelectLegalDoc,
}: FooterProps) {
  return (
    <footer className="site-footer">
      <div className="container">
        <div className="footer-top-grid">
          <div className="footer-brand-col">
            <a
              href={buildRouteHref('/')}
              className="brand"
              onClick={(e) => {
                e.preventDefault();
                onNavigate('/');
              }}
            >
              <NovaBrandLogo size={18} />
              <span>Nova Voice Assistant</span>
            </a>

            <p className="footer-brand-copy">
              Real-time Gemini 3.1 Live voice, humanlike thinking, universal AI summarizers, hybrid RAG, continuity bridge, and 422 Windows desktop tools secured by a local DPAPI vault.
            </p>

            <div className="footer-quick-actions">
              <span className="cta cta--sm">
                <a href={DIRECT_INSTALLER_URL} download={INSTALLER_FILENAME}>
                  Download Setup v2.1
                </a>
              </span>
              <GitHubStarButton source="footer" />
            </div>
          </div>

          <div className="footer-nav-col">
            <h3 className="footer-col-title">Platform</h3>
            <ul className="footer-col-list">
              <li>
                <a href="#workflow" onClick={() => onSectionLink('#workflow')}>
                  Workflow Comparison
                </a>
              </li>
              <li>
                <a href="#telemetry" onClick={() => onSectionLink('#telemetry')}>
                  Neural Orb &amp; Architecture
                </a>
              </li>
              <li>
                <a href="#tools" onClick={() => onSectionLink('#tools')}>
                  422 Assistant Tools
                </a>
              </li>
              <li>
                <a href="#setup" onClick={() => onSectionLink('#setup')}>
                  Setup, Process &amp; Usage
                </a>
              </li>
              <li>
                <a href="#faq" onClick={() => onSectionLink('#faq')}>
                  FAQ
                </a>
              </li>
              <li>
                <a href="#security" onClick={() => onSectionLink('#security')}>
                  DPAPI Vault &amp; Security
                </a>
              </li>
              <li>
                <a href="#install" onClick={() => onSectionLink('#install')}>
                  Windows Installer &amp; SHA-256
                </a>
              </li>
              <li>
                <a href="#mobile" onClick={() => onSectionLink('#mobile')}>
                  Nova for Mobile (Coming Soon)
                </a>
              </li>
            </ul>
          </div>

          <div className="footer-nav-col">
            <h3 className="footer-col-title">Resources &amp; Maintainer</h3>
            <ul className="footer-col-list">
              <li>
                <a href={`mailto:${CONTACT_EMAIL}`}>
                  <Mail size={14} strokeWidth={1.8} aria-hidden="true" />
                  <span>{CONTACT_EMAIL}</span>
                </a>
              </li>
              <li>
                <a href={CONTACT_ISSUES_URL} target="_blank" rel="noopener noreferrer">
                  <span>GitHub Issue Tracker</span>
                  <ArrowUpRight size={13} strokeWidth={1.8} aria-hidden="true" />
                </a>
              </li>
              <li>
                <a href={CONTACT_SECURITY_URL} target="_blank" rel="noopener noreferrer">
                  <ShieldCheck size={14} strokeWidth={1.8} aria-hidden="true" />
                  <span>Private Security Advisory</span>
                </a>
              </li>
              <li>
                <a
                  href={buildRouteHref('/privacy')}
                  onClick={(e) => {
                    e.preventDefault();
                    onNavigate('/privacy');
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
                    onNavigate('/terms');
                  }}
                >
                  Terms &amp; Conditions
                </a>
              </li>
            </ul>
          </div>
        </div>

        <nav className="footer-legal-nav" aria-label="Legal and compliance directory">
          <div className="footer-legal-head">
            <span>Legal &amp; Compliance Suite (01–15)</span>
            <button
              type="button"
              className="footer-cookie-trigger"
              onClick={onOpenCookies}
            >
              Cookie &amp; telemetry preferences
            </button>
          </div>
          <ul className="footer-legal-grid">
            {LEGAL_DOCUMENTS.map((doc) => (
              <li key={doc.id}>
                <a
                  href={`#legal-${doc.id}`}
                  onClick={(e) => {
                    e.preventDefault();
                    onSelectLegalDoc(doc.id, true);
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
            Built by Sachin (Sachinxcode-01) · MIT Licensed · Nova Voice Assistant v2.1
          </span>
          <div className="footer-bar-actions">
            <button type="button" className="footer-link-btn" onClick={onOpenCookies}>
              Cookie settings
            </button>
            <a href="#top" onClick={() => onSectionLink('#top')}>
              Back to top
            </a>
          </div>
        </div>
      </div>
    </footer>
  );
}
