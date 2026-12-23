import { Power, ShieldAlert, Smartphone, X } from 'lucide-solid';
import { For, Show, createSignal, onMount } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';

export function RemoteControlBadge() {
  const [open, setOpen] = createSignal(false);
  const [toggling, setToggling] = createSignal(false);

  const baseUrl = () => ultronStore.getBackendHttpBase();

  const fetchState = async () => {
    try {
      const res = await fetch(`${baseUrl()}/remote/state`);
      if (!res.ok) return;
      const data = await res.json();
      if (data.ok) ultronStore.setRemoteStatus(data);
    } catch {
      // bridge may still be booting
    }
  };

  onMount(() => {
    void fetchState();
  });

  const toggleBridge = async () => {
    setToggling(true);
    try {
      const next = !ultronStore.remoteStatus().running;
      const res = await fetch(`${baseUrl()}/remote/toggle`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ enabled: next }),
      });
      const data = await res.json();
      if (data.ok) ultronStore.setRemoteStatus(data);
    } catch {
      // ignore transient errors
    } finally {
      setToggling(false);
    }
  };

  const st = () => ultronStore.remoteStatus();
  const isOnline = () => st().telegram === 'online' || st().whatsapp === 'online';

  return (
    <div class="relative">
      <button
        type="button"
        onClick={() => {
          setOpen((v) => !v);
          void fetchState();
        }}
        class="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[10.5px] font-semibold tracking-wide transition cursor-pointer"
        style={{
          background: isOnline() ? 'rgba(34, 197, 94, 0.14)' : 'rgba(255, 255, 255, 0.06)',
          border: isOnline()
            ? '1px solid rgba(34, 197, 94, 0.45)'
            : '1px solid rgba(255, 42, 31, 0.28)',
          color: isOnline() ? '#86efac' : 'var(--muted)',
        }}
        title={`Telegram: ${st().telegramLabel} · WhatsApp: ${st().whatsappLabel}`}
      >
        <Smartphone size={12} />
        <span class="hidden sm:inline">{`TG: ${st().telegramLabel} · WA: ${st().whatsappLabel}`}</span>
      </button>

      <Show when={open()}>
        <div
          class="absolute right-0 top-9 z-50 w-80 rounded-xl p-3.5 space-y-3"
          style={{
            background: 'rgba(16, 5, 7, 0.96)',
            border: '1px solid rgba(255, 42, 31, 0.38)',
            'box-shadow': '0 16px 40px rgba(0, 0, 0, 0.65)',
            color: 'var(--text)',
          }}
        >
          <div class="flex items-center justify-between">
            <span class="text-xs font-bold tracking-wide" style={{ color: '#ffe8e4' }}>
              Remote PC Control
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              class="rounded p-1 hover:bg-white/10 cursor-pointer"
              style={{ color: 'var(--muted)' }}
            >
              <X size={13} />
            </button>
          </div>

          <div class="grid grid-cols-2 gap-2 text-[11px]">
            <div
              class="rounded-lg px-2.5 py-2"
              style={{ background: 'rgba(0,0,0,0.35)', border: '1px solid rgba(255,255,255,0.08)' }}
            >
              <div style={{ color: 'var(--muted)' }}>Telegram</div>
              <div class="font-bold" style={{ color: st().telegram === 'online' ? '#4ade80' : '#fbbf24' }}>
                {st().telegramLabel}
              </div>
            </div>
            <div
              class="rounded-lg px-2.5 py-2"
              style={{ background: 'rgba(0,0,0,0.35)', border: '1px solid rgba(255,255,255,0.08)' }}
            >
              <div style={{ color: 'var(--muted)' }}>WhatsApp</div>
              <div class="font-bold" style={{ color: st().whatsapp === 'online' ? '#4ade80' : '#fbbf24' }}>
                {st().whatsappLabel}
              </div>
            </div>
          </div>

          <button
            type="button"
            disabled={toggling()}
            onClick={() => void toggleBridge()}
            class="flex w-full items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold cursor-pointer disabled:opacity-50"
            style={{
              background: st().running ? 'rgba(255, 42, 31, 0.2)' : 'rgba(34, 197, 94, 0.18)',
              border: st().running
                ? '1px solid rgba(255, 42, 31, 0.5)'
                : '1px solid rgba(34, 197, 94, 0.45)',
              color: st().running ? '#fca5a5' : '#86efac',
            }}
          >
            <Power size={13} />
            {toggling() ? 'Updating…' : st().running ? 'Stop Remote Listener' : 'Start Remote Listener'}
          </button>

          <Show when={st().error}>
            <div class="flex items-start gap-1.5 text-[10.5px]" style={{ color: '#fbbf24' }}>
              <ShieldAlert size={13} class="mt-0.5 shrink-0" />
              <span>{st().error}</span>
            </div>
          </Show>

          <div class="space-y-1">
            <div class="text-[10.5px] font-semibold uppercase tracking-wider" style={{ color: 'var(--muted)' }}>
              Recent Remote Audit
            </div>
            <Show
              when={(st().audit || []).length > 0}
              fallback={<div class="text-[11px]" style={{ color: 'var(--muted)' }}>No remote activity yet.</div>}
            >
              <div class="max-h-40 space-y-1 overflow-y-auto pr-1">
                <For each={(st().audit || []).slice(0, 8)}>
                  {(row) => (
                    <div
                      class="rounded px-2 py-1 text-[10.5px]"
                      style={{ background: 'rgba(0,0,0,0.32)', border: '1px solid rgba(255,255,255,0.06)' }}
                    >
                      <div class="flex items-center justify-between gap-2">
                        <span class="font-semibold uppercase" style={{ color: '#fbbf24' }}>
                          {row.channel} · {row.action}
                        </span>
                        <span
                          style={{
                            color:
                              row.status === 'ok' || row.status === 'approved'
                                ? '#4ade80'
                                : row.status === 'ignored' || row.status === 'denied'
                                  ? '#fca5a5'
                                  : '#fbbf24',
                          }}
                        >
                          {row.status}
                        </span>
                      </div>
                      <Show when={row.detail}>
                        <div class="truncate" style={{ color: 'var(--muted)' }}>
                          {row.detail}
                        </div>
                      </Show>
                    </div>
                  )}
                </For>
              </div>
            </Show>
          </div>
        </div>
      </Show>
    </div>
  );
}

