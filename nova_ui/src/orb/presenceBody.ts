import type { PresenceState } from './sharedWebgl';

const SLOW_MOODS = new Set(['tired', 'stressed', 'exhausted', 'sad', 'lonely', 'heartbreak']);

export interface BodyLanguageSample {
  /** Breathing cadence multiplier (~0.65 when night_mode or tired/stressed). */
  breathRate: number;
  /** Particle turbulence / flow multiplier. */
  turbulence: number;
  /** Damped cursor gaze rotation in radians. */
  rotX: number;
  rotY: number;
  /** Damped cursor gaze position offset (±0.15 units). */
  posX: number;
  posY: number;
  /** Scale multiplier from 250ms speech-onset micro-nod (1.0 -> 1.07 -> 1.0). */
  nodScale: number;
  /** 0..1 gentle nudge pulse envelope. */
  nudgePulse: number;
}

/**
 * Shared non-verbal body language controller for Nova's Three.js and WebGL2 orbs.
 * - Damped pointer gaze/lean (`0.05` damping factor, `±0.15` position offset)
 * - Slowed breathing (~35%) and calmer turbulence during Night Mode or tired/stressed moods
 * - Quick 250ms speech-onset micro-nod (`1.0 -> 1.07 -> 1.0`) when entering listening
 */
export class PresenceBodyController {
  private targetX = 0;
  private targetY = 0;
  private curX = 0;
  private curY = 0;
  private nodStartMs = -1;
  private pulseStartMs = -1;
  private presence: PresenceState = {
    mood: 'neutral',
    intensity: 0,
    night_mode: false,
    nudge_pulse: false,
  };

  setPointer(normX: number, normY: number) {
    this.targetX = Math.max(-1, Math.min(1, normX));
    this.targetY = Math.max(-1, Math.min(1, normY));
  }

  resetPointer() {
    this.targetX = 0;
    this.targetY = 0;
  }

  setPresence(state: PresenceState, nowMs = performance.now()) {
    this.presence = state;
    if (state.nudge_pulse) {
      this.pulseStartMs = nowMs;
    }
  }

  triggerSpeechOnsetNod(nowMs = performance.now()) {
    this.nodStartMs = nowMs;
  }

  step(nowMs = performance.now()): BodyLanguageSample {
    // 0.05 damping factor toward normalized cursor coordinates
    const damp = 0.05;
    this.curX += (this.targetX - this.curX) * damp;
    this.curY += (this.targetY - this.curY) * damp;

    const moodLow = (this.presence.mood || '').toLowerCase();
    const slowed = this.presence.night_mode || SLOW_MOODS.has(moodLow);
    const breathRate = slowed ? 0.65 : 1.0;
    const turbulence = slowed ? 0.55 : 1.0;

    // Speech-onset micro-nod: 250ms bounce 1.0 -> 1.07 -> 1.0
    let nodScale = 1.0;
    if (this.nodStartMs >= 0) {
      const elapsed = nowMs - this.nodStartMs;
      if (elapsed >= 0 && elapsed < 250) {
        nodScale = 1.0 + 0.07 * Math.sin(Math.PI * (elapsed / 250));
      } else if (elapsed >= 250) {
        this.nodStartMs = -1;
      }
    }

    // Soft proactive nudge pulse (1400ms warm envelope)
    let nudgePulse = 0;
    if (this.pulseStartMs >= 0) {
      const elapsed = nowMs - this.pulseStartMs;
      if (elapsed >= 0 && elapsed < 1400) {
        nudgePulse = Math.sin(Math.PI * (elapsed / 1400));
      } else if (elapsed >= 1400) {
        this.pulseStartMs = -1;
      }
    }

    return {
      breathRate,
      turbulence,
      rotY: this.curX * 0.22,
      rotX: this.curY * 0.16,
      posX: this.curX * 0.15,
      posY: -this.curY * 0.15,
      nodScale,
      nudgePulse,
    };
  }
}
