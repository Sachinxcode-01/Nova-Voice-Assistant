import { Check, Cpu, Laptop, Mic, Play, RefreshCw, Square, Volume2, X } from 'lucide-solid';
import { For, Show, createEffect, createMemo, createSignal, onCleanup, onMount } from 'solid-js';
import { ultronStore, type VoiceprintInfo } from '../../state/ultronStore';

const STEPS = ['Welcome & You', 'Laptop & System', 'Talking', 'Your Screen', 'Your Voice', 'Ready'];

function formatBytesGb(bytes: number | null | undefined): string {
  if (!bytes) return '—';
  return `${(bytes / 1024 ** 3).toFixed(1)} GB`;
}

export function UltronTour() {
  const s = () => ultronStore.settings();
  const h = () => ultronStore.health();
  const st = () => ultronStore.stats();

  const name = () => (s().assistantName || 'Nova').trim() || 'Nova';
  const creator = () => (s().createdBy || 'Sachin').trim() || 'Sachin';
  const owner = () => (s().ownerName || creator()).trim() || 'Sachin';
  const callLabel = () => (s().callUser || s().actualName || 'sir').trim() || 'sir';

  const sentences = () => [
    `${name()}, check my system status and tell me what is running.`,
    `${name()}, open my calendar and remind me about tomorrow morning.`,
    `${name()}, summarize what is on my screen right now.`,
  ];

  const step = () => ultronStore.tourStep();
  const setStep = (n: number | ((prev: number) => number)) => ultronStore.setTourStep(n);

  const [nowClock, setNowClock] = createSignal(new Date());
  const [micCheck, setMicCheck] = createSignal<'checking' | 'ready' | 'missing'>('checking');
  const [micDeviceName, setMicDeviceName] = createSignal('');
  const [profileSyncMsg, setProfileSyncMsg] = createSignal('');
  const [apiKeyInput, setApiKeyInput] = createSignal('');
  const [showApiKey, setShowApiKey] = createSignal(false);

  const [recordingIdx, setRecordingIdx] = createSignal<number | null>(null);
  const [elapsedSec, setElapsedSec] = createSignal(0);
  const [liveMicLevel, setLiveMicLevel] = createSignal(0);
  const [clips, setClips] = createSignal<(Blob | null)[]>([null, null, null]);
  const [clipUrls, setClipUrls] = createSignal<(string | null)[]>([null, null, null]);
  const [playingIdx, setPlayingIdx] = createSignal<number | null>(null);
  const [savingVoice, setSavingVoice] = createSignal(false);
  const [voiceStatus, setVoiceStatus] = createSignal('');
  const [savedVoiceInfo, setSavedVoiceInfo] = createSignal<VoiceprintInfo | null>(null);

  let recorder: MediaRecorder | null = null;
  let recTimer: number | null = null;
  let recStart = 0;
  let meterRaf = 0;
  let meterCtx: AudioContext | null = null;
  let activeAudioEl: HTMLAudioElement | null = null;

  const refreshLiveSystem = async () => {
    await Promise.all([ultronStore.fetchStats(), ultronStore.fetchHealth()]);
  };

  const refreshVoiceprintStatus = async () => {
    try {
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/voiceprint/status`);
      if (!res.ok) return;
      const data = (await res.json()) as VoiceprintInfo & { ok?: boolean };
      setSavedVoiceInfo(data);
      if (data.enrolled !== s().voiceprintEnrolled) {
        ultronStore.updateSettings({ voiceprintEnrolled: Boolean(data.enrolled) });
      }
    } catch {
      // ignore if offline
    }
  };

  const checkMicrophone = async () => {
    try {
      if (!navigator.mediaDevices?.enumerateDevices) {
        setMicCheck('missing');
        return;
      }
      const devs = await navigator.mediaDevices.enumerateDevices();
      const mics = devs.filter((d) => d.kind === 'audioinput');
      if (mics.length > 0) {
        setMicCheck('ready');
        setMicDeviceName(mics[0].label || `${mics.length} audio input(s)`);
      } else {
        setMicCheck('missing');
      }
    } catch {
      setMicCheck('missing');
    }
  };

  onMount(() => {
    refreshLiveSystem();
    refreshVoiceprintStatus();
    checkMicrophone();

    const clockId = window.setInterval(() => setNowClock(new Date()), 1000);
    const statsId = window.setInterval(() => {
      ultronStore.fetchStats();
    }, 1000);

    onCleanup(() => {
      window.clearInterval(clockId);
      window.clearInterval(statsId);
      if (recTimer) window.clearInterval(recTimer);
      if (meterRaf) cancelAnimationFrame(meterRaf);
      if (recorder && recorder.state === 'recording') recorder.stop();
      if (meterCtx) meterCtx.close().catch(() => {});
      if (activeAudioEl) activeAudioEl.pause();
      clipUrls().forEach((u) => {
        if (u) URL.revokeObjectURL(u);
      });
    });
  });

  createEffect(() => {
    if (step() === 2) {
      refreshLiveSystem();
      checkMicrophone();
    } else if (step() === 5) {
      refreshVoiceprintStatus();
    }
  });

  const syncNamesToBackend = async (markDone = false) => {
    const cur = s();
    setProfileSyncMsg('Saving setup profile...');
    try {
      const base = ultronStore.getBackendHttpBase();
      const langMap: Record<string, string> = {
        'hi-IN': 'Hindi',
        'kn-IN': 'Kannada',
        'en-IN': 'English and Hindi',
        'en-GB': 'English (UK)',
        'en-US': 'English (US)',
      };
      const payload: Record<string, string> = {
        USER_NAME: cur.actualName.trim(),
        NOVA_CALL_USER: cur.callUser.trim(),
        LAN: langMap[cur.lang] || cur.lang,
        NOVA_VOICE: cur.voiceId || 'Leda',
      };
      if (apiKeyInput().trim()) {
        payload.GOOGLE_API_KEY = apiKeyInput().trim();
      }
      if (markDone) {
        payload.NOVA_TOUR_DONE = '1';
      }
      const res = await fetch(`${base}/config`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(cur.ownerLock && cur.ownerKey ? { 'X-Nova-Owner-Key': cur.ownerKey } : {}),
        },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (data.ok) {
        setProfileSyncMsg(apiKeyInput().trim() ? 'Profile & API key saved encrypted.' : 'Profile saved.');
        if (apiKeyInput().trim()) setApiKeyInput('');
        await ultronStore.fetchHealth();
      } else {
        setProfileSyncMsg(data.error || 'Saved locally.');
      }
    } catch {
      setProfileSyncMsg('Saved locally.');
    }
  };

  const closeTour = () => {
    if (recorder && recorder.state === 'recording') recorder.stop();
    syncNamesToBackend(true);
    ultronStore.updateSettings({ tourDone: true });
    ultronStore.setTourOpen(false);
    ultronStore.sendWs('ui_event', { action: 'Setup Wizard', detail: 'Completed & closed' });
  };

  const handleNext = async () => {
    if (step() === 1) {
      await syncNamesToBackend(false);
    } else if (step() === 5 && recordedCount() > 0 && !s().voiceprintEnrolled) {
      await saveVoiceprint();
    }
    setStep((n) => Math.min(6, n + 1));
  };

  const handleBack = () => {
    setStep((n) => Math.max(1, n - 1));
  };

  function stopMicMeter() {
    if (meterRaf) {
      cancelAnimationFrame(meterRaf);
      meterRaf = 0;
    }
    if (meterCtx) {
      meterCtx.close().catch(() => {});
      meterCtx = null;
    }
    setLiveMicLevel(0);
  }

  async function toggleRecordRow(idx: number) {
    if (recordingIdx() === idx && recorder && recorder.state === 'recording') {
      recorder.stop();
      return;
    }
    if (recordingIdx() !== null) return;

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      setMicCheck('ready');
      const trackLabel = stream.getAudioTracks()[0]?.label;
      if (trackLabel) setMicDeviceName(trackLabel);
      ultronStore.sendWs('ui_event', { action: 'Voice Recording', detail: `Recording sample ${idx + 1}/3...` });

      // Real-time mic input level meter via Web Audio AnalyserNode
      try {
        const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
        if (Ctx) {
          const ctx = new Ctx();
          meterCtx = ctx;
          const src = ctx.createMediaStreamSource(stream);
          const analyser = ctx.createAnalyser();
          analyser.fftSize = 256;
          src.connect(analyser);
          const buf = new Uint8Array(analyser.fftSize);
          const sampleMeter = () => {
            if (recordingIdx() !== idx) return;
            analyser.getByteTimeDomainData(buf);
            let sum = 0;
            for (let i = 0; i < buf.length; i++) {
              const v = (buf[i] - 128) / 128;
              sum += v * v;
            }
            const rms = Math.sqrt(sum / buf.length);
            setLiveMicLevel(Math.min(100, Math.round(rms * 380)));
            meterRaf = requestAnimationFrame(sampleMeter);
          };
          meterRaf = requestAnimationFrame(sampleMeter);
        }
      } catch {
        // meter optional
      }

      const chunks: BlobPart[] = [];
      const preferredMime = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus'].find(
        (m) => typeof MediaRecorder.isTypeSupported === 'function' && MediaRecorder.isTypeSupported(m),
      );
      const mr = preferredMime ? new MediaRecorder(stream, { mimeType: preferredMime }) : new MediaRecorder(stream);
      recorder = mr;
      recStart = performance.now();
      setRecordingIdx(idx);
      setElapsedSec(0);
      setVoiceStatus('');

      mr.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data);
      };

      mr.onstop = () => {
        if (recTimer) window.clearInterval(recTimer);
        stopMicMeter();
        stream.getTracks().forEach((t) => t.stop());
        const dur = (performance.now() - recStart) / 1000;
        setRecordingIdx(null);
        if (dur < 1.2) {
          setVoiceStatus('Please speak for at least 1.2 seconds.');
          return;
        }
        const blob = new Blob(chunks, { type: mr.mimeType || 'audio/webm' });
        const url = URL.createObjectURL(blob);
        setClips((prev) => {
          const next = [...prev];
          next[idx] = blob;
          return next;
        });
        setClipUrls((prev) => {
          const next = [...prev];
          if (next[idx]) URL.revokeObjectURL(next[idx]!);
          next[idx] = url;
          return next;
        });
        setVoiceStatus(`Recorded clip ${idx + 1} (${dur.toFixed(1)}s). Click "Save my voice" when ready.`);
      };

      mr.start(120);
      recTimer = window.setInterval(() => {
        const sec = (performance.now() - recStart) / 1000;
        setElapsedSec(sec);
        if (sec >= 10) mr.stop();
      }, 100);
    } catch {
      setRecordingIdx(null);
      stopMicMeter();
      setMicCheck('missing');
      setVoiceStatus('Microphone permission is needed to record your voice.');
    }
  }

  function playClip(idx: number, e: Event) {
    e.stopPropagation();
    const url = clipUrls()[idx];
    if (!url) return;
    if (activeAudioEl) {
      activeAudioEl.pause();
      activeAudioEl = null;
      if (playingIdx() === idx) {
        setPlayingIdx(null);
        return;
      }
    }
    const audio = new Audio(url);
    activeAudioEl = audio;
    setPlayingIdx(idx);
    audio.onended = () => {
      setPlayingIdx(null);
      activeAudioEl = null;
    };
    audio.onerror = () => {
      setPlayingIdx(null);
      activeAudioEl = null;
    };
    audio.play().catch(() => setPlayingIdx(null));
  }

  async function saveVoiceprint() {
    const entries = clips()
      .map((blob, idx) => ({ blob, idx }))
      .filter((item): item is { blob: Blob; idx: number } => Boolean(item.blob));
    if (entries.length === 0 || savingVoice()) return;

    setSavingVoice(true);
    setVoiceStatus('Saving voiceprint to disk...');
    try {
      const fd = new FormData();
      fd.append('actualName', s().actualName.trim());
      fd.append('callUser', s().callUser.trim());
      entries.forEach(({ blob, idx }) => fd.append(`sample_${idx}`, blob, `sample_${idx}.webm`));
      const base = ultronStore.getBackendHttpBase();
      const key = (s().ownerKey || '').trim();
      const res = await fetch(`${base}/voiceprint/enroll`, {
        method: 'POST',
        headers: key ? { 'X-Nova-Owner-Key': key } : undefined,
        credentials: 'include',
        body: fd,
      });
      const data = await res.json();
      if (res.ok && data.ok) {
        ultronStore.updateSettings({ voiceprintEnrolled: true });
        await refreshVoiceprintStatus();
        await ultronStore.fetchHealth();
        setVoiceStatus(`Saved ${data.saved} voice recording(s) to ${data.dir}`);
      } else {
        setVoiceStatus(data.error || 'Failed to save voiceprint on server.');
      }
    } catch (err) {
      setVoiceStatus(`Could not reach backend to save voice: ${String(err)}`);
    } finally {
      setSavingVoice(false);
    }
  }

  async function resetVoiceprint() {
    if (activeAudioEl) activeAudioEl.pause();
    setPlayingIdx(null);
    clipUrls().forEach((u) => {
      if (u) URL.revokeObjectURL(u);
    });
    setClips([null, null, null]);
    setClipUrls([null, null, null]);
    setVoiceStatus('Clearing saved voiceprint...');
    ultronStore.updateSettings({ voiceprintEnrolled: false });
    ultronStore.sendWs('voiceprint_reset');
    try {
      const base = ultronStore.getBackendHttpBase();
      const key = (s().ownerKey || '').trim();
      await fetch(`${base}/voiceprint/reset`, {
        method: 'POST',
        headers: key ? { 'X-Nova-Owner-Key': key } : undefined,
        credentials: 'include',
      });
      await refreshVoiceprintStatus();
      await ultronStore.fetchHealth();
    } catch {
      // ignore
    }
    setVoiceStatus('Voiceprint cleared.');
  }

  const recordedCount = createMemo(() => clips().filter(Boolean).length);
  const device = () => st().device;
  const formattedLocalDate = () =>
    device()?.localDate ||
    nowClock().toLocaleDateString(undefined, { weekday: 'short', day: '2-digit', month: 'short', year: 'numeric' });
  const formattedLocalTime = () =>
    device()?.localTime || nowClock().toLocaleTimeString();

  const cardBoxStyle = {
    border: '1px solid var(--line)',
    'border-radius': '10px',
    padding: '10px 12px',
    background: 'rgba(255,255,255,0.03)',
  };

  return (
    <div class="jv-modal-backdrop" role="dialog" aria-modal="true" aria-label="Setup wizard">
      <div class="jv-tour">
        <div class="jv-tour-dots">
          <For each={STEPS}>
            {(_, i) => (
              <button
                type="button"
                aria-label={`Go to step ${i() + 1}: ${STEPS[i()]}`}
                onClick={() => setStep(i() + 1)}
                class="jv-tour-dot"
                classList={{ on: i() < step() }}
                style={{ border: 'none', padding: 0, cursor: 'pointer' }}
              />
            )}
          </For>
        </div>

        {/* Top header with step label + Close (X) button */}
        <div style={{ display: 'flex', 'align-items': 'center', 'justify-content': 'space-between', 'margin-bottom': '12px' }}>
          <div style={{ 'font-family': 'var(--mono)', 'font-size': '11px', color: 'var(--muted)' }}>
            {`Step ${step()} of 6 · ${STEPS[step() - 1]}`}
          </div>
          <button
            type="button"
            class="jv-icon"
            aria-label="Close setup"
            title="Close setup"
            onClick={closeTour}
            style={{ width: '30px', height: '30px' }}
          >
            <X size={16} />
          </button>
        </div>

        {/* Step 1: Welcome & User Name / Call Name */}
        <Show when={step() === 1}>
          <h2 style={{ margin: '0 0 8px', 'font-size': '22px' }}>{`I'm ${name()}`}</h2>
          <p style={{ margin: '0 0 12px', color: 'var(--text)', 'font-size': '13.5px' }}>
            {`Your real-time voice & desktop AI assistant, built by ${creator()} (Creator & Owner: ${owner()}). Let's personalize how I address you.`}
          </p>

          <div style={{ display: 'grid', gap: '10px' }}>
            <div class="jv-field" style={{ 'margin-bottom': 0 }}>
              <label for="tour-actual-name">What's your actual name?</label>
              <input
                id="tour-actual-name"
                type="text"
                placeholder="e.g. Sachin Sharma"
                value={s().actualName}
                onInput={(e) => ultronStore.updateSettings({ actualName: e.currentTarget.value })}
              />
            </div>

            <div class="jv-field" style={{ 'margin-bottom': 0 }}>
              <label for="tour-call-user">{`What must ${name()} call you?`}</label>
              <input
                id="tour-call-user"
                type="text"
                placeholder="e.g. sir, boss, Sachin..."
                value={s().callUser}
                onInput={(e) => ultronStore.updateSettings({ callUser: e.currentTarget.value })}
              />
              <div style={{ display: 'flex', 'flex-wrap': 'wrap', gap: '6px', 'margin-top': '6px' }}>
                <For
                  each={[
                    'sir',
                    'boss',
                    ...(s().actualName.trim() ? [s().actualName.trim()] : []),
                    'friend',
                  ]}
                >
                  {(preset) => (
                    <button
                      type="button"
                      class="jv-btn"
                      style={{
                        padding: '4px 10px',
                        'font-size': '12px',
                        'border-color': s().callUser === preset ? 'var(--acc)' : 'var(--line)',
                      }}
                      onClick={() => ultronStore.updateSettings({ callUser: preset })}
                    >
                      {preset}
                    </button>
                  )}
                </For>
              </div>
            </div>

            <div class="jv-field" style={{ 'margin-bottom': 0 }}>
              <label for="tour-lang">Preferred language</label>
              <select
                id="tour-lang"
                value={s().lang}
                onChange={(e) =>
                  ultronStore.updateSettings({
                    lang: e.currentTarget.value as 'hi-IN' | 'kn-IN' | 'en-IN' | 'en-GB' | 'en-US',
                  })
                }
              >
                <option value="hi-IN">{`Hindi (default · ${name()} replies in Hindi)`}</option>
                <option value="kn-IN">{`Kannada (${name()} replies in Kannada)`}</option>
                <option value="en-IN">English (India) & Hindi</option>
                <option value="en-GB">English (UK)</option>
                <option value="en-US">English (US)</option>
              </select>
            </div>

            <div style={{ display: 'grid', 'grid-template-columns': '1fr 1.2fr', gap: '8px' }}>
              <div class="jv-field" style={{ 'margin-bottom': 0 }}>
                <label for="tour-voice">{`${name()} voice`}</label>
                <input
                  id="tour-voice"
                  type="text"
                  value="Leda (LiveKit · Hindi / English / Kannada)"
                  readOnly
                />
              </div>

              <div class="jv-field" style={{ 'margin-bottom': 0 }}>
                <label for="tour-api-key">
                  {h().hasGoogleKey ? 'Gemini Key (✓ Saved)' : 'Gemini API Key (GOOGLE_API_KEY)'}
                </label>
                <div style={{ display: 'flex', gap: '4px' }}>
                  <input
                    id="tour-api-key"
                    type={showApiKey() ? 'text' : 'password'}
                    placeholder={h().hasGoogleKey ? '•••••• (keep existing)' : 'Paste AIza... key'}
                    value={apiKeyInput()}
                    onInput={(e) => setApiKeyInput(e.currentTarget.value)}
                  />
                  <button
                    type="button"
                    class="jv-btn"
                    style={{ padding: '4px 8px', 'font-size': '11px' }}
                    onClick={() => setShowApiKey((v) => !v)}
                  >
                    {showApiKey() ? 'Hide' : 'Show'}
                  </button>
                </div>
              </div>
            </div>

            <Show when={profileSyncMsg()}>
              <div style={{ 'font-size': '12px', color: 'var(--acc)' }}>{profileSyncMsg()}</div>
            </Show>
          </div>
        </Show>

        {/* Step 2: Real-Time Laptop & System Details */}
        <Show when={step() === 2}>
          <div style={{ display: 'flex', 'align-items': 'center', 'justify-content': 'space-between', 'margin-bottom': '10px' }}>
            <h2 style={{ margin: 0, 'font-size': '21px', display: 'inline-flex', 'align-items': 'center', gap: '8px' }}>
              <Laptop size={19} style={{ color: 'var(--acc)' }} />
              <span>Live Laptop & System</span>
            </h2>
            <button
              type="button"
              class="jv-btn"
              style={{ padding: '4px 9px', 'font-size': '11.5px', display: 'inline-flex', 'align-items': 'center', gap: '5px' }}
              onClick={refreshLiveSystem}
            >
              <RefreshCw size={12} />
              <span>Refresh</span>
            </button>
          </div>

          <div style={{ display: 'grid', 'grid-template-columns': 'repeat(2, minmax(0, 1fr))', gap: '8px', 'font-size': '12.5px' }}>
            <div style={cardBoxStyle}>
              <div style={{ 'font-family': 'var(--mono)', 'font-size': '10.5px', color: 'var(--muted)' }}>LAPTOP NAME</div>
              <div style={{ 'font-weight': 600, 'margin-top': '2px', overflow: 'hidden', 'text-overflow': 'ellipsis', 'white-space': 'nowrap' }}>
                {device()?.hostname || 'Detecting...'}
              </div>
              <div style={{ 'font-size': '11.5px', color: 'var(--muted)', 'margin-top': '2px' }}>
                {device()?.osName ? `${device()!.osName} · ${device()?.arch || ''}` : 'Reading OS...'}
              </div>
            </div>

            <div style={cardBoxStyle}>
              <div style={{ 'font-family': 'var(--mono)', 'font-size': '10.5px', color: 'var(--muted)' }}>DATE & TIME (LIVE)</div>
              <div style={{ 'font-family': 'var(--mono)', 'font-weight': 700, 'font-size': '14px', color: 'var(--acc)', 'margin-top': '2px' }}>
                {formattedLocalTime()}
              </div>
              <div style={{ 'font-size': '11.5px', color: 'var(--muted)', 'margin-top': '2px' }}>
                {`${formattedLocalDate()} · ${device()?.timezone || 'Local'}`}
              </div>
            </div>

            <div style={{ ...cardBoxStyle, 'grid-column': '1 / -1' }}>
              <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
                <span style={{ 'font-family': 'var(--mono)', 'font-size': '10.5px', color: 'var(--muted)', display: 'inline-flex', 'align-items': 'center', gap: '5px' }}>
                  <Cpu size={12} /> PROCESSOR (CPU)
                </span>
                <strong style={{ 'font-family': 'var(--mono)', color: 'var(--acc)' }}>
                  {st().cpu != null ? `${st().cpu!.toFixed(1)}%` : '—'}
                </strong>
              </div>
              <div style={{ 'font-weight': 600, 'margin-top': '2px' }}>
                {device()?.cpuName || 'Detecting CPU...'}
              </div>
              <div style={{ 'font-size': '11.5px', color: 'var(--muted)', 'margin-top': '2px' }}>
                {`${device()?.cpuPhysical ?? '—'} physical / ${device()?.cpuLogical ?? '—'} threads${device()?.cpuFreqMhz ? ` · ${(device()!.cpuFreqMhz! / 1000).toFixed(2)} GHz` : ''}`}
              </div>
              <div class="jv-meter-track" style={{ 'margin-top': '6px', height: '5px' }}>
                <div class="jv-meter-fill" style={{ width: `${Math.min(100, st().cpu ?? 0)}%` }} />
              </div>
            </div>

            <div style={{ ...cardBoxStyle, 'grid-column': '1 / -1' }}>
              <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center' }}>
                <span style={{ 'font-family': 'var(--mono)', 'font-size': '10.5px', color: 'var(--muted)' }}>GRAPHICS (GPU)</span>
                <strong style={{ 'font-family': 'var(--mono)', color: 'var(--acc)' }}>
                  {st().gpu?.util != null ? `${Math.round(st().gpu!.util!)}%` : st().gpu?.name ? 'Active' : '—'}
                </strong>
              </div>
              <div style={{ 'font-weight': 600, 'margin-top': '2px' }}>
                {st().gpu?.name || 'Detecting GPU...'}
              </div>
              <Show when={st().gpu?.mem_total != null || st().gpu?.temp != null}>
                <div style={{ 'font-size': '11.5px', color: 'var(--muted)', 'margin-top': '2px' }}>
                  {`${st().gpu?.mem_total ? `VRAM ${(st().gpu!.mem_used! / 1024).toFixed(1)} / ${(st().gpu!.mem_total! / 1024).toFixed(1)} GB` : ''}${st().gpu?.temp != null ? ` · ${st().gpu!.temp}°C` : ''}`}
                </div>
              </Show>
            </div>

            <div style={cardBoxStyle}>
              <div style={{ 'font-family': 'var(--mono)', 'font-size': '10.5px', color: 'var(--muted)' }}>MEMORY (RAM)</div>
              <div style={{ 'font-weight': 600, 'margin-top': '2px' }}>
                {st().ram_total ? `${formatBytesGb(st().ram_used)} / ${formatBytesGb(st().ram_total)}` : '—'}
              </div>
              <div style={{ 'font-size': '11.5px', color: 'var(--muted)' }}>
                {st().ram_pct != null ? `${st().ram_pct!.toFixed(1)}% used` : '—'}
              </div>
            </div>

            <div style={cardBoxStyle}>
              <div style={{ 'font-family': 'var(--mono)', 'font-size': '10.5px', color: 'var(--muted)' }}>DISK & BATTERY</div>
              <div style={{ 'font-weight': 600, 'margin-top': '2px' }}>
                {device()?.diskPct != null ? `Disk ${device()!.diskPct}% (${formatBytesGb(device()?.diskTotal)})` : 'Disk —'}
              </div>
              <div style={{ 'font-size': '11.5px', color: 'var(--muted)' }}>
                {device()?.batteryPct != null
                  ? `Battery ${device()!.batteryPct}% (${device()?.batteryPlugged ? 'Plugged in' : 'On battery'})`
                  : 'Desktop / AC Power'}
              </div>
            </div>

            {/* Required readiness items */}
            <div style={{ ...cardBoxStyle, 'grid-column': '1 / -1', display: 'flex', 'flex-direction': 'column', gap: '8px', 'font-size': '12px' }}>
              <div style={{ display: 'flex', 'flex-wrap': 'wrap', gap: '8px 14px' }}>
                <span style={{ color: h().hasGoogleKey ? '#5fe08a' : '#ffcf6b' }}>
                  {h().hasGoogleKey ? `✓ Gemini Key (${h().envSources?.google || 'Env'})` : '• GOOGLE_API_KEY missing in Windows Env'}
                </span>
                <span style={{ color: h().hasLiveKit ? '#5fe08a' : '#ffcf6b' }}>
                  {h().hasLiveKit ? `✓ LiveKit (${h().roomName || 'nova'})` : '• LiveKit missing'}
                </span>
                <span style={{ color: micCheck() === 'ready' ? '#5fe08a' : '#ffcf6b' }} title={micDeviceName()}>
                  {micCheck() === 'ready' ? `✓ Mic (${micDeviceName().slice(0, 22)})` : '• Check Mic'}
                </span>
                <span style={{ color: s().voiceprintEnrolled || savedVoiceInfo()?.enrolled ? '#5fe08a' : 'var(--muted)' }}>
                  {s().voiceprintEnrolled || savedVoiceInfo()?.enrolled ? '✓ Voiceprint saved' : '• Voiceprint pending'}
                </span>
              </div>
              <Show when={!h().hasGoogleKey}>
                <div style={{ display: 'flex', 'flex-wrap': 'wrap', gap: '6px', 'align-items': 'center', color: 'var(--muted)' }}>
                  <span>Add <code>GOOGLE_API_KEY</code> in Windows Environment Variables:</span>
                  <button
                    type="button"
                    class="jv-btn"
                    style={{ padding: '3px 8px', 'font-size': '11.5px' }}
                    onClick={() => ultronStore.openWindowsEnvSettings()}
                  >
                    Open Env Vars
                  </button>
                  <button
                    type="button"
                    class="jv-btn"
                    style={{ padding: '3px 8px', 'font-size': '11.5px' }}
                    onClick={() => ultronStore.refreshWindowsEnv()}
                  >
                    Re-check Env
                  </button>
                </div>
              </Show>
            </div>
          </div>
        </Show>

        {/* Step 3: Talking & Commands */}
        <Show when={step() === 3}>
          <h2 style={{ margin: '0 0 10px', 'font-size': '22px' }}>{`Talking to ${name()}`}</h2>
          <ul style={{ margin: '0 0 12px', 'padding-left': '18px', display: 'flex', 'flex-direction': 'column', gap: '7px', 'font-size': '13.5px' }}>
            <li>{`Start with “${name()}”, then ask. Within 30 seconds of a reply you don’t need to repeat it.`}</li>
            <li>Press Space or click the orb anytime to start or pause listening.</li>
            <li>Talk over me, or say “stop”, to interrupt me mid-sentence.</li>
            <li>Prefer typing? Use the command bar at the bottom.</li>
          </ul>
          <dl style={{ display: 'grid', 'grid-template-columns': '110px 1fr', gap: '6px 10px', margin: 0, 'font-size': '12.5px' }}>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>PC & Apps</dt>
            <dd style={{ margin: 0 }}>{`“${name()}, open VS Code” or “check CPU and battery”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Screen</dt>
            <dd style={{ margin: 0 }}>{`“${name()}, what’s on my screen?”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Look & Theme</dt>
            <dd style={{ margin: 0 }}>Switch between Neural Orb & fullscreen Sentinel 3D Mode in Settings.</dd>
          </dl>
        </Show>

        {/* Step 4: Your Screen */}
        <Show when={step() === 4}>
          <h2 style={{ margin: '0 0 10px', 'font-size': '22px' }}>Your screen</h2>
          <ul style={{ margin: 0, 'padding-left': '18px', display: 'flex', 'flex-direction': 'column', gap: '8px', 'font-size': '14px' }}>
            <li>Left: <strong>Transcript</strong>{` shows what you said and what ${name()} replied.`}</li>
            <li>Right: <strong>System</strong>, <strong>Now</strong>, and <strong>Self test</strong> track live hardware, tools, and health.</li>
            <li>Click any panel header to fold or unfold it anytime.</li>
            <li>Top right: open <strong>Activity</strong> for the full tool log, or <strong>Settings</strong>{` to customize ${name()}.`}</li>
          </ul>
        </Show>

        {/* Step 5: Real-Time Voice Recording & Saving */}
        <Show when={step() === 5}>
          <h2 style={{ margin: '0 0 6px', 'font-size': '22px' }}>Your voice</h2>
          <p style={{ margin: '0 0 10px', color: 'var(--muted)', 'font-size': '13px' }}>
            {`Record up to 3 short voice samples so ${name()} recognizes you (${recordedCount()}/3 recorded):`}
          </p>

          <Show when={savedVoiceInfo()?.enrolled}>
            <div style={{ ...cardBoxStyle, 'margin-bottom': '10px', 'font-size': '12px', color: '#5fe08a' }}>
              {`✓ Saved on disk: ${savedVoiceInfo()!.sampleCount} clip(s) in ${savedVoiceInfo()!.dir}`}
            </div>
          </Show>

          <div style={{ display: 'flex', 'flex-direction': 'column', gap: '8px', 'margin-bottom': '10px' }}>
            <For each={sentences()}>
              {(sent, idx) => {
                const isRec = () => recordingIdx() === idx();
                const isDone = () => Boolean(clips()[idx()]);
                const isPlaying = () => playingIdx() === idx();
                return (
                  <div
                    style={{
                      display: 'flex',
                      'align-items': 'center',
                      gap: '8px',
                      border: `1px solid ${isRec() ? 'var(--acc)' : 'var(--line)'}`,
                      'border-radius': '10px',
                      padding: '8px 10px',
                      background: 'rgba(255,255,255,0.03)',
                    }}
                  >
                    <button
                      type="button"
                      class="jv-btn"
                      style={{
                        flex: 1,
                        display: 'flex',
                        'align-items': 'center',
                        gap: '10px',
                        'text-align': 'left',
                        border: 'none',
                        background: 'transparent',
                        padding: '2px 4px',
                      }}
                      onClick={() => toggleRecordRow(idx())}
                    >
                      <span style={{ color: isRec() ? 'var(--acc)' : isDone() ? '#5fe08a' : 'var(--text)' }}>
                        <Show when={!isRec()} fallback={<Square size={16} />}>
                          <Show when={!isDone()} fallback={<Check size={16} />}>
                            <Mic size={16} />
                          </Show>
                        </Show>
                      </span>
                      <div style={{ flex: 1 }}>
                        <div style={{ 'font-size': '13px' }}>{`${idx() + 1}. ${sent}`}</div>
                        <Show when={isRec()}>
                          <div style={{ 'margin-top': '5px' }}>
                            <div style={{ 'font-family': 'var(--mono)', 'font-size': '11px', color: 'var(--acc)', display: 'flex', 'justify-content': 'space-between' }}>
                              <span>{`● Recording ${elapsedSec().toFixed(1)}s · click to stop`}</span>
                              <span>{`${liveMicLevel()}%`}</span>
                            </div>
                            <div class="jv-meter-track" style={{ height: '4px', 'margin-top': '3px' }}>
                              <div class="jv-meter-fill" style={{ width: `${liveMicLevel()}%` }} />
                            </div>
                          </div>
                        </Show>
                      </div>
                    </button>

                    <Show when={isDone() && !isRec()}>
                      <button
                        type="button"
                        class="jv-btn"
                        aria-label={`Play clip ${idx() + 1}`}
                        title="Play recording"
                        style={{ padding: '6px 9px', 'font-size': '12px', display: 'inline-flex', 'align-items': 'center', gap: '4px' }}
                        onClick={(e) => playClip(idx(), e)}
                      >
                        <Show when={isPlaying()} fallback={<Play size={13} />}>
                          <Volume2 size={13} />
                        </Show>
                        <span>{isPlaying() ? 'Playing' : 'Play'}</span>
                      </button>
                    </Show>
                  </div>
                );
              }}
            </For>
          </div>

          <Show when={voiceStatus()}>
            <div style={{ 'font-size': '12px', color: 'var(--acc)', 'margin-bottom': '10px', 'word-break': 'break-word' }}>
              {voiceStatus()}
            </div>
          </Show>

          <div style={{ display: 'flex', gap: '8px', 'flex-wrap': 'wrap' }}>
            <button
              type="button"
              class="jv-btn jv-btn-primary"
              disabled={recordedCount() === 0 || savingVoice()}
              onClick={saveVoiceprint}
            >
              {savingVoice() ? 'Saving...' : `Save my voice (${recordedCount()}/3)`}
            </button>
            <button type="button" class="jv-btn" onClick={resetVoiceprint}>
              Reset my voice
            </button>
          </div>
        </Show>

        {/* Step 6: Ready */}
        <Show when={step() === 6}>
          <h2 style={{ margin: '0 0 10px', 'font-size': '22px' }}>{`You're all set, ${callLabel()}`}</h2>
          <div style={{ ...cardBoxStyle, 'margin-bottom': '12px', 'font-size': '12.5px', display: 'grid', gap: '4px' }}>
            <div>{`Actual name: ${s().actualName.trim() || 'Not set'}`}</div>
            <div>{`${name()} calls you: ${callLabel()}`}</div>
            <div>{`Laptop: ${device()?.hostname || 'Connected PC'}`}</div>
            <div>{`Voiceprint: ${s().voiceprintEnrolled || savedVoiceInfo()?.enrolled ? 'Saved ✓' : 'Optional (not saved yet)'}`}</div>
          </div>
          <p style={{ margin: '0 0 8px', color: 'var(--muted)', 'font-size': '13px' }}>Try saying:</p>
          <ul style={{ margin: '0 0 12px', 'padding-left': '18px', display: 'flex', 'flex-direction': 'column', gap: '6px', 'font-size': '13.5px' }}>
            <li>{`“${name()}, what is on my screen right now?”`}</li>
            <li>{`“${name()}, check my system CPU and memory.”`}</li>
            <li>{`“${name()}, open Spotify and play my liked songs.”`}</li>
          </ul>
          <p style={{ margin: 0, 'font-weight': 600 }}>Press Space to start listening.</p>
        </Show>

        {/* Footer with Skip/Close, Back, and Next/Finish */}
        <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', 'margin-top': '18px', 'padding-top': '14px', 'border-top': '1px solid var(--line)' }}>
          <button type="button" class="jv-btn" onClick={closeTour}>
            Close
          </button>

          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              type="button"
              class="jv-btn"
              disabled={step() <= 1}
              onClick={handleBack}
            >
              Back
            </button>
            <Show
              when={step() < 6}
              fallback={
                <button
                  type="button"
                  class="jv-btn jv-btn-primary"
                  onClick={async () => {
                    await syncNamesToBackend(true);
                    ultronStore.updateSettings({ tourDone: true });
                    ultronStore.setTourOpen(false);
                    ultronStore.sendWs('ui_event', { action: 'Setup Wizard', detail: 'Completed & closed' });
                  }}
                >
                  Finish
                </button>
              }
            >
              <button type="button" class="jv-btn jv-btn-primary" onClick={handleNext}>
                Next
              </button>
            </Show>
          </div>
        </div>
      </div>
    </div>
  );
}
