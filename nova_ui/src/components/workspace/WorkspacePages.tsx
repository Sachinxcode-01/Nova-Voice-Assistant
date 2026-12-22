import { For, Show, createEffect, createMemo, createSignal, onMount } from 'solid-js';
import {
  Cpu,
  Database,
  FileText,
  HardDrive,
  Lock,
  Search,
  ShieldCheck,
  Sliders,
} from 'lucide-solid';
import { ALL_201_TOOLS, TOOL_SUITE_CATEGORIES } from '../../data/tools201Data';
import { ultronStore } from '../../state/ultronStore';
import { AudioMonitor } from '../voice/AudioMonitor';
import { CORE_EDITIONS, THEMES, type CoreMode, type LookMode, type ThemeId } from '../../types/ultron';

const LOCKED_VOICE = 'Leda';

const LANG_ENV_MAP: Record<string, string> = {
  'hi-IN': 'Hindi',
  'kn-IN': 'Kannada',
  'en-IN': 'English and Hindi',
  'en-GB': 'English (UK)',
  'en-US': 'English (US)',
};

export function WorkspacePages() {
  const [geminiModel, setGeminiModel] = createSignal('gemini-2.5-flash-native-audio-preview-12-2025');
  const [visionProvider, setVisionProvider] = createSignal('auto');
  const [openrouterModel, setOpenrouterModel] = createSignal('google/gemini-2.5-flash-lite');
  const [googleKey, setGoogleKey] = createSignal('');
  const [groqKey, setGroqKey] = createSignal('');
  const [tavilyKey, setTavilyKey] = createSignal('');
  const [youtubeKey, setYoutubeKey] = createSignal('');
  const [openrouterKey, setOpenrouterKey] = createSignal('');
  const [gmailId, setGmailId] = createSignal('');
  const [gmailAppPass, setGmailAppPass] = createSignal('');
  const [calendarIcs, setCalendarIcs] = createSignal('');
  const [homeCity, setHomeCity] = createSignal('');
  const [ollamaHost, setOllamaHost] = createSignal('http://localhost:11434');
  const [ollamaModel, setOllamaModel] = createSignal('qwen3.5:2b');
  const [screenUi, setScreenUi] = createSignal(false);
  const [notifications, setNotifications] = createSignal(true);
  const [hydratedFromHealth, setHydratedFromHealth] = createSignal(false);
  const [envActionMsg, setEnvActionMsg] = createSignal('');
  const [saveMsg, setSaveMsg] = createSignal('');
  const [diagMsg, setDiagMsg] = createSignal('');
  const [updateMsg, setUpdateMsg] = createSignal('');
  const [updateDismissed, setUpdateDismissed] = createSignal(false);
  const [screenOut, setScreenOut] = createSignal('');
  const [toolCat, setToolCat] = createSignal<string>('all');
  const [toolSearch, setToolSearch] = createSignal('');

  const filteredTools = createMemo(() => {
    const q = toolSearch().trim().toLowerCase();
    const cat = toolCat();
    return ALL_201_TOOLS.filter((t) => {
      if (cat !== 'all' && t.categoryId !== cat) return false;
      if (!q) return true;
      return (
        t.name.toLowerCase().includes(q) ||
        t.module.toLowerCase().includes(q) ||
        t.description.toLowerCase().includes(q)
      );
    });
  });

  const toolCounts = createMemo(() => {
    const counts: Record<string, number> = {};
    for (const c of TOOL_SUITE_CATEGORIES) counts[c.id] = 0;
    for (const t of ALL_201_TOOLS) counts[t.categoryId] = (counts[t.categoryId] ?? 0) + 1;
    return counts;
  });

  const s = () => ultronStore.settings();
  const h = () => ultronStore.health();
  const name = () => (s().assistantName || 'Nova').trim() || 'Nova';
  const creator = () => (s().createdBy || 'Sachin').trim() || 'Sachin';
  const owner = () => (s().ownerName || creator()).trim() || 'Sachin';

  onMount(() => {
    ultronStore.fetchHealth();
    void ultronStore.checkForUpdates();
  });

  createEffect(() => {
    const info = h();
    const cfg = info.config;
    if (hydratedFromHealth() || !cfg) return;
    if (cfg.geminiModel) setGeminiModel(cfg.geminiModel);
    if (cfg.visionProvider) setVisionProvider(cfg.visionProvider);
    if (cfg.openrouterModel) setOpenrouterModel(cfg.openrouterModel);
    if (cfg.ollamaHost) setOllamaHost(cfg.ollamaHost);
    if (cfg.ollamaModel) setOllamaModel(cfg.ollamaModel);
    if (cfg.screenUi !== undefined) setScreenUi(cfg.screenUi === '1' || cfg.screenUi === 'true');
    if (cfg.notifications !== undefined) setNotifications(cfg.notifications !== '0' && cfg.notifications !== 'false');
    if (info.homeCity) setHomeCity(info.homeCity);
    setHydratedFromHealth(true);
  });

  const badgeStyle = (kind: 'connected' | 'fallback' | 'missing') => ({
    display: 'inline-block',
    padding: '2px 8px',
    'border-radius': '999px',
    'font-size': '10.5px',
    'font-weight': 700,
    background:
      kind === 'connected'
        ? 'rgba(95, 224, 138, 0.16)'
        : kind === 'fallback'
          ? 'rgba(245, 165, 36, 0.16)'
          : 'rgba(255, 77, 94, 0.16)',
    color: kind === 'connected' ? '#5fe08a' : kind === 'fallback' ? '#f5a524' : '#ff6b7a',
  });

  const handleExportDiagnostics = async () => {
    setDiagMsg('Preparing redacted diagnostics bundle...');
    try {
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/diagnostics/export`);
      if (!res.ok) {
        setDiagMsg(ultronStore.friendlyErrorMessage(`Export failed (HTTP ${res.status})`));
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `nova-diagnostics-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.zip`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setDiagMsg('Redacted diagnostics zip downloaded (secrets stripped).');
    } catch (e) {
      setDiagMsg(ultronStore.friendlyErrorMessage(e));
    }
  };

  const handleCheckUpdates = async () => {
    setUpdateMsg('Checking GitHub Releases...');
    setUpdateDismissed(false);
    const res = await ultronStore.checkForUpdates(true);
    if (!res || !res.ok) {
      setUpdateMsg('Could not check updates (offline or GitHub unreachable).');
    } else if (res.updateAvailable) {
      setUpdateMsg(`Update available: v${res.latestVersion} (current v${res.currentVersion}).`);
    } else {
      setUpdateMsg(`Up to date (v${res.currentVersion}).`);
    }
  };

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
        NOVA_VOICE: LOCKED_VOICE,
        NOVA_GEMINI_MODEL: geminiModel().trim() || 'gemini-2.5-flash-native-audio-preview-12-2025',
        SCREEN_VISION_PROVIDER: visionProvider(),
        OPENROUTER_VISION_MODEL: openrouterModel().trim() || 'google/gemini-2.5-flash-lite',
        ...(googleKey().trim() ? { GOOGLE_API_KEY: googleKey().trim() } : {}),
        ...(groqKey().trim() ? { GROQ_API_KEY: groqKey().trim() } : {}),
        ...(tavilyKey().trim() ? { TAVILY_API_KEY: tavilyKey().trim() } : {}),
        ...(youtubeKey().trim() ? { YOUTUBE_API_KEY: youtubeKey().trim() } : {}),
        ...(openrouterKey().trim() ? { OPENROUTER_API_KEY: openrouterKey().trim() } : {}),
        ...(gmailId().trim() ? { GMAIL_ID: gmailId().trim() } : {}),
        ...(gmailAppPass().trim() ? { APP_PASS: gmailAppPass().trim() } : {}),
        ...(calendarIcs().trim() ? { GOOGLE_CALENDAR_ICS: calendarIcs().trim() } : {}),
        ...(homeCity().trim() ? { NOVA_HOME_CITY: homeCity().trim() } : {}),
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
        setGoogleKey('');
        setGroqKey('');
        setTavilyKey('');
        setYoutubeKey('');
        setOpenrouterKey('');
        setGmailId('');
        setGmailAppPass('');
        setCalendarIcs('');
        await ultronStore.fetchHealth();
        setSaveMsg(data.restarted ? 'Saved encrypted & agent restarted.' : 'Saved encrypted & synced.');
      } else {
        setSaveMsg(ultronStore.friendlyErrorMessage(data.error || 'Could not save settings.'));
      }
    } catch (e) {
      setSaveMsg(ultronStore.friendlyErrorMessage(e));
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
          <h1 class="ws-display" style={{ margin: '0 0 6px', 'font-size': '28px' }}>{`${name()} Operations Dashboard`}</h1>
          <p style={{ margin: '0 0 18px', 'font-size': '13.5px', color: 'var(--color-text-secondary)' }}>
            {`${name()} Voice Assistant · Built by ${creator()} · 201 registered Windows modules · LiveKit ${ultronStore.livekitConnected() ? 'Connected' : 'Standby'}`}
          </p>
          <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(210px, 1fr))', gap: '12px', 'margin-bottom': '18px' }}>
            <div class="ws-card">
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>CPU UTILIZATION</div>
              <div class="ws-display" style={{ 'font-size': '30px', 'font-weight': 700, color: 'var(--color-accent)', 'margin-top': '4px' }}>
                {ultronStore.stats().cpu != null ? `${Math.round(ultronStore.stats().cpu!)}%` : '—'}
              </div>
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-tertiary)', 'margin-top': '4px' }}>
                {ultronStore.stats().device?.cpuName || 'Host Processor'}
              </div>
            </div>
            <div class="ws-card">
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>MEMORY</div>
              <div class="ws-display" style={{ 'font-size': '30px', 'font-weight': 700, color: 'var(--color-accent)', 'margin-top': '4px' }}>
                {ultronStore.stats().ram_pct != null ? `${Math.round(ultronStore.stats().ram_pct!)}%` : '—'}
              </div>
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-tertiary)', 'margin-top': '4px' }}>
                {ultronStore.stats().device?.diskPct != null ? `Disk ${Math.round(ultronStore.stats().device!.diskPct!)}%` : 'System RAM'}
              </div>
            </div>
            <div class="ws-card">
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>{`${name().toUpperCase()} AGENT`}</div>
              <div class="ws-display" style={{ 'font-size': '22px', 'font-weight': 700, 'margin-top': '6px' }}>
                {h().agentStatus}
              </div>
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-success, #3dffa8)', 'margin-top': '4px' }}>
                {`${ALL_201_TOOLS.length} tools · ${TOOL_SUITE_CATEGORIES.length} suites`}
              </div>
            </div>
            <div class="ws-card">
              <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>SCREEN VISION</div>
              <button
                type="button"
                onClick={runScreenAnalysis}
                style={{ 'margin-top': '10px', padding: '8px 14px', 'border-radius': '999px', border: 'none', background: 'var(--color-accent)', color: '#041018', 'font-weight': 700, 'font-size': '12.5px', cursor: 'pointer' }}
              >
                Analyze Screen
              </button>
            </div>
          </div>
          <Show when={screenOut()}>
            <div class="ws-card" style={{ 'white-space': 'pre-wrap', 'font-size': '13.5px', 'line-height': 1.55 }}>
              {screenOut()}
            </div>
          </Show>
        </Show>

        <Show when={r() === '/data-sources'}>
          <h1 class="ws-display" style={{ margin: '0 0 6px', 'font-size': '28px' }}>Data Sources &amp; Security Vault</h1>
          <p style={{ margin: '0 0 18px', 'font-size': '13.5px', color: 'var(--color-text-secondary)' }}>
            {`Local-first storage and security layers connected to ${name()} Voice Assistant.`}
          </p>
          <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(260px, 1fr))', gap: '12px' }}>
            <div class="ws-card">
              <div style={{ display: 'flex', 'align-items': 'center', gap: '8px', 'margin-bottom': '6px' }}>
                <Lock size={16} style={{ color: 'var(--color-accent)' }} />
                <strong>DPAPI Secret Vault</strong>
              </div>
              <p style={{ margin: 0, 'font-size': '13px', color: 'var(--color-text-secondary)' }}>
                Encrypts GOOGLE_API_KEY and GROQ_API_KEY with Windows CryptProtectData bound to your user SID.
              </p>
            </div>
            <div class="ws-card">
              <div style={{ display: 'flex', 'align-items': 'center', gap: '8px', 'margin-bottom': '6px' }}>
                <Database size={16} style={{ color: 'var(--color-accent)' }} />
                <strong>Rolling Memory (memory.json)</strong>
              </div>
              <p style={{ margin: 0, 'font-size': '13px', color: 'var(--color-text-secondary)' }}>
                Persists recent user and assistant turns locally with user-only NTFS permissions.
              </p>
            </div>
            <div class="ws-card">
              <div style={{ display: 'flex', 'align-items': 'center', gap: '8px', 'margin-bottom': '6px' }}>
                <Sliders size={16} style={{ color: 'var(--color-accent)' }} />
                <strong>Preferences &amp; Instructions</strong>
              </div>
              <p style={{ margin: 0, 'font-size': '13px', color: 'var(--color-text-secondary)' }}>
                11 behavioral rules and preference handlers in Tools/user_choice.py.
              </p>
            </div>
            <div class="ws-card">
              <div style={{ display: 'flex', 'align-items': 'center', gap: '8px', 'margin-bottom': '6px' }}>
                <FileText size={16} style={{ color: 'var(--color-accent)' }} />
                <strong>Local Documents &amp; OCR</strong>
              </div>
              <p style={{ margin: 0, 'font-size': '13px', color: 'var(--color-text-secondary)' }}>
                Direct Word, Excel, PowerPoint, PDF, and Tesseract OCR pipelines.
              </p>
            </div>
          </div>
        </Show>

        <Show when={r() === '/agents'}>
          <h1 class="ws-display" style={{ margin: '0 0 6px', 'font-size': '28px' }}>Agents &amp; 201 Assistant Tools</h1>
          <p style={{ margin: '0 0 18px', 'font-size': '13.5px', color: 'var(--color-text-secondary)' }}>
            Manage the live realtime agent and inspect all 201 Windows automation tools registered in agent.py.
          </p>
          <div style={{ display: 'grid', gap: '14px' }}>
            <div class="ws-card">
              <div style={{ display: 'flex', 'flex-wrap': 'wrap', 'justify-content': 'space-between', 'align-items': 'center', gap: '12px' }}>
                <div>
                  <div style={{ display: 'flex', 'align-items': 'center', gap: '8px' }}>
                    <ShieldCheck size={16} style={{ color: 'var(--color-accent)' }} />
                    <strong>{`${name()} Realtime Voice Agent`}</strong>
                  </div>
                  <div style={{ 'font-size': '13px', color: 'var(--color-text-secondary)', 'margin-top': '4px' }}>
                    {`Built by ${creator()} · Status: ${h().agentStatus} · LiveKit ${ultronStore.livekitConnected() ? 'Connected' : 'Standby'}`}
                  </div>
                </div>
                <div style={{ display: 'flex', gap: '8px', 'flex-wrap': 'wrap' }}>
                  <button
                    type="button"
                    onClick={() => ultronStore.runSelfTest()}
                    style={{ padding: '8px 14px', 'border-radius': '999px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', color: 'var(--color-text)', cursor: 'pointer', 'font-size': '12.5px', 'font-weight': 600 }}
                  >
                    Run Self Test
                  </button>
                  <button
                    type="button"
                    onClick={() => ultronStore.sendWs('agent_restart')}
                    style={{ padding: '8px 14px', 'border-radius': '999px', border: 'none', background: 'var(--color-accent)', color: '#041018', 'font-weight': 700, cursor: 'pointer', 'font-size': '12.5px' }}
                  >
                    {`Restart ${name()} Agent`}
                  </button>
                </div>
              </div>
            </div>

            <div class="ws-card" style={{ display: 'grid', gap: '14px' }}>
              <div style={{ display: 'flex', 'flex-wrap': 'wrap', 'align-items': 'center', 'justify-content': 'space-between', gap: '10px' }}>
                <div style={{ display: 'flex', 'align-items': 'center', gap: '8px' }}>
                  <Cpu size={16} style={{ color: 'var(--color-accent)' }} />
                  <strong>{`201 Tools Registry (${filteredTools().length} shown)`}</strong>
                </div>
                <div style={{ display: 'flex', 'align-items': 'center', gap: '6px', padding: '6px 10px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', flex: '1 1 240px', 'max-width': '340px' }}>
                  <Search size={14} style={{ color: 'var(--color-text-tertiary)' }} />
                  <input
                    type="search"
                    placeholder="Filter 201 tools..."
                    value={toolSearch()}
                    onInput={(e) => setToolSearch(e.currentTarget.value)}
                    style={{ border: 'none', outline: 'none', background: 'transparent', color: 'var(--color-text)', width: '100%', 'font-size': '12.5px' }}
                  />
                </div>
              </div>

              <div style={{ display: 'flex', 'flex-wrap': 'wrap', gap: '6px' }}>
                <button
                  type="button"
                  class={`ws-tool-chip ${toolCat() === 'all' ? 'ws-tool-chip--active' : ''}`}
                  onClick={() => setToolCat('all')}
                >
                  {`All (${ALL_201_TOOLS.length})`}
                </button>
                <For each={TOOL_SUITE_CATEGORIES}>
                  {(cat) => (
                    <button
                      type="button"
                      class={`ws-tool-chip ${toolCat() === cat.id ? 'ws-tool-chip--active' : ''}`}
                      onClick={() => setToolCat(cat.id)}
                    >
                      {`${cat.shortLabel} (${toolCounts()[cat.id] ?? 0})`}
                    </button>
                  )}
                </For>
              </div>

              <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fill, minmax(230px, 1fr))', gap: '10px', 'max-height': '460px', 'overflow-y': 'auto', 'padding-right': '4px' }}>
                <For each={filteredTools()}>
                  {(tool) => (
                    <div style={{ padding: '12px', 'border-radius': '12px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', display: 'grid', gap: '5px' }}>
                      <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                        <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-accent)' }}>
                          {`#${String(tool.id).padStart(3, '0')}`}
                        </span>
                        <span class="ws-mono" style={{ 'font-size': '10.5px', color: 'var(--color-text-tertiary)' }}>
                          {tool.module}
                        </span>
                      </div>
                      <div class="ws-mono" style={{ 'font-size': '12.5px', 'font-weight': 600, 'word-break': 'break-word' }}>
                        {tool.name}
                      </div>
                      <div style={{ 'font-size': '12px', color: 'var(--color-text-secondary)', 'line-height': 1.45 }}>
                        {tool.description}
                      </div>
                    </div>
                  )}
                </For>
              </div>
            </div>
          </div>
        </Show>

        <Show when={r() === '/logs'}>
          <h1 class="ws-display" style={{ margin: '0 0 6px', 'font-size': '28px' }}>Agent logs</h1>
          <p style={{ margin: '0 0 18px', 'font-size': '13.5px', color: 'var(--color-text-secondary)' }}>
            {`Live microphone spectrum, detected voice tone, ${name()} response animation, and every tool call.`}
          </p>
          <div class="nlog-top">
            <AudioMonitor />
          </div>
          <Show
            when={ultronStore.toolFeed().length > 0}
            fallback={
              <div class="nlog-empty">
                {`Nothing yet. Ask ${name()} to do something and each tool call will appear here, newest first.`}
              </div>
            }
          >
            <div class="nlog-list">
              <For each={ultronStore.toolFeed()}>
                {(item) => (
                  <div class="nlog-card" data-channel={item.channel || 'tool'} data-status={item.status || 'done'}>
                    <div class="nlog-card__top">
                      <span class="nlog-card__name">{item.name.replace(/_/g, ' ')}</span>
                      <span class="nlog-card__meta">
                        <i class="nlog-card__status" />
                        {`${new Date(item.ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })} · ${item.channel || 'voice'}`}
                      </span>
                    </div>
                    <Show when={item.args && item.args !== '{}'}>
                      <pre class="nlog-card__args">{item.args}</pre>
                    </Show>
                    <div class="nlog-card__result">{item.result || 'Done'}</div>
                  </div>
                )}
              </For>
            </div>
          </Show>
        </Show>

        <Show when={r() === '/settings'}>
          <h1 class="ws-display" style={{ margin: '0 0 6px', 'font-size': '26px' }}>{`${name()} Settings & Configuration`}</h1>
          <p style={{ margin: '0 0 18px', 'font-size': '13px', color: 'var(--color-text-secondary)' }}>
            {`${name()} Voice Assistant · Built by ${creator()} · Creator & Owner: ${owner()}`}
          </p>

          <div style={{ display: 'grid', gap: '16px', 'max-width': '760px' }}>
            <Show when={ultronStore.updateInfo()?.updateAvailable && !updateDismissed()}>
              <div style={{ display: 'flex', 'flex-wrap': 'wrap', 'align-items': 'center', 'justify-content': 'space-between', gap: '10px', padding: '12px 16px', 'border-radius': '12px', border: '1px solid var(--color-accent)', background: 'color-mix(in srgb, var(--color-accent) 10%, var(--color-surface))', 'font-size': '13px' }}>
                <span>
                  {`New Nova release available: v${ultronStore.updateInfo()!.latestVersion} (you are on v${ultronStore.updateInfo()!.currentVersion}).`}
                </span>
                <div style={{ display: 'flex', gap: '8px', 'align-items': 'center' }}>
                  <a
                    href={ultronStore.updateInfo()!.downloadUrl || ultronStore.updateInfo()!.releaseUrl}
                    target="_blank"
                    rel="noreferrer"
                    style={{ padding: '6px 12px', 'border-radius': '8px', background: 'var(--color-accent)', color: '#070203', 'font-weight': 700, 'text-decoration': 'none', 'font-size': '12px' }}
                  >
                    Download Update
                  </a>
                  <button
                    type="button"
                    onClick={() => setUpdateDismissed(true)}
                    style={{ padding: '6px 10px', 'border-radius': '8px', border: '1px solid var(--color-border)', background: 'transparent', color: 'var(--color-text-secondary)', cursor: 'pointer', 'font-size': '12px' }}
                  >
                    Dismiss
                  </button>
                </div>
              </div>
            </Show>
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
                  <span>Look & Core Edition</span>
                  <select
                    value={s().look === 'humanoid' ? 'humanoid:neural' : `orb:${s().core}`}
                    onChange={(e) => {
                      const [look, core] = e.currentTarget.value.split(':') as [LookMode, CoreMode];
                      const spec = CORE_EDITIONS.find((ed) => ed.id === core);
                      ultronStore.updateSettings({
                        look,
                        core,
                        ...(look === 'orb' && spec?.isNew ? { theme: spec.defaultTheme } : {}),
                      });
                    }}
                    style={inputStyle}
                  >
                    <For each={CORE_EDITIONS}>
                      {(ed) => (
                        <option value={`orb:${ed.id}`}>
                          {ed.isNew ? `${ed.tier} · ${ed.label}` : ed.label}
                        </option>
                      )}
                    </For>
                    <option value="humanoid:neural">Humanoid Hologram (Sentinel 3D)</option>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>Language</span>
                  <select
                    value={s().lang}
                    onChange={(e) => ultronStore.updateSettings({ lang: e.currentTarget.value as 'hi-IN' | 'kn-IN' | 'en-IN' | 'en-GB' | 'en-US' })}
                    style={inputStyle}
                  >
                    <option value="hi-IN">{`Hindi (default · ${name()} replies in Hindi)`}</option>
                    <option value="kn-IN">{`Kannada (${name()} replies in Kannada)`}</option>
                    <option value="en-IN">English (India) & Hindi</option>
                    <option value="en-GB">English (UK)</option>
                    <option value="en-US">English (US)</option>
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
                  <span>Voice (Locked)</span>
                  <input type="text" value="LiveKit · Leda (Hindi / English / Kannada)" readOnly style={inputStyle} />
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

            {/* 3. API Keys (Encrypted DPAPI Vault) & Live Status */}
            <div style={cardStyle}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>
                API KEYS &amp; INTEGRATIONS (DPAPI ENCRYPTED VAULT)
              </div>
              <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(220px, 1fr))', gap: '10px', 'font-size': '12.5px' }}>
                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                    <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>GOOGLE_API_KEY *</span>
                    <span style={badgeStyle(h().hasGoogleKey ? 'connected' : 'missing')}>{h().hasGoogleKey ? 'Connected' : 'Not set'}</span>
                  </div>
                  <input type="password" placeholder={h().hasGoogleKey ? '•••••• (saved — enter to replace)' : 'AIza... (required for voice)'} value={googleKey()} onInput={(e) => setGoogleKey(e.currentTarget.value)} style={{ ...inputStyle, width: '100%', 'margin-top': '8px', 'box-sizing': 'border-box' }} />
                </div>

                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                    <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>GROQ_API_KEY</span>
                    <span style={badgeStyle(h().hasGroqKey ? 'connected' : h().hasGoogleKey ? 'fallback' : 'missing')}>{h().hasGroqKey ? 'Connected' : h().hasGoogleKey ? 'Fallback' : 'Not set'}</span>
                  </div>
                  <input type="password" placeholder={h().hasGroqKey ? '•••••• (saved)' : 'gsk_... (optional fast fallback)'} value={groqKey()} onInput={(e) => setGroqKey(e.currentTarget.value)} style={{ ...inputStyle, width: '100%', 'margin-top': '8px', 'box-sizing': 'border-box' }} />
                </div>

                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                    <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>TAVILY_API_KEY</span>
                    <span style={badgeStyle(h().hasTavilyKey ? 'connected' : 'fallback')}>{h().hasTavilyKey ? 'Connected' : 'Fallback'}</span>
                  </div>
                  <input type="password" placeholder={h().hasTavilyKey ? '•••••• (saved)' : 'tvly-... (DuckDuckGo fallback)'} value={tavilyKey()} onInput={(e) => setTavilyKey(e.currentTarget.value)} style={{ ...inputStyle, width: '100%', 'margin-top': '8px', 'box-sizing': 'border-box' }} />
                </div>

                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                    <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>YOUTUBE_API_KEY</span>
                    <span style={badgeStyle(h().hasYouTubeKey ? 'connected' : 'missing')}>{h().hasYouTubeKey ? 'Connected' : 'Not set'}</span>
                  </div>
                  <input type="password" placeholder={h().hasYouTubeKey ? '•••••• (saved)' : 'Optional YouTube Data key'} value={youtubeKey()} onInput={(e) => setYoutubeKey(e.currentTarget.value)} style={{ ...inputStyle, width: '100%', 'margin-top': '8px', 'box-sizing': 'border-box' }} />
                </div>

                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                    <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>OPENROUTER_API_KEY</span>
                    <span style={badgeStyle(h().hasOpenRouterKey ? 'connected' : 'fallback')}>{h().hasOpenRouterKey ? 'Connected' : 'Fallback'}</span>
                  </div>
                  <input type="password" placeholder={h().hasOpenRouterKey ? '•••••• (saved)' : 'sk-or-v1-... (Gemini/Ollama fallback)'} value={openrouterKey()} onInput={(e) => setOpenrouterKey(e.currentTarget.value)} style={{ ...inputStyle, width: '100%', 'margin-top': '8px', 'box-sizing': 'border-box' }} />
                </div>

                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                    <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>LIVEKIT BACKBONE</span>
                    <span style={badgeStyle(h().hasLiveKit ? 'connected' : 'missing')}>{h().hasLiveKit ? 'Connected' : 'Not set'}</span>
                  </div>
                  <div style={{ 'font-size': '12px', color: 'var(--color-text-secondary)', 'margin-top': '10px' }}>
                    {h().hasRemoteTokenEndpoint
                      ? 'Using server-side token endpoint'
                      : h().hasLiveKit
                        ? `Room: ${h().roomName || 'nova-room'}`
                        : 'Configure livekit.env or token server'}
                  </div>
                </div>

                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', 'grid-column': '1 / -1' }}>
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                    <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>GMAIL (GMAIL_ID + APP_PASS)</span>
                    <span style={badgeStyle(h().hasGmail ? 'connected' : 'missing')}>{h().hasGmail ? 'Connected' : 'Not set'}</span>
                  </div>
                  <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(220px, 1fr))', gap: '8px', 'margin-top': '8px' }}>
                    <input type="email" placeholder={h().hasGmail ? '•••••• (saved)' : 'you@gmail.com'} value={gmailId()} onInput={(e) => setGmailId(e.currentTarget.value)} style={inputStyle} />
                    <input type="password" placeholder={h().hasGmail ? '•••••• (saved)' : '16-char Google App Password'} value={gmailAppPass()} onInput={(e) => setGmailAppPass(e.currentTarget.value)} style={inputStyle} />
                  </div>
                  <div style={{ 'font-size': '11.5px', color: 'var(--color-text-secondary)', 'margin-top': '6px' }}>
                    Use a <strong>Google App Password</strong> (Google Account → Security → 2-Step Verification → App Passwords), never your main Gmail password.
                  </div>
                </div>

                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                    <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>GOOGLE_CALENDAR_ICS</span>
                    <span style={badgeStyle(h().hasCalendarIcs ? 'connected' : 'missing')}>{h().hasCalendarIcs ? 'Connected' : 'Not set'}</span>
                  </div>
                  <input type="password" placeholder={h().hasCalendarIcs ? '•••••• (saved)' : 'https://calendar.google.com/.../basic.ics'} value={calendarIcs()} onInput={(e) => setCalendarIcs(e.currentTarget.value)} style={{ ...inputStyle, width: '100%', 'margin-top': '8px', 'box-sizing': 'border-box' }} />
                </div>

                <div style={{ padding: '10px 12px', 'border-radius': '10px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)' }}>
                  <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', gap: '6px' }}>
                    <span class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>NOVA_HOME_CITY</span>
                    <span style={badgeStyle(h().homeCity ? 'connected' : 'missing')}>{h().homeCity ? 'Connected' : 'Not set'}</span>
                  </div>
                  <input type="text" placeholder="e.g. Pune, New Delhi, Mumbai" value={homeCity()} onInput={(e) => setHomeCity(e.currentTarget.value)} style={{ ...inputStyle, width: '100%', 'margin-top': '8px', 'box-sizing': 'border-box' }} />
                </div>
              </div>

              <div style={{ 'font-size': '12px', color: 'var(--color-text-secondary)', 'line-height': 1.55 }}>
                Keys entered above are encrypted at rest with Windows DPAPI (bound to your Windows login). You can also set them as Windows Environment Variables.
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
                  Re-check &amp; Start Agent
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
                    <option value="auto">auto (OpenRouter → Gemini → Ollama → OCR)</option>
                    <option value="openrouter">openrouter (cloud vision)</option>
                    <option value="gemini">gemini</option>
                    <option value="ollama">ollama (fixed local)</option>
                  </select>
                </label>
                <label style={{ display: 'grid', gap: '4px', 'font-size': '13px' }}>
                  <span>OPENROUTER_VISION_MODEL</span>
                  <input type="text" placeholder="google/gemini-2.5-flash-lite" value={openrouterModel()} onInput={(e) => setOpenrouterModel(e.currentTarget.value)} style={inputStyle} />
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

            {/* 4. Diagnostics & Updates */}
            <div style={cardStyle}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>
                DIAGNOSTICS &amp; UPDATES
              </div>
              <div style={{ 'font-size': '12.5px', color: 'var(--color-text-secondary)', 'line-height': 1.5 }}>
                {`Version v${h().appVersion || '2.1'} · Voice ID: ${h().voiceprint?.voiceIdActive ? 'Active' : h().voiceprint?.enrolled ? 'Samples saved (model pending)' : 'Not enrolled'} · Diagnostics export automatically redacts API keys, passwords, OTPs, and card numbers.`}
              </div>
              <div style={{ display: 'flex', 'flex-wrap': 'wrap', gap: '10px', 'align-items': 'center' }}>
                <button
                  type="button"
                  onClick={handleExportDiagnostics}
                  style={{ padding: '8px 14px', 'border-radius': '8px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', color: 'var(--color-text)', 'font-weight': 600, cursor: 'pointer' }}
                >
                  Export Redacted Diagnostics (.zip)
                </button>
                <button
                  type="button"
                  onClick={handleCheckUpdates}
                  style={{ padding: '8px 14px', 'border-radius': '8px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', color: 'var(--color-text)', 'font-weight': 600, cursor: 'pointer' }}
                >
                  Check for Updates
                </button>
                <button
                  type="button"
                  onClick={() => ultronStore.navigate('/privacy')}
                  style={{ padding: '8px 14px', 'border-radius': '8px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', color: 'var(--color-text)', 'font-weight': 600, cursor: 'pointer' }}
                >
                  Privacy &amp; Terms
                </button>
                <Show when={diagMsg()}>
                  <span style={{ 'font-size': '12px', color: 'var(--color-text-secondary)' }}>{diagMsg()}</span>
                </Show>
                <Show when={updateMsg()}>
                  <span style={{ 'font-size': '12px', color: 'var(--color-text-secondary)' }}>{updateMsg()}</span>
                </Show>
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

        <Show when={r() === '/privacy'}>
          <h1 class="ws-display" style={{ margin: '0 0 6px', 'font-size': '28px' }}>Privacy &amp; Terms</h1>
          <p style={{ margin: '0 0 18px', 'font-size': '13.5px', color: 'var(--color-text-secondary)' }}>
            {`How ${name()} handles your voice, screen, keys, and local data on Windows.`}
          </p>

          <div style={{ display: 'grid', gap: '16px', 'max-width': '760px' }}>
            <div style={cardStyle}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>
                WHAT LEAVES YOUR PC
              </div>
              <ul style={{ margin: 0, 'padding-left': '18px', display: 'grid', gap: '8px', 'font-size': '13px', color: 'var(--color-text-secondary)', 'line-height': 1.55 }}>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>Voice &amp; Audio → LiveKit Cloud / Google Gemini:</strong>{' '}
                  When voice mode is active, microphone audio is streamed over WebRTC through LiveKit to Google Gemini (Native Audio Realtime, locked voice Leda) for transcription and replies.
                </li>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>Web Search → Tavily / DuckDuckGo:</strong>{' '}
                  Search queries are sent to Tavily when <code>TAVILY_API_KEY</code> is configured, or to DuckDuckGo as the default fallback.
                </li>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>Screen &amp; Camera Vision → OpenRouter / Google Gemini:</strong>{' '}
                  Frames leave your PC only when you explicitly ask Nova to analyze your screen or camera. Selecting Ollama or OCR keeps vision processing local.
                </li>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>Optional LLM Fallbacks:</strong>{' '}
                  Text fallbacks only contact providers whose API keys you add (such as Groq, OpenRouter, OpenAI, Anthropic, Mistral, NVIDIA, DeepSeek, Z.ai, MiniMax, or AtlasCloud).
                </li>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>Update Checks → GitHub Releases:</strong>{' '}
                  On startup, Nova makes a read-only request to <code>api.github.com</code> to check for newer installer versions. No personal data or usage telemetry is sent.
                </li>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>Secret Redaction:</strong>{' '}
                  Before logs or untrusted tool outputs are stored or exported, <code>nova_store.redact()</code> masks API keys, tokens, OTPs, passwords, and Luhn-valid card numbers.
                </li>
              </ul>
            </div>

            <div style={cardStyle}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>
                WHAT STAYS LOCAL ON YOUR PC
              </div>
              <ul style={{ margin: 0, 'padding-left': '18px', display: 'grid', gap: '8px', 'font-size': '13px', color: 'var(--color-text-secondary)', 'line-height': 1.55 }}>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>SQLite Database (<code>nova.db</code>):</strong>{' '}
                  Saved memories, persistent reminders, and redacted action logs stay in <code>%LOCALAPPDATA%\NovaVoiceAssistant</code>.
                </li>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>Windows DPAPI Secret Vault (<code>vault.dpapi</code>):</strong>{' '}
                  API keys are encrypted with Windows <code>CryptProtectData</code> bound to your Windows user account SID, protected by user-only NTFS permissions.
                </li>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>App-Usage Exe Names &amp; Context Learning:</strong>{' '}
                  Active executable names and learned workflow shortcuts stay strictly on your device.
                </li>
                <li>
                  <strong style={{ color: 'var(--color-text)' }}>Voiceprint Recordings &amp; Logs:</strong>{' '}
                  Enrolled voice samples and local crash/security logs never leave your PC automatically. Diagnostics are only exported when you click <strong>Export Redacted Diagnostics (.zip)</strong>.
                </li>
              </ul>
            </div>

            <div style={cardStyle}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>
                TERMS OF USE
              </div>
              <ul style={{ margin: 0, 'padding-left': '18px', display: 'grid', gap: '8px', 'font-size': '13px', color: 'var(--color-text-secondary)', 'line-height': 1.55 }}>
                <li>Released under the <strong>MIT License</strong>, provided “as is” without warranty.</li>
                <li>You are responsible for your own third-party API keys, accounts, quotas, and terms (Google Gemini, LiveKit, search, and optional fallback providers).</li>
                <li>Desktop automation and Pilot Mode act directly on your Windows PC. Review confirmation prompts for high-risk actions and press <code>Esc × 2</code> anytime to halt immediately.</li>
                <li>Zero ads, zero hidden analytics, and zero paywalls.</li>
              </ul>
            </div>

            <div style={{ display: 'flex', 'flex-wrap': 'wrap', gap: '10px', 'align-items': 'center' }}>
              <button
                type="button"
                onClick={handleExportDiagnostics}
                style={{ padding: '8px 14px', 'border-radius': '8px', border: '1px solid var(--color-border)', background: 'var(--color-bg-secondary)', color: 'var(--color-text)', 'font-weight': 600, cursor: 'pointer' }}
              >
                Export Redacted Diagnostics (.zip)
              </button>
              <button
                type="button"
                onClick={() => ultronStore.navigate('/settings')}
                style={{ padding: '8px 14px', 'border-radius': '8px', border: 'none', background: 'var(--color-accent)', color: '#070203', 'font-weight': 700, cursor: 'pointer' }}
              >
                Back to Settings
              </button>
              <Show when={diagMsg()}>
                <span style={{ 'font-size': '12px', color: 'var(--color-text-secondary)' }}>{diagMsg()}</span>
              </Show>
            </div>
          </div>
        </Show>

        <Show when={r() === '/profile'}>
          <h1 class="ws-display" style={{ margin: '0 0 6px', 'font-size': '28px' }}>{`${name()} Profile`}</h1>
          <p style={{ margin: '0 0 18px', 'font-size': '13.5px', color: 'var(--color-text-secondary)' }}>
            {`Assistant identity, voice, and account settings for ${name()} Voice Assistant.`}
          </p>
          <div style={{ display: 'grid', gap: '16px', 'max-width': '640px' }}>
            <div class="ws-card" style={{ display: 'grid', gap: '12px' }}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>IDENTITY</div>
              <div style={{ display: 'grid', gap: '10px' }}>
                <div style={{ display: 'flex', 'align-items': 'center', gap: '12px' }}>
                  <div style={{ width: '52px', height: '52px', 'border-radius': '50%', background: 'color-mix(in srgb, var(--color-accent) 20%, var(--color-surface))', display: 'flex', 'align-items': 'center', 'justify-content': 'center', 'font-size': '22px', 'font-weight': 700, color: 'var(--color-accent)' }}>
                    {name().charAt(0).toUpperCase()}
                  </div>
                  <div>
                    <div class="ws-display" style={{ 'font-size': '20px', 'font-weight': 700 }}>{name()}</div>
                    <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-text-secondary)' }}>{`Built by ${creator()} · Owner ${owner()}`}</div>
                  </div>
                </div>
              </div>
            </div>
            <div class="ws-card" style={{ display: 'grid', gap: '12px' }}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>VOICE SETTINGS</div>
              <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(200px, 1fr))', gap: '10px' }}>
                <div>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>VOICE ENGINE</div>
                  <div style={{ 'font-weight': 600, 'margin-top': '4px' }}>LiveKit Gemini Realtime</div>
                </div>
                <div>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>VOICE ID</div>
                  <div style={{ 'font-weight': 600, 'margin-top': '4px' }}>Leda</div>
                </div>
                <div>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>LANGUAGE</div>
                  <div style={{ 'font-weight': 600, 'margin-top': '4px' }}>{s().lang}</div>
                </div>
                <div>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>SPEAKING SPEED</div>
                  <div style={{ 'font-weight': 600, 'margin-top': '4px' }}>{`${s().speakingSpeed.toFixed(2)}x`}</div>
                </div>
              </div>
            </div>
            <div class="ws-card" style={{ display: 'grid', gap: '12px' }}>
              <div class="ws-mono" style={{ 'font-size': '11.5px', color: 'var(--color-accent)', 'font-weight': 700 }}>SYSTEM STATUS</div>
              <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(160px, 1fr))', gap: '10px' }}>
                <div>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>AGENT STATUS</div>
                  <div style={{ 'font-weight': 600, 'margin-top': '4px', color: h().agentStatus === 'running' ? 'var(--color-success)' : 'var(--color-accent-amber)' }}>{h().agentStatus}</div>
                </div>
                <div>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>LIVEKIT</div>
                  <div style={{ 'font-weight': 600, 'margin-top': '4px', color: ultronStore.livekitConnected() ? 'var(--color-success)' : 'var(--color-accent-amber)' }}>{ultronStore.livekitConnected() ? 'Connected' : 'Standby'}</div>
                </div>
                <div>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>CPU</div>
                  <div style={{ 'font-weight': 600, 'margin-top': '4px' }}>{ultronStore.stats().cpu != null ? `${Math.round(ultronStore.stats().cpu!)}%` : '—'}</div>
                </div>
                <div>
                  <div class="ws-mono" style={{ 'font-size': '11px', color: 'var(--color-text-secondary)' }}>RAM</div>
                  <div style={{ 'font-weight': 600, 'margin-top': '4px' }}>{ultronStore.stats().ram_pct != null ? `${Math.round(ultronStore.stats().ram_pct!)}%` : '—'}</div>
                </div>
              </div>
            </div>
          </div>
        </Show>

        <Show when={r() === '/get-started'}>
          <h1 class="ws-display" style={{ margin: '0 0 8px', 'font-size': '28px' }}>{`Get Started with ${name()}`}</h1>
          <p style={{ color: 'var(--color-text-secondary)', 'margin-bottom': '18px' }}>
            {`${name()} Voice Assistant — Built by ${creator()}. Switch to Voice Mode anytime to control the Neural Orb HUD, Vision drawer, Pilot Mode, and 201 Windows tools.`}
          </p>
          <div style={{ display: 'grid', 'grid-template-columns': 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', 'margin-bottom': '18px' }}>
            <div class="ws-card">
              <HardDrive size={16} style={{ color: 'var(--color-accent)', 'margin-bottom': '6px' }} />
              <div style={{ 'font-weight': 700, 'margin-bottom': '4px' }}>1. Verify API Key &amp; Env</div>
              <div style={{ 'font-size': '12.5px', color: 'var(--color-text-secondary)' }}>Add GOOGLE_API_KEY in Settings or Windows Environment Variables.</div>
            </div>
            <div class="ws-card">
              <Cpu size={16} style={{ color: 'var(--color-accent)', 'margin-bottom': '6px' }} />
              <div style={{ 'font-weight': 700, 'margin-bottom': '4px' }}>2. Explore 201 Tools</div>
              <div style={{ 'font-size': '12.5px', color: 'var(--color-text-secondary)' }}>Browse VS Code, Excel, Vision, OCR, and File suites in Agents.</div>
            </div>
            <div class="ws-card">
              <ShieldCheck size={16} style={{ color: 'var(--color-accent)', 'margin-bottom': '6px' }} />
              <div style={{ 'font-weight': 700, 'margin-bottom': '4px' }}>3. Enter Live Voice</div>
              <div style={{ 'font-size': '12.5px', color: 'var(--color-text-secondary)' }}>Use Space for push-to-talk or Esc twice to halt Pilot Mode anytime.</div>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '10px', 'flex-wrap': 'wrap' }}>
            <button
              type="button"
              onClick={() => ultronStore.navigate('/ultron')}
              style={{ padding: '10px 20px', 'border-radius': '999px', border: 'none', background: 'var(--color-accent)', color: '#041018', 'font-weight': 700, cursor: 'pointer' }}
            >
              Launch Voice Mode
            </button>
            <button
              type="button"
              onClick={() => ultronStore.navigate('/agents')}
              style={{ padding: '10px 18px', 'border-radius': '999px', border: '1px solid var(--color-border)', background: 'var(--color-surface)', color: 'var(--color-text)', 'font-weight': 600, cursor: 'pointer' }}
            >
              Browse 201 Tools
            </button>
          </div>
        </Show>
      </div>
    </div>
  );
}
