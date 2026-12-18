export const SPECTRUM_BARS = 20;

export function silentSpectrum(): number[] {
  return new Array<number>(SPECTRUM_BARS).fill(0);
}

/** Turn FFT byte frequency data into a compact log-spaced spectrum for UI bars. */
export function computeSpectrum(freq: Uint8Array | Uint8Array<ArrayBuffer>, bars = SPECTRUM_BARS): number[] {
  const out = new Array<number>(bars).fill(0);
  const bins = freq.length;
  if (bins < bars + 2) return out;

  const minBin = 1;
  const maxBin = Math.max(minBin + bars, Math.floor(bins * 0.82));
  const logMin = Math.log(minBin);
  const logMax = Math.log(maxBin);

  for (let b = 0; b < bars; b++) {
    const a = Math.floor(Math.exp(logMin + (logMax - logMin) * (b / bars)));
    const c = Math.max(a + 1, Math.floor(Math.exp(logMin + (logMax - logMin) * ((b + 1) / bars))));
    const end = Math.min(c, bins);
    let sum = 0;
    let peak = 0;
    for (let i = a; i < end; i++) {
      const v = freq[i];
      sum += v;
      if (v > peak) peak = v;
    }
    const avg = sum / Math.max(1, end - a);
    out[b] = Math.min(1, ((avg * 0.55 + peak * 0.45) / 255) * 1.25);
  }
  return out;
}

/** Smooth a new spectrum against the previous frame so bars move naturally. */
export function smoothSpectrum(prev: number[], next: number[]): number[] {
  const bars = next.length;
  const out = new Array<number>(bars);
  for (let i = 0; i < bars; i++) {
    const p = prev[i] ?? 0;
    const n = next[i] ?? 0;
    const neighbor = ((next[i - 1] ?? n) + (next[i + 1] ?? n)) * 0.5;
    const blended = n * 0.55 + neighbor * 0.2 + p * 0.25;
    out[i] = Math.max(0, Math.min(1, blended));
  }
  return out;
}
