import * as THREE from 'three';
import { themeHueAngleRad } from '../../lib/theme';

export const SENTINEL_PALETTE_HEX = {
  deep: '#9E001C',
  bright: '#FF1E38',
  crimson: '#B0101E',
  white: '#FFF6CC',
  amber: '#FFA500',
  orange: '#FF3B00',
  gold: '#FFB52E',
} as const;

export interface SentinelPalette {
  deep: THREE.Color;
  bright: THREE.Color;
  crimson: THREE.Color;
  white: THREE.Color;
  amber: THREE.Color;
  orange: THREE.Color;
  gold: THREE.Color;
}

function shiftColorByHue(hex: string, hueShiftRad: number): THREE.Color {
  const col = new THREE.Color(hex);
  if (Math.abs(hueShiftRad) < 0.02) return col;
  const hsl = { h: 0, s: 0, l: 0 };
  col.getHSL(hsl);
  const shiftTurns = hueShiftRad / (Math.PI * 2);
  col.setHSL(((hsl.h + shiftTurns) % 1 + 1) % 1, hsl.s, hsl.l);
  return col;
}

/** Build Sentinel color palette C; exact default C when accent is #ff2a1f, hue-tinted for other Nova themes. */
export function buildSentinelPalette(accentHex?: string): SentinelPalette {
  const hueRad = accentHex ? themeHueAngleRad(accentHex) : 0;
  return {
    deep: shiftColorByHue(SENTINEL_PALETTE_HEX.deep, hueRad),
    bright: shiftColorByHue(SENTINEL_PALETTE_HEX.bright, hueRad),
    crimson: shiftColorByHue(SENTINEL_PALETTE_HEX.crimson, hueRad),
    white: new THREE.Color(SENTINEL_PALETTE_HEX.white),
    amber: new THREE.Color(SENTINEL_PALETTE_HEX.amber),
    orange: shiftColorByHue(SENTINEL_PALETTE_HEX.orange, hueRad * 0.55),
    gold: new THREE.Color(SENTINEL_PALETTE_HEX.gold),
  };
}

export const PIVOT = new THREE.Vector3(0, -1.15, -0.1);
export const CORE_REST = new THREE.Vector3(0, -0.12, 0.84);
export const NODE_REST = new THREE.Vector3(0, -2.35, 0.62);
export const RADAR_REST = new THREE.Vector3(0, -0.02, 0.35);

export function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = Math.max(0, Math.min(1, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

/** CPU mirror of GLSL deform(vec3 p) for anchoring sprites, radar, and parallax. */
export function deformPoint(
  out: THREE.Vector3,
  p: THREE.Vector3,
  yaw: number,
  pitch: number,
  roll: number,
  timeSec: number,
): THREE.Vector3 {
  let x = p.x;
  let y = p.y;
  let z = p.z;

  // 4.6s breathing cycle expanding lower chest
  const breath = Math.sin((timeSec * Math.PI * 2) / 4.6);
  const chestW = (1 - smoothstep(-2.4, -1.45, y)) * smoothstep(-4.7, -2.7, y);
  x *= 1 + breath * 0.012 * chestW;
  y += breath * 0.016 * chestW;
  z += breath * 0.024 * chestW * (z > 0 ? 1 : 0.35);

  const hw = smoothstep(-1.4, -0.75, y);
  if (hw > 0.0001) {
    const ay = yaw * hw;
    const ap = pitch * hw;
    const ar = roll * hw;

    let rx = x - PIVOT.x;
    let ry = y - PIVOT.y;
    let rz = z - PIVOT.z;

    // Roll (Z)
    const cr = Math.cos(ar);
    const sr = Math.sin(ar);
    const rx1 = rx * cr - ry * sr;
    const ry1 = rx * sr + ry * cr;
    rx = rx1;
    ry = ry1;

    // Pitch (X)
    const cp = Math.cos(ap);
    const sp = Math.sin(ap);
    const ry2 = ry * cp - rz * sp;
    const rz2 = ry * sp + rz * cp;
    ry = ry2;
    rz = rz2;

    // Yaw (Y)
    const cy = Math.cos(ay);
    const sy = Math.sin(ay);
    const rx3 = rx * cy + rz * sy;
    const rz3 = -rx * sy + rz * cy;

    x = rx3 + PIVOT.x;
    y = ry + PIVOT.y;
    z = rz3 + PIVOT.z;
  }

  return out.set(x, y, z);
}

/** Critically damped 1D spring integrated with 240Hz sub-steps. */
export class CriticallyDampedSpring {
  public x = 0;
  public v = 0;
  public target = 0;
  public w = 3.0;

  public step(dt: number) {
    const h = 1 / 240;
    let rem = Math.min(0.05, Math.max(0, dt));
    while (rem > 1e-6) {
      const s = Math.min(h, rem);
      const a = -2 * this.w * this.v - this.w * this.w * (this.x - this.target);
      this.v += a * s;
      this.x += this.v * s;
      rem -= s;
    }
  }
}

export class HeadKinematics {
  public yaw = new CriticallyDampedSpring();
  public pitch = new CriticallyDampedSpring();
  public roll = new CriticallyDampedSpring();

  public step(dt: number) {
    this.yaw.step(dt);
    this.pitch.step(dt);
    this.roll.step(dt);
  }
}

/** Synthetic syllable cadence fallback when no live audio stream analyzer is active. */
export function syntheticCadence(t: number): {
  level: number;
  mid: number;
  bands: [number, number, number, number];
} {
  const s1 = Math.max(0, Math.sin(t * 7.4) * 0.55 + Math.sin(t * 11.7 + 0.9) * 0.45);
  const s2 = Math.max(0, Math.sin(t * 4.3 + 1.4) * 0.6 + 0.35);
  const phrase = 0.45 + 0.55 * Math.max(0, Math.sin(t * 1.35) + 0.35 * Math.sin(t * 0.58));
  const level = Math.min(1, Math.pow(s1 * s2, 0.85) * phrase);
  const b0 = Math.min(1, level * (0.85 + 0.25 * Math.sin(t * 5.2)));
  const b1 = Math.min(1, level * (0.8 + 0.3 * Math.sin(t * 9.1 + 1.1)));
  const b2 = Math.min(1, level * (0.7 + 0.35 * Math.sin(t * 14.3 + 2.2)));
  const b3 = Math.min(1, level * (0.6 + 0.4 * Math.sin(t * 19.6 + 0.5)));
  return { level, mid: (b1 + b2) * 0.5, bands: [b0, b1, b2, b3] };
}
