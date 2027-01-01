import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ArrowUp, MessageCircle, X } from 'lucide-react';
import { CONTACT_EMAIL, CONTACT_ISSUES_URL } from '../data/novaData';
import { trackEvent } from '../utils/analytics';
import { askNova, isAiChatConfigured, type ChatTurn } from '../utils/chatApi';
import type { AppRoute } from '../utils/routing';
import { ChatMarkdown } from './ChatMarkdown';

interface ChatAction {
  label: string;
  hash?: string;
  href?: string;
}

interface ChatMessage {
  id: string;
  from: 'bot' | 'user';
  text: string;
  actions?: ChatAction[];
}

interface KnowledgeEntry {
  id: string;
  keywords: string[];
  answer: string;
  actions?: ChatAction[];
}

const KNOWLEDGE_BASE: KnowledgeEntry[] = [
  {
    id: 'install',
    keywords: ['download', 'install', 'installer', 'setup', 'exe', 'get started', 'windows'],
    answer:
      'Download NovaVoiceAssistant-Setup.exe (263.5 MB) for Windows 10/11 x64 from the install section. Run it, finish the 6-step wizard, and add your GOOGLE_API_KEY. The installer needs no Python or Node.js.',
    actions: [
      { label: 'Go to Download', hash: '#install' },
      { label: 'Setup guide', hash: '#setup' },
    ],
  },
  {
    id: 'api-key',
    keywords: ['api', 'key', 'google_api_key', 'gemini', 'token', 'secret', 'credential'],
    answer:
      'Get a key from Google AI Studio. Paste it in the first-run wizard or the Settings drawer. Nova encrypts it with Windows DPAPI in vault.dpapi under your Windows account. You can also set GOOGLE_API_KEY as a Windows environment variable. Never share the key or commit it to Git.',
    actions: [{ label: 'Setup guide', hash: '#setup' }],
  },
  {
    id: 'offline',
    keywords: ['offline', 'internet', 'network', 'ollama', 'local', 'wifi', 'no connection'],
    answer:
      'Live voice and Gemini screen analysis need internet. When offline, Nova falls back to local Ollama for text and vision, and Tesseract OCR for screen text. Local tools like files, Excel, VS Code, and reminders keep working without internet.',
  },
  {
    id: 'requirements',
    keywords: ['requirement', 'system', 'ram', 'cpu', 'gpu', 'python', 'node', 'spec', 'pc', 'hardware'],
    answer:
      'Windows 10 or 11 x64. The installer needs no Python or Node.js. To run from source, use Python 3.10+ and Node.js 18+. Ollama is optional for local AI, and Tesseract-OCR is optional for OCR screen clicks.',
  },
  {
    id: 'uninstall',
    keywords: ['uninstall', 'remove', 'delete', 'clean up'],
    answer:
      'Close Nova from the system tray. Open Settings > Apps > Installed apps, select Nova Voice Assistant, and click Uninstall. Then delete %LOCALAPPDATA%\\NovaVoiceAssistant to remove the vault, memory, voiceprint, and logs. Remove GOOGLE_API_KEY from environment variables if you added it.',
  },
  {
    id: 'tools',
    keywords: ['tool', 'tools', '433', '426', '375', '242', '201', 'automation', 'feature', 'capability', 'vscode', 'excel', 'whatsapp', 'instagram', 'reels', 'cricket', 'pdf', 'rag', 'maps', 'shopping', 'sing', 'summarizer', 'summary', 'video', 'flashcard', 'antigravity', 'what can'],
    answer:
      'Nova has 433 tools across 14 suites: Instagram Voice Control (reels, likes, comments, share, DMs), Live Cricket Scores & Alerts, Follow Me PC-to-Phone Handoff, Universal & Video AI Summarizers (PDF, photo, audio, DOCX, Excel, PPTX, YouTube, code), SM-2 Flashcards, Antigravity IDE/CLI & VS Code, Windows/Pilot UI, Widget Forge, 31-tool PDF Suite, FFmpeg Media & Singing Studio, Screen/Camera Vision, Local Hybrid RAG, Continuity & Remote, Maps 3D, Shopping Co-Pilot, and Security/Voice ID.',
    actions: [{ label: 'Explore 433 tools', hash: '#tools' }],
  },
  {
    id: 'voices',
    keywords: ['voice', 'voices', 'profile', 'charon', 'aoede', 'kore', 'puck', 'fenrir', 'zephyr', 'leda', 'orus', 'audio', 'language', 'hindi', 'hinglish', 'kannada', 'emotion', 'night mode', 'mood'],
    answer:
      'Nova uses Gemini 3.1 Flash Live (default locked voice Leda) with 8 voice profiles, speaking English, Hindi, Hinglish, and Kannada. It includes a real-time Emotion Engine, Human Presence (greetings, resume, repair, day rhythm, recap), and automatic Night Mode (22:00–00:00).',
    actions: [{ label: 'Hear voice samples', hash: '#onboarding-heading' }],
  },
  {
    id: 'remote',
    keywords: ['remote', 'phone', 'continuity', 'lan', 'qr', 'telegram', 'whatsapp', 'rag', 'knowledge', 'maps', 'shopping', 'roast', 'sing'],
    answer:
      'Nova includes a local LAN Continuity Bridge (QR, TLS, SSE, offline PWA, per-device revoke) plus owner-only Telegram/WhatsApp remote PC control with OTP/button safety approvals, local hybrid RAG search (FastEmbed + LanceDB), Google Maps 3D flyovers, and Flipkart/Amazon.in/AJIO shopping search with hard checkout blocks.',
    actions: [{ label: 'Explore 433 tools', hash: '#tools' }],
  },
  {
    id: 'security',
    keywords: ['security', 'privacy', 'safe', 'data', 'vault', 'dpapi', 'permission', 'track'],
    answer:
      'Keys are encrypted with Windows DPAPI in vault.dpapi under your user account, and NTFS permissions lock the folder to you. The local bridge only listens on 127.0.0.1. Nova only sends data to the AI providers you configure.',
    actions: [
      { label: 'Security details', hash: '#security' },
      { label: 'Legal & privacy', hash: '#legal' },
    ],
  },
  {
    id: 'mobile',
    keywords: ['mobile', 'android', 'ios', 'phone', 'tablet', 'apk', 'kotlin'],
    answer:
      'Nova for Android (v2.2.2, Kotlin + Jetpack Compose, Android 11+ API 30-35) is built in nova_kotlin/ with Gemini Live (Leda), optional offline Vosk "Hey Nova" wake word, floating orb overlay, on-device Face/Voice/PIN Owner ID, WhatsApp search & auto-send, call assistant, Help Nova SOS, cricket alerts, and 100+ Android tools. Build the APK from source in nova_kotlin/ or request access via the contact form; iOS is still planned.',
    actions: [{ label: 'Mobile overview', hash: '#mobile' }],
  },
  {
    id: 'license',
    keywords: ['price', 'cost', 'free', 'paid', 'license', 'mit', 'subscription', 'buy'],
    answer:
      'Nova is free and open source under the MIT License. You only need your own GOOGLE_API_KEY, and Google\'s free tier may cover normal use.',
  },
  {
    id: 'source',
    keywords: ['source', 'github', 'repo', 'code', 'build', 'developer', 'contribute'],
    answer:
      'The source code is on GitHub at Sachinxcode-01/Nova-Voice-Assistant. To run from source, use Python 3.10+ and Node.js 18+, then follow the setup guide.',
    actions: [
      { label: 'Setup guide', hash: '#setup' },
      { label: 'Open GitHub', href: 'https://github.com/Sachinxcode-01/Nova-Voice-Assistant' },
    ],
  },
  {
    id: 'usage',
    keywords: ['use', 'command', 'shortcut', 'space', 'esc', 'pilot', 'how to use', 'controls', 'mute'],
    answer:
      'Press Space to mute or unmute the mic. Speak anytime to interrupt Nova mid-sentence. Press Esc twice to stop Pilot Mode. Ask about your screen to run vision analysis.',
    actions: [{ label: 'Usage guide', hash: '#setup' }],
  },
  {
    id: 'contact',
    keywords: ['contact', 'support', 'help', 'bug', 'issue', 'email', 'report', 'problem', 'error', 'not working', 'broken'],
    answer: `For setup help or bug reports, email ${CONTACT_EMAIL} or open a GitHub issue. For security reports, use the private GitHub advisory.`,
    actions: [
      { label: 'Contact form', hash: '#contact' },
      { label: 'GitHub issues', href: CONTACT_ISSUES_URL },
    ],
  },
];

const QUICK_PROMPTS = [
  'How do I install Nova?',
  'How do I set up my API key?',
  'Does it work offline?',
  'What are the 433 tools?',
];

const AI_ENABLED = isAiChatConfigured();

const WELCOME_MESSAGE: ChatMessage = {
  id: 'welcome',
  from: 'bot',
  text: AI_ENABLED
    ? "Hi! I'm Nova Assistant. Ask me anything about Nova: setup, the API key, offline use, tools, voices, security, mobile, or uninstall."
    : "Hi! I'm Nova's on-site guide. Ask me about setup, the API key, offline use, tools, voices, security, mobile, or uninstall.",
  actions: [{ label: 'Frequently asked questions', hash: '#faq' }],
};

function findAnswer(input: string): KnowledgeEntry {
  const q = input.toLowerCase();
  let best: KnowledgeEntry | null = null;
  let bestScore = 0;

  for (const entry of KNOWLEDGE_BASE) {
    let score = 0;
    for (const keyword of entry.keywords) {
      if (q.includes(keyword)) {
        score += keyword.includes(' ') ? 2 : 1;
      }
    }
    if (score > bestScore) {
      bestScore = score;
      best = entry;
    }
  }

  if (best) return best;

  return {
    id: 'fallback',
    keywords: [],
    answer:
      "I'm a simple on-site guide, so I may not know that. Try asking about setup, the API key, offline use, tools, voices, security, mobile, or uninstall. For anything else, use the contact form.",
    actions: [
      { label: 'Contact form', hash: '#contact' },
      { label: 'FAQ', hash: '#faq' },
    ],
  };
}

interface ChatWidgetProps {
  route: AppRoute;
  onNavigate: (route: AppRoute, hash?: string) => void;
}

export function ChatWidget({ route, onNavigate }: ChatWidgetProps) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([WELCOME_MESSAGE]);
  const [input, setInput] = useState('');
  const [typing, setTyping] = useState(false);
  const listRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const replyTimerRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const counterRef = useRef(0);

  useEffect(() => {
    return () => {
      if (replyTimerRef.current !== null) {
        window.clearTimeout(replyTimerRef.current);
      }
      abortRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    if (open) {
      window.requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  useEffect(() => {
    const el = listRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [messages, typing, open]);

  useEffect(() => {
    if (!open) return undefined;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open]);

  const nextId = (prefix: string) => {
    counterRef.current += 1;
    return `${prefix}-${counterRef.current}`;
  };

  const sendLocalAnswer = (text: string, delayMs: number) => {
    if (replyTimerRef.current !== null) {
      window.clearTimeout(replyTimerRef.current);
    }
    replyTimerRef.current = window.setTimeout(() => {
      const entry = findAnswer(text);
      setMessages((prev) => [
        ...prev,
        {
          id: nextId('bot'),
          from: 'bot',
          text: entry.answer,
          actions: entry.actions,
        },
      ]);
      setTyping(false);
      trackEvent('chatbot_reply_shown', { topic: entry.id });
    }, delayMs);
  };

  const sendMessage = async (raw: string) => {
    const text = raw.trim();
    if (!text || typing) return;

    setInput('');
    const userMessage: ChatMessage = { id: nextId('user'), from: 'user', text };
    setMessages((prev) => [...prev, userMessage]);
    trackEvent('chatbot_message_sent', { length: text.length });
    setTyping(true);

    if (!AI_ENABLED) {
      sendLocalAnswer(text, 420);
      return;
    }

    const history: ChatTurn[] = [...messages, userMessage]
      .filter((m) => m.id !== 'welcome')
      .map((m) => ({
        role: m.from === 'user' ? 'user' : 'assistant',
        content: m.text,
      }));

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const reply = await askNova(history, controller.signal);
      setMessages((prev) => [...prev, { id: nextId('bot'), from: 'bot', text: reply }]);
      setTyping(false);
      trackEvent('chatbot_reply_shown', { topic: 'ai' });
    } catch {
      if (controller.signal.aborted) return;
      const entry = findAnswer(text);
      setMessages((prev) => [
        ...prev,
        {
          id: nextId('bot'),
          from: 'bot',
          text: `The live assistant is unavailable right now, so here is a quick answer from the site guide.\n\n${entry.answer}`,
          actions: entry.actions,
        },
      ]);
      setTyping(false);
      trackEvent('chatbot_ai_error');
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    sendMessage(input);
  };

  const handleQuickPrompt = (prompt: string) => {
    trackEvent('chatbot_quick_reply', { prompt });
    sendMessage(prompt);
  };

  const handleAction = (action: ChatAction) => {
    trackEvent('chatbot_action_click', { label: action.label });
    if (action.href) {
      window.open(action.href, '_blank', 'noopener,noreferrer');
      return;
    }
    if (!action.hash) return;
    setOpen(false);
    if (route !== '/') {
      onNavigate('/', action.hash);
      return;
    }
    const el = document.querySelector(action.hash);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  const handleToggle = () => {
    setOpen((prev) => {
      const next = !prev;
      if (next) {
        trackEvent('chatbot_open');
      }
      return next;
    });
  };

  return (
    <div className="chat-widget">
      {open && (
        <div
          className="chat-panel"
          role="dialog"
          aria-modal="false"
          aria-label="Nova on-site assistant"
        >
          <div className="chat-panel__head">
            <div className="chat-panel__title-group">
              <span className="chat-panel__avatar" aria-hidden="true">
                <MessageCircle size={16} strokeWidth={1.9} />
              </span>
              <div>
                <div className="chat-panel__title">Nova Assistant</div>
                <div className="chat-panel__sub">
                  {AI_ENABLED ? 'AI assistant · powered by Gemini' : 'On-site guide · instant answers'}
                </div>
              </div>
            </div>
            <button
              type="button"
              className="chat-panel__close"
              aria-label="Close chat"
              onClick={() => setOpen(false)}
            >
              <X size={17} strokeWidth={1.9} aria-hidden="true" />
            </button>
          </div>

          <div className="chat-panel__messages" ref={listRef} aria-live="polite">
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`chat-msg ${msg.from === 'user' ? 'chat-msg--user' : 'chat-msg--bot'}`}
              >
                <div
                  className={`chat-msg__bubble ${msg.from === 'bot' ? 'chat-msg__bubble--md' : ''}`}
                >
                  {msg.from === 'bot' ? <ChatMarkdown text={msg.text} /> : msg.text}
                </div>
                {msg.actions && msg.actions.length > 0 && (
                  <div className="chat-msg__actions">
                    {msg.actions.map((action) => (
                      <button
                        key={action.label}
                        type="button"
                        className="chat-msg__action"
                        onClick={() => handleAction(action)}
                      >
                        {action.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
            {typing && (
              <div className="chat-msg chat-msg--bot">
                <div className="chat-msg__bubble chat-msg__bubble--typing" aria-label="Nova is typing">
                  <span />
                  <span />
                  <span />
                </div>
              </div>
            )}
          </div>

          <div className="chat-panel__prompts" aria-label="Suggested questions">
            {QUICK_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                className="chat-prompt-chip"
                onClick={() => handleQuickPrompt(prompt)}
                disabled={typing}
              >
                {prompt}
              </button>
            ))}
          </div>

          <form className="chat-panel__form" onSubmit={handleSubmit}>
            <input
              ref={inputRef}
              type="text"
              className="chat-panel__input"
              placeholder="Ask about setup, tools, or security..."
              aria-label="Ask Nova a question"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              disabled={typing}
            />
            <button
              type="submit"
              className="chat-panel__send"
              aria-label="Send message"
              disabled={!input.trim() || typing}
            >
              <ArrowUp size={16} strokeWidth={2} aria-hidden="true" />
            </button>
          </form>
        </div>
      )}

      <button
        type="button"
        className="chat-launcher"
        aria-label={open ? 'Close Nova assistant' : 'Open Nova assistant'}
        aria-expanded={open}
        onClick={handleToggle}
      >
        {open ? (
          <X size={20} strokeWidth={1.9} aria-hidden="true" />
        ) : (
          <MessageCircle size={20} strokeWidth={1.9} aria-hidden="true" />
        )}
        <span className="chat-launcher__label">{open ? 'Close' : 'Ask Nova'}</span>
      </button>
    </div>
  );
}
