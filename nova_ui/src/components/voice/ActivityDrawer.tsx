import { X } from 'lucide-solid';
import { For, Show } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';
import { AudioMonitor } from './AudioMonitor';

function formatTs(ts: number): string {
  const d = new Date(ts);
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function ActivityDrawer() {
  const name = () => (ultronStore.settings().assistantName || 'Nova').trim() || 'Nova';

  return (
    <>
      <div class="jv-drawer-backdrop" onClick={() => ultronStore.setActivityOpen(false)} />
      <aside class="jv-drawer jv-actions jv-log-panel" aria-label="Agent logs">
        <div class="jv-drawer-head">
          <div>
            <h2 class="jv-log-title">Agent logs</h2>
            <div class="jv-log-sub">
              {`Live voice monitor and every tool ${name()} used · newest first`}
            </div>
          </div>
          <button
            type="button"
            class="jv-icon"
            aria-label="Close agent logs"
            onClick={() => ultronStore.setActivityOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        <AudioMonitor />

        <div class="jv-log-section">
          <span class="jv-log-section-title">Tool activity</span>
          <span class="jv-log-count">{ultronStore.toolFeed().length}</span>
        </div>

        <Show
          when={ultronStore.toolFeed().length > 0}
          fallback={
            <div class="jv-log-empty">
              {`Nothing yet. Ask ${name()} to do something and it will appear here with time, channel and result.`}
            </div>
          }
        >
          <div class="jv-log-list">
            <For each={ultronStore.toolFeed()}>
              {(item) => (
                <div
                  class="jv-logcard"
                  data-channel={item.channel || 'tool'}
                  data-status={item.status || 'done'}
                >
                  <div class="jv-logcard__top">
                    <span class="jv-logcard__name">{item.name.replace(/_/g, ' ')}</span>
                    <span class="jv-logcard__meta">
                      <i class="jv-logcard__status" />
                      {`${formatTs(item.ts)} · ${item.channel || 'voice'}`}
                    </span>
                  </div>
                  <Show when={item.args && item.args !== '{}'}>
                    <pre class="jv-logcard__args">{item.args}</pre>
                  </Show>
                  <div class="jv-logcard__result">{item.result || 'Done'}</div>
                </div>
              )}
            </For>
          </div>
        </Show>
      </aside>
    </>
  );
}
