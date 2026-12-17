import { THEMES, type ThemeId } from '../types/ultron';

export function getThemeHex(id: ThemeId): string {
  return THEMES.find((t) => t.id === id)?.hex ?? '#ff2a1f';
}

export function hexToRgb(hex: string): [number, number, number] {
  const clean = hex.replace('#', '');
  const full = clean.length === 3
    ? clean.split('').map((c) => c + c).join('')
    : clean.padEnd(6, '0');
  const n = parseInt(full, 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

/** Compute YIQ hue rotation angle in radians relative to base Ultron red (#ff2a1f). */
export function themeHueAngleRad(hex: string): number {
  const [r, g, b] = hexToRgb(hex);
  const [br, bg, bb] = hexToRgb('#ff2a1f');

  const toIq = (rv: number, gv: number, bv: number): [number, number] => [
    0.596 * rv - 0.274 * gv - 0.322 * bv,
    0.211 * rv - 0.523 * gv + 0.312 * bv,
  ];

  const [bi, bq] = toIq(br, bg, bb);
  const [ti, tq] = toIq(r, g, b);
  return Math.atan2(tq, ti) - Math.atan2(bq, bi);
}
