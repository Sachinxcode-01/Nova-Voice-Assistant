import { Download, RefreshCw, RotateCw, Search, X } from 'lucide-solid';
import { For, Show, createSignal, onCleanup, onMount } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';

function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(2)} MB`;
}

export function DiagnosticsPanel() {
  const [query, setQuery] = createSignal('');
  const [level, setLevel] = createSignal('ALL');
  const [exportStatus, setExportStatus] = createSignal('');

  const refresh = () => {
    void ultronStore.fetchDiagnosticsLogs({
      q: query().trim(),
      level: level(),
      limit: 250,
    });
    void ultronStore.fetchDiagnosticsFiles();
    void ultronStore.refreshBackendStatus();
  };

  onMount(() => {
    refresh();
    const t = window.setInterval(refresh, 3000);
    onCleanup(() => window.clearInterval(t));
  });

  const handleExport = async () => {
    setExportStatus('Preparing redacted bundle…');
    try {
      const res = await fetch(`${ultronStore.getBackendHttpBase()}/diagnostics/export`, {
        credentials: 'include',
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `nova-diagnostics-${Date.now()}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setExportStatus('Exported redacted ZIP.');
    } catch (err) {
      setExportStatus(ultronStore.friendlyErrorMessage(err));
    }
  };

  const levelColor = (lvl: string) => {
    if (lvl === 'ERROR' || lvl === 'CRITICAL') return '#ff6b6b';
    if (lvl === 'WARNING') return '#fbbf24';
    if (lvl === 'DEBUG') return 'var(--muted)';
    return 'var(--acc)';
  };

  return (
    <>
      <div class="jv-drawer-backdrop" onClick={() => ultronStore.setDiagnosticsOpen(false)} />
      <aside class="jv-drawer jv-actions jv-log-panel" aria-label="Diagnostics and Logs">
        <div class="jv-drawer-head">
          <div>
            <h2 class="jv-log-title">Diagnostics & Logs</h2>
            <div class="jv-log-sub">Real-time · searchable · redacted · rotating log files</div>
          </div>
          <button
            type="button"
            class="jv-icon"
            aria-label="Close diagnostics"
            onClick={() => ultronStore.setDiagnosticsOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        <Show when={ultronStore.backendStatus()}>
          {(bs) => (
            <div
              style={{
                display: 'flex',
                'justify-content': 'space-between',
                'align-items': 'center',
                padding: '8px 10px',
                'border-radius': '10px',
                border: '1px solid rgba(255,255,255,0.09)',
                background: 'rgba(255,255,255,0.03)',
                'font-size': '11.5px',
                'margin-bottom': '10px',
              }}
            >
              <span>
                Backend: <strong style={{ color: bs().healthy ? '#3dffa8' : '#fbbf24' }}>{bs().status}</strong>
                {` · :${bs().port} · restarts ${bs().restarts}`}
              </span>
              <button type="button" class="jv-btn" style={{ padding: '4px 8px', 'font-size': '11px' }} onClick={() => void ultronStore.restartBackend()}>
                Restart
              </button>
            </div>
          )}
        </Show>

        <div style={{ display: 'flex', gap: '6px', 'margin-bottom': '10px' }}>
          <div style={{ position: 'relative', flex: '1' }}>
            <Search size={13} style={{ position: 'absolute', left: '9px', top: '9px', opacity: 0.55 }} />
            <input
              type="text"
              placeholder="Search redacted logs…"
              value={query()}
              onInput={(e) => {
                setQuery(e.currentTarget.value);
                refresh();
              }}
              style={{
                width: '100%',
                'padding-left': '28px',
                'padding-right': '8px',
                height: '30px',
                'border-radius': '8px',
                border: '1px solid rgba(255,255,255,0.12)',
                background: 'rgba(0,0,0,0.32)',
                color: 'var(--text)',
                'font-size': '12px',
              }}
            />
          </div>
          <select
            value={level()}
            onChange={(e) => {
              setLevel(e.currentTarget.value);
              refresh();
            }}
            aria-label="Filter log level"
            style={{
              height: '30px',
              'border-radius': '8px',
              border: '1px solid rgba(255,255,255,0.12)',
              background: 'rgba(0,0,0,0.38)',
              color: 'var(--text)',
              'font-size': '11.5px',
              padding: '0 6px',
            }}
          >
            <option value="ALL">All</option>
            <option value="INFO">Info</option>
            <option value="WARNING">Warn</option>
            <option value="ERROR">Error</option>
            <option value="DEBUG">Debug</option>
          </select>
        </div>

        <div style={{ display: 'flex', gap: '6px', 'flex-wrap': 'wrap', 'margin-bottom': '10px' }}>
          <button type="button" class="jv-btn" style={{ display: 'inline-flex', 'align-items': 'center', gap: '5px', padding: '5px 9px', 'font-size': '11px' }} onClick={refresh}>
            <RefreshCw size={12} /> Refresh
          </button>
          <button type="button" class="jv-btn" style={{ display: 'inline-flex', 'align-items': 'center', gap: '5px', padding: '5px 9px', 'font-size': '11px' }} onClick={() => void ultronStore.rotateDiagnosticsLogs().then(refresh)}>
            <RotateCw size={12} /> Rotate Log
          </button>
          <button type="button" class="jv-btn" style={{ display: 'inline-flex', 'align-items': 'center', gap: '5px', padding: '5px 9px', 'font-size': '11px' }} onClick={() => void handleExport()}>
            <Download size={12} /> Export ZIP
          </button>
        </div>
        <Show when={exportStatus()}>
          <div style={{ 'font-size': '11px', color: 'var(--acc)', 'margin-bottom': '8px' }}>{exportStatus()}</div>
        </Show>

        <Show when={ultronStore.diagnosticsFiles().length > 0}>
          <div style={{ 'font-size': '11px', color: 'var(--muted)', 'margin-bottom': '8px' }}>
            <For each={ultronStore.diagnosticsFiles().slice(0, 4)}>
              {(f) => (
                <div style={{ display: 'flex', 'justify-content': 'space-between', padding: '2px 0' }}>
                  <span>{f.name}</span>
                  <span>{formatBytes(f.sizeBytes)}</span>
                </div>
              )}
            </For>
          </div>
        </Show>

        <div class="jv-log-list">
          <Show
            when={ultronStore.diagnosticsLogs().length > 0}
            fallback={<div class="jv-log-empty">No matching redacted log entries yet.</div>}
          >
            <For each={ultronStore.diagnosticsLogs()}>
              {(entry) => (
                <div
                  class="jv-logcard"
                  style={{ 'font-family': "'JetBrains Mono', monospace", 'font-size': '11px', padding: '7px 9px' }}
                >
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'margin-bottom': '3px', opacity: 0.85 }}>
                    <strong style={{ color: levelColor(entry.level) }}>{`${entry.level} · ${entry.source}`}</strong>
                    <span>{entry.time.split(' ')[1] || entry.time}</span>
                  </div>
                  <div style={{ 'white-space': 'pre-wrap', 'word-break': 'break-word' }}>{entry.message}</div>
                </div>
              )}
            </For>
          </Show>
        </div>
      </aside>
    </>
  );
}
