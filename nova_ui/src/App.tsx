import { Show, createSignal, onCleanup, onMount } from 'solid-js';
import { VoiceHud } from './components/voice/VoiceHud';
import { ChatArea, CommandPalette } from './components/workspace/ChatArea';
import { ApprovalBell, Sidebar, SidebarToggleButton, SystemPulse } from './components/workspace/WorkspaceChrome';
import { WorkspacePages } from './components/workspace/WorkspacePages';
import { initUltronApp, ultronStore } from './state/ultronStore';

export default function App() {
  const [sidebarCollapsed, setSidebarCollapsed] = createSignal(false);

  onMount(() => {
    initUltronApp();

    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        ultronStore.setCommandPaletteOpen((v) => !v);
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'i') {
        e.preventDefault();
        ultronStore.setSystemModalOpen((v) => !v);
      } else if (e.key === 'Escape') {
        if (ultronStore.commandPaletteOpen()) {
          ultronStore.setCommandPaletteOpen(false);
        } else if (ultronStore.systemModalOpen()) {
          ultronStore.setSystemModalOpen(false);
        }
      }
    };
    window.addEventListener('keydown', onKeyDown);
    onCleanup(() => window.removeEventListener('keydown', onKeyDown));
  });

  return (
    <Show
      when={ultronStore.route() !== '/ultron'}
      fallback={<VoiceHud />}
    >
      <div class="ws-root">
        <div class="hud-backdrop" />
        <SystemPulse />

        <div style={{ display: 'flex', flex: 1, 'min-height': 0, position: 'relative', 'z-index': 2 }}>
          <Sidebar collapsed={sidebarCollapsed()} onToggle={() => setSidebarCollapsed((v) => !v)} />

          <div style={{ flex: 1, display: 'flex', 'flex-direction': 'column', 'min-width': 0 }}>
            <header style={{ display: 'flex', 'align-items': 'center', 'justify-content': 'space-between', padding: '12px 18px', 'z-index': 15 }}>
              <SidebarToggleButton onClick={() => setSidebarCollapsed((v) => !v)} />
              <ApprovalBell />
            </header>

            <Show when={ultronStore.route() === '/'} fallback={<WorkspacePages />}>
              <ChatArea />
            </Show>
          </div>
        </div>

        <Show when={ultronStore.commandPaletteOpen()}>
          <CommandPalette />
        </Show>

        <Show when={ultronStore.systemModalOpen()}>
          <div
            style={{
              position: 'fixed',
              inset: 0,
              'z-index': 60,
              background: 'rgba(0,0,0,0.55)',
              display: 'grid',
              'place-items': 'center',
            }}
            onClick={() => ultronStore.setSystemModalOpen(false)}
          >
            <div
              onClick={(e) => e.stopPropagation()}
              style={{
                width: 'min(420px, 92vw)',
                background: 'var(--color-surface)',
                border: '1px solid var(--color-border)',
                'border-radius': '16px',
                padding: '18px',
              }}
            >
              <h3 class="ws-display" style={{ margin: '0 0 10px' }}>System</h3>
              <div class="ws-mono" style={{ display: 'grid', gap: '6px', 'font-size': '12.5px' }}>
                <div>CPU: {ultronStore.stats().cpu ?? '—'}%</div>
                <div>RAM: {ultronStore.stats().ram_pct ?? '—'}%</div>
                <div>Agent: {ultronStore.health().agentStatus}</div>
                <div>WebSocket: {ultronStore.wsConnected() ? 'connected' : 'connecting…'}</div>
              </div>
            </div>
          </div>
        </Show>
      </div>
    </Show>
  );
}
