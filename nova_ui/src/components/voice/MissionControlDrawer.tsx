import { Activity, Cpu, Ear, Shield, Trash2, Volume2, X, Zap } from 'lucide-solid';
import { For, Show, createSignal, onMount } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';
import type { GraphicsQuality } from '../../types/ultron';

function fmtAgo(ts: number): string {
  const s = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  return `${Math.floor(m / 60)}h ago`;
}

export function MissionControlDrawer() {
  const [tab, setTab] = createSignal<'tasks' | 'wake' | 'graphics'>('tasks');

  onMount(() => {
    void ultronStore.fetchWakeState();
    void ultronStore.fetchWakeHistory();
    void ultronStore.refreshBackendStatus();
  });

  const ws = () => ultronStore.wakeState();
  const s = () => ultronStore.settings();
  const st = () => ultronStore.stats();

  return (
    <>
      <div class="jv-drawer-backdrop" onClick={() => ultronStore.setMissionControlOpen(false)} />
      <aside class="jv-drawer jv-actions jv-log-panel" aria-label="Mission Control">
        <div class="jv-drawer-head">
          <div>
            <h2 class="jv-log-title">Mission Control</h2>
            <div class="jv-log-sub">Active agents · offline wake & clap · GPU & power</div>
          </div>
          <button
            type="button"
            class="jv-icon"
            aria-label="Close Mission Control"
            onClick={() => ultronStore.setMissionControlOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        <div style={{ display: 'flex', gap: '6px', 'margin-bottom': '12px' }}>
          {(
            [
              { id: 'tasks', label: 'Agents & Tasks', icon: Activity },
              { id: 'wake', label: 'Wake & Clap', icon: Ear },
              { id: 'graphics', label: 'GPU & Power', icon: Cpu },
            ] as const
          ).map((item) => (
            <button
              type="button"
              class="jv-btn"
              classList={{ 'jv-btn-primary': tab() === item.id }}
              style={{ flex: '1', display: 'inline-flex', 'align-items': 'center', 'justify-content': 'center', gap: '5px', padding: '6px 8px', 'font-size': '11.5px' }}
              onClick={() => setTab(item.id)}
            >
              <item.icon size={13} /> {item.label}
            </button>
          ))}
        </div>

        <Show when={tab() === 'tasks'}>
          <div style={{ display: 'grid', gap: '8px', 'font-size': '12px' }}>
            <div class="jv-logcard">
              <div style={{ display: 'flex', 'justify-content': 'space-between', 'margin-bottom': '4px' }}>
                <strong>AI Runtime & Connectivity</strong>
                <span style={{ color: ultronStore.wsConnected() ? '#3dffa8' : '#ff6b6b' }}>
                  {ultronStore.wsConnected() ? 'ONLINE' : 'OFFLINE'}
                </span>
              </div>
              <div style={{ color: 'var(--muted)', display: 'grid', gap: '2px', 'font-size': '11.5px' }}>
                <div>Agent worker: {st().ai?.agentStatus || ultronStore.health().agentStatus || 'standby'}</div>
                <div>LiveKit voice: {ultronStore.livekitConnected() ? 'connected' : st().ai?.livekitConfigured ? 'configured' : 'needs setup'}</div>
                <div>Active tasks: {st().active_tasks ?? 0} {ultronStore.pilot().active ? '· Pilot running' : ''}</div>
                <div>Network: {st().network?.online === false ? 'offline' : st().network?.rx_kbps != null ? `↓ ${st().network!.rx_kbps} / ↑ ${st().network!.tx_kbps ?? 0} KB/s` : 'active'}</div>
                <div>Battery: {st().device?.batteryPct != null ? `${Math.round(st().device!.batteryPct!)}%${st().device?.batteryPlugged ? ' (charging)' : ''}` : 'AC / desktop'}</div>
                <div>Microphone: {st().microphone?.privacyPaused ? 'privacy paused' : st().microphone?.capturing ? `standby (${st().microphone?.clapMode})` : ultronStore.micOn() ? 'active command' : 'muted'}</div>
              </div>
            </div>

            <Show when={ultronStore.pilot().active}>
              <div class="jv-logcard">
                <div style={{ display: 'flex', 'justify-content': 'space-between', 'margin-bottom': '4px' }}>
                  <strong>Pilot Task · Step {ultronStore.pilot().step}</strong>
                  <button type="button" class="jv-btn" style={{ padding: '2px 8px', 'font-size': '11px' }} onClick={() => ultronStore.stopPilot()}>
                    Stop
                  </button>
                </div>
                <div style={{ 'font-size': '11.5px', color: 'var(--muted)' }}>
                  {ultronStore.pilot().statusText || ultronStore.pilot().task}
                </div>
              </div>
            </Show>

            <div class="jv-log-section" style={{ 'margin-top': '4px' }}>
              <span class="jv-log-section-title">Command History</span>
              <span class="jv-log-count">{ultronStore.toolFeed().length}</span>
            </div>
            <div class="jv-log-list">
              <Show
                when={ultronStore.toolFeed().length > 0}
                fallback={<div class="jv-log-empty">No commands executed yet.</div>}
              >
                <For each={ultronStore.toolFeed().slice(0, 20)}>
                  {(item) => (
                    <div class="jv-logcard">
                      <div class="jv-logcard__top">
                        <span class="jv-logcard__name">{item.name.replace(/_/g, ' ')}</span>
                        <span class="jv-logcard__meta">{`${fmtAgo(item.ts)} · ${item.status}`}</span>
                      </div>
                      <div class="jv-logcard__result">{item.result || 'Running…'}</div>
                    </div>
                  )}
                </For>
              </Show>
            </div>
          </div>
        </Show>

        <Show when={tab() === 'wake'}>
          <div style={{ display: 'grid', gap: '10px', 'font-size': '12px' }}>
            <div class="jv-logcard" style={{ display: 'grid', gap: '6px' }}>
              <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
                <strong style={{ display: 'inline-flex', 'align-items': 'center', gap: '5px' }}>
                  <Shield size={13} /> 100% Local Privacy
                </strong>
                <span style={{ color: ws()?.capturing ? '#3dffa8' : 'var(--muted)', 'font-size': '11px' }}>
                  {ws()?.privacyPaused ? 'Paused' : ws()?.capturing ? 'Listening Offline' : 'Stopped'}
                </span>
              </div>
              <div style={{ 'font-size': '11px', color: 'var(--muted)' }}>
                Backend: {ws()?.wakeBackend || 'offline DSP'} · Audio is never uploaded continuously.
              </div>
              <label style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
                <span>Enable Offline Wake Engine</span>
                <input
                  type="checkbox"
                  checked={ws()?.config.enabled ?? true}
                  onChange={(e) => void ultronStore.updateWakeConfig({ enabled: e.currentTarget.checked })}
                />
              </label>
              <label style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
                <span>Privacy Pause (stops mic capture)</span>
                <input
                  type="checkbox"
                  checked={ws()?.config.privacy_paused ?? false}
                  onChange={(e) => void ultronStore.updateWakeConfig({ privacy_paused: e.currentTarget.checked })}
                />
              </label>
              <label style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
                <span style={{ display: 'inline-flex', 'align-items': 'center', gap: '4px' }}>
                  <Volume2 size={12} /> Activation Chime
                </span>
                <input
                  type="checkbox"
                  checked={ws()?.config.activation_sound ?? true}
                  onChange={(e) => void ultronStore.updateWakeConfig({ activation_sound: e.currentTarget.checked })}
                />
              </label>
              <label style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
                <span>Echo / Speaker Suppression</span>
                <input
                  type="checkbox"
                  checked={ws()?.config.echo_suppression ?? true}
                  onChange={(e) => void ultronStore.updateWakeConfig({ echo_suppression: e.currentTarget.checked })}
                />
              </label>
            </div>

            <div class="jv-logcard" style={{ display: 'grid', gap: '8px' }}>
              <div class="jv-field" style={{ margin: 0 }}>
                <label>Clap Activation Mode (Double-clap recommended)</label>
                <select
                  value={ws()?.config.clap_mode ?? 'double'}
                  onChange={(e) =>
                    void ultronStore.updateWakeConfig({
                      clap_mode: e.currentTarget.value as 'off' | 'single' | 'double',
                    })
                  }
                >
                  <option value="double">Double-clap (default, lowest false triggers)</option>
                  <option value="single">Single-clap</option>
                  <option value="off">Off</option>
                </select>
              </div>
              <div class="jv-field" style={{ margin: 0 }}>
                <label>{`Clap Sensitivity (${Math.round((ws()?.config.clap_sensitivity ?? 0.6) * 100)}%)`}</label>
                <input
                  type="range"
                  min="0.1"
                  max="1"
                  step="0.05"
                  value={ws()?.config.clap_sensitivity ?? 0.6}
                  onChange={(e) => void ultronStore.updateWakeConfig({ clap_sensitivity: Number(e.currentTarget.value) })}
                />
              </div>
              <div class="jv-field" style={{ margin: 0 }}>
                <label>{`Wake-Word Sensitivity (${Math.round((ws()?.config.wake_sensitivity ?? 0.6) * 100)}%)`}</label>
                <input
                  type="range"
                  min="0.1"
                  max="1"
                  step="0.05"
                  value={ws()?.config.wake_sensitivity ?? 0.6}
                  onChange={(e) => void ultronStore.updateWakeConfig({ wake_sensitivity: Number(e.currentTarget.value) })}
                />
              </div>
              <div class="jv-field" style={{ margin: 0 }}>
                <label>Standby Microphone</label>
                <select
                  value={ws()?.config.microphone_id ?? ''}
                  onChange={(e) =>
                    void ultronStore.updateWakeConfig({
                      microphone_id: e.currentTarget.value || null,
                    })
                  }
                >
                  <option value="">System Default Microphone</option>
                  <For each={ws()?.microphones ?? []}>
                    {(m) => (
                      <option value={m.id}>{`${m.name}${m.isDefault ? ' (Default)' : ''}`}</option>
                    )}
                  </For>
                </select>
              </div>
              <button
                type="button"
                class="jv-btn"
                style={{ display: 'inline-flex', 'align-items': 'center', 'justify-content': 'center', gap: '5px' }}
                onClick={() => void ultronStore.testWakeTrigger(ws()?.config.clap_mode === 'single' ? 'single_clap' : 'double_clap')}
              >
                <Zap size={13} /> Test Wake Activation & Chime
              </button>
            </div>

            <div class="jv-log-section">
              <span class="jv-log-section-title">Wake History</span>
              <button
                type="button"
                class="jv-btn"
                style={{ padding: '2px 7px', 'font-size': '10.5px', display: 'inline-flex', 'align-items': 'center', gap: '4px' }}
                onClick={() => void ultronStore.clearWakeHistory()}
              >
                <Trash2 size={11} /> Clear
              </button>
            </div>
            <div class="jv-log-list">
              <Show
                when={ultronStore.wakeHistory().length > 0}
                fallback={<div class="jv-log-empty">No wake activations recorded yet.</div>}
              >
                <For each={ultronStore.wakeHistory()}>
                  {(h) => (
                    <div class="jv-logcard">
                      <div class="jv-logcard__top">
                        <span class="jv-logcard__name">{h.trigger.replace(/_/g, ' ')}</span>
                        <span class="jv-logcard__meta">{`${fmtAgo(h.ts)} · ${Math.round(h.confidence * 100)}%`}</span>
                      </div>
                      <Show when={h.command}>
                        <div class="jv-logcard__result">{`Command: ${h.command}`}</div>
                      </Show>
                    </div>
                  )}
                </For>
              </Show>
            </div>
          </div>
        </Show>

        <Show when={tab() === 'graphics'}>
          <div class="jv-logcard" style={{ display: 'grid', gap: '10px', 'font-size': '12px' }}>
            <div class="jv-field" style={{ margin: 0 }}>
              <label>Particle Density & Graphics Quality (Aether Core)</label>
              <select
                value={s().graphicsQuality}
                onChange={(e) =>
                  ultronStore.updateSettings({
                    graphicsQuality: e.currentTarget.value as GraphicsQuality,
                  })
                }
              >
                <option value="auto">Auto (adaptive 60k → 1M+ GPU particles)</option>
                <option value="eco">Eco (60k particles)</option>
                <option value="balanced">Balanced (150k particles)</option>
                <option value="high">High (400k particles)</option>
                <option value="ultra">Ultra (1,048,576 GPU shader particles)</option>
              </select>
            </div>
            <label style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
              <span>Adaptive Dynamic Resolution</span>
              <input
                type="checkbox"
                checked={s().adaptiveResolution}
                onChange={(e) => ultronStore.updateSettings({ adaptiveResolution: e.currentTarget.checked })}
              />
            </label>
            <label style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
              <span>Power-Saving Mode (30 FPS cap)</span>
              <input
                type="checkbox"
                checked={s().powerSaving}
                onChange={(e) => ultronStore.updateSettings({ powerSaving: e.currentTarget.checked })}
              />
            </label>
            <label style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
              <span>Reduced Motion (Accessibility)</span>
              <input
                type="checkbox"
                checked={s().reducedMotion}
                onChange={(e) => ultronStore.updateSettings({ reducedMotion: e.currentTarget.checked })}
              />
            </label>
            <div style={{ display: 'flex', gap: '6px', 'padding-top': '4px' }}>
              <button type="button" class="jv-btn" style={{ flex: '1' }} onClick={() => void ultronStore.hideToTray()}>
                Hide to Tray
              </button>
              <button type="button" class="jv-btn" style={{ flex: '1' }} onClick={() => void ultronStore.quitDesktopApp()}>
                Quit Nova
              </button>
            </div>
          </div>
        </Show>
      </aside>
    </>
  );
}
