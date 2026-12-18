import { useEffect, useRef } from 'react';

const SHEET_URL =
  'https://images.higgs.ai/?default=1&output=webp&url=https%3A%2F%2Fd8j0ntlcm91z4.cloudfront.net%2Fuser_38xzZboKViGWJOttwIXH07lWA1P%2Fhf_20261030_025250_100df7b8-31fd-4614-aa4a-c1b7d5b6b273.png&w=1600&q=85';

const SRC: Record<'LA' | 'RA' | 'LB' | 'RB', [number, number, number, number]> = {
  LA: [0, 0.06, 0.47, 0.4],
  RA: [0.53, 0.06, 0.47, 0.4],
  LB: [0, 0.55, 0.47, 0.4],
  RB: [0.53, 0.55, 0.47, 0.4],
};

const LOOP = 20;
const LEVELS = [0, 0.26, 0.52, 0.78, 1];

declare global {
  interface Window {
    __render?: (t: number) => void;
  }
}

export function DotMatrixHandsCanvas() {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  useEffect(() => {
    const cv = canvasRef.current;
    if (!cv) return undefined;
    const ctx = cv.getContext('2d');
    if (!ctx) return undefined;

    const fA = document.createElement('canvas');
    const fB = document.createElement('canvas');
    const cA = fA.getContext('2d', { willReadFrequently: true });
    const cB = fB.getContext('2d', { willReadFrequently: true });
    if (!cA || !cB) return undefined;

    const tiles: Partial<Record<'LA' | 'RA' | 'LB' | 'RB', HTMLCanvasElement>> = {};
    let W = 0;
    let H = 0;
    let DPR = 1;
    let step = 7;
    let rowStep = 14.35;
    let cols = 1;
    let rows = 1;
    let seeds = new Float32Array(1);
    let rafId = 0;
    let disposed = false;

    const hash = (a: number, b: number) => {
      const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453;
      return s - Math.floor(s);
    };

    const sm = (a: number, b: number, x: number) => {
      const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
      return t * t * (3 - 2 * t);
    };

    const mixAt = (t: number, on: number, off: number, dur: number) =>
      sm(on, on + dur, t) * (1 - sm(off, off + dur, t));

    const resize = () => {
      DPR = Math.min(2, window.devicePixelRatio || 1);
      W = Math.max(1, cv.clientWidth);
      H = Math.max(1, cv.clientHeight);
      cv.width = Math.round(W * DPR);
      cv.height = Math.round(H * DPR);
      step = Math.max(5, W / 205);
      rowStep = step * 2.05;
      cols = Math.max(1, Math.ceil(W / step));
      rows = Math.max(1, Math.ceil(H / rowStep));
      fA.width = fB.width = cols;
      fA.height = fB.height = rows;
      seeds = new Float32Array(cols * rows);
      for (let j = 0; j < rows; j += 1) {
        for (let i = 0; i < cols; i += 1) {
          seeds[j * cols + i] = 0.55 * hash(i, j) + 0.45 * hash(j * 3.1, 7.7);
        }
      }
    };

    const layout = () => {
      const portrait = H > W;
      const hw = portrait ? W * 0.66 : W * 0.53;
      const hh = (hw * (0.4 * 1520)) / (0.47 * 2688);
      const cy = portrait ? H * 0.66 : H * 0.54;
      return { hw, hh, cy };
    };

    const drawHand = (
      c: CanvasRenderingContext2D,
      key: 'LA' | 'RA' | 'LB' | 'RB',
      side: 0 | 1,
      t: number,
      L: { hw: number; hh: number; cy: number }
    ) => {
      const img = tiles[key];
      if (!img) return;
      const ph = side ? Math.PI : 0;
      const a = (2 * Math.PI * t) / LOOP;
      const reach =
        (0.035 * Math.sin(a + ph) + 0.012 * Math.sin(2 * a + 1.3 + ph)) * W;
      const sc = 1 + 0.07 * Math.sin(a + 0.9 + ph);
      const rot = (side ? -1 : 1) * 0.045 * Math.sin(a + 2.1 + ph);
      const x = side ? W - L.hw + W * 0.045 - reach : reach - W * 0.045;

      c.save();
      c.scale(cols / W, rows / H);
      c.translate(side ? W : 0, L.cy);
      c.rotate(rot);
      c.scale(sc, sc);
      c.translate(-(side ? W : 0), -L.cy);
      c.drawImage(img, x, L.cy - L.hh / 2, L.hw, L.hh);
      c.restore();
    };

    const render = (tRaw: number) => {
      if (disposed || W <= 0 || H <= 0) return;
      const t = ((tRaw % LOOP) + LOOP) % LOOP;
      const L = layout();

      const pairs: [CanvasRenderingContext2D, 'LA' | 'LB', 'RA' | 'RB'][] = [
        [cA, 'LA', 'RA'],
        [cB, 'LB', 'RB'],
      ];
      for (const [c, l, r] of pairs) {
        c.fillStyle = '#fff';
        c.fillRect(0, 0, cols, rows);
        c.imageSmoothingQuality = 'high';
        drawHand(c, l, 0, t, L);
        drawHand(c, r, 1, t, L);
      }

      const dA = cA.getImageData(0, 0, cols, rows).data;
      const dB = cB.getImageData(0, 0, cols, rows).data;

      const mL = mixAt(t, 6.2, 14.6, 1.6);
      const mR = mixAt(t, 2.4, 10.4, 1.6);

      ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
      ctx.clearRect(0, 0, W, H);
      ctx.fillStyle = '#0d0d0d';
      const R = step * 0.46;
      const tick = Math.floor(t * 7);
      const portrait = H > W;

      for (let j = 0; j < rows; j += 1) {
        const g = hash(j, tick);
        const shift = g > 0.965 ? Math.round((hash(tick, j) - 0.5) * 8) : 0;
        const y = (j + 0.5) * rowStep;

        for (let i = 0; i < cols; i += 1) {
          const si = Math.min(cols - 1, Math.max(0, i - shift));
          const k = j * cols + si;
          const p = k * 4;
          const m = i < cols / 2 ? mL : mR;
          const s = seeds[k];
          const useB = s < m;
          const lum = (useB ? dB[p] : dA[p]) / 255;

          let v = Math.min(1, Math.max(0, (1 - lum - 0.16) / 0.42));
          const edge = Math.abs(s - m);
          if (m > 0.001 && m < 0.999 && edge < 0.12) {
            v *= (edge / 0.12) * (hash(i + tick, j) > 0.4 ? 1 : 0.3);
          }

          v *= 0.86 + 0.14 * Math.sin(t * 3.2 + s * 40);

          const cx = Math.abs((i + 0.5) / cols - 0.5);
          v *= sm(0.035, 0.11, cx);

          const ex = cx / (portrait ? 0.44 : 0.2);
          const ey =
            (((j + 0.5) * rowStep) / H - (portrait ? 0.33 : 0.385)) / 0.085;
          v *= sm(0.85, 1.25, Math.hypot(ex, ey));

          let q = 0;
          for (let n = LEVELS.length - 1; n >= 0; n -= 1) {
            if (v >= LEVELS[n] - 0.13) {
              q = LEVELS[n];
              break;
            }
          }
          if (q <= 0) continue;

          const r = R * (q < 0.3 ? 0.38 : q);
          ctx.beginPath();
          ctx.arc((i + 0.5) * step, y, r, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    };

    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      if (disposed) return;
      for (const k of ['LA', 'RA', 'LB', 'RB'] as const) {
        const [x, y, w, h] = SRC[k];
        const sw = img.width * w;
        const shh = img.height * h;
        const c = document.createElement('canvas');
        c.width = 420;
        c.height = Math.round((420 * shh) / sw);
        const g = c.getContext('2d');
        if (g) {
          g.imageSmoothingQuality = 'high';
          g.drawImage(
            img,
            img.width * x,
            img.height * y,
            sw,
            shh,
            0,
            0,
            c.width,
            c.height
          );
          tiles[k] = c;
        }
      }
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
        render(0);
      }
    };
    img.src = SHEET_URL;

    resize();
    window.addEventListener('resize', resize);
    window.__render = render;

    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const t0 = performance.now();

    const loop = (now: number) => {
      if (disposed) return;
      render((now - t0) / 1000);
      if (!reduceMotion.matches) {
        rafId = window.requestAnimationFrame(loop);
      }
    };

    if (reduceMotion.matches) {
      render(0);
    } else {
      rafId = window.requestAnimationFrame(loop);
    }

    return () => {
      disposed = true;
      window.removeEventListener('resize', resize);
      if (rafId) window.cancelAnimationFrame(rafId);
      if (window.__render === render) delete window.__render;
    };
  }, []);

  return <canvas ref={canvasRef} id="dots" className="dots-canvas" aria-hidden="true" />;
}
