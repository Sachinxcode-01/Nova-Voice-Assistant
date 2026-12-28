import type { EffortLevel, OrbState, Phase } from '../types/ultron';

export type OrbParamTuple = readonly [
  morph: number,
  ring: number,
  spin: number,
  flow: number,
  fire: number,
  pulse: number,
  heat: number,
  ember: number,
  ripple: number,
  glitch: number,
  bright: number,
  core: number,
  effort: number,
  energy: number,
  flush: number,
  scatter: number,
];

export const ORB_PARAMS: Record<OrbState, OrbParamTuple> = {
  idle:    [0.00, 0.0, 0.35, 0.10, 0.10, 0.5, 0.00, 0.00, 0.0, 0, 0.85, 0.15, 0, 0.05, 0.00, 0.00],
  wake:    [0.04, 0.0, 0.70, 0.20, 0.35, 1.0, 0.15, 0.00, 0.3, 0, 1.15, 0.45, 0, 0.60, 1.00, 0.00],
  listen:  [0.08, 0.0, 0.45, 0.20, 0.20, 0.8, 0.05, 0.00, 1.0, 0, 1.00, 0.30, 0, 0.20, 0.00, 0.12],
  easy:    [0.40, 0.0, 0.60, 0.35, 0.25, 1.0, 0.12, 0.00, 0.0, 0, 1.00, 0.35, 1, 0.30, 0.00, 0.00],
  normal:  [0.70, 0.0, 1.00, 0.60, 0.50, 1.6, 0.35, 0.15, 0.0, 0, 1.10, 0.50, 2, 0.55, 0.00, 0.00],
  hard:    [1.00, 0.0, 2.00, 1.10, 0.97, 2.8, 0.95, 1.00, 0.0, 0, 1.30, 1.00, 3, 0.80, 0.00, 0.00],
  tool:    [0.35, 0.9, 1.20, 0.80, 0.45, 2.0, 0.35, 0.00, 0.0, 0, 1.10, 0.55, 0, 0.45, 0.00, 0.00],
  speak:   [0.62, 0.0, 0.80, 0.50, 0.60, 1.6, 0.30, 0.10, 0.0, 0, 1.15, 0.60, 0, 0.60, 0.00, 0.00],
  success: [0.04, 0.0, 0.60, 0.30, 0.30, 1.0, 0.20, 0.00, 0.0, 0, 1.30, 0.70, 0, 0.80, 0.60, 0.00],
  offline: [0.00, 0.0, 0.12, 0.03, 0.02, 0.2, 0.00, 0.00, 0.0, 0, 0.42, 0.06, 0, 0.00, 0.00, 0.08],
  error:   [0.20, 0.0, 0.20, 0.10, 0.05, 0.3, 0.00, 0.00, 0.0, 1, 0.70, 0.10, 0, 0.00, 0.00, 1.00],
};

export interface OrbResolveInput {
  now: number;
  phase: Phase;
  effort: EffortLevel;
  toolsActive: number;
  errorAt: number;
  wakeAt: number;
  successAt: number;
  offline?: boolean;
}

export function resolveOrbState(input: OrbResolveInput): OrbState {
  if (input.errorAt > 0 && input.now - input.errorAt < 2600) return 'error';
  if (input.wakeAt > 0 && input.now - input.wakeAt < 900) return 'wake';
  if (input.offline && input.phase === 'idle' && input.toolsActive === 0) return 'offline';
  if (input.phase === 'thinking') {
    return input.toolsActive > 0 ? 'tool' : input.effort;
  }
  if (input.phase === 'speaking') return 'speak';
  if (input.successAt > 0 && input.now - input.successAt < 1800) return 'success';
  if (input.phase === 'listening') return 'listen';
  return 'idle';
}

export const DEMO_TOUR: { state: OrbState; durationMs: number }[] = [
  { state: 'idle', durationMs: 2400 },
  { state: 'wake', durationMs: 1200 },
  { state: 'listen', durationMs: 2400 },
  { state: 'easy', durationMs: 2200 },
  { state: 'normal', durationMs: 2400 },
  { state: 'hard', durationMs: 2800 },
  { state: 'tool', durationMs: 2800 },
  { state: 'speak', durationMs: 2600 },
  { state: 'success', durationMs: 2000 },
  { state: 'error', durationMs: 2400 },
];
