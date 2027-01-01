import { X } from 'lucide-solid';
import { For, Show, createSignal, onMount } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';
import { CORE_EDITIONS, THEMES, type CoreMode, type LookMode, type ThemeId } from '../../types/ultron';

const LOCKED_VOICE = 'Leda';

const MIC_LABELS = ['Noisy room', 'Low', 'Normal', 'High', 'Quiet room'];

export function SettingsDrawer() {
  const [phonePairedOpen, setPhonePairedOpen] = createSignal(false);
  const [supporterInput, setSupporterInput] = createSignal('');
  const [syncStatus, setSyncStatus] = createSignal('');
  const [diagStatus, setDiagStatus] = createSignal('');
  const [friends, setFriends] = createSignal<
    Array<{ folder: string; name: string; is_boss: boolean; sample_count: number; has_embedding: boolean; style?: string }>
  >([]);
  const [friendName, setFriendName] = createSignal('');
  const [friendStyle, setFriendStyle] = createSignal('');
  const [friendStatus, setFriendStatus] = createSignal('');
  let friendFileInput: HTMLInputElement | undefined;
  let chatBackupInput: HTMLInputElement | undefined;

  const ownerHeaders = (): Record<string, string> => {
    const key = (s().ownerKey || '').trim();
    return key ? { 'X-Nova-Owner-Key': key } : {};
  };

  const loadFriends = async () => {
    try {
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/friends/voices`, { credentials: 'include' });
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data.profiles)) setFriends(data.profiles);
    } catch {
      // ignore when backend is offline
    }
  };

  onMount(() => {
    void loadFriends();
  });

  const handleUploadFriendVoice = async () => {
    const fname = friendName().trim();
    if (!fname) {
      setFriendStatus('Enter a friend name first.');
      return;
    }
    const files = friendFileInput?.files;
    if (!files || files.length === 0) {
      setFriendStatus('Choose one or more audio clips (.wav/.mp3/.m4a/.ogg/.webm).');
      return;
    }
    setFriendStatus(`Uploading & enrolling ${fname}...`);
    try {
      const fd = new FormData();
      fd.append('name', fname);
      if (friendStyle().trim()) fd.append('style', friendStyle().trim());
      for (const f of Array.from(files)) fd.append('clips', f);
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/friends/voices/upload`, {
        method: 'POST',
        headers: ownerHeaders(),
        credentials: 'include',
        body: fd,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) {
        setFriendStatus(data.error || `Upload failed (HTTP ${res.status})`);
        return;
      }
      if (Array.isArray(data.profiles)) setFriends(data.profiles);
      setFriendName('');
      setFriendStyle('');
      if (friendFileInput) friendFileInput.value = '';
      setFriendStatus(`Saved ${data.savedClips || 0} clip(s) for ${data.name}.`);
    } catch (err) {
      setFriendStatus(ultronStore.friendlyErrorMessage(err));
    }
  };

  const handleRebuildFriends = async () => {
    setFriendStatus('Rebuilding voiceprints...');
    try {
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/friends/voices/rebuild`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...ownerHeaders() },
        credentials: 'include',
        body: JSON.stringify({}),
      });
      const data = await res.json().catch(() => ({}));
      if (Array.isArray(data.profiles)) setFriends(data.profiles);
      setFriendStatus(
        data.ok
          ? `Rebuilt: ${(data.built || []).join(', ') || 'none'}`
          : data.error || 'Rebuild failed.'
      );
    } catch (err) {
      setFriendStatus(ultronStore.friendlyErrorMessage(err));
    }
  };

  const handleRemoveFriend = async (fname: string) => {
    setFriendStatus(`Removing ${fname}...`);
    try {
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/friends/voices/remove`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...ownerHeaders() },
        credentials: 'include',
        body: JSON.stringify({ name: fname }),
      });
      const data = await res.json().catch(() => ({}));
      if (Array.isArray(data.profiles)) setFriends(data.profiles);
      setFriendStatus(data.ok ? `Removed ${fname}.` : data.error || 'Remove failed.');
    } catch (err) {
      setFriendStatus(ultronStore.friendlyErrorMessage(err));
    }
  };

  const handleExportChatBackup = () => {
    try {
      const json = ultronStore.exportChatsBackup();
      const blob = new Blob([json], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `nova-chats-backup-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.json`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      setDiagStatus('Chat backup JSON downloaded. Save it to Drive or any folder.');
    } catch (err) {
      setDiagStatus(ultronStore.friendlyErrorMessage(err));
    }
  };

  const handleRestoreChatBackup = async (e: Event) => {
    const input = e.currentTarget as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    if (!file) return;
    try {
      const text = await file.text();
      const res = ultronStore.importChatsBackup(text);
      if (!res.ok) {
        setDiagStatus(res.error);
        return;
      }
      setDiagStatus(
        `Restored ${res.addedThreads} new thread(s), ${res.addedMessages} new message(s) (${res.totalThreads} total).`,
      );
    } catch (err) {
      setDiagStatus(ultronStore.friendlyErrorMessage(err));
    }
  };

  const handleExportDiagnostics = async () => {
    setDiagStatus('Preparing redacted logs...');
    try {
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/diagnostics/export`);
      if (!res.ok) {
        setDiagStatus(ultronStore.friendlyErrorMessage(`Export failed (HTTP ${res.status})`));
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
      setDiagStatus('Redacted diagnostics zip downloaded.');
    } catch (err) {
      setDiagStatus(ultronStore.friendlyErrorMessage(err));
    }
  };

  const s = () => ultronStore.settings();
  const name = () => (s().assistantName || 'Nova').trim() || 'Nova';
  const isPhone = () => ultronStore.health().deviceMode !== 'pc';

  const handleSyncToBackend = async () => {
    setSyncStatus('Saving & syncing...');
    try {
      const cur = s();
      const base = ultronStore.getBackendHttpBase();
      const langMap: Record<string, string> = {
        'hi-IN': 'Hindi',
        'kn-IN': 'Kannada',
        'en-IN': 'English and Hindi',
        'en-GB': 'English (UK)',
        'en-US': 'English (US)',
      };
      const body: Record<string, string> = {
        NOVA_NAME: name(),
        NOVA_CREATOR: (cur.createdBy || 'Sachin').trim() || 'Sachin',
        NOVA_OWNER: (cur.ownerName || cur.createdBy || 'Sachin').trim() || 'Sachin',
        USER_NAME: cur.actualName.trim(),
        NOVA_CALL_USER: cur.callUser.trim(),
        LAN: langMap[cur.lang] || cur.lang,
        NOVA_REPLIES: cur.replies,
        NOVA_WAKE_WORD: cur.wakeWord ? '1' : '0',
        NOVA_BARGE_IN: cur.bargeIn ? '1' : '0',
        NOVA_PAUSE_MS: String(cur.pauseMs),
        NOVA_OWNER_LOCK: cur.ownerLock ? '1' : '0',
      };
      if (cur.ownerLock && cur.ownerKey) {
        body.NOVA_OWNER_KEY = cur.ownerKey;
      }
      body.NOVA_VOICE = LOCKED_VOICE;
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
        setSyncStatus(data.restarted ? 'Saved & agent restarted.' : 'Saved & synced.');
      } else {
        setSyncStatus(data.error || 'Could not save.');
      }
    } catch (err) {
      setSyncStatus(`Saved locally (${String(err)})`);
    }
  };

  const handleReplayTour = () => {
    ultronStore.setSettingsOpen(false);
    ultronStore.openTourAtStep(1);
  };

  const handleRecordVoice = () => {
    ultronStore.setSettingsOpen(false);
    ultronStore.openTourAtStep(5);
  };

  const handleResetVoice = async () => {
    ultronStore.updateSettings({ voiceprintEnrolled: false });
    ultronStore.sendWs('voiceprint_reset');
    try {
      const base = ultronStore.getBackendHttpBase();
      await fetch(`${base}/voiceprint/reset`, {
        method: 'POST',
        headers: ownerHeaders(),
        credentials: 'include',
      });
      await ultronStore.fetchHealth();
    } catch {
      // backend offline
    }
  };

  const handlePairPhone = async () => {
    setPhonePairedOpen(true);
    setSyncStatus('Starting phone continuity bridge...');
    try {
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/continuity/start`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setSyncStatus(data.error || 'Could not start continuity bridge.');
        return;
      }
      const pinRes = await fetch(`${base}/continuity/pin`, { method: 'POST' });
      const pinData = await pinRes.json();
      const url = data.url || data.lanUrl || window.location.origin;
      const pin = pinData.pin || data.pin || '';
      ultronStore.updateSettings({
        phonePairingKey: pin,
        phonePcAddress: url,
      });
      setSyncStatus(pin ? `Bridge live — PIN: ${pin}` : 'Bridge live.');
    } catch (err) {
      setSyncStatus(`Could not reach continuity bridge (${String(err)})`);
    }
  };

  const handleUnpairPhones = async () => {
    setPhonePairedOpen(false);
    try {
      const base = ultronStore.getBackendHttpBase();
      await fetch(`${base}/continuity/stop`, { method: 'POST' });
      ultronStore.updateSettings({ phonePairingKey: '', phoneLinked: false });
      setSyncStatus('Phone continuity bridge stopped.');
    } catch (err) {
      setSyncStatus(`Could not stop bridge (${String(err)})`);
    }
  };

  const handleAddSupporterKey = () => {
    const key = supporterInput().trim();
    if (!key) return;
    ultronStore.updateSettings({
      supporterKey: key,
      supporterName: s().createdBy || 'Supporter',
    });
    setSupporterInput('');
  };

  return (
    <>
      <div class="jv-drawer-backdrop" onClick={() => ultronStore.setSettingsOpen(false)} />
      <aside class="jv-drawer" aria-label="Settings">
        <div class="jv-drawer-head">
          <h2>Settings</h2>
          <button
            type="button"
            class="jv-icon"
            aria-label="Close settings"
            onClick={() => ultronStore.setSettingsOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        {/* Theme Swatches */}
        <div class="jv-field">
          <label>Theme</label>
          <div class="jv-swatches">
            <For each={THEMES}>
              {(t) => (
                <button
                  type="button"
                  class="jv-swatch"
                  classList={{ on: s().theme === t.id }}
                  style={{ background: t.hex }}
                  aria-label={t.label}
                  title={t.label}
                  onClick={() => ultronStore.updateSettings({ theme: t.id as ThemeId })}
                />
              )}
            </For>
          </div>
        </div>

        {/* Look */}
        <div class="jv-field">
          <label for="jv-look">Look</label>
          <select
            id="jv-look"
            value={s().look}
            onChange={(e) => ultronStore.updateSettings({ look: e.currentTarget.value as LookMode })}
          >
            <option value="orb">Orb</option>
            <option value="humanoid">Humanoid (Sentinel hologram, full screen)</option>
          </select>
        </div>

        {/* Core */}
        <div class="jv-field">
          <label for="jv-core-sel">Core & UI Edition</label>
          <select
            id="jv-core-sel"
            value={s().core}
            onChange={(e) => {
              const core = e.currentTarget.value as CoreMode;
              const spec = CORE_EDITIONS.find((ed) => ed.id === core);
              ultronStore.updateSettings({
                core,
                ...(spec?.isNew ? { theme: spec.defaultTheme } : {}),
              });
            }}
          >
            <For each={CORE_EDITIONS}>
              {(ed) => (
                <option value={ed.id}>
                  {ed.isNew ? `${ed.tier} · ${ed.label}` : ed.label}
                </option>
              )}
            </For>
          </select>
        </div>

        {/* Brain */}
        <div class="jv-field">
          <label for="jv-brain">Brain</label>
          <select
            id="jv-brain"
            value={s().brain}
            onChange={(e) => ultronStore.updateSettings({ brain: e.currentTarget.value as 'cloud' | 'local' })}
          >
            <option value="cloud">Cloud first (fast, free, auto-fallback)</option>
            <option value="local">Local only (private, slower)</option>
          </select>
        </div>

        {/* Speech recognition */}
        <div class="jv-field">
          <label for="jv-stt">Speech recognition</label>
          <select
            id="jv-stt"
            value={s().stt}
            onChange={(e) => ultronStore.updateSettings({ stt: e.currentTarget.value as 'livekit' | 'browser' | 'whisper' })}
          >
            <option value="livekit">LiveKit Realtime (default, WebRTC + Gemini Native Audio)</option>
            <option value="browser">Browser fallback (offline Web Speech API)</option>
            <option value="whisper">Private (local Whisper, ~2–4 s slower)</option>
          </select>
        </div>

        {/* Language you speak */}
        <div class="jv-field">
          <label for="jv-lang">Language you speak</label>
          <select
            id="jv-lang"
            value={s().lang}
            onChange={(e) =>
              ultronStore.updateSettings({
                lang: e.currentTarget.value as 'hi-IN' | 'kn-IN' | 'en-IN' | 'en-GB' | 'en-US',
              })
            }
          >
            <option value="hi-IN">{`Hindi (default · ${name()} replies in Hindi)`}</option>
            <option value="kn-IN">{`Kannada (${name()} replies in Kannada)`}</option>
            <option value="en-IN">English (India)</option>
            <option value="en-GB">English (UK)</option>
            <option value="en-US">English (US)</option>
          </select>
        </div>

        {/* Voice (locked to LiveKit Gemini Leda) */}
        <div class="jv-field">
          <label for="jv-voice">Voice</label>
          <input
            id="jv-voice"
            type="text"
            value="LiveKit · Leda (Hindi / English / Kannada)"
            readOnly
          />
        </div>

        {/* Speaking speed */}
        <div class="jv-field">
          <div style={{ display: 'flex', 'justify-content': 'space-between' }}>
            <label for="jv-speed">Speaking speed</label>
            <output style={{ 'font-family': 'var(--mono)', 'font-size': '12px' }}>
              {`${s().speakingSpeed.toFixed(2)}×`}
            </output>
          </div>
          <input
            id="jv-speed"
            type="range"
            min="0.7"
            max="1.5"
            step="0.05"
            value={s().speakingSpeed}
            onInput={(e) => ultronStore.updateSettings({ speakingSpeed: parseFloat(e.currentTarget.value) })}
          />
        </div>

        {/* Replies */}
        <div class="jv-field">
          <label for="jv-replies">Replies</label>
          <select
            id="jv-replies"
            value={s().replies}
            onChange={(e) => ultronStore.updateSettings({ replies: e.currentTarget.value as 'short' | 'detailed' })}
          >
            <option value="short">Short and snappy</option>
            <option value="detailed">Detailed</option>
          </select>
        </div>

        {/* Assistant & Creator Identity */}
        <fieldset class="jv-fieldset">
          <legend>Assistant & Creator</legend>
          <div class="jv-field">
            <label for="jv-assistant-name">Assistant name</label>
            <input
              id="jv-assistant-name"
              type="text"
              placeholder="Nova"
              value={s().assistantName}
              onInput={(e) => ultronStore.updateSettings({ assistantName: e.currentTarget.value })}
            />
          </div>

          <div class="jv-field">
            <label for="jv-created">Built by / Creator</label>
            <input
              id="jv-created"
              type="text"
              placeholder="Sachin"
              value={s().createdBy}
              onInput={(e) => ultronStore.updateSettings({ createdBy: e.currentTarget.value })}
            />
          </div>

          <div class="jv-field">
            <label for="jv-owner">Owner</label>
            <input
              id="jv-owner"
              type="text"
              placeholder="Sachin"
              value={s().ownerName}
              onInput={(e) => ultronStore.updateSettings({ ownerName: e.currentTarget.value })}
            />
          </div>

          <div class="jv-field">
            <label for="jv-actual-name">Your actual name</label>
            <input
              id="jv-actual-name"
              type="text"
              placeholder="Your name"
              value={s().actualName}
              onInput={(e) => ultronStore.updateSettings({ actualName: e.currentTarget.value })}
            />
          </div>

          <div class="jv-field" style={{ 'margin-bottom': 0 }}>
            <label for="jv-call">{`What ${name()} must call you`}</label>
            <input
              id="jv-call"
              type="text"
              placeholder="sir"
              value={s().callUser}
              onInput={(e) => ultronStore.updateSettings({ callUser: e.currentTarget.value })}
            />
          </div>
        </fieldset>

        {/* Pause before Nova answers */}
        <div class="jv-field">
          <div style={{ display: 'flex', 'justify-content': 'space-between' }}>
            <label for="jv-pause">{`Pause before ${name()} answers (lower = faster)`}</label>
            <output style={{ 'font-family': 'var(--mono)', 'font-size': '12px' }}>
              {`${(s().pauseMs / 1000).toFixed(1)} s`}
            </output>
          </div>
          <input
            id="jv-pause"
            type="range"
            min="300"
            max="1500"
            step="50"
            value={s().pauseMs}
            onInput={(e) => ultronStore.updateSettings({ pauseMs: parseInt(e.currentTarget.value, 10) })}
          />
        </div>

        {/* Interrupt checkbox */}
        <label style={{ display: 'flex', 'align-items': 'flex-start', gap: '8px', 'font-size': '13px', 'margin-bottom': '12px', cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={s().bargeIn}
            onChange={(e) => ultronStore.updateSettings({ bargeIn: e.currentTarget.checked })}
          />
          <span>{`Interrupt ${name()} by talking over it (best with headphones)`}</span>
        </label>

        {/* Mic sensitivity */}
        <div class="jv-field">
          <div style={{ display: 'flex', 'justify-content': 'space-between' }}>
            <label for="jv-micsens">Mic sensitivity</label>
            <output style={{ 'font-family': 'var(--mono)', 'font-size': '12px' }}>
              {MIC_LABELS[Math.max(0, Math.min(4, s().micSensitivity - 1))]}
            </output>
          </div>
          <input
            id="jv-micsens"
            type="range"
            min="1"
            max="5"
            step="1"
            value={s().micSensitivity}
            onInput={(e) => ultronStore.updateSettings({ micSensitivity: parseInt(e.currentTarget.value, 10) })}
          />
        </div>

        {/* Wake word checkbox */}
        <label style={{ display: 'flex', 'align-items': 'flex-start', gap: '8px', 'font-size': '13px', 'margin-bottom': '14px', cursor: 'pointer' }}>
          <input
            type="checkbox"
            checked={s().wakeWord}
            onChange={(e) => ultronStore.updateSettings({ wakeWord: e.currentTarget.checked })}
          />
          <span>{`Say “${name()}” to start (follow-ups within 30 s don’t need it)`}</span>
        </label>

        {/* Your voice fieldset */}
        <fieldset class="jv-fieldset">
          <legend>Your voice</legend>
          <div style={{ display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
            <button type="button" class="jv-btn" onClick={handleRecordVoice}>
              Record my voice
            </button>
            <button type="button" class="jv-btn" onClick={handleResetVoice}>
              Reset my voice and start fresh
            </button>
          </div>
        </fieldset>

        {/* Friends' voices fieldset */}
        <fieldset class="jv-fieldset">
          <legend>Friends’ voices</legend>
          <div style={{ display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
            <Show
              when={friends().length > 0}
              fallback={
                <p style={{ margin: 0, 'font-size': '12px', color: 'var(--muted)' }}>
                  No friend voiceprints yet. Add clips below so {name()} can tell friends apart from the Boss.
                </p>
              }
            >
              <For each={friends()}>
                {(f) => (
                  <div
                    style={{
                      display: 'flex',
                      'align-items': 'center',
                      'justify-content': 'space-between',
                      gap: '8px',
                      'font-size': '12px',
                    }}
                  >
                    <span>
                      {f.name} ({f.is_boss ? 'Boss' : 'friend'}) · {f.sample_count} clip(s) ·{' '}
                      {f.has_embedding ? 'ready' : 'pending'}
                    </span>
                    <Show when={!f.is_boss}>
                      <button
                        type="button"
                        class="jv-btn"
                        style={{ padding: '2px 8px', 'font-size': '11px' }}
                        onClick={() => void handleRemoveFriend(f.folder)}
                      >
                        Remove
                      </button>
                    </Show>
                  </div>
                )}
              </For>
            </Show>
            <div class="jv-field" style={{ margin: 0 }}>
              <label>Friend name</label>
              <input
                type="text"
                placeholder="e.g. Rishabh"
                value={friendName()}
                onInput={(e) => setFriendName(e.currentTarget.value)}
              />
            </div>
            <div class="jv-field" style={{ margin: 0 }}>
              <label>Style note (optional)</label>
              <input
                type="text"
                placeholder="e.g. casual Hinglish"
                value={friendStyle()}
                onInput={(e) => setFriendStyle(e.currentTarget.value)}
              />
            </div>
            <input
              ref={friendFileInput}
              type="file"
              accept=".wav,.mp3,.m4a,.ogg,.webm"
              multiple
              style={{ 'font-size': '12px' }}
            />
            <div style={{ display: 'flex', gap: '8px' }}>
              <button type="button" class="jv-btn" onClick={() => void handleUploadFriendVoice()}>
                Add / upload clips
              </button>
              <button type="button" class="jv-btn" onClick={() => void handleRebuildFriends()}>
                Rebuild
              </button>
            </div>
            <Show when={friendStatus()}>
              <p style={{ margin: 0, 'font-size': '12px', color: 'var(--muted)' }}>{friendStatus()}</p>
            </Show>
          </div>
        </fieldset>

        {/* Owner lock fieldset */}
        <fieldset class="jv-fieldset">
          <legend>Owner lock</legend>
          <label style={{ display: 'flex', 'align-items': 'center', gap: '8px', 'font-size': '13px', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={s().ownerLock}
              onChange={(e) => ultronStore.updateSettings({ ownerLock: e.currentTarget.checked })}
            />
            <span>{`Lock this ${name()} to me`}</span>
          </label>
          <p style={{ margin: '8px 0 0', 'font-size': '12px', color: 'var(--muted)', 'line-height': '1.45' }}>
            {`On, only this window can change or restart ${name()}. A copied build has no key, so it can’t claim to be yours. Off, ${name()} runs open for anyone.`}
          </p>
        </fieldset>

        {/* Phone fieldset */}
        <fieldset class="jv-fieldset">
          <legend>Phone</legend>
          <Show
            when={!isPhone()}
            fallback={
              <div style={{ display: 'flex', 'flex-direction': 'column', gap: '10px' }}>
                <div class="jv-field" style={{ margin: 0 }}>
                  <label>PC address (Tailscale)</label>
                  <input
                    type="text"
                    value={s().phonePcAddress}
                    onInput={(e) => ultronStore.updateSettings({ phonePcAddress: e.currentTarget.value })}
                  />
                </div>
                <div class="jv-field" style={{ margin: 0 }}>
                  <label>Pairing key (from the PC)</label>
                  <input
                    type="text"
                    value={s().phonePairingKey}
                    onInput={(e) => ultronStore.updateSettings({ phonePairingKey: e.currentTarget.value })}
                  />
                </div>
                <div class="jv-field" style={{ margin: 0 }}>
                  <label>Standalone: cloud API address</label>
                  <input
                    type="text"
                    value={s().phoneCloudUrl}
                    onInput={(e) => ultronStore.updateSettings({ phoneCloudUrl: e.currentTarget.value })}
                  />
                </div>
                <div class="jv-field" style={{ margin: 0 }}>
                  <label>Standalone: cloud API key</label>
                  <input
                    type="password"
                    value={s().phoneCloudKey}
                    onInput={(e) => ultronStore.updateSettings({ phoneCloudKey: e.currentTarget.value })}
                  />
                </div>
                <div class="jv-field" style={{ margin: 0 }}>
                  <label>Standalone: model</label>
                  <input
                    type="text"
                    value={s().phoneCloudModel}
                    onInput={(e) => ultronStore.updateSettings({ phoneCloudModel: e.currentTarget.value })}
                  />
                </div>
                <button
                  type="button"
                  class="jv-btn jv-btn-primary"
                  onClick={() => ultronStore.updateSettings({ phoneLinked: true })}
                >
                  {`Save and connect (${s().phoneLinked ? 'linked' : 'not linked'})`}
                </button>
              </div>
            }
          >
            <div style={{ display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
              <button type="button" class="jv-btn" onClick={handlePairPhone}>
                Pair my phone
              </button>
              <Show when={phonePairedOpen() || s().phonePairingKey}>
                <div style={{ 'font-size': '12px', color: 'var(--muted)', display: 'flex', 'flex-direction': 'column', gap: '4px' }}>
                  <div>Bridge URL: {s().phonePcAddress || window.location.origin}</div>
                  <Show when={s().phonePairingKey}>
                    <div>
                      Pairing PIN: <code>{s().phonePairingKey}</code>
                    </div>
                  </Show>
                  <code>tailscale serve --bg 8787</code>
                </div>
              </Show>
              <button type="button" class="jv-btn" onClick={handleUnpairPhones}>
                Unpair all phones
              </button>
            </div>
          </Show>
        </fieldset>

        {/* Supporter fieldset */}
        <fieldset class="jv-fieldset">
          <legend>Supporter</legend>
          <Show
            when={s().supporterKey}
            fallback={
              <div style={{ display: 'flex', 'flex-direction': 'column', gap: '8px' }}>
                <div class="jv-field" style={{ margin: 0 }}>
                  <label>Supporter key</label>
                  <input
                    type="text"
                    placeholder="PRO1...."
                    value={supporterInput()}
                    onInput={(e) => setSupporterInput(e.currentTarget.value)}
                  />
                </div>
                <button type="button" class="jv-btn" onClick={handleAddSupporterKey}>
                  Add key
                </button>
              </div>
            }
          >
            <div style={{ 'font-size': '12.5px', color: 'var(--text)' }}>
              {`♥ Thank you, ${s().supporterName || 'friend'}. New features reach you first...`}
            </div>
          </Show>
        </fieldset>

        {/* Bottom action buttons */}
        <div style={{ display: 'flex', 'flex-direction': 'column', gap: '8px', 'margin-top': '4px' }}>
          <button type="button" class="jv-btn jv-btn-primary" onClick={handleSyncToBackend}>
            Save & Sync to Agent
          </button>
          <Show when={syncStatus()}>
            <div style={{ 'font-size': '12px', color: 'var(--acc)', 'text-align': 'center' }}>
              {syncStatus()}
            </div>
          </Show>
          <button
            type="button"
            class="jv-btn"
            onClick={() => {
              ultronStore.setSettingsOpen(false);
              ultronStore.navigate('/settings');
            }}
          >
            Open Full API & System Settings
          </button>
          <button type="button" class="jv-btn" onClick={handleExportChatBackup}>
            Backup Chats (.json)
          </button>
          <button type="button" class="jv-btn" onClick={() => chatBackupInput?.click()}>
            Restore Chats (.json)
          </button>
          <input
            ref={chatBackupInput}
            type="file"
            accept=".json,application/json"
            style={{ display: 'none' }}
            onChange={handleRestoreChatBackup}
          />
          <button type="button" class="jv-btn" onClick={handleExportDiagnostics}>
            Export Redacted Diagnostics (.zip)
          </button>
          <Show when={diagStatus()}>
            <div style={{ 'font-size': '12px', color: 'var(--acc)', 'text-align': 'center' }}>
              {diagStatus()}
            </div>
          </Show>
          <button
            type="button"
            class="jv-btn"
            onClick={() => {
              ultronStore.setSettingsOpen(false);
              ultronStore.navigate('/privacy');
            }}
          >
            Privacy & Terms
          </button>
          <button type="button" class="jv-btn" onClick={handleReplayTour}>
            Replay the setup tour
          </button>
          <button type="button" class="jv-btn" onClick={() => ultronStore.resetSettings()}>
            Reset to defaults
          </button>
          <button
            type="button"
            class="jv-btn"
            onClick={() => {
              ultronStore.setSettingsOpen(false);
              ultronStore.setSupportOpen(true);
            }}
          >
            {`About ${name()} ♥`}
          </button>
        </div>
      </aside>
    </>
  );
}
