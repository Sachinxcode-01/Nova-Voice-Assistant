import { useEffect, useRef } from 'react';
import { ORB_STATES, type OrbPreviewState } from '../data/novaData';

interface NeuralOrbCanvasProps {
  orbState: OrbPreviewState;
  accentHex: string;
  paused: boolean;
}

interface GrainPoint {
  x: number;
  y: number;
  z: number;
  rand: number;
  kind: 'core' | 'ring';
}

function buildPointCloud(): GrainPoint[] {
  const points: GrainPoint[] = [];
  const coreCount = 460;
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));

  for (let i = 0; i < coreCount; i += 1) {
    const y = 1 - (i / (coreCount - 1)) * 2;
    const radius = Math.sqrt(Math.max(0, 1 - y * y));
    const theta = goldenAngle * i;
    points.push({
      x: Math.cos(theta) * radius,
      y,
      z: Math.sin(theta) * radius,
      rand: ((i * 73) % 100) / 100,
      kind: 'core',
    });
  }

  const ringCount = 132;
  for (let i = 0; i < ringCount; i += 1) {
    const angle = (i / ringCount) * Math.PI * 2;
    points.push({
      x: Math.cos(angle),
      y: Math.sin(angle),
      z: 0,
      rand: (i % 3) / 3,
      kind: 'ring',
    });
  }

  return points;
}

function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace('#', '');
  if (clean.length !== 6) return [255, 194, 71];
  const r = Number.parseInt(clean.slice(0, 2), 16);
  const g = Number.parseInt(clean.slice(2, 4), 16);
  const b = Number.parseInt(clean.slice(4, 6), 16);
  return [r, g, b];
}

export function NeuralOrbCanvas({ orbState, accentHex, paused }: NeuralOrbCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const stateRef = useRef<OrbPreviewState>(orbState);
  const accentRef = useRef<string>(accentHex);
  const pausedRef = useRef<boolean>(paused);

  stateRef.current = orbState;
  accentRef.current = accentHex;
  pausedRef.current = paused;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;
    const ctx = canvas.getContext('2d');
    if (!ctx) return undefined;

    const points = buildPointCloud();
    const reduceMotionQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
    let inView = true;
    let rafId = 0;
    let simTime = 0;
    let lastTs = performance.now();

    let curMorph = 0;
    let curRing = 0;
    let curSpin = 0.35;
    let curRipple = 0;
    let curEnergy = 0.2;
    const [initR, initG, initB] = hexToRgb(accentRef.current);
    let curR = initR;
    let curG = initG;
    let curB = initB;

    const resize = () => {
      const rect = canvas.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.max(1, Math.floor(rect.width * dpr));
      const h = Math.max(1, Math.floor(rect.height * dpr));
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
    };

    const drawFrame = (dt: number) => {
      resize();
      const spec = ORB_STATES.find((s) => s.id === stateRef.current) ?? ORB_STATES[0];
      const lerp = reduceMotionQuery.matches ? 1 : Math.min(1, dt * 4.5);

      curMorph += (spec.morph - curMorph) * lerp;
      curRing += (spec.ring - curRing) * lerp;
      curSpin += (spec.spin - curSpin) * lerp;
      curRipple += (spec.ripple - curRipple) * lerp;
      curEnergy += (spec.energy - curEnergy) * lerp;

      const [targetR, targetG, targetB] = hexToRgb(accentRef.current);
      curR += (targetR - curR) * lerp;
      curG += (targetG - curG) * lerp;
      curB += (targetB - curB) * lerp;

      if (!pausedRef.current && !reduceMotionQuery.matches) {
        simTime += dt * (0.65 + curSpin * 0.65);
      }

      const w = canvas.width;
      const h = canvas.height;
      const cx = w * 0.5;
      const cy = h * 0.47;
      const baseRadius = Math.min(w, h) * 0.3;
      const rCol = Math.round(curR);
      const gCol = Math.round(curG);
      const bCol = Math.round(curB);

      ctx.clearRect(0, 0, w, h);

      // Subtle inner core radial tint (never a page-wide halo)
      const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, baseRadius * 1.18);
      grad.addColorStop(0, `rgba(${rCol}, ${gCol}, ${bCol}, ${0.14 + curEnergy * 0.14})`);
      grad.addColorStop(0.55, `rgba(${rCol}, ${gCol}, ${bCol}, ${0.04 + curEnergy * 0.04})`);
      grad.addColorStop(1, 'rgba(0, 0, 0, 0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, baseRadius * 1.18, 0, Math.PI * 2);
      ctx.fill();

      const cosY = Math.cos(simTime * 0.55);
      const sinY = Math.sin(simTime * 0.55);
      const cosX = Math.cos(Math.sin(simTime * 0.35) * 0.38);
      const sinX = Math.sin(Math.sin(simTime * 0.35) * 0.38);

      for (let i = 0; i < points.length; i += 1) {
        const pt = points[i];

        if (pt.kind === 'ring') {
          if (curRing < 0.02) continue;
          const ringIdx = Math.round(pt.rand * 3);
          const spinDir = ringIdx === 1 ? -1 : 1;
          const ang = Math.atan2(pt.y, pt.x) + simTime * (0.65 + ringIdx * 0.25) * spinDir;
          const rr = (1.14 + ringIdx * 0.12) * baseRadius;
          let rx = Math.cos(ang) * rr;
          let ry = Math.sin(ang) * rr;
          let rz = 0;

          const tilt = ringIdx === 0 ? 0.92 : ringIdx === 1 ? -0.78 : 0.48;
          const ct = Math.cos(tilt);
          const st = Math.sin(tilt);
          const ny = ry * ct - rz * st;
          const nz = ry * st + rz * ct;
          ry = ny;
          rz = nz;

          const depth = 1 / (1 - rz / (baseRadius * 4.5));
          const px = cx + rx * depth;
          const py = cy + ry * depth;
          const alpha = Math.max(0.12, Math.min(0.9, (0.45 + rz / (baseRadius * 2.4)) * curRing));

          ctx.fillStyle = `rgba(${rCol}, ${gCol}, ${bCol}, ${alpha.toFixed(3)})`;
          ctx.beginPath();
          ctx.arc(px, py, Math.max(1.2, 1.9 * depth), 0, Math.PI * 2);
          ctx.fill();
          continue;
        }

        // Core spherical grain + curl/ripple displacement
        let px = pt.x * cosY + pt.z * sinY;
        const pz0 = -pt.x * sinY + pt.z * cosY;
        let py = pt.y * cosX - pz0 * sinX;
        let pz = pt.y * sinX + pz0 * cosX;

        const curl =
          Math.sin(py * 5.2 + simTime * 1.4) * Math.cos(px * 4.7 - simTime * 1.1) +
          Math.cos(pz * 5.8 + simTime * 0.9) * 0.5;
        const ripple =
          Math.sin(py * 11 - simTime * 5.4) * 0.075 * curRipple;
        const scale = 1 + curMorph * curl * 0.17 + ripple;

        px *= baseRadius * scale;
        py *= baseRadius * scale;
        pz *= baseRadius * scale;

        const depth = 1 / (1 - pz / (baseRadius * 3.8));
        const sx = cx + px * depth;
        const sy = cy + py * depth;
        const zNorm = (pz / baseRadius + 1) * 0.5;
        const alpha = Math.max(0.14, Math.min(0.96, 0.2 + zNorm * 0.68 + curEnergy * 0.12));
        const size = Math.max(1.1, (1.4 + zNorm * 1.65) * depth);

        ctx.fillStyle =
          zNorm > 0.72
            ? `rgba(244, 244, 248, ${(alpha * 0.92).toFixed(3)})`
            : `rgba(${rCol}, ${gCol}, ${bCol}, ${alpha.toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(sx, sy, size, 0, Math.PI * 2);
        ctx.fill();
      }
    };

    const tick = (now: number) => {
      const dt = Math.min(0.05, (now - lastTs) / 1000);
      lastTs = now;
      if (inView && (!pausedRef.current || reduceMotionQuery.matches)) {
        drawFrame(dt);
      } else if (pausedRef.current) {
        drawFrame(0);
      }
      if (!reduceMotionQuery.matches) {
        rafId = window.requestAnimationFrame(tick);
      }
    };

    const observer = new IntersectionObserver(
      (entries) => {
        inView = entries.some((entry) => entry.isIntersecting);
      },
      { threshold: 0.05 }
    );
    observer.observe(canvas);

    drawFrame(0.016);
    if (!reduceMotionQuery.matches) {
      rafId = window.requestAnimationFrame(tick);
    }

    const onResize = () => drawFrame(0);
    window.addEventListener('resize', onResize);

    return () => {
      window.cancelAnimationFrame(rafId);
      observer.disconnect();
      window.removeEventListener('resize', onResize);
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      className="orb-canvas"
      aria-label={`Interactive Nova Neural Orb visualization in ${orbState} state`}
    />
  );
}
