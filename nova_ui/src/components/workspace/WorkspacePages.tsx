import { For, Show, createEffect, createSignal, onMount } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';
import { THEMES, type CoreMode, type LookMode, type ThemeId } from '../../types/ultron';

const GEMINI_VOICES = ['Charon', 'Puck', 'Kore', 'Fenrir', 'Aoede', 'Zephyr', 'Leda', 'Orus'];

const LANG_ENV_MAP: Record<string, string> = {
  'en-IN': 'English and Hindi',
  'en-GB': 'English (UK)',
  'en-US': 'English (US)',
  'hi-IN': 'Hindi',
};

export function WorkspacePages() {
  const [geminiModel, setGeminiModel] = createSignal('gemini-2.5-flash-native-audio-preview-12-2025');
  const [visionProvider, setVisionProvider] = createSignal('auto');
  const [ollamaHost, setOllamaHost] = createSignal('http://localhost:11434');
  const [ollamaModel, setOllamaModel] = createSignal('qwen3.5:2b');
  const [screenUi, setScreenUi] = createSignal(false);
  const [notifications, setNotifications] = createSignal(true);
  const [hydratedFromHealth, setHydratedFromHealth] = createSignal(false);
  const [envActionMsg, setEnvActionMsg] = createSignal('');
  const [saveMsg, setSaveMsg] = createSignal('');
  const [screenOut, setScreenOut] = createSignal('');

  const s = () => ultronStore.settings();
  const h = () => ultronStore.health();
  const name = () => (s().assistantName || 'Nova').trim() || 'Nova';
  const creator = () => (s().createdBy || 'Sachin').trim() || 'Sachin';
  const owner = () => (s().ownerName || creator()).trim() || 'Sachin';

  onMount(() => {
    ultronStore.fetchHealth();
  });

  createEffect(() => {
    const info = h();
    const cfg = info.config;
    if (hydratedFromHealth() || !cfg) return;
    if (cfg.geminiModel) setGeminiModel(cfg.geminiModel);
    if (cfg.visionProvider) setVisionProvider(cfg.visionProvider);
    if (cfg.ollamaHost) setOllamaHost(cfg.ollamaHost);
    if (cfg.ollamaModel) setOllamaModel(cfg.ollamaModel);
    if (cfg.screenUi !== undefined) setScreenUi(cfg.screenUi === '1' || cfg.screenUi === 'true');
    if (cfg.notifications !== undefined) setNotifications(cfg.notifications !== '0' && cfg.notifications !== 'false');
    setHydratedFromHealth(true);
  });

  const handleRefreshWindowsEnv = async () => {
    setEnvActionMsg('Re-checking Windows Environment Variables...');
    const updated = await ultronStore.refreshWindowsEnv();
    if (!updated) {
      setEnvActionMsg('Could not reach local Nova bridge.');
      return;
    }
    setEnvActionMsg(
      updated.hasGoogleKey
        ? `GOOGLE_API_KEY detected (${updated.envSources?.google || 'env'}). Agent status: ${updated.agentStatus}.`
        : 'GOOGLE_API_KEY not found in Windows Environment Variables yet.',
    );
  };

  const handleOpenWindowsEnv = async () => {
    const ok = await ultronStore.openWindowsEnvSettings();
    setEnvActionMsg(
      ok
        ? 'Opened Windows Environment Variables. Add GOOGLE_API_KEY, click OK, then click Re-check.'
        : 'Press Win + search "Edit the system environment variables" -> Environment Variables -> New -> GOOGLE_API_KEY.',
    );
  };

  const saveNovaConfig = async () => {
    setSaveMsg('Saving & applying...');
    try {
      const cur = s();
      const base = ultronStore.getBackendHttpBase();
      const body: Record<string, string> = {
        NOVA_NAME: (cur.assistantName || 'Nova').trim() || 'Nova',
        NOVA_CREATOR: (cur.createdBy || 'Sachin').trim() || 'Sachin',
        NOVA_OWNER: (cur.ownerName || cur.createdBy || 'Sachin').trim() || 'Sachin',
        USER_NAME: cur.actualName.trim(),
        NOVA_CALL_USER: cur.callUser.trim(),
        LAN: LANG_ENV_MAP[cur.lang] || cur.lang,
        NOVA_VOICE: GEMINI_VOICES.includes(cur.voiceId) ? cur.voiceId : 'Charon',
        NOVA_GEMINI_MODEL: geminiModel().trim() || 'gemini-2.5-flash-native-audio-preview-12-2025',
        SCREEN_VISION_PROVIDER: visionProvider(),
        OLLAMA_HOST: ollamaHost().trim() || 'http://localhost:11434',
        OLLAMA_VISION_MODEL: ollamaModel().trim() || 'qwen3.5:2b',
        NOVA_SCREEN_UI: screenUi() ? '1' : '0',
        NOVA_NOTIFICATIONS: notifications() ? '1' : '0',
        NOVA_REPLIES: cur.replies,
        NOVA_WAKE_WORD: cur.wakeWord ? '1' : '0',
        NOVA_BARGE_IN: cur.bargeIn ? '1' : '0',
        NOVA_PAUSE_MS: String(cur.pauseMs),
        NOVA_OWNER_LOCK: cur.ownerLock ? '1' : '0',
      };
      if (cur.ownerLock && cur.ownerKey) body.NOVA_OWNER_KEY = cur.ownerKey;

      const res = await fetch(`${base}/config`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(cur.ownerLock && cur.ownerKey ? { 'X-Nova-Owner-Key': cur.ownerKey } : {}),
        },
        body: JSON.stringify(body),
      });
      const data = await res.json();
      if (data.ok) {
        await ultronStore.fetchHealth();
        setSaveMsg(data.restarted ? 'Saved & agent restarted.' : 'Saved & synced.');
      } else {
        setSaveMsg(data.error || 'Could not save settings.');
      }
    } catch (e) {
      setSaveMsg(String(e));
    }
  };

  const runScreenAnalysis = async () => {
    setScreenOut('Analyzing screen...');
    try {
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/analyze-screen`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: 'What is currently visible on my screen? Summarize key details and any errors.' }),
      });
      const data = await res.json();
      setScreenOut(data.analysis || data.error || JSON.stringify(data));
    } catch (e) {
      setScreenOut(String(e));
    }
  };

  const r = () => ultronStore.route();

  const inputStyle = {
    padding: '8px 10px',
    'border-radius': '8px',
    border: '1px solid var(--color-border)',
    background: 'var(--color-bg-secondary)',
    color: 'var(--color-text)',
  };

  const cardStyle = {
    display: 'grid',
    gap: '12px',
    padding: '18px',
    'border-radius': '14px',
    border: '1px solid var(--color-border)',
    background: 'var(--color-surface)',
  };

  return (
    <div style={{ flex: 1, 'overflow-y': 'auto', padding: '24px 28px', 'z-index': 2 }}>
      <div style={{ 'max-width': '980px', margin: '0 auto' }}>
        <Show when={r() === '/dashboard'}>
          <h1 class="ws-display" style={{ margin: '0 0 6px', 'font-size': '26px' }}>{`${name()} Dashboard`}</h1>
          <p style={{ margin: '0 0 16px', 'font-size': '13px', color: 'var(--color-text-secondary)' }}>
            {`${name()} Voice Assistant · Built by ${creator()} · Creator & Owner: ${owner()}`}
          </p>
          <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(210px, 1fr))', gap: '12px', 'margin-bottom': '20px' }}>
            <div style={{ padding: '16px', 'border-radius': '14px', border: '1px solid var(--color-border)', background: 'var(--color-surface)' }}>
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>CPU</div>
              <div class="ws-display" style={{ 'font-size': '28px', 'font-weight': 700, color: 'var(--color-accent)' }}>
                {ultronStore.stats().cpu != null ? `${Math.round(ultronStore.stats().cpu!)}%` : '—'}
              </div>
            </div>
            <div style={{ padding: '16px', 'border-radius': '14px', border: '1px solid var(--color-border)', background: 'var(--color-surface)' }}>
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>RAM</div>
              <div class="ws-display" style={{ 'font-size': '28px', 'font-weight': 700, color: 'var(--color-accent)' }}>
                {ultronStore.stats().ram_pct != null ? `${Math.round(ultronStore.stats().ram_pct!)}%` : '—'}
              </div>
            </div>
            <div style={{ padding: '16px', 'border-radius': '14px', border: '1px solid var(--color-border)', background: 'var(--color-surface)' }}>
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>{`${name().toUpperCase()} AGENT`}</div>
              <div class="ws-display" style={{ 'font-size': '20px', 'font-weight': 700 }}>
                {h().agentStatus}
              </div>
            </div>
            <div style={{ padding: '16px', 'border-radius': '14px', border: '1px solid var(--color-border)', background: 'var(--color-surface)' }}>
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>SCREEN VISION</div>
              <button
                type="button"
                onClick={runScreenAnalysis}
                style={{ 'margin-top': '8px', padding: '7px 12px', 'border-radius': '8px', border: 'none', background: 'var(--color-accent)', color: '#070203', 'font-weight': 600, cursor: 'pointer' }}
              >
                Analyze Screen
              </button>
            </div>
          </div>
          <Show when={screenOut()}>
            <div style={{ padding: '14px', 'border-radius': '12px', border: '1px solid var(--color-border)', background: 'var(--color-surface)', 'white-space': 'pre-wrap', 'font-size': '13.5px' }}>
              {screenOut()}
            </div>
          </Show>
        </Show>

        <Show when={r() === '/data-sources'}>
          <h1 class="ws-display" style={{ margin: '0 0 12px', 'font-size': '26px' }}>Data Sources</h1>
          <p style={{ color: 'var(--color-text-secondary)' }}>
            {`Connected ${name()} knowledge sources: rolling memory (memory.json), local documents (PDF/Excel/Word), and user preferences.`}
          </p>
        </Show>

        <Show when={r() === '/agents'}>
          <h1 class="ws-display" style={{ margin: '0 0 12px', 'font-size': '26px' }}>Agents & Channels</h1>
          <div style={{ display: 'grid', gap: '12px' }}>
            <div style={{ padding: '16px', 'border-radius': '14px', border: '1px solid var(--color-border)', background: 'var(--color-surface)' }}>
              <strong>{`${name()} Realtime Voice Agent`}</strong>
              <div style={{ 'font-size': '13px', color: 'var(--color-text-secondary)', 'margin-top': '4px' }}>
                {`Built by ${creator()} (Creator & Owner: ${owner()}) · Status: ${h().agentStatus} · LiveKit ${ultronStore.livekitConnected() ? 'Connected' : 'Standby'}`}
              </div>
              <div style={{ display: 'flex', gap: '8px', 'margin-top': '10px' }}>
                <button
                  type="button"
                  onClick={() => ultronStore.runSelfTest()}
                  style={{ padding: '7px 12px', 'border-radius': '8px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', color: 'var(--color-text)', cursor: 'pointer' }}
                >
                  Run Self Test
                </button>
                <button
                  type="button"
                  onClick={() => ultronStore.sendWs('agent_restart')}
                  style={{ padding: '7px 12px', 'border-radius': '8px', border: 'none', background: 'var(--color-accent)', color: '#070203', 'font-weight': 600, cursor: 'pointer' }}
                >
                  {`Restart ${name()} Agent`}
                </button>
              </div>
            </div>
          </div>
        </Show>

        <Show when={r() === '/logs'}>
          <h1 class="ws-display" style={{ margin: '0 0 12px', 'font-size': '26px' }}>Logs</h1>
          <div style={{ display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
            <For each={ultronStore.toolFeed()}>
              {(item) => (
                <div style={{ padding: '10px 14px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-surface)' }}>
                  <div class="ws-mono" style={{ 'font-size': '12px', color: 'var(--color-accent)' }}>{item.name}</div>
                  <div style={{ 'font-size': '13px', color: 'var(--color-text-secondary)' }}>{item.result || item.args}</div>
                </div>
              )}
            </For>
          </div>
        </Show>

        <Show when={r() === '/settings'}>
          <h1 class="ws-display" style={{ margin: '0 0 6px', 'font-size': '26px' }}>{`${name()} Settings & Configuration`}</h1>
          <p style={{ margin: '0 0 18px', 'font-size': '13px', color: 'var(--color-text-secondary)' }}>
            {`${name()} Voice Assistant · Built by ${creator()} · Creator & Owner: ${owner()}`}
          </p>

          <div style={{ display: 'grid', gap: '16px', 'max-width': '720px' }}>
            {/* 1. Assistant Identity & Creator / Owner */}
            <div style={cardStyle}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>
                ASSISTANT IDENTITY & CREATOR / OWNER
              </div>
              <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Assistant Name</span>
                  <input
                    type="text"
                    placeholder="Nova"
                    value={s().assistantName}
                    onInput={(e) => ultronStore.updateSettings({ assistantName: e.currentTarget.value })}
                    style={inputStyle}
                  />
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Built By / Creator</span>
                  <input
                    type="text"
                    placeholder="Sachin"
                    value={s().createdBy}
                    onInput={(e) => ultronStore.updateSettings({ createdBy: e.currentTarget.value })}
                    style={inputStyle}
                  />
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Owner</span>
                  <input
                    type="text"
                    placeholder="Sachin"
                    value={s().ownerName}
                    onInput={(e) => ultronStore.updateSettings({ ownerName: e.currentTarget.value })}
                    style={inputStyle}
                  />
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Your Actual Name (USER_NAME)</span>
                  <input
                    type="text"
                    placeholder="Your actual name"
                    value={s().actualName}
                    onInput={(e) => ultronStore.updateSettings({ actualName: e.currentTarget.value })}
                    style={inputStyle}
                  />
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>{`What ${name()} Must Call You`}</span>
                  <input
                    type="text"
                    placeholder="sir"
                    value={s().callUser}
                    onInput={(e) => ultronStore.updateSettings({ callUser: e.currentTarget.value })}
                    style={inputStyle}
                  />
                </label>
              </div>
            </div>

            {/* 2. Voice, Behavior & Appearance */}
            <div style={cardStyle}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>
                VOICE, BEHAVIOR & APPEARANCE
              </div>
              <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px' }}>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>HUD Theme</span>
                  <select
                    value={s().theme}
                    onChange={(e) => ultronStore.updateSettings({ theme: e.currentTarget.value as ThemeId })}
                    style={inputStyle}
                  >
                    <For each={THEMES}>{(t) => <option value={t.id}>{t.label}</option>}</For>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Look & Core</span>
                  <select
                    value={`${s().look}:${s().core}`}
                    onChange={(e) => {
                      const [look, core] = e.currentTarget.value.split(':') as [LookMode, CoreMode];
                      ultronStore.updateSettings({ look, core });
                    }}
                    style={inputStyle}
                  >
                    <option value="orb:neural">Neural Orb (3D WebGL)</option>
                    <option value="orb:classic">Classic Orb (Lighter)</option>
                    <option value="humanoid:neural">Humanoid Hologram</option>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Language</span>
                  <select
                    value={s().lang}
                    onChange={(e) => ultronStore.updateSettings({ lang: e.currentTarget.value as 'en-IN' | 'en-GB' | 'en-US' | 'hi-IN' })}
                    style={inputStyle}
                  >
                    <option value="en-IN">English (India) & Hindi</option>
                    <option value="en-GB">English (UK)</option>
                    <option value="en-US">English (US)</option>
                    <option value="hi-IN">{`Hindi (${name()} replies in Hindi)`}</option>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Brain Mode</span>
                  <select
                    value={s().brain}
                    onChange={(e) => ultronStore.updateSettings({ brain: e.currentTarget.value as 'cloud' | 'local' })}
                    style={inputStyle}
                  >
                    <option value="cloud">Cloud first (Gemini + auto-fallback)</option>
                    <option value="local">Local only (Ollama)</option>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Voice Engine</span>
                  <select
                    value={s().ttsEngine}
                    onChange={(e) => ultronStore.updateSettings({ ttsEngine: e.currentTarget.value as 'ultron' | 'browser' | 'kokoro' })}
                    style={inputStyle}
                  >
                    <option value="ultron">{`${name()} Realtime (Gemini)`}</option>
                    <option value="browser">Browser Neural Voices</option>
                    <option value="kokoro">Kokoro (local)</option>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Realtime Voice (NOVA_VOICE)</span>
                  <select
                    value={GEMINI_VOICES.includes(s().voiceId) ? s().voiceId : 'Charon'}
                    onChange={(e) => ultronStore.updateSettings({ voiceId: e.currentTarget.value })}
                    style={inputStyle}
                  >
                    <For each={GEMINI_VOICES}>{(v) => <option value={v}>{v}</option>}</For>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Reply Style</span>
                  <select
                    value={s().replies}
                    onChange={(e) => ultronStore.updateSettings({ replies: e.currentTarget.value as 'short' | 'detailed' })}
                    style={inputStyle}
                  >
                    <option value="short">Short and snappy</option>
                    <option value="detailed">Detailed</option>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>{`Speaking Speed (${s().speakingSpeed.toFixed(2)}×)`}</span>
                  <input
                    type="range"
                    min="0.7"
                    max="1.5"
                    step="0.05"
                    value={s().speakingSpeed}
                    onInput={(e) => ultronStore.updateSettings({ speakingSpeed: parseFloat(e.currentTarget.value) })}
                  />
                </label>
              </div>
              <div style={{ display: 'flex', 'flex-wrap': 'wrap', gap: '16px', 'font-size': '13px', 'padding-top': '4px' }}>
                <label style={{ display: 'inline-flex', 'align-items': 'center', gap: '6px', cursor: 'pointer' }}>
                  <input type="checkbox" checked={s().wakeWord} onChange={(e) => ultronStore.updateSettings({ wakeWord: e.currentTarget.checked })} />
                  <span>{`Wake word (“${name()}”)`}</span>
                </label>
                <label style={{ display: 'inline-flex', 'align-items': 'center', gap: '6px', cursor: 'pointer' }}>
                  <input type="checkbox" checked={s().bargeIn} onChange={(e) => ultronStore.updateSettings({ bargeIn: e.currentTarget.checked })} />
                  <span>Allow interrupt (barge-in)</span>
                </label>
                <label style={{ display: 'inline-flex', 'align-items': 'center', gap: '6px', cursor: 'pointer' }}>
                  <input type="checkbox" checked={s().ownerLock} onChange={(e) => ultronStore.updateSettings({ ownerLock: e.currentTarget.checked })} />
                  <span>Owner lock</span>
                </label>
                <label style={{ display: 'inline-flex', 'align-items': 'center', gap: '6px', cursor: 'pointer' }}>
                  <input type="checkbox" checked={notifications()} onChange={(e) => setNotifications(e.currentTarget.checked)} />
                  <span>Windows notifications</span>
                </label>
                <label style={{ display: 'inline-flex', 'align-items': 'center', gap: '6px', cursor: 'pointer' }}>
                  <input type="checkbox" checked={screenUi()} onChange={(e) => setScreenUi(e.currentTarget.checked)} />
                  <span>Screen analysis HUD</span>
                </label>
              </div>
            </div>

            {/* 3. Windows Environment Variables (AI Model Keys) & LiveKit Backbone */}
            <div style={cardStyle}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>
                AI MODEL KEYS (WINDOWS ENVIRONMENT VARIABLES) & LIVEKIT
              </div>
              <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(210px, 1fr))', gap: '10px', 'font-size': '13px' }}>
                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>GOOGLE_API_KEY</div>
                  <div style={{ 'font-weight': 700, 'margin-top': '4px', color: h().hasGoogleKey ? '#5fe08a' : '#f5a524' }}>
                    {h().hasGoogleKey ? `Detected ✓ (${h().envSources?.google || 'Env'})` : 'Missing — Add in Windows Env'}
                  </div>
                </div>
                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>GROQ_API_KEY (Optional)</div>
                  <div style={{ 'font-weight': 700, 'margin-top': '4px', color: h().hasGroqKey ? '#5fe08a' : 'var(--color-text-secondary)' }}>
                    {h().hasGroqKey ? `Detected ✓ (${h().envSources?.groq || 'Env'})` : 'Not set'}
                  </div>
                </div>
                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>LIVEKIT BACKBONE</div>
                  <div style={{ 'font-weight': 700, 'margin-top': '4px', color: h().hasLiveKit ? '#5fe08a' : '#f5a524' }}>
                    {h().hasLiveKit ? `Ready ✓ (${h().roomName || 'nova-room'})` : 'Not configured in livekit.env'}
                  </div>
                </div>
              </div>

              <div style={{ 'font-size': '12.5px', color: 'var(--color-text-secondary)', 'line-height': 1.55 }}>
                To use your own AI model key: open Windows Search → <strong>Edit the system environment variables</strong> → <strong>Environment Variables…</strong> → add <code>GOOGLE_API_KEY</code> (and optional <code>GROQ_API_KEY</code>) → click <strong>Re-check & Start Agent</strong>.
              </div>

              <div style={{ display: 'flex', 'flex-wrap': 'wrap', gap: '10px', 'align-items': 'center' }}>
                <button
                  type="button"
                  onClick={handleOpenWindowsEnv}
                  style={{ padding: '8px 14px', 'border-radius': '8px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', color: 'var(--color-text)', 'font-weight': 600, cursor: 'pointer' }}
                >
                  Open Windows Environment Variables
                </button>
                <button
                  type="button"
                  onClick={handleRefreshWindowsEnv}
                  style={{ padding: '8px 14px', 'border-radius': '8px', border: 'none', background: 'var(--color-accent)', color: '#070203', 'font-weight': 600, cursor: 'pointer' }}
                >
                  Re-check & Start Agent
                </button>
                <Show when={envActionMsg()}>
                  <span style={{ 'font-size': '12px', color: 'var(--color-text-secondary)' }}>{envActionMsg()}</span>
                </Show>
              </div>

              <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', 'margin-top': '4px' }}>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>NOVA_GEMINI_MODEL</span>
                  <input type="text" value={geminiModel()} onInput={(e) => setGeminiModel(e.currentTarget.value)} style={inputStyle} />
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>SCREEN_VISION_PROVIDER</span>
                  <select value={visionProvider()} onChange={(e) => setVisionProvider(e.currentTarget.value)} style={inputStyle}>
                    <option value="auto">auto (Gemini Vision → Ollama → OCR)</option>
                    <option value="gemini">gemini</option>
                    <option value="ollama">ollama</option>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>OLLAMA_HOST</span>
                  <input type="text" value={ollamaHost()} onInput={(e) => setOllamaHost(e.currentTarget.value)} style={inputStyle} />
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>OLLAMA_VISION_MODEL</span>
                  <input type="text" value={ollamaModel()} onInput={(e) => setOllamaModel(e.currentTarget.value)} style={inputStyle} />
                </label>
              </div>
            </div>

            <div style={{ display: 'flex', 'flex-wrap': 'wrap', 'align-items': 'center', gap: '12px' }}>
              <button
                type="button"
                onClick={saveNovaConfig}
                style={{ padding: '10px 18px', 'border-radius': '9px', border: 'none', background: 'var(--color-accent)', color: '#070203', 'font-weight': 700, cursor: 'pointer' }}
              >
                Save & Apply All Settings
              </button>
              <button
                type="button"
                onClick={() => {
                  ultronStore.resetSettings();
                  setSaveMsg('Reset UI preferences to defaults (Nova · Sachin).');
                }}
                style={{ padding: '10px 16px', 'border-radius': '9px', border: '1px solid var(--color-border)', background: 'var(--color-surface)', color: 'var(--color-text)', cursor: 'pointer' }}
              >
                Reset Defaults
              </button>
              <button
                type="button"
                onClick={() => ultronStore.sendWs('agent_restart')}
                style={{ padding: '10px 16px', 'border-radius': '9px', border: '1px solid var(--color-border)', background: 'var(--color-surface)', color: 'var(--color-text)', cursor: 'pointer' }}
              >
                {`Restart ${name()} Agent`}
              </button>
              <span style={{ 'font-size': '12.5px', color: 'var(--color-text-secondary)' }}>{saveMsg()}</span>
            </div>
          </div>
        </Show>

        <Show when={r() === '/get-started'}>
          <h1 class="ws-display" style={{ margin: '0 0 12px', 'font-size': '26px' }}>{`Get Started with ${name()}`}</h1>
          <p style={{ color: 'var(--color-text-secondary)', 'margin-bottom': '14px' }}>
            {`${name()} Voice Assistant — Built by ${creator()} (Creator & Owner: ${owner()}). Switch to Voice Mode anytime to interact with the ${name()} HUD, Vision Mode, Pilot Mode, and 200+ Windows tools.`}
          </p>
          <button
            type="button"
            onClick={() => ultronStore.navigate('/ultron')}
            style={{ padding: '10px 18px', 'border-radius': '10px', border: 'none', background: 'var(--color-accent)', color: '#070203', 'font-weight': 700, cursor: 'pointer' }}
          >
            Launch Voice Mode
          </button>
        </Show>
      </div>
    </div>
  );
}
