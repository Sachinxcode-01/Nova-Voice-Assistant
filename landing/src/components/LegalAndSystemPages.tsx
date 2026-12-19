import { useState } from 'react';
import {
  ArrowLeft,
  Check,
  CheckCircle2,
  Copy,
  Download,
  ExternalLink,
  Mail,
  Terminal,
} from 'lucide-react';
import {
  CONTACT_EMAIL,
  CONTACT_MAINTAINER,
  DIRECT_INSTALLER_URL,
  INSTALLER_FILENAME,
  INSTALLER_SHA256,
  REPO_URL,
} from '../data/novaData';
import type { AppRoute } from '../utils/routing';

interface PageProps {
  onNavigate: (route: AppRoute, hash?: string) => void;
}

interface ThankYouReceipt {
  kind: 'contact' | 'download';
  name?: string;
  email?: string;
  topic?: string;
  message?: string;
  submittedAt?: string;
}

function readReceipt(): ThankYouReceipt | null {
  try {
    const raw = window.sessionStorage.getItem('nova_thank_you_receipt');
    if (!raw) return null;
    return JSON.parse(raw) as ThankYouReceipt;
  } catch {
    return null;
  }
}

export function ThankYouPage({ onNavigate }: PageProps) {
  const [receipt] = useState<ThankYouReceipt | null>(() => readReceipt());
  const [copiedCmd, setCopiedCmd] = useState(false);

  const isContact = receipt?.kind === 'contact';
  const verifyCommand = 'Get-FileHash .\\NovaVoiceAssistant-Setup.exe -Algorithm SHA256';

  const mailtoHref = isContact
    ? `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(
        `[Nova Voice Assistant] ${receipt.topic ?? 'Inquiry'} — ${receipt.name ?? ''}`
      )}&body=${encodeURIComponent(
        `${receipt.message ?? ''}\n\nReply-to: ${receipt.email ?? ''}`
      )}`
    : `mailto:${CONTACT_EMAIL}`;

  const handleCopyCommand = async () => {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(verifyCommand);
        setCopiedCmd(true);
        window.setTimeout(() => setCopiedCmd(false), 2400);
      }
    } catch {
      setCopiedCmd(false);
    }
  };

  return (
    <section className="section subpage-section" aria-labelledby="thankyou-heading">
      <div className="container subpage-wrap">
        <div className="subpage-card">
          <div className="subpage-eyebrow">
            <CheckCircle2 size={18} strokeWidth={1.75} aria-hidden="true" />
            <span>{isContact ? 'MESSAGE READY' : 'DOWNLOAD STARTED'}</span>
          </div>

          <h1 id="thankyou-heading" className="subpage-title">
            {isContact
              ? `Thank you${receipt?.name ? `, ${receipt.name}` : ''}.`
              : 'Thank you for downloading Nova v2.0.0.'}
          </h1>

          <p className="lead" style={{ color: 'var(--color-ink-2)' }}>
            {isContact
              ? `Your ${receipt?.topic?.toLowerCase() ?? 'inquiry'} has been logged locally. Open your email client below to send it directly to ${CONTACT_MAINTAINER}, or return to the homepage.`
              : 'Verify the installer SHA-256 hash before running NovaVoiceAssistant-Setup.exe, then complete the 6-step onboarding wizard with your GOOGLE_API_KEY.'}
          </p>

          {isContact && receipt?.message ? (
            <div className="receipt-box">
              <div className="receipt-row">
                <span className="receipt-label">Recipient</span>
                <span className="mono-value">{CONTACT_EMAIL}</span>
              </div>
              <div className="receipt-row">
                <span className="receipt-label">Topic</span>
                <span>{receipt.topic}</span>
              </div>
              <div className="receipt-row">
                <span className="receipt-label">Reply email</span>
                <span className="mono-value">{receipt.email}</span>
              </div>
              <div className="receipt-message">{receipt.message}</div>
            </div>
          ) : (
            <div className="receipt-box">
              <div className="receipt-row">
                <span className="receipt-label">Expected SHA-256</span>
                <code className="checksum-hash">{INSTALLER_SHA256}</code>
              </div>
              <div className="receipt-row">
                <span className="receipt-label">Verify in PowerShell</span>
                <code className="checksum-hash">{verifyCommand}</code>
              </div>
              <div>
                <button type="button" className="btn btn--quiet" onClick={handleCopyCommand}>
                  {copiedCmd ? (
                    <Check size={16} strokeWidth={1.75} aria-hidden="true" />
                  ) : (
                    <Copy size={16} strokeWidth={1.75} aria-hidden="true" />
                  )}
                  <span>{copiedCmd ? 'Copied command' : 'Copy PowerShell command'}</span>
                </button>
              </div>
            </div>
          )}

          <div className="hero-actions">
            {isContact ? (
              <a href={mailtoHref} className="btn btn--primary">
                <Mail size={18} strokeWidth={1.75} aria-hidden="true" />
                <span>Send via Email App</span>
              </a>
            ) : (
              <a
                href={DIRECT_INSTALLER_URL}
                download={INSTALLER_FILENAME}
                className="btn btn--primary btn--download-pro"
              >
                <Download size={18} strokeWidth={1.75} aria-hidden="true" />
                <span>Download {INSTALLER_FILENAME}</span>
              </a>
            )}
            <button type="button" className="btn" onClick={() => onNavigate('/')}>
              <ArrowLeft size={18} strokeWidth={1.75} aria-hidden="true" />
              <span>Return to Nova home</span>
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}

export function PrivacyPage({ onNavigate }: PageProps) {
  return (
    <section className="section subpage-section" aria-labelledby="privacy-heading">
      <div className="container subpage-wrap">
        <div className="subpage-card legal-prose">
          <div className="subpage-eyebrow">PRIVACY POLICY · UPDATED DEC 18, 2026</div>
          <h1 id="privacy-heading" className="subpage-title">
            Local-first Windows security and transparent website storage.
          </h1>
          <p className="lead" style={{ color: 'var(--color-ink-2)' }}>
            Nova Voice Assistant is built so credentials, voiceprints, and desktop logs stay on your machine under your Windows user SID.
          </p>

          <div className="legal-block">
            <h2>1. Nova Desktop Application Data</h2>
            <ul>
              <li>
                <strong>DPAPI Secret Vault:</strong> API keys (<code>GOOGLE_API_KEY</code>,{' '}
                <code>GROQ_API_KEY</code>) are encrypted at rest with Windows{' '}
                <code>CryptProtectData</code> in <code>%LOCALAPPDATA%\NovaVoiceAssistant\vault.dpapi</code>.
              </li>
              <li>
                <strong>User-Only NTFS Permissions:</strong> Runtime data, rolling memory (
                <code>memory.json</code>), voiceprints, and logs are restricted via <code>icacls</code>{' '}
                so other local Windows accounts cannot inspect them.
              </li>
              <li>
                <strong>Loopback-Only Bridge:</strong> The local HTTP and WebSocket bridge binds strictly to{' '}
                <code>127.0.0.1</code> with Host and Origin allowlist checks.
              </li>
              <li>
                <strong>Third-Party AI Processing:</strong> Voice audio, screen frames, and webcam images are transmitted only when active, directly to the services you configure (Google Gemini API, LiveKit room isolation via <code>device_id</code>, or local Ollama when offline).
              </li>
            </ul>
          </div>

          <div className="legal-block">
            <h2>2. Landing Website Cookies &amp; Analytics</h2>
            <ul>
              <li>
                <strong>Essential Storage:</strong> Your cookie preference (<code>nova_cookie_consent</code> in <code>localStorage</code>) and optional contact form confirmation summary (<code>sessionStorage</code>) stay strictly in your browser.
              </li>
              <li>
                <strong>Opt-In Analytics:</strong> Telemetry events (page views and button interactions) run only if you click <strong>Accept analytics</strong> in the cookie banner and your browser does not enforce Do Not Track.
              </li>
              <li>
                <strong>Contact Inquiries:</strong> Messages drafted in the contact form are not uploaded to any third-party marketing database; they remain local until you choose to send them via email.
              </li>
            </ul>
          </div>

          <div className="legal-block">
            <h2>3. Privacy Contact</h2>
            <p>
              Questions, data deletion inquiries, or security disclosures may be sent directly to{' '}
              <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>.
            </p>
          </div>

          <div className="hero-actions">
            <button type="button" className="btn btn--primary" onClick={() => onNavigate('/')}>
              <ArrowLeft size={18} strokeWidth={1.75} aria-hidden="true" />
              <span>Return to Nova home</span>
            </button>
            <button type="button" className="btn" onClick={() => onNavigate('/terms')}>
              <span>Read Terms &amp; Conditions</span>
            </button>
            <button type="button" className="btn" onClick={() => onNavigate('/', '#legal')}>
              <span>All 15 Compliance Docs</span>
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}

export function TermsPage({ onNavigate }: PageProps) {
  return (
    <section className="section subpage-section" aria-labelledby="terms-heading">
      <div className="container subpage-wrap">
        <div className="subpage-card legal-prose">
          <div className="subpage-eyebrow">TERMS &amp; CONDITIONS · MIT LICENSE</div>
          <h1 id="terms-heading" className="subpage-title">
            Terms of use for Nova Voice Assistant v2.0.0.
          </h1>
          <p className="lead" style={{ color: 'var(--color-ink-2)' }}>
            Nova Voice Assistant is open-source software licensed under the MIT License by {CONTACT_MAINTAINER}.
          </p>

          <div className="legal-block">
            <h2>1. Open-Source License</h2>
            <p>
              Permission is granted, free of charge, to use, copy, modify, merge, publish, and distribute Nova Voice Assistant in accordance with the repository MIT License, provided copyright and permission notices remain intact.
            </p>
          </div>

          <div className="legal-block">
            <h2>2. Desktop Automation &amp; Pilot Mode Responsibility</h2>
            <p>
              Nova executes real Windows desktop, filesystem, editor, email, and messaging actions across 201 tool modules. You are responsible for reviewing actions taken on your machine, keeping Pilot Mode under supervision, and using the global <code>Esc × 2</code> emergency halt whenever needed.
            </p>
          </div>

          <div className="legal-block">
            <h2>3. API Keys &amp; Third-Party Services</h2>
            <p>
              Running Nova requires your own API credentials (such as <code>GOOGLE_API_KEY</code>) or local models (Ollama). Usage quotas, billing, and model terms for external providers remain governed by your agreements with those providers.
            </p>
          </div>

          <div className="legal-block">
            <h2>4. Disclaimer of Warranty</h2>
            <p>
              The software is provided &ldquo;AS IS&rdquo;, without warranty of any kind, express or implied. Verify the published SHA-256 checksum before executing <code>NovaVoiceAssistant-Setup.exe</code>. For support or legal notices, contact{' '}
              <a href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>.
            </p>
          </div>

          <div className="hero-actions">
            <button type="button" className="btn btn--primary" onClick={() => onNavigate('/')}>
              <ArrowLeft size={18} strokeWidth={1.75} aria-hidden="true" />
              <span>Return to Nova home</span>
            </button>
            <button type="button" className="btn" onClick={() => onNavigate('/privacy')}>
              <span>Read Privacy Policy</span>
            </button>
            <button type="button" className="btn" onClick={() => onNavigate('/', '#legal')}>
              <span>All 15 Compliance Docs</span>
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}

export function NotFoundPage({ onNavigate }: PageProps) {
  return (
    <section className="section subpage-section" aria-labelledby="notfound-heading">
      <div className="container subpage-wrap">
        <div className="subpage-card">
          <div className="subpage-eyebrow">
            <Terminal size={18} strokeWidth={1.75} aria-hidden="true" />
            <span>ERROR 404 · ROUTE NOT FOUND</span>
          </div>
          <h1 id="notfound-heading" className="subpage-title">
            This route is outside the Nova bridge.
          </h1>
          <p className="lead" style={{ color: 'var(--color-ink-2)' }}>
            The page you requested does not exist or moved. Return to the main studio page to test the Neural Orb, inspect the 201 Windows tools, or download v2.0.0.
          </p>
          <div className="hero-actions">
            <button type="button" className="btn btn--primary" onClick={() => onNavigate('/')}>
              <ArrowLeft size={18} strokeWidth={1.75} aria-hidden="true" />
              <span>Return to Nova home</span>
            </button>
            <button type="button" className="btn" onClick={() => onNavigate('/', '#install')}>
              <Download size={18} strokeWidth={1.75} aria-hidden="true" />
              <span>Go to Download v2.0.0</span>
            </button>
            <a href={REPO_URL} target="_blank" rel="noopener noreferrer" className="btn">
              <ExternalLink size={18} strokeWidth={1.75} aria-hidden="true" />
              <span>GitHub repository</span>
            </a>
          </div>
        </div>
      </div>
    </section>
  );
}
