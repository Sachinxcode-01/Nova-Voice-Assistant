import { For, createSignal, onCleanup, onMount } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';

function barStyle(value: number, index: number, offset = 0): string {
  const pct = Math.max(6, Math.min(100, value * 100)).toFixed(1);
  const delay = (((index * 7 + offset) % 13) * 0.09).toFixed(2);
  return `--bar-h:${pct}%;animation-delay:${delay}s`;
}

function wave(index: number, tick: number, speed: number, min = 0.16, span = 0.5): number {
  const a = Math.abs(Math.sin(index * 0.62 + tick * speed));
  const b = Math.abs(Math.sin(index * 0.23 + tick * speed * 0.6 + 1.3));
  return min + span * (a * 0.65 + b * 0.35);
}

export function AudioMonitor() {
  const [tick, setTick] = createSignal(0);

  onMount(() => {
    const id = window.setInterval(() => {
      const ph = ultronStore.phase();
      if (ph === 'speaking' || ph === 'thinking') setTick((t) => t + 1);
    }, 110);
    onCleanup(() => window.clearInterval(id));
  });

  const name = () => (ultronStore.settings().assistantName || 'Nova').trim() || 'Nova';
  const phase = () => ultronStore.phase();
  const isListening = () => phase() === 'listening';
  const isThinking = () => phase() === 'thinking';
  const isSpeaking = () => phase() === 'speaking';
  const tone = () => ultronStore.userTone();

  const micActive = () => ultronStore.micOn() || isListening();

  const micBadge = () => {
    if (isListening()) return 'Listening';
    if (ultronStore.micOn()) return 'Mic on';
    return 'Muted';
  };

  const novaBadge = () => {
    if (isSpeaking()) return 'Speaking';
    if (isThinking()) return 'Thinking';
    return 'Standing by';
  };

  const micBarValue = (v: number, i: number): number => {
    if (!micActive()) return wave(i, 0, 0.16, 0.14, 0.34);
    return Math.max(v, 0.06);
  };

  const novaBarValue = (v: number, i: number): number => {
    if (!isSpeaking()) {
      return isThinking()
        ? wave(i, tick(), 0.55, 0.18, 0.48)
        : wave(i, 0, 0.16, 0.14, 0.34);
    }
    const peak = Math.max(...ultronStore.agentSpectrum());
    if (peak < 0.06) {
      // Synthetic speaking animation when no real audio level is available yet (e.g. browser voice).
      const level = Math.max(0.35, Math.min(1, ultronStore.amp()));
      const shape = Math.abs(Math.sin(i * 0.55 + tick() * 0.75)) * 0.62 +
        Math.abs(Math.sin(i * 0.21 + tick() * 0.31 + 1.0)) * 0.38;
      return Math.min(1, level * (0.28 + 0.72 * shape));
    }
    return Math.max(v, 0.08);
  };

  return (
    <div class="nova-audio" data-phase={phase()}>
      <div
        class="nova-audio__lane nova-audio__lane--mic"
        classList={{ active: micActive() }}
      >
        <div class="nova-audio__head">
          <span class="nova-audio__label">
            <i class="nova-audio__dot" />
            Microphone · live spectrum
          </span>
          <span class="nova-audio__badge">{micBadge()}</span>
        </div>
        <div class="nova-audio__spec" aria-hidden="true">
          <For each={ultronStore.micSpectrum()}>
            {(v, i) => (
              <span class="nova-audio__bar">
                <i style={barStyle(micBarValue(v, i()), i())} />
              </span>
            )}
          </For>
        </div>
        <div class="nova-audio__foot">
          <span>Voice tone</span>
          <strong style={{ color: tone().color }}>
            {tone().speaking ? `${tone().label} · ${Math.round(tone().confidence * 100)}%` : 'Waiting…'}
          </strong>
        </div>
      </div>

      <div
        class="nova-audio__lane nova-audio__lane--nova"
        classList={{ active: isSpeaking() || isThinking() }}
      >
        <div class="nova-audio__head">
          <span class="nova-audio__label">
            <i class="nova-audio__dot" />
            {`${name()} · response`}
          </span>
          <span class="nova-audio__badge">{novaBadge()}</span>
        </div>
        <div class="nova-audio__spec" aria-hidden="true">
          <For each={ultronStore.agentSpectrum()}>
            {(v, i) => (
              <span class="nova-audio__bar">
                <i style={barStyle(novaBarValue(v, i()), i(), 3)} />
              </span>
            )}
          </For>
        </div>
        <div class="nova-audio__foot">
          <span>Response</span>
          <strong>
            {isSpeaking()
              ? `Speaking · ${Math.round(Math.min(1, ultronStore.amp()) * 100)}% level`
              : isThinking()
                ? 'Thinking…'
                : 'Ready'}
          </strong>
        </div>
      </div>
    </div>
  );
}
