import { useEffect, useMemo, useRef, useState } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import {
  AlertTriangle,
  Archive,
  Check,
  CheckCircle2,
  Code2,
  Cookie,
  Copy,
  Copyright,
  CreditCard,
  Eye,
  FileText,
  Handshake,
  Link2,
  Lock,
  Mail,
  Scale,
  Search,
  ShieldCheck,
  Trash2,
  type LucideIcon,
} from 'lucide-react';
import {
  LEGAL_CONTACT_EMAIL,
  LEGAL_DOCUMENTS,
  type LegalDocument,
  type LegalIconKey,
} from '../data/legalData';
import type { ConsentPreferences } from '../state/consentPrefs';
import { AnimatedHeading } from './AnimatedHeading';

const LEGAL_ICONS: Record<LegalIconKey, LucideIcon> = {
  privacy: ShieldCheck,
  terms: FileText,
  gdpr: Scale,
  cookies: Cookie,
  'legal-basis': CheckCircle2,
  marketing: Mail,
  deletion: Trash2,
  retention: Archive,
  dpa: Handshake,
  'third-party': Eye,
  security: Lock,
  breach: AlertTriangle,
  ip: Copyright,
  oss: Code2,
  payment: CreditCard,
};

const LOCAL_DATA_CMD = 'Remove-Item -Recurse -Force "$env:LOCALAPPDATA\\NovaVoiceAssistant"';

interface LegalHubProps {
  activeDocId: string;
  onSelectDoc: (id: string) => void;
  consent: ConsentPreferences;
  onSaveConsent: (prefs: { diagnostics: boolean; marketing: boolean }) => void;
  onClearSiteData: () => void;
}

export function LegalHub({
  activeDocId,
  onSelectDoc,
  consent,
  onSaveConsent,
  onClearSiteData,
}: LegalHubProps) {
  const [query, setQuery] = useState('');
  const [copiedLink, setCopiedLink] = useState(false);
  const [copiedCmd, setCopiedCmd] = useState(false);
  const [savedNotice, setSavedNotice] = useState('');
  const [purgedNotice, setPurgedNotice] = useState('');
  const readerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const id = window.requestAnimationFrame(() => ScrollTrigger.refresh());
    return () => window.cancelAnimationFrame(id);
  }, []);

  const filteredDocs = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return LEGAL_DOCUMENTS;
    return LEGAL_DOCUMENTS.filter(
      (doc) =>
        doc.number.includes(q) ||
        doc.title.toLowerCase().includes(q) ||
        doc.category.toLowerCase().includes(q) ||
        doc.summary.toLowerCase().includes(q)
    );
  }, [query]);

  const activeDoc: LegalDocument =
    LEGAL_DOCUMENTS.find((d) => d.id === activeDocId) ?? LEGAL_DOCUMENTS[0];
  const ActiveIcon = LEGAL_ICONS[activeDoc.icon];

  const handleSelect = (id: string) => {
    onSelectDoc(id);
    setSavedNotice('');
    setPurgedNotice('');
    if (
      readerRef.current &&
      !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      gsap.fromTo(
        readerRef.current,
        { opacity: 0.4, y: 6 },
        { opacity: 1, y: 0, duration: 0.24, ease: 'power2.out', clearProps: 'transform,opacity' }
      );
    }
  };

  const handleCopyDocLink = async () => {
    const url = `${window.location.origin}${window.location.pathname}#legal-${activeDoc.id}`;
    try {
      await navigator.clipboard?.writeText(url);
      setCopiedLink(true);
      window.setTimeout(() => setCopiedLink(false), 2000);
    } catch {
      setCopiedLink(false);
    }
  };

  const handleCopyDeleteCmd = async () => {
    try {
      await navigator.clipboard?.writeText(LOCAL_DATA_CMD);
      setCopiedCmd(true);
      window.setTimeout(() => setCopiedCmd(false), 2000);
    } catch {
      setCopiedCmd(false);
    }
  };

  const handleToggleConsent = (key: 'diagnostics' | 'marketing', value: boolean) => {
    onSaveConsent({
      diagnostics: key === 'diagnostics' ? value : consent.diagnostics,
      marketing: key === 'marketing' ? value : consent.marketing,
    });
    setSavedNotice('Preferences saved locally.');
  };

  const handlePurgeBrowserStorage = () => {
    onClearSiteData();
    setPurgedNotice('Cleared Nova website localStorage preferences from this browser.');
  };

  return (
    <section id="legal" className="section section--compact" aria-labelledby="legal-heading">
      <div className="container js-reveal">
        <div className="section-head">
          <AnimatedHeading
            as="h2"
            id="legal-heading"
            text="Legal, GDPR, and compliance documentation."
            highlightWords={['GDPR,', 'compliance']}
            className="section-head__title"
          />
          <p className="section-head__lead lead">
            Fifteen structured disclosures covering privacy, GDPR rights, consent controls, data retention, security, licensing, and billing.
          </p>
        </div>

        <div className="legal-shell">
          <aside className="legal-sidebar" aria-label="Legal and compliance document index">
            <div className="legal-search-wrap">
              <Search size={15} strokeWidth={1.75} className="legal-search-icon" aria-hidden="true" />
              <input
                type="search"
                className="legal-search-input"
                placeholder="Filter 15 documents…"
                aria-label="Filter legal and compliance documents"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>

            <div className="legal-index-list" role="tablist" aria-label="Compliance documents">
              {filteredDocs.length === 0 ? (
                <div className="legal-empty">No matching policy found.</div>
              ) : (
                filteredDocs.map((doc) => {
                  const Icon = LEGAL_ICONS[doc.icon];
                  const isActive = doc.id === activeDoc.id;
                  return (
                    <button
                      key={doc.id}
                      type="button"
                      role="tab"
                      id={`legal-tab-${doc.id}`}
                      aria-selected={isActive}
                      aria-controls="legal-doc-panel"
                      className={`legal-index-item ${isActive ? 'legal-index-item--active' : ''}`}
                      onClick={() => handleSelect(doc.id)}
                    >
                      <span className="legal-index-num">{doc.number}</span>
                      <Icon size={15} strokeWidth={1.75} className="legal-index-icon" aria-hidden="true" />
                      <span className="legal-index-title">{doc.title}</span>
                    </button>
                  );
                })
              )}
            </div>
          </aside>

          <article
            ref={readerRef}
            id="legal-doc-panel"
            role="tabpanel"
            aria-labelledby={`legal-tab-${activeDoc.id}`}
            className="legal-reader"
          >
            <header className="legal-reader__header">
              <div>
                <div className="legal-reader__eyebrow">
                  <span className="legal-reader__badge">
                    <ActiveIcon size={14} strokeWidth={1.75} aria-hidden="true" />
                    <span>Document {activeDoc.number}</span>
                  </span>
                  <span className="legal-reader__category">{activeDoc.category}</span>
                  <span className="legal-reader__date">Effective {activeDoc.effectiveDate}</span>
                </div>
                <h3 className="legal-reader__title">{activeDoc.title}</h3>
                <p className="legal-reader__summary">{activeDoc.summary}</p>
              </div>

              <button
                type="button"
                className="chip-btn"
                onClick={handleCopyDocLink}
                aria-label={`Copy direct link to ${activeDoc.title}`}
              >
                {copiedLink ? <Check size={14} strokeWidth={1.75} aria-hidden="true" /> : <Link2 size={14} strokeWidth={1.75} aria-hidden="true" />}
                <span>{copiedLink ? 'Link copied' : 'Copy link'}</span>
              </button>
            </header>

            <div className="legal-reader__body">
              {activeDoc.sections.map((section) => (
                <section key={section.heading} className="legal-section">
                  <h4>{section.heading}</h4>
                  {section.paragraphs?.map((para, idx) => (
                    <p key={idx}>{para}</p>
                  ))}
                  {section.bullets && (
                    <ul className="legal-bullets">
                      {section.bullets.map((item, idx) => (
                        <li key={idx}>{item}</li>
                      ))}
                    </ul>
                  )}
                  {section.table && (
                    <div className="legal-table-wrap">
                      <table className="legal-table">
                        <thead>
                          <tr>
                            {section.table.columns.map((col) => (
                              <th key={col} scope="col">
                                {col}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody>
                          {section.table.rows.map((row, rIdx) => (
                            <tr key={rIdx}>
                              {row.map((cell, cIdx) => (
                                <td key={cIdx}>{cell}</td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              ))}

              {activeDoc.interactive === 'cookie' && (
                <div className="legal-interactive-box" aria-label="Interactive cookie preferences">
                  <div className="legal-interactive-box__head">
                    <h4>Cookie &amp; Browser Storage Controls</h4>
                    <span className="moment-meta">
                      {consent.updatedAt
                        ? `Saved ${new Date(consent.updatedAt).toLocaleDateString()}`
                        : 'Default: Essential only'}
                    </span>
                  </div>
                  <div className="legal-toggle-list">
                    <div className="legal-toggle-row">
                      <div>
                        <strong>Strictly Necessary Storage</strong>
                        <p>Stores your consent choices and UI state in localStorage.</p>
                      </div>
                      <span className="legal-pill-locked">Always active</span>
                    </div>
                    <label className="legal-toggle-row">
                      <div>
                        <strong>Optional Performance Diagnostics</strong>
                        <p>Enables client-side FPS and load timing telemetry checks.</p>
                      </div>
                      <input
                        type="checkbox"
                        className="legal-checkbox"
                        checked={consent.diagnostics}
                        onChange={(e) => handleToggleConsent('diagnostics', e.target.checked)}
                      />
                    </label>
                    <label className="legal-toggle-row">
                      <div>
                        <strong>Optional Release Announcements</strong>
                        <p>Remembers opt-in preference for new Nova release notices.</p>
                      </div>
                      <input
                        type="checkbox"
                        className="legal-checkbox"
                        checked={consent.marketing}
                        onChange={(e) => handleToggleConsent('marketing', e.target.checked)}
                      />
                    </label>
                  </div>
                  <div className="legal-interactive-actions">
                    <button
                      type="button"
                      className="chip-btn"
                      onClick={() => {
                        onSaveConsent({ diagnostics: false, marketing: false });
                        setSavedNotice('Essential-only mode saved.');
                      }}
                    >
                      Essential only
                    </button>
                    <button
                      type="button"
                      className="chip-btn"
                      aria-pressed={consent.diagnostics && consent.marketing}
                      onClick={() => {
                        onSaveConsent({ diagnostics: true, marketing: true });
                        setSavedNotice('All optional preferences enabled.');
                      }}
                    >
                      Accept all
                    </button>
                    {savedNotice && <span className="legal-status-ok">{savedNotice}</span>}
                  </div>
                </div>
              )}

              {activeDoc.interactive === 'marketing' && (
                <div className="legal-interactive-box" aria-label="Marketing consent controls">
                  <div className="legal-interactive-box__head">
                    <h4>Release &amp; Marketing Opt-In Control</h4>
                    <span className="moment-meta">
                      Status: {consent.marketing ? 'Opted in' : 'Opted out (default)'}
                    </span>
                  </div>
                  <label className="legal-toggle-row">
                    <div>
                      <strong>Receive optional Nova release &amp; feature announcements</strong>
                      <p>No third-party marketing lists; stored strictly as a local opt-in flag.</p>
                    </div>
                    <input
                      type="checkbox"
                      className="legal-checkbox"
                      checked={consent.marketing}
                      onChange={(e) => handleToggleConsent('marketing', e.target.checked)}
                    />
                  </label>
                  <div className="legal-interactive-actions">
                    <a
                      href={`mailto:${LEGAL_CONTACT_EMAIL}?subject=Withdraw%20Marketing%20Consent`}
                      className="chip-btn"
                    >
                      Email withdrawal request
                    </a>
                    {savedNotice && <span className="legal-status-ok">{savedNotice}</span>}
                  </div>
                </div>
              )}

              {activeDoc.interactive === 'deletion' && (
                <div className="legal-interactive-box" aria-label="Self-service data deletion tools">
                  <div className="legal-interactive-box__head">
                    <h4>Self-Service Browser &amp; Local Purge</h4>
                    <span className="moment-meta">
                      {consent.updatedAt ? 'Consent record present' : 'No stored consent key'}
                    </span>
                  </div>
                  <div className="legal-interactive-actions">
                    <button
                      type="button"
                      className="chip-btn"
                      onClick={handlePurgeBrowserStorage}
                    >
                      <Trash2 size={14} strokeWidth={1.75} aria-hidden="true" />
                      <span>Clear website localStorage</span>
                    </button>
                    {purgedNotice && <span className="legal-status-ok">{purgedNotice}</span>}
                  </div>
                  <div className="legal-cmd-box">
                    <span className="moment-meta">Windows PowerShell full local app purge:</span>
                    <div className="legal-cmd-row">
                      <code>{LOCAL_DATA_CMD}</code>
                      <button
                        type="button"
                        className="chip-btn"
                        onClick={handleCopyDeleteCmd}
                      >
                        {copiedCmd ? <Check size={14} strokeWidth={1.75} aria-hidden="true" /> : <Copy size={14} strokeWidth={1.75} aria-hidden="true" />}
                        <span>{copiedCmd ? 'Copied' : 'Copy'}</span>
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>

            <footer className="legal-reader__footer">
              <span>Controller contact: {LEGAL_CONTACT_EMAIL}</span>
              <span>Nova Voice Assistant v2.0.0</span>
            </footer>
          </article>
        </div>
      </div>
    </section>
  );
}
