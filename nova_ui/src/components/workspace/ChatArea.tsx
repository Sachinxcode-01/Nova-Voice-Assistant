import { ArrowUp, Check, Copy, Mic, Search, Sparkles, Square } from 'lucide-solid';
import { For, Show, createMemo, createSignal, onCleanup } from 'solid-js';
import { copyText } from '../../lib/clipboard';
import { ultronStore } from '../../state/ultronStore';
import { MarkdownMessage } from './MarkdownMessage';

function timeGreeting(): string {
  const h = new Date().getHours();
  if (h < 12) return 'Good morning';
  if (h < 17) return 'Good afternoon';
  return 'Good evening';
}

function MessageBubble(props: { role: 'user' | 'assistant'; text: string }) {
  const [copied, setCopied] = createSignal(false);
  let timer: number | undefined;

  onCleanup(() => window.clearTimeout(timer));

  const isUser = () => props.role === 'user';

  const handleCopy = async () => {
    const ok = await copyText(props.text);
    if (!ok) return;
    setCopied(true);
    window.clearTimeout(timer);
    timer = window.setTimeout(() => setCopied(false), 1600);
  };

  return (
    <div class={`ws-msg ${isUser() ? 'ws-msg--user' : 'ws-msg--assistant'}`}>
      <div class="ws-msg__bubble">
        <Show when={!isUser()} fallback={<span class="ws-msg__plain">{props.text}</span>}>
          <MarkdownMessage text={props.text} />
        </Show>
      </div>
      <button
        type="button"
        class="ws-msg__copy"
        onClick={handleCopy}
        aria-label={copied() ? 'Message copied' : 'Copy message'}
        title="Copy message"
      >
        <Show when={copied()} fallback={<Copy size={13} />}>
          <Check size={13} />
        </Show>
        <span>{copied() ? 'Copied' : 'Copy'}</span>
      </button>
    </div>
  );
}

export function ChatArea() {
  const [text, setText] = createSignal('');
  const isMac = typeof navigator !== 'undefined' && /Mac/i.test(navigator.platform);
  const modKey = isMac ? '⌘K' : 'Ctrl+K';

  const assistantName = createMemo(() => (ultronStore.settings().assistantName || 'Nova').trim() || 'Nova');
  const creatorName = createMemo(() => (ultronStore.settings().createdBy || 'Sachin').trim() || 'Sachin');
  const ownerName = createMemo(() => (ultronStore.settings().ownerName || creatorName()).trim() || 'Sachin');

  const activeThread = createMemo(() =>
    ultronStore.chats().find((c) => c.id === ultronStore.activeChatId()) ?? ultronStore.chats()[0],
  );

  const isBusy = () => ultronStore.phase() === 'thinking' || ultronStore.phase() === 'speaking';

  const submit = () => {
    const val = text().trim();
    if (!val) return;
    setText('');
    const tid = activeThread()?.id ?? 'thread-1';
    ultronStore.appendChatMessage(tid, 'user', val);
    ultronStore.sendWs('workspace_chat', {
      threadId: tid,
      text: val,
      model: ultronStore.selectedModel().id,
      deepResearch: ultronStore.deepResearch(),
    });
  };

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  return (
    <div style={{ flex: 1, display: 'flex', 'flex-direction': 'column', 'min-height': 0, position: 'relative', 'z-index': 2 }}>
      {/* Messages or Greeting */}
      <div style={{ flex: 1, 'overflow-y': 'auto', padding: '24px 20px', display: 'flex', 'flex-direction': 'column', 'align-items': 'center' }}>
        <Show
          when={(activeThread()?.messages.length ?? 0) > 0}
          fallback={
            <div style={{ 'max-width': '640px', margin: 'auto', 'text-align': 'center', display: 'flex', 'flex-direction': 'column', 'align-items': 'center', gap: '16px' }}>
              <h1 class="ws-display" style={{ margin: 0, 'font-size': '34px', 'font-weight': 700 }}>
                {timeGreeting()}
              </h1>
              <p style={{ margin: 0, color: 'var(--color-text-secondary)', 'font-size': '15px' }}>
                {`Ask anything. ${assistantName()} Voice Assistant — built by ${creatorName()} (Creator & Owner: ${ownerName()}).`}
              </p>

              <div style={{ display: 'flex', gap: '10px', 'flex-wrap': 'wrap', 'justify-content': 'center', 'margin-top': '6px' }}>
                <button
                  type="button"
                  onClick={() => ultronStore.navigate('/data-sources')}
                  style={{
                    padding: '9px 14px',
                    'border-radius': '10px',
                    border: '1px solid var(--color-border)',
                    background: 'var(--color-surface)',
                    color: 'var(--color-text)',
                    'font-size': '13px',
                    cursor: 'pointer',
                  }}
                >
                  Connect Data Sources
                </button>
                <button
                  type="button"
                  onClick={() => ultronStore.navigate('/agents')}
                  style={{
                    padding: '9px 14px',
                    'border-radius': '10px',
                    border: '1px solid var(--color-border)',
                    background: 'var(--color-surface)',
                    color: 'var(--color-text)',
                    'font-size': '13px',
                    cursor: 'pointer',
                  }}
                >
                  Set Up Messaging Channels
                </button>
              </div>
            </div>
          }
        >
          <div style={{ width: '100%', 'max-width': '760px', display: 'flex', 'flex-direction': 'column', gap: '14px' }}>
            <For each={activeThread()?.messages ?? []}>
              {(m) => <MessageBubble role={m.role} text={m.text} />}
            </For>
          </div>
        </Show>
      </div>

      {/* Composer */}
      <div style={{ width: '100%', 'max-width': '780px', margin: '0 auto', padding: '0 16px 18px' }}>
        <div
          style={{
            border: '1px solid var(--color-border)',
            'border-radius': '16px',
            background: 'var(--color-surface)',
            padding: '10px 12px',
            'box-shadow': '0 12px 32px rgba(0,0,0,0.18)',
          }}
        >
          <div style={{ display: 'flex', 'align-items': 'center', gap: '8px', 'margin-bottom': '6px' }}>
            <button
              type="button"
              aria-pressed={ultronStore.deepResearch()}
              onClick={() => ultronStore.setDeepResearch(!ultronStore.deepResearch())}
              style={{
                display: 'inline-flex',
                'align-items': 'center',
                gap: '5px',
                padding: '4px 10px',
                'border-radius': '999px',
                border: '1px solid var(--color-border)',
                background: ultronStore.deepResearch()
                  ? 'color-mix(in srgb, var(--color-accent) 18%, transparent)'
                  : 'transparent',
                color: ultronStore.deepResearch() ? 'var(--color-accent)' : 'var(--color-text-secondary)',
                'font-size': '12px',
                cursor: 'pointer',
              }}
            >
              <Sparkles size={12} />
              <span>Deep Research</span>
            </button>
          </div>

          <div style={{ display: 'flex', 'align-items': 'flex-end', gap: '8px' }}>
            <textarea
              rows={1}
              value={text()}
              onInput={(e) => setText(e.currentTarget.value)}
              onKeyDown={onKeyDown}
              placeholder={
                ultronStore.selectedModel()
                  ? `Message ${assistantName()}...`
                  : `Pick a model first (${modKey})...`
              }
              style={{
                flex: 1,
                border: 'none',
                outline: 'none',
                resize: 'none',
                background: 'transparent',
                color: 'var(--color-text)',
                'font-size': '14.5px',
                'line-height': 1.45,
                padding: '6px 4px',
              }}
            />

            <button
              type="button"
              aria-label="Voice mode"
              onClick={() => ultronStore.navigate('/ultron')}
              style={{
                width: '36px',
                height: '36px',
                'border-radius': '10px',
                border: '1px solid var(--color-border)',
                background: 'var(--color-bg-secondary)',
                color: 'var(--color-text)',
                display: 'inline-flex',
                'align-items': 'center',
                'justify-content': 'center',
                cursor: 'pointer',
              }}
            >
              <Mic size={16} />
            </button>

            <button
              type="button"
              aria-label={isBusy() ? 'Stop' : 'Send'}
              onClick={isBusy() ? () => ultronStore.interruptAssistant() : submit}
              disabled={!isBusy() && !text().trim()}
              style={{
                width: '36px',
                height: '36px',
                'border-radius': '10px',
                border: 'none',
                background: 'var(--color-accent)',
                color: '#070203',
                display: 'inline-flex',
                'align-items': 'center',
                'justify-content': 'center',
                cursor: 'pointer',
                opacity: !isBusy() && !text().trim() ? 0.4 : 1,
              }}
            >
              <Show when={isBusy()} fallback={<ArrowUp size={16} />}>
                <Square size={14} />
              </Show>
            </button>
          </div>
        </div>
        <div class="ws-mono" style={{ 'text-align': 'center', 'font-size': '11px', color: 'var(--color-text-tertiary)', 'margin-top': '6px' }}>
          Enter to send · Shift+Enter for new line
        </div>
      </div>
    </div>
  );
}

export function CommandPalette() {
  const [tab, setTab] = createSignal<'installed' | 'catalogue' | 'cloud'>('cloud');
  const [q, setQ] = createSignal('');

  const filtered = createMemo(() =>
    ultronStore.availableModels().filter((m) => {
      if (m.kind !== tab()) return false;
      const query = q().trim().toLowerCase();
      return !query || m.name.toLowerCase().includes(query) || m.provider.toLowerCase().includes(query);
    }),
  );

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        'z-index': 60,
        background: 'rgba(0,0,0,0.55)',
        'backdrop-filter': 'blur(6px)',
        display: 'grid',
        'place-items': 'center',
        padding: '16px',
      }}
      onClick={() => ultronStore.setCommandPaletteOpen(false)}
    >
      <div
        onClick={(e) => e.stopPropagation()}
        style={{
          width: 'min(560px, 100%)',
          background: 'var(--color-surface)',
          border: '1px solid var(--color-border)',
          'border-radius': '16px',
          padding: '16px',
          'box-shadow': '0 24px 70px rgba(0,0,0,0.5)',
        }}
      >
        <div style={{ display: 'flex', 'align-items': 'center', gap: '8px', padding: '6px 10px', 'border-radius': '10px', border: '1px solid var(--color-border)', 'margin-bottom': '12px' }}>
          <Search size={15} style={{ color: 'var(--color-text-tertiary)' }} />
          <input
            type="text"
            autofocus
            placeholder="Select a model..."
            value={q()}
            onInput={(e) => setQ(e.currentTarget.value)}
            style={{ flex: 1, border: 'none', outline: 'none', background: 'transparent', color: 'var(--color-text)', 'font-size': '14px' }}
          />
        </div>

        <div style={{ display: 'flex', gap: '6px', 'margin-bottom': '12px' }}>
          <For each={(['installed', 'catalogue', 'cloud'] as const)}>
            {(t) => (
              <button
                type="button"
                onClick={() => setTab(t)}
                style={{
                  padding: '6px 12px',
                  'border-radius': '8px',
                  border: '1px solid var(--color-border)',
                  background: tab() === t ? 'var(--color-accent)' : 'transparent',
                  color: tab() === t ? '#070203' : 'var(--color-text-secondary)',
                  'font-size': '12.5px',
                  'font-weight': 600,
                  'text-transform': 'capitalize',
                  cursor: 'pointer',
                }}
              >
                {t === 'catalogue' ? 'Catalogue' : t === 'installed' ? 'Installed' : 'Cloud'}
              </button>
            )}
          </For>
        </div>

        <div style={{ display: 'flex', 'flex-direction': 'column', gap: '6px', 'max-height': '280px', 'overflow-y': 'auto' }}>
          <For each={filtered()}>
            {(m) => (
              <button
                type="button"
                onClick={() => {
                  ultronStore.setSelectedModel(m);
                  ultronStore.setCommandPaletteOpen(false);
                }}
                style={{
                  display: 'flex',
                  'align-items': 'center',
                  'justify-content': 'space-between',
                  padding: '10px 12px',
                  'border-radius': '10px',
                  border: '1px solid var(--color-border)',
                  background: ultronStore.selectedModel().id === m.id ? 'color-mix(in srgb, var(--color-accent) 14%, transparent)' : 'var(--color-bg-secondary)',
                  color: 'var(--color-text)',
                  cursor: 'pointer',
                  'text-align': 'left',
                }}
              >
                <div>
                  <div style={{ 'font-weight': 600, 'font-size': '13.5px' }}>{m.name}</div>
                  <div style={{ 'font-size': '12px', color: 'var(--color-text-secondary)' }}>{m.provider}</div>
                </div>
                <Show when={m.badge}>
                  <span class="ws-mono" style={{ 'font-size': '11px', padding: '2px 7px', 'border-radius': '999px', border: '1px solid var(--color-border)', color: 'var(--color-accent)' }}>
                    {m.badge}
                  </span>
                </Show>
              </button>
            )}
          </For>
        </div>
      </div>
    </div>
  );
}
