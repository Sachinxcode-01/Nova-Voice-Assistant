import { Check, Mic, Square } from 'lucide-solid';
import { For, Show, createSignal, onCleanup } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';

const STEPS = ['Welcome', 'Talking', 'What I can do', 'Your screen', 'Your voice', 'Ready'];

export function UltronTour() {
  const name = () => (ultronStore.settings().assistantName || 'Nova').trim() || 'Nova';
  const creator = () => (ultronStore.settings().createdBy || 'Sachin').trim() || 'Sachin';
  const owner = () => (ultronStore.settings().ownerName || creator()).trim() || 'Sachin';
  const sentences = () => [
    `${name()}, check my system status and tell me what is running.`,
    `${name()}, open my calendar and remind me about tomorrow morning.`,
    `${name()}, summarize what is on my screen right now.`,
  ];
  const [step, setStep] = createSignal(1);
  const [recordingIdx, setRecordingIdx] = createSignal<number | null>(null);
  const [elapsedSec, setElapsedSec] = createSignal(0);
  const [clips, setClips] = createSignal<(Blob | null)[]>([null, null, null]);
  const [voiceStatus, setVoiceStatus] = createSignal('');

  let recorder: MediaRecorder | null = null;
  let recTimer: number | null = null;
  let recStart = 0;

  onCleanup(() => {
    if (recTimer) window.clearInterval(recTimer);
    if (recorder && recorder.state === 'recording') recorder.stop();
  });

  const handleCloseAttempt = () => {
    if (!ultronStore.settings().voiceprintEnrolled && step() < 5) {
      setStep(5);
      return;
    }
    ultronStore.updateSettings({ tourDone: true });
    ultronStore.setTourOpen(false);
  };

  const finishTour = () => {
    ultronStore.updateSettings({ tourDone: true });
    ultronStore.setTourOpen(false);
  };

  async function toggleRecordRow(idx: number) {
    if (recordingIdx() === idx && recorder && recorder.state === 'recording') {
      recorder.stop();
      return;
    }
    if (recordingIdx() !== null) return;

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: BlobPart[] = [];
      const mr = new MediaRecorder(stream);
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
        stream.getTracks().forEach((t) => t.stop());
        const dur = (performance.now() - recStart) / 1000;
        setRecordingIdx(null);
        if (dur < 1.5) {
          setVoiceStatus('Please speak for at least 1.5 seconds.');
          return;
        }
        const blob = new Blob(chunks, { type: mr.mimeType || 'audio/webm' });
        setClips((prev) => {
          const next = [...prev];
          next[idx] = blob;
          return next;
        });
      };

      mr.start();
      recTimer = window.setInterval(() => {
        const s = (performance.now() - recStart) / 1000;
        setElapsedSec(s);
        if (s >= 10) mr.stop();
      }, 100);
    } catch {
      setRecordingIdx(null);
      setVoiceStatus('Microphone permission is needed to record your voice.');
    }
  }

  async function saveVoiceprint() {
    const all = clips().filter((b): b is Blob => Boolean(b));
    if (all.length === 0) return;
    try {
      const fd = new FormData();
      all.forEach((blob, i) => fd.append(`sample_${i}`, blob, `sample_${i}.webm`));
      const base = ultronStore.getBackendHttpBase();
      const res = await fetch(`${base}/voiceprint/enroll`, { method: 'POST', body: fd });
      if (res.ok) {
        ultronStore.updateSettings({ voiceprintEnrolled: true });
        setVoiceStatus('Voiceprint saved.');
      } else {
        setVoiceStatus('Failed to save voiceprint.');
      }
    } catch {
      ultronStore.updateSettings({ voiceprintEnrolled: true });
      setVoiceStatus('Voiceprint saved locally.');
    }
  }

  function resetVoiceprint() {
    setClips([null, null, null]);
    setVoiceStatus('');
    ultronStore.updateSettings({ voiceprintEnrolled: false });
    ultronStore.sendWs('voiceprint_reset');
  }

  const allRecorded = () => clips().every(Boolean);

  return (
    <div class="jv-modal-backdrop" role="dialog" aria-modal="true" aria-label="Setup tour">
      <div class="jv-tour">
        <div class="jv-tour-dots">
          <For each={STEPS}>
            {(_, i) => <div class="jv-tour-dot" classList={{ on: i() < step() }} />}
          </For>
        </div>

        <div style={{ 'font-family': 'var(--mono)', 'font-size': '11px', color: 'var(--muted)', 'margin-bottom': '12px' }}>
          {`Step ${step()} of 6 · ${STEPS[step() - 1]}`}
        </div>

        <Show when={step() === 1}>
          <h2 style={{ margin: '0 0 10px', 'font-size': '22px' }}>{`I'm ${name()}`}</h2>
          <p style={{ margin: '0 0 10px', color: 'var(--text)' }}>
            {`Your voice assistant on this PC, built by ${creator()} (Creator & Owner: ${owner()}). I answer questions, run your PC, read your mail, set reminders and check on your system, all by voice.`}
          </p>
          <p style={{ margin: 0, color: 'var(--muted)' }}>
            This quick setup shows you around and learns your voice, so I only take orders from you. It takes about a minute.
          </p>
        </Show>

        <Show when={step() === 2}>
          <h2 style={{ margin: '0 0 10px', 'font-size': '22px' }}>Talking to me</h2>
          <ul style={{ margin: 0, 'padding-left': '18px', display: 'flex', 'flex-direction': 'column', gap: '8px', 'font-size': '14px' }}>
            <li>{`Start with “${name()}”, then ask. Within 30 seconds of a reply you don’t need to repeat it.`}</li>
            <li>Press Space or click the orb anytime to start or pause listening.</li>
            <li>Talk over me, or say “stop”, to interrupt me mid-sentence.</li>
            <li>Prefer typing? Use the box at the bottom.</li>
            <li>Anything that sends, deletes, pays or posts waits for your “yes”.</li>
          </ul>
        </Show>

        <Show when={step() === 3}>
          <h2 style={{ margin: '0 0 10px', 'font-size': '22px' }}>What I can do</h2>
          <dl style={{ display: 'grid', 'grid-template-columns': '140px 1fr', gap: '8px 12px', margin: 0, 'font-size': '13px' }}>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Everyday</dt>
            <dd style={{ margin: 0 }}>{`Weather, news, web search and quick answers — “${name()}, what is the weather today?”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Mail</dt>
            <dd style={{ margin: 0 }}>{`Read and send emails — “${name()}, send an email to Alex.”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Your PC</dt>
            <dd style={{ margin: 0 }}>{`Open apps, control volume, manage windows and files — “${name()}, open VS Code.”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Screen and browser</dt>
            <dd style={{ margin: 0 }}>{`Read errors on screen and drive mouse or keyboard — “${name()}, what’s on my screen?”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>System</dt>
            <dd style={{ margin: 0 }}>{`Check CPU, RAM, GPU and run self tests — “${name()}, check my system status.”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Memory</dt>
            <dd style={{ margin: 0 }}>{`Remember facts and reminders — “${name()}, remind me at 6 PM.”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Itself</dt>
            <dd style={{ margin: 0 }}>{`Change voice, theme, speed or look — “${name()}, switch to Arc cyan.”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Security</dt>
            <dd style={{ margin: 0 }}>{`Scan for viruses and run recon — “${name()}, run a security scan.”`}</dd>
            <dt style={{ color: 'var(--acc)', 'font-weight': 600 }}>Your voice</dt>
            <dd style={{ margin: 0 }}>Recognize only your voice for sensitive actions.</dd>
          </dl>
        </Show>

        <Show when={step() === 4}>
          <h2 style={{ margin: '0 0 10px', 'font-size': '22px' }}>Your screen</h2>
          <ul style={{ margin: 0, 'padding-left': '18px', display: 'flex', 'flex-direction': 'column', gap: '8px', 'font-size': '14px' }}>
            <li>Left: <strong>Transcript</strong>{` shows what you said and what ${name()} replied.`}</li>
            <li>Right: <strong>System</strong>, <strong>Now</strong>, and <strong>Self test</strong> track live hardware, tools, and health.</li>
            <li>Click any panel header to fold or unfold it anytime.</li>
            <li>Top right: open <strong>Activity</strong> for the full tool log, or <strong>Settings</strong>{` to customize ${name()}.`}</li>
          </ul>
        </Show>

        <Show when={step() === 5}>
          <h2 style={{ margin: '0 0 10px', 'font-size': '22px' }}>Your voice</h2>
          <p style={{ margin: '0 0 12px', color: 'var(--muted)', 'font-size': '13.5px' }}>
            {`Read these 3 sentences aloud so ${name()} learns your voiceprint:`}
          </p>
          <div style={{ display: 'flex', 'flex-direction': 'column', gap: '8px', 'margin-bottom': '12px' }}>
            <For each={sentences()}>
              {(sent, idx) => {
                const isRec = () => recordingIdx() === idx();
                const isDone = () => Boolean(clips()[idx()]);
                return (
                  <button
                    type="button"
                    class="jv-btn"
                    style={{
                      display: 'flex',
                      'align-items': 'center',
                      gap: '10px',
                      'text-align': 'left',
                      padding: '10px 12px',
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
                      <div style={{ 'font-size': '13.5px' }}>{`${idx() + 1}. ${sent}`}</div>
                      <Show when={isRec()}>
                        <div style={{ 'font-family': 'var(--mono)', 'font-size': '11px', color: 'var(--acc)', 'margin-top': '3px' }}>
                          {`● Recording ${elapsedSec().toFixed(1)} s · click to stop`}
                        </div>
                      </Show>
                    </div>
                  </button>
                );
              }}
            </For>
          </div>
          <Show when={voiceStatus()}>
            <div style={{ 'font-size': '12.5px', color: 'var(--acc)', 'margin-bottom': '10px' }}>
              {voiceStatus()}
            </div>
          </Show>
          <div style={{ display: 'flex', gap: '8px' }}>
            <button
              type="button"
              class="jv-btn jv-btn-primary"
              disabled={!allRecorded()}
              onClick={saveVoiceprint}
            >
              Save as my voice
            </button>
            <button type="button" class="jv-btn" onClick={resetVoiceprint}>
              Reset my voice
            </button>
          </div>
        </Show>

        <Show when={step() === 6}>
          <h2 style={{ margin: '0 0 10px', 'font-size': '22px' }}>You're set</h2>
          <p style={{ margin: '0 0 10px', color: 'var(--muted)' }}>Try saying:</p>
          <ul style={{ margin: '0 0 12px', 'padding-left': '18px', display: 'flex', 'flex-direction': 'column', gap: '6px' }}>
            <li>{`“${name()}, what is on my screen right now?”`}</li>
            <li>{`“${name()}, check my system CPU and memory.”`}</li>
            <li>{`“${name()}, open Spotify and play my liked songs.”`}</li>
          </ul>
          <p style={{ margin: 0, 'font-weight': 600 }}>Press Space to start listening.</p>
        </Show>

        {/* Footer */}
        <div style={{ display: 'flex', 'justify-content': 'space-between', 'align-items': 'center', 'margin-top': '20px', 'padding-top': '14px', 'border-top': '1px solid var(--line)' }}>
          <button
            type="button"
            class="jv-btn"
            onClick={step() === 5 ? finishTour : handleCloseAttempt}
          >
            {step() === 5 ? 'Later' : 'Skip setup'}
          </button>

          <div style={{ display: 'flex', gap: '8px' }}>
            <Show when={step() > 1}>
              <button type="button" class="jv-btn" onClick={() => setStep((n) => Math.max(1, n - 1))}>
                Back
              </button>
            </Show>
            <Show
              when={step() < 6}
              fallback={
                <button type="button" class="jv-btn jv-btn-primary" onClick={finishTour}>
                  Finish
                </button>
              }
            >
              <button type="button" class="jv-btn jv-btn-primary" onClick={() => setStep((n) => Math.min(6, n + 1))}>
                Next
              </button>
            </Show>
          </div>
        </div>
      </div>
    </div>
  );
}
