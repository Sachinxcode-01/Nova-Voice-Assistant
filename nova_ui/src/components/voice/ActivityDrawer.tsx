import { X } from 'lucide-solid';
import { For, Show } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';

function formatTs(ts: number): string {
  const d = new Date(ts);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function ActivityDrawer() {
  return (
    <>
      <div class="jv-drawer-backdrop" onClick={() => ultronStore.setActivityOpen(false)} />
      <aside class="jv-drawer jv-actions" aria-label="Activity">
        <div class="jv-drawer-head">
          <h2>Activity</h2>
          <button
            type="button"
            class="jv-icon"
            aria-label="Close activity"
            onClick={() => ultronStore.setActivityOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        <p style={{ margin: '0 0 16px', 'font-size': '13px', color: 'var(--muted)' }}>
          {`Every tool ${(ultronStore.settings().assistantName || 'Nova').trim() || 'Nova'} used, newest first. Secrets and codes are hidden.`}
        </p>

        <Show
          when={ultronStore.toolFeed().length > 0}
          fallback={
            <div style={{ color: 'var(--muted)', 'font-size': '14px', padding: '24px 0' }}>
              Nothing yet.
            </div>
          }
        >
          <div style={{ display: 'flex', 'flex-direction': 'column', gap: '10px' }}>
            <For each={ultronStore.toolFeed()}>
              {(item) => (
                <div
                  style={{
                    border: '1px solid var(--line)',
                    'border-radius': '10px',
                    padding: '12px',
                    background: 'rgba(255,255,255,0.03)',
                  }}
                >
                  <div style={{ display: 'flex', 'justify-content': 'space-between', gap: '8px', 'margin-bottom': '4px' }}>
                    <strong style={{ 'font-family': 'var(--mono)', 'font-size': '12.5px', color: 'var(--acc)' }}>
                      {item.name}
                    </strong>
                    <span style={{ 'font-family': 'var(--mono)', 'font-size': '11px', color: 'var(--muted)' }}>
                      {`${formatTs(item.ts)} · ${item.channel}`}
                    </span>
                  </div>
                  <Show when={item.args && item.args !== '{}'}>
                    <pre
                      style={{
                        margin: '6px 0',
                        padding: '6px 8px',
                        'border-radius': '6px',
                        background: 'rgba(0,0,0,0.35)',
                        'font-family': 'var(--mono)',
                        'font-size': '11.5px',
                        'white-space': 'pre-wrap',
                        'word-break': 'break-word',
                      }}
                    >
                      {item.args}
                    </pre>
                  </Show>
                  <div style={{ 'font-size': '13px', color: 'var(--text)', 'white-space': 'pre-wrap' }}>
                    {item.result}
                  </div>
                </div>
              )}
            </For>
          </div>
        </Show>
      </aside>
    </>
  );
}
