import { useState } from 'react';
import { ChevronDown } from 'lucide-react';
import { trackEvent } from '../utils/analytics';
import { AnimatedHeading } from './AnimatedHeading';

interface FaqItem {
  id: string;
  question: string;
  answer: string;
}

const FAQ_ITEMS: FaqItem[] = [
  {
    id: 'api-key',
    question: 'How do I set up my GOOGLE_API_KEY?',
    answer:
      'Create a key in Google AI Studio, then paste it into the first-run setup wizard or the Settings drawer. Nova encrypts it with Windows DPAPI in vault.dpapi under your Windows account. You can also set GOOGLE_API_KEY as a Windows environment variable. Never share the key or commit it to Git.',
  },
  {
    id: 'offline',
    question: 'Does Nova work offline?',
    answer:
      'Live voice and cloud screen analysis need an internet connection. When offline, Nova falls back to local Ollama for text, vision, and RAG summaries, Tesseract OCR for screen text, and procedural focus soundscapes. Local tools such as files, Excel, PDF suite, FFmpeg media tools, VS Code, and reminders keep working without internet.',
  },
  {
    id: 'continuity',
    question: 'How do Continuity Bridge and remote PC control work?',
    answer:
      'Continuity Bridge pairs your phone over local LAN via QR, TLS, and SSE as an offline-ready PWA with per-device revoke and secret-redacted clipboard sync. Optional Telegram and WhatsApp remote control enforces an owner-only whitelist and asks for inline Approve/Deny buttons or a 4-digit OTP before high-risk actions.',
  },
  {
    id: 'requirements',
    question: 'What are the Windows requirements?',
    answer:
      'Windows 10 or 11 x64. The installer needs no Python or Node.js. To run from source, install Python 3.10+ and Node.js 18+. Ollama is optional for local AI, and Tesseract-OCR is optional for OCR screen clicks.',
  },
  {
    id: 'uninstall',
    question: 'How do I uninstall Nova?',
    answer:
      'Close Nova from the system tray. Open Settings > Apps > Installed apps, select Nova Voice Assistant, and click Uninstall. Then delete %LOCALAPPDATA%\\NovaVoiceAssistant to remove the vault, memory, voiceprint, and logs. If you added GOOGLE_API_KEY as an environment variable, remove it too.',
  },
];

export function FaqSection() {
  const [openId, setOpenId] = useState<string | null>(FAQ_ITEMS[0].id);

  const handleToggle = (item: FaqItem) => {
    const next = openId === item.id ? null : item.id;
    setOpenId(next);
    if (next) {
      trackEvent('faq_open', { question: item.id });
    }
  };

  return (
    <section id="faq" className="section section--compact" aria-labelledby="faq-heading">
      <div className="container js-reveal">
        <div className="section-head">
          <AnimatedHeading
            as="h2"
            id="faq-heading"
            text="Frequently asked questions."
            className="section-head__title"
          />
          <p className="section-head__lead lead">
            Quick answers about API keys, offline use, Windows requirements, and uninstalling Nova.
          </p>
        </div>

        <div className="faq-list">
          {FAQ_ITEMS.map((item) => {
            const isOpen = openId === item.id;
            return (
              <div key={item.id} className={`faq-item ${isOpen ? 'faq-item--open' : ''}`}>
                <h3 className="faq-item__heading">
                  <button
                    type="button"
                    className="faq-item__trigger"
                    aria-expanded={isOpen}
                    aria-controls={`faq-panel-${item.id}`}
                    id={`faq-trigger-${item.id}`}
                    onClick={() => handleToggle(item)}
                  >
                    <span>{item.question}</span>
                    <ChevronDown
                      size={18}
                      strokeWidth={1.85}
                      className="faq-item__chevron"
                      aria-hidden="true"
                    />
                  </button>
                </h3>
                <div
                  id={`faq-panel-${item.id}`}
                  role="region"
                  aria-labelledby={`faq-trigger-${item.id}`}
                  className="faq-item__panel"
                  hidden={!isOpen}
                >
                  <p>{item.answer}</p>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
