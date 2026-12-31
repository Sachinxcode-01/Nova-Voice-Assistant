export type ToneMood =
  | 'neutral'
  | 'calm'
  | 'happy'
  | 'excited'
  | 'angry'
  | 'frustrated'
  | 'stressed'
  | 'sad'
  | 'tired'
  | 'confused'
  | 'surprised'
  | 'anxious';

export interface VoiceToneState {
  mood: ToneMood;
  label: string;
  color: string;
  confidence: number;
  energy: number;
  pitchHz: number;
  pitchVar: number;
  speechRate: number;
  speaking: boolean;
  updatedAt: number;
}

const TONE_META: Record<ToneMood, { label: string; color: string }> = {
  neutral: { label: 'Neutral', color: '#9fb3c8' },
  calm: { label: 'Calm', color: '#3dd6c6' },
  happy: { label: 'Happy', color: '#ffd166' },
  excited: { label: 'Excited', color: '#ff9f43' },
  angry: { label: 'Angry', color: '#ff5a5f' },
  frustrated: { label: 'Frustrated', color: '#ff7b54' },
  stressed: { label: 'Stressed', color: '#f78fb3' },
  sad: { label: 'Sad', color: '#7aa7ff' },
  tired: { label: 'Tired', color: '#94a3b8' },
  confused: { label: 'Unsure', color: '#b388ff' },
  surprised: { label: 'Surprised', color: '#f5a9b8' },
  anxious: { label: 'Anxious', color: '#fab387' },
};

export function neutralTone(): VoiceToneState {
  const meta = TONE_META.neutral;
  return {
    mood: 'neutral',
    label: meta.label,
    color: meta.color,
    confidence: 0,
    energy: 0,
    pitchHz: 0,
    pitchVar: 0,
    speechRate: 0,
    speaking: false,
    updatedAt: 0,
  };
}

function clamp01(v: number): number {
  return Math.max(0, Math.min(1, v));
}

function mean(values: number[]): number {
  let sum = 0;
  for (const v of values) sum += v;
  return sum / Math.max(1, values.length);
}

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length / 2)] ?? 0;
}

/**
 * Estimate speaking pitch with normalized autocorrelation.
 * Returns pitch in Hz and a 0..1 clarity score. Unvoiced frames return pitch 0.
 */
export function estimatePitch(
  samples: Float32Array | Float32Array<ArrayBuffer>,
  sampleRate: number,
): { pitchHz: number; clarity: number } {
  const n = Math.min(samples.length, 2048);
  if (n < 256 || sampleRate <= 0) return { pitchHz: 0, clarity: 0 };

  let meanVal = 0;
  for (let i = 0; i < n; i++) meanVal += samples[i];
  meanVal /= n;

  let energy = 0;
  for (let i = 0; i < n; i++) {
    const v = samples[i] - meanVal;
    energy += v * v;
  }
  const rms = Math.sqrt(energy / n);
  if (rms < 0.006) return { pitchHz: 0, clarity: 0 };

  const minLag = Math.max(2, Math.floor(sampleRate / 420));
  const maxLag = Math.min(Math.floor(sampleRate / 70), Math.floor(n / 2) - 1);
  if (maxLag <= minLag) return { pitchHz: 0, clarity: 0 };

  const corr = new Float32Array(maxLag - minLag + 1);
  let maxCorr = 0;
  for (let lag = minLag; lag <= maxLag; lag++) {
    let c = 0;
    let e1 = 0;
    let e2 = 0;
    const limit = n - lag;
    for (let i = 0; i < limit; i += 2) {
      const a = samples[i] - meanVal;
      const b = samples[i + lag] - meanVal;
      c += a * b;
      e1 += a * a;
      e2 += b * b;
    }
    const norm = c / (Math.sqrt(e1 * e2) + 1e-9);
    corr[lag - minLag] = norm;
    if (norm > maxCorr) maxCorr = norm;
  }

  if (maxCorr < 0.28) return { pitchHz: 0, clarity: Math.max(0, maxCorr) };

  // Pick the shortest strong peak first so we do not fall an octave low.
  let bestLag = 0;
  const strong = maxCorr * 0.88;
  for (let idx = 1; idx < corr.length - 1; idx++) {
    const v = corr[idx];
    if (v >= strong && v >= corr[idx - 1] && v >= corr[idx + 1]) {
      bestLag = idx + minLag;
      break;
    }
  }
  if (!bestLag) {
    let bestIdx = 0;
    for (let idx = 1; idx < corr.length; idx++) {
      if (corr[idx] > corr[bestIdx]) bestIdx = idx;
    }
    bestLag = bestIdx + minLag;
  }

  return { pitchHz: sampleRate / Math.max(1, bestLag), clarity: Math.min(1, maxCorr) };
}

interface ToneFrame {
  t: number;
  rms: number;
  pitch: number;
  clarity: number;
  zcr: number;
}

/**
 * Small real-time prosody analyzer. It watches loudness, pitch, pitch changes,
 * voice breaks and speech tempo over a rolling 2.8 s window and estimates a
 * mood cue for the UI and agent logs.
 */
export class VoiceToneAnalyzer {
  private frames: ToneFrame[] = [];
  private lastSpeechAt = 0;
  private current: VoiceToneState = neutralTone();

  reset(): VoiceToneState {
    this.frames = [];
    this.lastSpeechAt = 0;
    this.current = neutralTone();
    return this.current;
  }

  push(
    input: { rms: number; pitchHz: number; clarity: number; zcr: number },
    now: number,
  ): VoiceToneState {
    const speaking = input.rms > 0.011;
    if (speaking) this.lastSpeechAt = now;
    this.frames.push({
      t: now,
      rms: input.rms,
      pitch: input.pitchHz,
      clarity: input.clarity,
      zcr: input.zcr,
    });
    while (
      this.frames.length > 40 ||
      (this.frames.length > 0 && this.frames[0].t < now - 2800)
    ) {
      this.frames.shift();
    }

    if (!speaking && now - this.lastSpeechAt > 900) {
      this.current = neutralTone();
      return this.current;
    }

    const active = this.frames.filter((f) => f.rms > 0.011);
    if (active.length < 3) return this.current;

    const avgRms = mean(active.map((f) => f.rms));
    const energy = clamp01(avgRms / 0.085);
    const zcrN = clamp01(mean(active.map((f) => f.zcr)) / 0.12);

    const voiced = active.filter(
      (f) => f.pitch > 65 && f.pitch < 460 && f.clarity > 0.3,
    );
    const pitchHz = voiced.length >= 2 ? median(voiced.map((f) => f.pitch)) : 0;

    let pitchVar = 0;
    if (pitchHz > 0) {
      const semitones = voiced.map((f) => 12 * Math.log2(f.pitch / pitchHz));
      const m = mean(semitones);
      pitchVar = Math.sqrt(mean(semitones.map((s) => (s - m) * (s - m))));
    }

    let peaks = 0;
    let lastPeakAt = 0;
    for (const f of active) {
      if (f.rms > avgRms * 1.1 && f.t - lastPeakAt > 130) {
        peaks++;
        lastPeakAt = f.t;
      }
    }
    const span = Math.max(
      0.8,
      (active[active.length - 1].t - active[0].t) / 1000,
    );
    const rate = peaks / span;

    const highEnergy = energy > 0.55;
    const lowEnergy = energy < 0.28;
    const mediumEnergy = energy >= 0.28 && energy <= 0.55;
    const mediumRate = rate >= 2.6 && rate <= 4.4;
    const highPitch = pitchHz > 175;
    const lowPitch = pitchHz > 0 && pitchHz < 120;
    const wideVar = pitchVar > 2.4;
    const flatVar = pitchHz > 0 && pitchVar < 1.3;
    const fastRate = rate > 4.4;
    const slowRate = rate < 2.6;

    let mood: ToneMood = 'neutral';
    if (highEnergy && zcrN > 0.5 && (wideVar || fastRate || pitchVar > 1.6)) {
      mood = 'angry';
    } else if (mediumEnergy && fastRate && zcrN > 0.4 && pitchVar > 1.6) {
      mood = 'frustrated';
    } else if (highEnergy && (highPitch || wideVar) && fastRate) {
      mood = 'excited';
    } else if (energy > 0.34 && (highPitch || wideVar)) {
      mood = 'happy';
    } else if (energy > 0.36 && fastRate && zcrN > 0.42) {
      mood = 'stressed';
    } else if (lowEnergy && slowRate && flatVar && (energy < 0.2 || pitchVar < 0.9)) {
      mood = 'tired';
    } else if (lowEnergy && (lowPitch || slowRate) && flatVar) {
      mood = 'sad';
    } else if (lowEnergy && flatVar) {
      mood = 'calm';
    } else if (wideVar && energy < 0.5 && rate < 4.2) {
      mood = 'confused';
    } else if (highEnergy && pitchHz > 200 && zcrN > 0.6 && energy > 0.6) {
      mood = 'surprised';
    } else if (mediumEnergy && mediumRate && pitchVar > 2.0 && zcrN > 0.3) {
      mood = 'anxious';
    }

    const meta = TONE_META[mood];
    const voiceShare = voiced.length / active.length;
    let confidence =
      0.38 + voiceShare * 0.24 + Math.min(0.2, Math.abs(energy - 0.42) * 0.6);
    if (mood === 'neutral') confidence -= 0.12;
    confidence = clamp01(Math.max(0.2, Math.min(0.93, confidence)));

    this.current = {
      mood,
      label: meta.label,
      color: meta.color,
      confidence,
      energy,
      pitchHz,
      pitchVar,
      speechRate: rate,
      speaking: true,
      updatedAt: now,
    };
    return this.current;
  }
}
