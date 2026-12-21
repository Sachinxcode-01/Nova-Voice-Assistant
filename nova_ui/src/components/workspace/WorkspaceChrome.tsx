import {
  AudioLines,
  Bell,
  Bot,
  Check,
  Database,
  FileText,
  LayoutDashboard,
  MessageSquare,
  Monitor,
  Moon,
  PanelLeft,
  Plus,
  Rocket,
  Search,
  Settings,
  ShieldCheck,
  Sparkles,
  Sun,
  User,
  X,
} from 'lucide-solid';
import { For, Show, createMemo, createSignal } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';
import type { RoutePath, WorkspaceTheme } from '../../types/ultron';
import { NovaLogoSvg } from './NovaLogoSvg';

const NAV_ITEMS: { label: string; route: RoutePath; icon: typeof MessageSquare }[] = [
  { label: 'Chat', route: '/', icon: MessageSquare },
  { label: 'Voice Mode', route: '/ultron', icon: AudioLines },
  { label: 'Dashboard', route: '/dashboard', icon: LayoutDashboard },
  { label: 'Data Sources', route: '/data-sources', icon: Database },
  { label: 'Agents', route: '/agents', icon: Bot },
  { label: 'Logs', route: '/logs', icon: FileText },
  { label: 'Settings', route: '/settings', icon: Settings },
  { label: 'Privacy & Terms', route: '/privacy', icon: ShieldCheck },
  { label: 'Get Started', route: '/get-started', icon: Rocket },
  { label: 'Profile', route: '/profile', icon: User },
];

export function SystemPulse() {
  const isAgent = () => ultronStore.phase() === 'thinking' || ultronStore.pilot().active;
  const isStreaming = () => ultronStore.phase() === 'speaking';
  return (
    <div
      class="ws-pulse-bar"
      classList={{ agent: isAgent(), streaming: !isAgent() && isStreaming() }}
    />
  );
}

export function ApprovalBell() {
  const [open, setOpen] = createSignal(false);
  const items = () => ultronStore.approvals();

  const riskColor = (risk: string) => {
    if (risk === 'High') return '#ff4d5e';
    if (risk === 'Medium') return '#f5a524';
    if (risk === 'Low') return '#22d3ee';
    return '#a1a1aa';
  };

  return (
    <div style={{ position: 'relative' }}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label="Action approvals"
        style={{
          display: 'inline-flex',
          'align-items': 'center',
          gap: '6px',
          padding: '6px 10px',
          'border-radius': '10px',
          border: '1px solid var(--color-border)',
          background: 'var(--color-surface)',
          color: 'var(--color-text)',
          cursor: 'pointer',
          'font-size': '12px',
        }}
      >
        <Bell size={15} />
        <Show when={items().length > 0}>
          <span
            style={{
              background: 'var(--color-accent)',
              color: '#070203',
              'border-radius': '999px',
              padding: '0 6px',
              'font-weight': 700,
              'font-size': '11px',
            }}
          >
            {items().length}
          </span>
        </Show>
      </button>

      <Show when={open()}>
        <div
          style={{
            position: 'absolute',
            top: '40px',
            right: 0,
            width: '340px',
            'max-height': '420px',
            'overflow-y': 'auto',
            background: 'var(--color-surface)',
            border: '1px solid var(--color-border)',
            'border-radius': '14px',
            padding: '12px',
            'box-shadow': '0 18px 48px rgba(0,0,0,0.45)',
            'z-index': 40,
          }}
        >
          <div style={{ display: 'flex', 'justify-content': 'space-between', 'margin-bottom': '8px', 'font-weight': 600, 'font-size': '13px' }}>
            <span>Action approvals</span>
            <button type="button" onClick={() => setOpen(false)} style={{ background: 'none', border: 'none', color: 'var(--color-text-secondary)', cursor: 'pointer' }}>
              <X size={14} />
            </button>
          </div>

          <Show
            when={items().length > 0}
            fallback={
              <div style={{ 'font-size': '12.5px', color: 'var(--color-text-secondary)', padding: '12px 0' }}>
                No pending approvals.
              </div>
            }
          >
            <div style={{ display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
              <For each={items()}>
                {(item) => (
                  <div style={{ border: '1px solid var(--color-border)', 'border-radius': '10px', padding: '10px' }}>
                    <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', 'margin-bottom': '4px' }}>
                      <strong style={{ 'font-size': '12.5px' }}>{item.tool}</strong>
                      <span style={{ 'font-size': '11px', 'font-weight': 700, color: riskColor(item.risk) }}>
                        {item.risk}
                      </span>
                    </div>
                    <div style={{ 'font-size': '12px', color: 'var(--color-text-secondary)', 'margin-bottom': '8px' }}>
                      {item.summary}
                    </div>
                    <div style={{ display: 'flex', gap: '6px' }}>
                      <button
                        type="button"
                        onClick={() => ultronStore.decideApproval(item.id, true)}
                        style={{
                          flex: 1,
                          padding: '5px 8px',
                          'border-radius': '7px',
                          border: 'none',
                          background: 'var(--color-accent)',
                          color: '#070203',
                          'font-weight': 600,
                          'font-size': '12px',
                          cursor: 'pointer',
                          display: 'inline-flex',
                          'align-items': 'center',
                          'justify-content': 'center',
                          gap: '4px',
                        }}
                      >
                        <Check size={13} /> Approve
                      </button>
                      <button
                        type="button"
                        onClick={() => ultronStore.decideApproval(item.id, false)}
                        style={{
                          flex: 1,
                          padding: '5px 8px',
                          'border-radius': '7px',
                          border: '1px solid var(--color-border)',
                          background: 'transparent',
                          color: 'var(--color-text)',
                          'font-size': '12px',
                          cursor: 'pointer',
                        }}
                      >
                        Deny
                      </button>
                    </div>
                  </div>
                )}
              </For>
            </div>
          </Show>
        </div>
      </Show>
    </div>
  );
}

export function Sidebar(props: { collapsed: boolean; onToggle: () => void }) {
  const [search, setSearch] = createSignal('');
  const isMac = typeof navigator !== 'undefined' && /Mac/i.test(navigator.platform);
  const modKey = isMac ? '⌘K' : 'Ctrl+K';

  const filteredChats = createMemo(() => {
    const q = search().trim().toLowerCase();
    return ultronStore.chats().filter((c) => !q || c.title.toLowerCase().includes(q));
  });

  const themeBtn = (mode: WorkspaceTheme, Icon: typeof Sun, label: string) => (
    <button
      type="button"
      aria-label={label}
      onClick={() => ultronStore.setWorkspaceTheme(mode)}
      style={{
        padding: '5px 7px',
        'border-radius': '7px',
        border: 'none',
        cursor: 'pointer',
        background: ultronStore.workspaceTheme() === mode ? 'var(--color-bg-tertiary)' : 'transparent',
        color: ultronStore.workspaceTheme() === mode ? 'var(--color-accent)' : 'var(--color-text-secondary)',
      }}
    >
      <Icon size={14} />
    </button>
  );

  return (
    <aside class="ws-sidebar" classList={{ collapsed: props.collapsed }}>
      <div style={{ padding: '14px 14px 10px', display: 'flex', 'align-items': 'center', 'justify-content': 'space-between' }}>
        <div style={{ display: 'flex', 'align-items': 'center', gap: '9px' }}>
          <NovaLogoSvg size={26} />
          <span class="ws-display" style={{ 'font-weight': 700, 'letter-spacing': '0.1em', 'font-size': '14px' }}>
            {((ultronStore.settings().assistantName || 'Nova').trim() || 'Nova').toUpperCase()}
          </span>
        </div>

        <div style={{ display: 'flex', 'align-items': 'center', gap: '2px', background: 'var(--color-bg-secondary)', padding: '2px', 'border-radius': '8px' }}>
          {themeBtn('light', Sun, 'Light theme')}
          {themeBtn('dark', Moon, 'Dark theme')}
          {themeBtn('system', Monitor, 'System theme')}
        </div>
      </div>

      <div style={{ padding: '0 12px 10px', display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
        <button
          type="button"
          onClick={() => {
            ultronStore.createChatThread();
            ultronStore.navigate('/');
          }}
          style={{
            display: 'flex',
            'align-items': 'center',
            gap: '8px',
            width: '100%',
            padding: '9px 12px',
            'border-radius': '10px',
            border: '1px solid var(--color-border)',
            background: 'var(--color-surface)',
            color: 'var(--color-text)',
            'font-size': '13px',
            'font-weight': 600,
            cursor: 'pointer',
          }}
        >
          <Plus size={15} />
          <span>New Chat</span>
        </button>

        {/* Model selector pill */}
        <button
          type="button"
          onClick={() => ultronStore.setCommandPaletteOpen(true)}
          style={{
            display: 'flex',
            'align-items': 'center',
            'justify-content': 'space-between',
            width: '100%',
            padding: '7px 10px',
            'border-radius': '10px',
            border: '1px solid var(--color-border)',
            background: 'var(--color-bg-secondary)',
            color: 'var(--color-text)',
            'font-size': '12px',
            cursor: 'pointer',
          }}
        >
          <span style={{ display: 'inline-flex', 'align-items': 'center', gap: '6px', overflow: 'hidden', 'text-overflow': 'ellipsis', 'white-space': 'nowrap' }}>
            <Sparkles size={13} style={{ color: 'var(--color-accent)', flex: 'none' }} />
            <span style={{ overflow: 'hidden', 'text-overflow': 'ellipsis' }}>
              {ultronStore.deepResearch()
                ? 'Deep Research'
                : ultronStore.selectedModel()?.name || 'Select model'}
            </span>
          </span>
          <kbd class="ws-mono" style={{ 'font-size': '10px', padding: '1px 5px', 'border-radius': '5px', background: 'var(--color-bg-tertiary)', color: 'var(--color-text-secondary)' }}>
            {modKey}
          </kbd>
        </button>

        {/* Search chats */}
        <div
          style={{
            display: 'flex',
            'align-items': 'center',
            gap: '6px',
            padding: '6px 10px',
            'border-radius': '9px',
            border: '1px solid var(--color-border)',
            background: 'var(--color-bg-secondary)',
          }}
        >
          <Search size={13} style={{ color: 'var(--color-text-tertiary)' }} />
          <input
            type="text"
            placeholder="Search chats..."
            value={search()}
            onInput={(e) => setSearch(e.currentTarget.value)}
            style={{
              border: 'none',
              outline: 'none',
              background: 'transparent',
              color: 'var(--color-text)',
              'font-size': '12.5px',
              width: '100%',
            }}
          />
        </div>
      </div>

      {/* Conversation list */}
      <div style={{ flex: 1, 'overflow-y': 'auto', padding: '0 10px', display: 'flex', 'flex-direction': 'column', gap: '2px' }}>
        <For each={filteredChats()}>
          {(c) => (
            <button
              type="button"
              onClick={() => {
                ultronStore.setActiveChatId(c.id);
                ultronStore.navigate('/');
              }}
              style={{
                'text-align': 'left',
                padding: '7px 10px',
                'border-radius': '8px',
                border: 'none',
                background:
                  ultronStore.activeChatId() === c.id && ultronStore.route() === '/'
                    ? 'var(--color-bg-tertiary)'
                    : 'transparent',
                color: 'var(--color-text)',
                'font-size': '12.5px',
                overflow: 'hidden',
                'text-overflow': 'ellipsis',
                'white-space': 'nowrap',
                cursor: 'pointer',
              }}
            >
              {c.title}
            </button>
          )}
        </For>
      </div>

      {/* Navigation items */}
      <nav style={{ padding: '10px', 'border-top': '1px solid var(--color-border)', display: 'flex', 'flex-direction': 'column', gap: '2px' }}>
        <For each={NAV_ITEMS}>
          {(item) => {
            const Icon = item.icon;
            const active = () => ultronStore.route() === item.route;
            return (
              <button
                type="button"
                onClick={() => ultronStore.navigate(item.route)}
                style={{
                  display: 'flex',
                  'align-items': 'center',
                  gap: '9px',
                  padding: '8px 10px',
                  'border-radius': '8px',
                  border: 'none',
                  background: active() ? 'color-mix(in srgb, var(--color-accent) 16%, transparent)' : 'transparent',
                  color: active() ? 'var(--color-accent)' : 'var(--color-text-secondary)',
                  'font-size': '13px',
                  'font-weight': active() ? 600 : 500,
                  cursor: 'pointer',
                }}
              >
                <Icon size={15} />
                <span>{item.label}</span>
              </button>
            );
          }}
        </For>
        <div
          class="ws-mono"
          style={{
            'margin-top': '8px',
            padding: '8px 10px 2px',
            'border-top': '1px solid var(--color-border)',
            'font-size': '10.5px',
            color: 'var(--color-text-tertiary)',
            'line-height': 1.4,
          }}
        >
          <div>{`${(ultronStore.settings().assistantName || 'Nova').trim() || 'Nova'} Voice Assistant`}</div>
          <div>{`Built by ${(ultronStore.settings().createdBy || 'Sachin').trim() || 'Sachin'}`}</div>
        </div>
      </nav>
    </aside>
  );
}

export function SidebarToggleButton(props: { onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={props.onClick}
      aria-label="Toggle sidebar"
      style={{
        padding: '6px 8px',
        'border-radius': '9px',
        border: '1px solid var(--color-border)',
        background: 'var(--color-surface)',
        color: 'var(--color-text)',
        cursor: 'pointer',
        display: 'inline-flex',
        'align-items': 'center',
      }}
    >
      <PanelLeft size={16} />
    </button>
  );
}
