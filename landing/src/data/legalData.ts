export type LegalIconKey =
  | 'privacy'
  | 'terms'
  | 'gdpr'
  | 'cookies'
  | 'legal-basis'
  | 'marketing'
  | 'deletion'
  | 'retention'
  | 'dpa'
  | 'third-party'
  | 'security'
  | 'breach'
  | 'ip'
  | 'oss'
  | 'payment';

export type LegalInteractiveKind = 'cookie' | 'marketing' | 'deletion';

export interface LegalTable {
  columns: string[];
  rows: string[][];
}

export interface LegalSection {
  heading: string;
  paragraphs?: string[];
  bullets?: string[];
  table?: LegalTable;
}

export interface LegalDocument {
  number: string;
  id: string;
  title: string;
  shortTitle: string;
  category: 'Core Policy' | 'GDPR & Consent' | 'Data Lifecycle' | 'Security & Governance' | 'Licensing & Billing';
  icon: LegalIconKey;
  effectiveDate: string;
  summary: string;
  interactive?: LegalInteractiveKind;
  sections: LegalSection[];
}

export const LEGAL_EFFECTIVE_DATE = 'December 18, 2026';
export const LEGAL_CONTACT_EMAIL = 'kalinganavarsachin@gmail.com';
export const LEGAL_CONTROLLER_NAME = 'Sachin (Sachinxcode-01), Nova Voice Assistant Project';

export const LEGAL_DOCUMENTS: LegalDocument[] = [
  {
    number: '01',
    id: 'privacy-policy',
    title: 'Privacy Policy',
    shortTitle: 'Privacy Policy',
    category: 'Core Policy',
    icon: 'privacy',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Explains how Nova Voice Assistant (desktop app v2.1 and this project website) handles voice audio, screen vision frames, local memory, API credentials, and diagnostic telemetry.',
    sections: [
      {
        heading: '1. Local-First Architecture & Controller Scope',
        paragraphs: [
          `Nova Voice Assistant is a local-first Windows desktop application maintained by ${LEGAL_CONTROLLER_NAME}. The project does not operate a centralized user account database, cloud analytics server, or advertising profile store.`,
          `On this static documentation and download website, no account registration is required. On your Windows PC, configuration, encrypted API keys, voiceprints, and conversation logs reside inside your user profile directory (%LOCALAPPDATA%\\NovaVoiceAssistant).`,
        ],
      },
      {
        heading: '2. Categories of Data Processed',
        bullets: [
          'Identity & Setup Preferences: Your chosen display name, preferred form of address, language (English, Hindi, Hinglish), and selected Gemini voice profile stored locally in your setup profile.',
          'Credentials (BYOK): User-supplied API keys (such as GOOGLE_API_KEY and GROQ_API_KEY) encrypted at rest with Windows DPAPI in vault.dpapi.',
          'Voice & Audio Streams: Microphone PCM/Opus audio captured only when voice standby or push-to-talk is active, plus up to three optional local voiceprint calibration samples.',
          'Screen & Camera Context: Active window metadata, DPI-aware screen captures (Tools/screen_analyzer.py), or webcam frames (Tools/camera_analysis.py) captured exclusively when you invoke Vision or Pilot Mode.',
          'Rolling Conversation Memory: Recent turns stored locally in memory.json so sessions maintain continuity without uploading full history to a Nova-operated server.',
        ],
      },
      {
        heading: '3. How Data Flows to User-Configured Providers',
        paragraphs: [
          'When you use cloud AI features with your own API keys, audio, text prompts, or vision frames are transmitted directly from your machine to your selected provider (such as Google Gemini API or LiveKit Cloud) over TLS/WebRTC. When offline or configured for local inference, Ollama and Tesseract OCR process requests locally on 127.0.0.1.',
        ],
      },
      {
        heading: '4. Contact & Privacy Requests',
        paragraphs: [
          `Questions regarding this Privacy Policy or data handling in Nova Voice Assistant can be sent to ${LEGAL_CONTACT_EMAIL}.`,
        ],
      },
    ],
  },
  {
    number: '02',
    id: 'terms-and-conditions',
    title: 'Terms & Conditions',
    shortTitle: 'Terms & Conditions',
    category: 'Core Policy',
    icon: 'terms',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Governs access to the Nova Voice Assistant website, Windows installer (NovaVoiceAssistant-Setup.exe), source code, and desktop automation capabilities.',
    sections: [
      {
        heading: '1. Acceptance & Eligibility',
        paragraphs: [
          'By downloading, installing, or running Nova Voice Assistant v2.1 or browsing this website, you agree to these Terms & Conditions. If you are using Nova on a managed or corporate Windows device, you confirm you have authorization to install desktop automation software.',
        ],
      },
      {
        heading: '2. Desktop Automation & Pilot Mode Responsibility',
        paragraphs: [
          'Nova provides 426 desktop, developer, AI summarizer, document, media, RAG, continuity, and messaging tools (including keyboard/mouse control, file management, VS Code/Antigravity automation, WhatsApp/Telegram remote control, and Gmail IMAP/SMTP dispatch). You remain solely responsible for reviewing commands, verifying automated actions, and complying with third-party platform rules.',
        ],
        bullets: [
          'Always verify SHA-256 checksums before running NovaVoiceAssistant-Setup.exe.',
          'Use the global Escape × 2 emergency kill switch immediately if Pilot Mode performs an unintended desktop action.',
          'Do not use Nova to automate unauthorized access, spam, or unlawful scraping.',
        ],
      },
      {
        heading: '3. Disclaimer of Warranties & Limitation of Liability',
        paragraphs: [
          'Consistent with the MIT License, Nova Voice Assistant is provided "AS IS", without warranty of any kind, express or implied, including merchantability, fitness for a particular purpose, or non-infringement. Neither the maintainer nor contributors are liable for indirect, incidental, or consequential damages, third-party API charges, or unintended local file or messaging actions triggered by user prompts.',
        ],
      },
    ],
  },
  {
    number: '03',
    id: 'gdpr-compliance',
    title: 'GDPR Compliance',
    shortTitle: 'GDPR Compliance',
    category: 'GDPR & Consent',
    icon: 'gdpr',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Details how Nova Voice Assistant aligns with Regulation (EU) 2016/679 (GDPR) and UK GDPR principles, including data minimization, local processing, and data subject rights.',
    sections: [
      {
        heading: '1. Does GDPR Apply to Nova Voice Assistant?',
        paragraphs: [
          'Regulation (EU) 2016/679 (EU GDPR) and the UK GDPR apply whenever individuals in the EEA or UK visit this website, opt into optional analytics, submit a contact inquiry, or use cloud-connected AI features. Even though Nova executes locally on Windows without a central user database, we apply GDPR privacy-by-design standards globally.',
        ],
      },
      {
        heading: '2. Privacy by Design & Local-First Minimization',
        paragraphs: [
          'Nova is engineered to minimize external personal data exposure: secrets are bound to your Windows SID via CryptProtectData, the local bridge binds strictly to 127.0.0.1, and each LiveKit Cloud session uses an isolated per-device room identifier (nova-<device_id>).',
        ],
      },
      {
        heading: '3. Your Rights Under Articles 15–22 GDPR',
        table: {
          columns: ['GDPR Right', 'How to Exercise in Nova'],
          rows: [
            ['Right of Access (Art. 15)', 'Inspect %LOCALAPPDATA%\\NovaVoiceAssistant\\memory.json, voiceprint files, and logs directly on your device.'],
            ['Right to Rectification (Art. 16)', 'Update your name, preferred address, language, or API keys anytime via the Nova Settings drawer.'],
            ['Right to Erasure (Art. 17)', 'Delete %LOCALAPPDATA%\\NovaVoiceAssistant or clear site preferences via Section 07 (Data Deletion).'],
            ['Right to Restrict / Object (Art. 18, 21)', 'Switch Vision/Chat to local Ollama + Tesseract OCR, disable microphone, or revoke optional consent preferences.'],
            ['Data Portability (Art. 20)', 'Export memory.json, voice.json, and settings directly in standard JSON/WebM formats from your local folder.'],
          ],
        },
      },
      {
        heading: '4. International Transfers & Third-Party APIs',
        paragraphs: [
          'Because Nova operates on a Bring-Your-Own-Key (BYOK) model, any cross-border transfer to Google Gemini, LiveKit Cloud, Groq, or Mistral occurs directly under the API account and data processing terms you establish with that provider.',
        ],
      },
    ],
  },
  {
    number: '04',
    id: 'cookie-consent',
    title: 'Cookie Consent',
    shortTitle: 'Cookie Consent',
    category: 'GDPR & Consent',
    icon: 'cookies',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Explains browser storage and cookie usage on this website and lets you inspect, update, or withdraw consent preferences at any time.',
    interactive: 'cookie',
    sections: [
      {
        heading: '1. Zero Advertising or Cross-Site Tracking Cookies',
        paragraphs: [
          'This Nova Voice Assistant website does not deploy advertising trackers, behavioral fingerprinting scripts, or third-party ad-network cookies. Essential localStorage keys are used only to remember your explicit consent choices and UI state.',
        ],
      },
      {
        heading: '2. Storage & Network Inventory',
        table: {
          columns: ['Identifier / Service', 'Category', 'Purpose', 'Duration'],
          rows: [
            ['nova_consent_prefs_v1', 'Strictly Necessary', 'Stores your cookie, telemetry, and release-update consent choices in browser localStorage.', 'Until cleared by you'],
            ['Google Fonts CDN', 'Functional (External)', 'Delivers Instrument Sans, Figtree, and JetBrains Mono typefaces declared in index.html.', 'Session / HTTP cache'],
            ['127.0.0.1 Bridge (Desktop App)', 'Strictly Necessary', 'Local loopback token/session handoff when running the Nova desktop HUD.', 'Process lifetime'],
          ],
        },
      },
    ],
  },
  {
    number: '05',
    id: 'legal-basis',
    title: 'Legal Basis for Data Processing',
    shortTitle: 'Legal Basis',
    category: 'GDPR & Consent',
    icon: 'legal-basis',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Maps every category of data processed across the Nova website and Windows client to its specific lawful basis under GDPR Article 6(1).',
    sections: [
      {
        heading: '1. Article 6(1) Mapping Matrix',
        table: {
          columns: ['Processing Activity', 'Lawful Basis (GDPR Art. 6)', 'Details & Withdrawal'],
          rows: [
            ['Serving website pages & release checksums', 'Legitimate Interest (Art. 6(1)(f))', 'Essential delivery of requested web resources and SHA-256 integrity verification.'],
            ['Consent preference storage', 'Compliance & Consent (Art. 6(1)(c) / (a))', 'Recording your opt-in/opt-out state in localStorage so preferences are respected.'],
            ['Voiceprint enrollment & microphone capture', 'Explicit Consent (Art. 6(1)(a))', 'Triggered only when you record voiceprints in Step 5 or unmute the microphone.'],
            ['Local DPAPI vault & tool execution', 'Performance of User Request (Art. 6(1)(b))', 'Encrypting your keys and executing desktop tools you explicitly invoke.'],
            ['Release update / marketing notices', 'Consent (Art. 6(1)(a))', 'Strictly opt-in; never enabled by default and revocable at any time.'],
          ],
        },
      },
      {
        heading: '2. Special Category & Biometric Consideration',
        paragraphs: [
          'Optional voiceprint recordings made during onboarding are stored locally in %LOCALAPPDATA%\\NovaVoiceAssistant\\voiceprint under user-only NTFS permissions and are never transmitted to a central biometric database by Nova.',
        ],
      },
    ],
  },
  {
    number: '06',
    id: 'marketing-consent',
    title: 'Marketing Consent',
    shortTitle: 'Marketing Consent',
    category: 'GDPR & Consent',
    icon: 'marketing',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Outlines our strict opt-in standard for release announcements, newsletters, and promotional communications, with instant preference withdrawal.',
    interactive: 'marketing',
    sections: [
      {
        heading: '1. Strict Opt-In Standard',
        paragraphs: [
          'Nova Voice Assistant includes zero in-app ads, trackers, or unsolicited promotional emails. We never pre-check marketing boxes or bundle promotional consent with software downloads.',
        ],
      },
      {
        heading: '2. Communication Channels & Unsubscribe',
        bullets: [
          'GitHub Releases: Following new builds via GitHub Watch/Releases is managed under your GitHub account notification settings.',
          'Optional Release Updates Preference: You may opt in or out below for browser-level update announcements, and withdraw consent at any time without affecting access to Nova.',
          `Direct Opt-Out: Email ${LEGAL_CONTACT_EMAIL} with subject "Unsubscribe / Withdraw Marketing Consent" to remove any email correspondence immediately.`,
        ],
      },
    ],
  },
  {
    number: '07',
    id: 'data-deletion',
    title: 'Data Deletion',
    shortTitle: 'Data Deletion',
    category: 'Data Lifecycle',
    icon: 'deletion',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Provides immediate self-service clearing of website browser state alongside step-by-step instructions to permanently erase all local desktop app artifacts.',
    interactive: 'deletion',
    sections: [
      {
        heading: '1. Erasing Website Browser Storage',
        paragraphs: [
          'Use the interactive purge control below to remove all Nova website localStorage keys (including consent preferences) from your current browser immediately.',
        ],
      },
      {
        heading: '2. Erasing Windows Desktop App Data',
        paragraphs: [
          'Uninstalling NovaVoiceAssistant-Setup.exe preserves your DPAPI vault by default so upgrades do not wipe your keys. To perform a complete erasure of credentials, rolling memory, voiceprints, and logs:',
        ],
        bullets: [
          'Close Nova Voice Assistant and verify agent.py / token_server.py are stopped.',
          'Delete the user-hardened directory: %LOCALAPPDATA%\\NovaVoiceAssistant (contains vault.dpapi, memory.json, voiceprint, and logs\\security.log).',
          'If running from source, delete local .env, nova_ui\\livekit.env, voice.json, and memory.json inside the repository folder.',
          'Revoke API keys directly in Google AI Studio, LiveKit Cloud, Groq, or Mistral dashboards if you are retiring the device.',
        ],
      },
    ],
  },
  {
    number: '08',
    id: 'data-retention',
    title: 'Data Retention',
    shortTitle: 'Data Retention',
    category: 'Data Lifecycle',
    icon: 'retention',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Specifies exact storage durations for DPAPI secrets, rolling conversation memory, voiceprints, screen frames, and security logs.',
    sections: [
      {
        heading: '1. Retention Schedule by Artifact',
        table: {
          columns: ['Artifact / Data Type', 'Location', 'Retention Period'],
          rows: [
            ['Encrypted API Keys (vault.dpapi)', '%LOCALAPPDATA%\\NovaVoiceAssistant', 'Retained until updated in Settings or deleted by user.'],
            ['Rolling Conversation Memory (memory.json)', '%LOCALAPPDATA%\\NovaVoiceAssistant', 'Bounded rolling window; overwritten automatically and deletable anytime.'],
            ['Voiceprint Samples', '%LOCALAPPDATA%\\NovaVoiceAssistant\\voiceprint', 'Retained locally until re-recorded or deleted by user.'],
            ['Screen & Camera Frames', 'In-memory / temporary capture buffer', 'Ephemeral during active Vision or Pilot turn; not persisted by Nova unless user saves a screenshot.'],
            ['Security Audit Log (logs\\security.log)', '%LOCALAPPDATA%\\NovaVoiceAssistant\\logs', 'Retained locally on disk for user diagnostics until rotated or deleted.'],
            ['Consent Preferences', 'Browser localStorage', 'Retained until cleared via Section 07 or browser site-data reset.'],
          ],
        },
      },
    ],
  },
  {
    number: '09',
    id: 'data-processing-agreements',
    title: 'Data Processing Agreements',
    shortTitle: 'DPAs',
    category: 'Data Lifecycle',
    icon: 'dpa',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Clarifies Controller/Processor roles for Nova Voice Assistant deployments and explains how organization users establish DPAs with underlying AI providers.',
    sections: [
      {
        heading: '1. Role Allocation in Self-Hosted / Desktop Mode',
        paragraphs: [
          'When you install Nova Voice Assistant on your own Windows workstation, you act as the Data Controller (or personal user) for prompts, screen captures, and tool outputs processed on your machine. The Nova maintainer does not access, host, or act as a cloud sub-processor of your desktop payloads.',
        ],
      },
      {
        heading: '2. Sub-Processor & Enterprise DPA Alignment',
        bullets: [
          'Google Gemini API: Covered by the Google Cloud / Gemini API Data Processing Addendum accepted under your Google Cloud or AI Studio billing project.',
          'LiveKit Cloud: Covered by LiveKit Cloud Terms and DPA for your LiveKit project or the shared Nova LiveKit backbone.',
          'Groq & Mistral AI: Governed by your respective commercial API DPAs when configured.',
          `Custom / Enterprise Requests: Organizations requiring written open-source compliance attestations or contributor DPAs may contact ${LEGAL_CONTACT_EMAIL}.`,
        ],
      },
    ],
  },
  {
    number: '10',
    id: 'third-party-disclosures',
    title: 'Third-Party Disclosures',
    shortTitle: 'Third-Party Disclosures',
    category: 'Security & Governance',
    icon: 'third-party',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Lists every external service, cloud API, and optional integration that Nova may communicate with depending on your configuration.',
    sections: [
      {
        heading: '1. External Services & Data Shared',
        table: {
          columns: ['Third Party', 'When Invoked', 'Data Transmitted'],
          rows: [
            ['Google Gemini API', 'Voice turns, text chat, Screen Vision, Pilot Mode', 'Audio stream, prompt text, active screen/camera frame (with your GOOGLE_API_KEY).'],
            ['LiveKit Cloud', 'Real-time WebRTC voice & lk.chat room transport', 'Encrypted WebRTC audio/control packets isolated by per-PC room ID (nova-<device_id>).'],
            ['Groq / Mistral AI', 'Optional user-configured fallback or routing', 'Prompt text when you supply GROQ_API_KEY or Mistral credentials.'],
            ['Gmail SMTP / WhatsApp', 'Only when you explicitly command email/message tools', 'Recipient, subject, message body, or media you instruct Nova to send.'],
            ['Website Analytics (Opt-In Only)', 'Only if you click "Accept analytics" and DNT is off', 'Page views and anonymized interaction events (GA4 / Plausible when configured).'],
            ['Local Ollama & Tesseract OCR', 'Offline or privacy-strict mode', 'Zero external disclosure; all inference stays on 127.0.0.1.'],
          ],
        },
      },
      {
        heading: '2. No Sale or Broker Sharing',
        paragraphs: [
          'We do not sell, rent, or trade user data, voice recordings, or screen captures to data brokers, advertisers, or third-party analytics firms.',
        ],
      },
    ],
  },
  {
    number: '11',
    id: 'data-security',
    title: 'Data Security',
    shortTitle: 'Data Security',
    category: 'Security & Governance',
    icon: 'security',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Documents the cryptographic, filesystem, network isolation, and release-integrity controls implemented across Nova Voice Assistant v2.1.',
    sections: [
      {
        heading: '1. Core Technical Controls (SECURITY.md)',
        bullets: [
          'Windows DPAPI Secret Vault (nova_ui/security_vault.py): API keys are encrypted at rest via CryptProtectData bound to the active Windows user SID in %LOCALAPPDATA%\\NovaVoiceAssistant\\vault.dpapi.',
          'User-Only NTFS ACLs: %LOCALAPPDATA%\\NovaVoiceAssistant is hardened with icacls to strip inherited permissions and block other local Windows accounts.',
          'Loopback-Only Bridge (nova_ui/token_server.py): Binds strictly to 127.0.0.1 with Host/Origin allowlist enforcement, Cache-Control: no-store headers, and optional Owner Lock (X-Nova-Owner-Key).',
          'Per-Device Room Isolation (nova_ui/nova_launcher.py): Generates a machine-specific device_id so LiveKit rooms never collide across installations.',
          'Signed Release Checksums: Every NovaVoiceAssistant-Setup.exe release publishes a verifiable SHA-256 digest.',
        ],
      },
      {
        heading: '2. Vulnerability Disclosure',
        paragraphs: [
          `Report suspected vulnerabilities privately via GitHub Security Advisories on Sachinxcode-01/Nova-Voice-Assistant or by emailing ${LEGAL_CONTACT_EMAIL}. Do not open public issues for security bugs.`,
        ],
      },
    ],
  },
  {
    number: '12',
    id: 'data-breach-procedures',
    title: 'Data Breach Procedures',
    shortTitle: 'Breach Procedures',
    category: 'Security & Governance',
    icon: 'breach',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Establishes incident response, containment, 72-hour regulatory notification workflows, and user remediation steps in the event of a security incident.',
    sections: [
      {
        heading: '1. Incident Classification & Containment',
        bullets: [
          'Detection & Triage: Upon receiving a report via GitHub Private Advisories or email, the maintainer assesses affected versions, components (DPAPI vault, loopback bridge, release artifacts), and severity within 24 hours.',
          'Containment: Compromised release binaries or leaked backbone credentials are immediately revoked, replaced, and flagged in GitHub Security Advisories.',
          'Local Audit Trail: Users can inspect %LOCALAPPDATA%\\NovaVoiceAssistant\\logs\\security.log for unexpected access or configuration changes on their local host.',
        ],
      },
      {
        heading: '2. Notification Timeline (GDPR Articles 33–34)',
        paragraphs: [
          'Where a personal data breach affects infrastructure under project control and poses a risk to individuals, the maintainer commits to notifying relevant supervisory authorities within 72 hours of confirmation and issuing a public Security Advisory and release patch note for affected users without undue delay.',
        ],
      },
      {
        heading: '3. Immediate User Remediation Checklist',
        bullets: [
          'Rotate your GOOGLE_API_KEY, GROQ_API_KEY, and LiveKit credentials if a local host compromise is suspected.',
          'Enable Owner Lock (NOVA_OWNER_LOCK=1) and set a strong X-Nova-Owner-Key in Nova Settings.',
          'Verify NovaVoiceAssistant-Setup.exe SHA-256 against the official v2.1 checksum before reinstalling.',
        ],
      },
    ],
  },
  {
    number: '13',
    id: 'intellectual-property',
    title: 'Intellectual Property',
    shortTitle: 'Intellectual Property',
    category: 'Licensing & Billing',
    icon: 'ip',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Clarifies copyright ownership, MIT source permissions, trademark usage for Nova Voice Assistant, and user ownership of generated outputs.',
    sections: [
      {
        heading: '1. Copyright & Project Ownership',
        paragraphs: [
          'Nova Voice Assistant source code and original assets are Copyright (c) 2026 Sachin (Sachinxcode-01) and licensed under the MIT License (LICENSE).',
        ],
      },
      {
        heading: '2. Brand, Assets & User Outputs',
        bullets: [
          'Permitted Reuse: You may fork, modify, and redistribute the codebase in accordance with the MIT License provided the copyright and permission notice are preserved.',
          'Attribution & Trademarks: Do not misrepresent forks or modified binaries as official releases signed or distributed by Sachin (Sachinxcode-01).',
          'User Content Ownership: You retain full ownership of all code, documents, spreadsheets, emails, and images you create or automate with Nova.',
        ],
      },
    ],
  },
  {
    number: '14',
    id: 'open-source-licences',
    title: 'Open-Source Licences',
    shortTitle: 'Open-Source Licences',
    category: 'Licensing & Billing',
    icon: 'oss',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Full attribution of the MIT project license and bundled Python, Frontend, and external open-source dependencies documented in THIRD_PARTY_LICENSES.md.',
    sections: [
      {
        heading: '1. Project License',
        paragraphs: [
          'Nova Voice Assistant is licensed under the MIT License. All third-party packages remain governed by their respective upstream licenses.',
        ],
      },
      {
        heading: '2. Key Python & Desktop Runtime Packages',
        table: {
          columns: ['Package / Tool', 'Version', 'License'],
          rows: [
            ['aiohttp', '3.13.5', 'Apache-2.0 AND MIT'],
            ['google-genai', '2.5.0', 'Apache-2.0'],
            ['livekit / livekit-agents / livekit-plugins-google', '1.1.8 / 1.5.11', 'Apache-2.0'],
            ['mistralai', '2.4.5', 'Apache-2.0'],
            ['opencv-python / pytesseract / requests', '4.13.0.92 / 0.3.13 / 2.34.2', 'Apache-2.0'],
            ['mss / ollama / openpyxl / pdfplumber / python-docx', 'Various', 'MIT'],
            ['pandas / psutil / python-dotenv / pywinauto', 'Various', 'BSD-3-Clause'],
            ['pyinstaller', '6.20.0', 'GPL-2.0-or-later WITH Bootloader-exception'],
            ['pywin32', '311', 'PSF-2.0'],
          ],
        },
      },
      {
        heading: '3. Frontend, HUD & Build Tooling',
        table: {
          columns: ['Package / Tool', 'Version', 'License'],
          rows: [
            ['react / react-dom (Landing)', '19.3.1', 'MIT'],
            ['gsap / @gsap/react (Landing)', '3.15.1 / 2.1.2', 'Standard GSAP License / MIT'],
            ['lucide-react / lucide-solid', '1.94.0 / 0.487.0', 'ISC'],
            ['solid-js / three / tailwindcss / vite', '1.9.21 / 0.175.0 / 4.3.5 / 6.4.6', 'MIT'],
            ['@mediapipe/tasks-vision / livekit-client / typescript', '0.10.35 / 2.26.3 / 5.9.3', 'Apache-2.0'],
            ['@tauri-apps/api & @tauri-apps/cli', '2.13.0 / 2.13.1', 'Apache-2.0 OR MIT'],
            ['Tesseract OCR / Inno Setup 7', 'External / Build-time', 'Apache-2.0 / Inno Setup License'],
          ],
        },
      },
    ],
  },
  {
    number: '15',
    id: 'payment-subscription-terms',
    title: 'Payment & Subscription Terms',
    shortTitle: 'Payment & Subscriptions',
    category: 'Licensing & Billing',
    icon: 'payment',
    effectiveDate: LEGAL_EFFECTIVE_DATE,
    summary:
      'Clarifies Nova Voice Assistant’s free open-source distribution model, BYOK third-party AI API billing, and terms for any optional future commercial plans.',
    sections: [
      {
        heading: '1. Free Open-Source Distribution ($0)',
        paragraphs: [
          'Nova Voice Assistant v2.1 is distributed free of charge under the MIT License with zero ads, trackers, or software paywalls. Downloading the Windows installer or source code creates no subscription or recurring billing obligation to Nova.',
        ],
      },
      {
        heading: '2. Bring-Your-Own-Key (BYOK) Provider Charges',
        paragraphs: [
          'Cloud inference providers (Google Gemini API, Groq, Mistral AI, or custom LiveKit Cloud tiers) bill you directly according to the quotas, free-tier allowances, and pricing schedules on your own provider accounts. Nova has no access to your payment methods and cannot issue refunds for third-party API consumption.',
        ],
      },
      {
        heading: '3. Optional Future Pro / Hosted Services Framework',
        bullets: [
          'Transparent Pricing & Renewal: Should optional hosted add-ons or commercial support subscriptions be introduced in the future, pricing, billing cycle, and auto-renewal terms will be clearly displayed prior to checkout.',
          'Cancellation & Refunds: Any future paid plan will support self-service cancellation before renewal and statutory cooling-off / refund rights where applicable under consumer protection law.',
          `Billing Inquiries: Contact ${LEGAL_CONTACT_EMAIL} for licensing, sponsorship, or commercial support questions.`,
        ],
      },
    ],
  },
];
