import { hexToRgb } from '../lib/theme';
import type { VoiceToneState } from '../lib/voiceTone';
import type { OrbState } from '../types/ultron';
import { ClassicOrb } from './ClassicOrb';
import { ORB_PARAMS } from './orbParams';
import {
  compileProgram,
  createBloomPipeline,
  createProjMatrix,
  initWebgl2Hdr,
  mulberry32,
  syncCanvasSize,
  type BloomPipeline,
  type OrbEngine,
} from './sharedWebgl';

/**
 * Edition 03 — Heart Edition (Art & Emotional Companion)
 * 90,000+ GPU-accelerated particles crafting a living 3D parametric heart:
 *   - 0: Volumetric 3D sculptural heart shell with silky inner glow
 *   - 1: Artistic flowing ribbon arcs around the heart
 *   - 2: Floating warm firefly embers & blossom petals
 * Features a physiological lub-dub double heartbeat synced to state/audio
 * and real-time empathy tinting blended from the user's VoiceToneState!
 */
const TOTAL_PARTICLES = 90000;

const HEART_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec4 aPos;   // xyz base shape / params, w=seed
layout(location = 1) in vec2 aAttr;  // x=size, y=layer (0=heart,1=ribbon,2=petal)

uniform mat4 uProj;
uniform float uTime;
uniform float uBeat;       // physiological lub-dub pulse [0..1]
uniform float uSpin;
uniform float uEnergy;
uniform float uAmp;
uniform float uListen;
uniform float uFlush;
uniform float uScatter;
uniform float uGlitch;
uniform float uPointScale;
uniform vec4 uBands;

out float vLayer;
out float vWarmth;
out float vSeed;

vec3 rotY(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
}
vec3 rotX(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(p.x, c * p.y - s * p.z, s * p.y + c * p.z);
}

void main() {
  float layer = aAttr.y;
  vLayer = layer;
  vSeed = aPos.w;
  float bandAvg = (uBands.x + uBands.y + uBands.z + uBands.w) * 0.25;
  float audio = max(uAmp, bandAvg);
  vec3 p;

  if (layer < 0.5) {
    // Living 3D heart sculpture with organic breathing + lub-dub expansion
    p = aPos.xyz;
    float pulse = 1.0 + uBeat * (0.085 + audio * 0.085 + uEnergy * 0.03) + uListen * 0.04;
    float wave = sin(p.y * 5.0 - uTime * 3.2) * 0.022 * (0.35 + audio * 1.4 + uListen * 0.6);
    p = p * pulse + normalize(p + vec3(1e-4)) * wave;
    // Gentle artistic sway instead of cold mechanical spin
    p = rotY(p, sin(uTime * 0.42) * 0.36 + uTime * 0.14 * (0.4 + uSpin * 0.3));
    p = rotX(p, sin(uTime * 0.28) * 0.12 - 0.06);
    float depth = length(aPos.xyz);
    vWarmth = clamp(0.26 + (1.0 - depth) * 0.68 + uBeat * 0.48 + audio * 0.42 + uFlush * 0.35, 0.0, 1.42);
  } else if (layer < 1.5) {
    // Sweeping calligraphic art ribbons embracing the heart
    float ribIdx = floor(aPos.w * 3.0);
    float u = aPos.x * 6.2831853 + uTime * (0.48 + ribIdx * 0.16) * (ribIdx == 1.0 ? -1.0 : 1.0);
    float rr = 0.88 + ribIdx * 0.14 + sin(u * 3.0 + uTime * 1.3) * 0.07 + uBeat * 0.06;
    p = vec3(
      cos(u) * rr,
      sin(u * 2.0 + ribIdx * 1.2) * (0.28 + ribIdx * 0.06),
      sin(u) * rr
    );
    p = rotX(p, 0.55 + ribIdx * 0.72);
    p = rotY(p, uTime * 0.12 + ribIdx * 0.8);
    vWarmth = clamp(0.65 + 0.35 * sin(u * 2.0) + uBeat * 0.4 + audio * 0.35, 0.0, 1.35);
  } else {
    // Rising glowing petals & warm embers
    float cyc = fract(aPos.y + uTime * (0.045 + aPos.w * 0.035));
    float ang = aPos.x * 6.2831853 + sin(uTime * 0.7 + aPos.w * 15.0) * 0.45;
    float spread = 0.52 + cyc * 0.78 + sin(cyc * 5.0 + aPos.w * 8.0) * 0.1;
    p = vec3(cos(ang) * spread, (cyc - 0.5) * 1.95, sin(ang) * spread * 0.78);
    p = rotY(p, uTime * 0.1);
    float fade = sin(cyc * 3.14159265);
    vWarmth = fade * (0.55 + uBeat * 0.45 + uFlush * 0.5);
  }

  if (uScatter > 0.01) {
    vec3 n = normalize(p + vec3(1e-4));
    p += n * (aPos.w - 0.35) * 0.38 * uScatter;
    if (uGlitch > 0.25) {
      p.x += sin(uTime * 40.0 + p.y * 12.0) * 0.04 * uGlitch;
    }
  }

  gl_Position = uProj * vec4(p, 1.0);
  float distScale = 2.95 / max(2.95 - p.z, 0.65);
  gl_PointSize = max(1.0, aAttr.x * uPointScale * distScale * (1.0 + uBeat * 0.18 + audio * 0.24));
}
`;

const HEART_FRAG = `#version 300 es
precision highp float;
in float vLayer;
in float vWarmth;
in float vSeed;

uniform vec3 uPrimary;    // Heart rose (#ff4d8d)
uniform vec3 uBlush;      // Warm blossom pearl (#ff8fa3)
uniform vec3 uGold;       // Golden highlight (#ffd166)
uniform vec3 uToneCol;    // Live voice tone empathy color
uniform float uToneMix;   // Blend amount when user speaks
uniform float uBright;

out vec4 fragColor;

void main() {
  vec2 c = gl_PointCoord - 0.5;
  float d2 = dot(c, c);
  if (d2 > 0.25) discard;
  float falloff = exp(-d2 * 14.5);

  vec3 pearl = vec3(1.0, 0.95, 0.96);
  vec3 base = mix(uPrimary, uBlush, smoothstep(0.15, 0.85, vSeed));
  base = mix(base, uToneCol, uToneMix * 0.55);
  vec3 col = mix(base, uGold, smoothstep(0.65, 1.15, vWarmth) * 0.65);
  col = mix(col, pearl, smoothstep(1.02, 1.4, vWarmth) * 0.72);

  if (vLayer > 0.5 && vLayer < 1.5) {
    col = mix(uBlush, uGold, 0.42 + 0.35 * sin(vSeed * 15.0));
  } else if (vLayer > 1.5) {
    col = mix(uGold, pearl, 0.45);
  }

  float layerGain = vLayer < 0.5 ? 0.35 : (vLayer < 1.5 ? 0.34 : 0.32);
  float alpha = falloff * clamp(vWarmth, 0.06, 1.4) * layerGain * uBright;
  fragColor = vec4(col * alpha, alpha);
}
`;

/** Physiological lub-dub heartbeat waveform returning [0..1]. */
function heartbeatPulse(phase: number): number {
  const p = phase % 1;
  const lub = Math.exp(-Math.pow((p - 0.14) / 0.055, 2));
  const dub = 0.68 * Math.exp(-Math.pow((p - 0.32) / 0.048, 2));
  const breath = 0.12 * (0.5 + 0.5 * Math.sin(p * Math.PI * 2));
  return Math.min(1, lub + dub + breath);
}

export class HeartEditionOrb implements OrbEngine {
  private canvas: HTMLCanvasElement;
  private gl: WebGL2RenderingContext | null = null;
  private bloom: BloomPipeline | null = null;
  private prog: WebGLProgram | null = null;
  private vao: WebGLVertexArrayObject | null = null;
  private bufs: WebGLBuffer[] = [];
  private fallback: ClassicOrb | null = null;

  private locs: Record<string, WebGLUniformLocation | null> = {};
  private primaryRgb: [number, number, number] = hexToRgb('#ff4d8d');
  private blushRgb: [number, number, number] = hexToRgb('#ff8fa3');
  private goldRgb: [number, number, number] = hexToRgb('#ffd166');
  private toneRgb: [number, number, number] = hexToRgb('#ff8fa3');
  private targetToneRgb: [number, number, number] = hexToRgb('#ff8fa3');
  private toneMix = 0;
  private targetToneMix = 0;

  private targetState: OrbState = 'idle';
  private cur = [...ORB_PARAMS.idle];
  private amp = 0;
  private listen = 0;
  private bands: [number, number, number, number] = [0, 0, 0, 0];
  private beatPhase = 0;
  private rafId = 0;
  private disposed = false;
  private lastT = performance.now();

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    this.init();
  }

  public setState(state: OrbState) {
    this.targetState = state;
  }

  public setAudio(amp: number, listen: number) {
    this.amp = Math.max(0, Math.min(1, amp));
    this.listen = Math.max(0, Math.min(1, listen));
  }

  public setAudioBands(bands: [number, number, number, number]) {
    this.bands = bands;
  }

  public setTone(tone: VoiceToneState) {
    if (tone.speaking && tone.confidence > 0.25) {
      this.targetToneRgb = hexToRgb(tone.color);
      this.targetToneMix = Math.min(0.85, tone.confidence);
    } else {
      this.targetToneMix = 0;
    }
  }

  public setAccentHex(hex: string) {
    this.primaryRgb = hexToRgb(hex);
    if (hex.toLowerCase() === '#ff4d8d') {
      this.blushRgb = hexToRgb('#ff8fa3');
      this.goldRgb = hexToRgb('#ffd166');
    } else {
      this.blushRgb = [
        Math.min(1, this.primaryRgb[0] * 0.65 + 0.35),
        Math.min(1, this.primaryRgb[1] * 0.65 + 0.3),
        Math.min(1, this.primaryRgb[2] * 0.65 + 0.32),
      ];
      this.goldRgb = hexToRgb('#ffd166');
    }
    if (this.fallback) this.fallback.setAccentHex(hex);
  }

  private init() {
    const gl = initWebgl2Hdr(this.canvas);
    if (!gl) {
      this.fallback = new ClassicOrb(this.canvas);
      this.startLoop();
      return;
    }
    const prog = compileProgram(gl, HEART_VERT, HEART_FRAG, 'HeartEdition');
    const bloom = createBloomPipeline(gl, 'HeartEdition');
    if (!prog || !bloom) {
      if (prog) gl.deleteProgram(prog);
      bloom?.dispose();
      this.fallback = new ClassicOrb(this.canvas);
      this.startLoop();
      return;
    }
    this.gl = gl;
    this.prog = prog;
    this.bloom = bloom;

    for (const name of [
      'uProj', 'uTime', 'uBeat', 'uSpin', 'uEnergy', 'uAmp', 'uListen', 'uFlush',
      'uScatter', 'uGlitch', 'uPointScale', 'uBands',
      'uPrimary', 'uBlush', 'uGold', 'uToneCol', 'uToneMix', 'uBright',
    ]) {
      this.locs[name] = gl.getUniformLocation(prog, name);
    }
    this.buildGeometry(gl);
    this.startLoop();
  }

  private buildGeometry(gl: WebGL2RenderingContext) {
    const rnd = mulberry32(202603);
    const heartCount = 68000;
    const ribbonCount = 14000;
    const pos = new Float32Array(TOTAL_PARTICLES * 4);
    const attr = new Float32Array(TOTAL_PARTICLES * 2);

    for (let i = 0; i < TOTAL_PARTICLES; i++) {
      const o4 = i * 4;
      const o2 = i * 2;
      const s = rnd();
      if (i < heartCount) {
        // Sculpted 3D pillow heart: preserve iconic 2D heart silhouette and inflate smoothly in Z
        const t = rnd() * Math.PI * 2;
        const hx = 16 * Math.pow(Math.sin(t), 3);
        const hy =
          13 * Math.cos(t) -
          5 * Math.cos(2 * t) -
          2 * Math.cos(3 * t) -
          Math.cos(4 * t);
        // Bias heavily near the contour shell (0.78..1.0) so lobes & center cleft stay razor sharp
        const rim = rnd() < 0.62 ? 0.88 + rnd() * 0.12 : Math.pow(rnd(), 0.42) * 0.92;
        const signZ = rnd() < 0.5 ? 1 : -1;
        // Dome thickness goes to 0 at rim=1 and puffs softly toward center of each lobe
        const pillow = Math.sqrt(Math.max(0, 1 - rim * rim * 0.94));
        const depth = signZ * (pillow * 7.2 + (rnd() - 0.5) * 0.45);
        const scale = 0.044;
        pos[o4] = hx * rim * scale;
        pos[o4 + 1] = (hy * rim + 2.2) * scale;
        pos[o4 + 2] = depth * scale;
        pos[o4 + 3] = s;
        attr[o2] = rim > 0.86 ? 1.2 + rnd() * 1.35 : 0.95 + rnd() * 1.05;
        attr[o2 + 1] = 0;
      } else if (i < heartCount + ribbonCount) {
        pos[o4] = rnd();
        pos[o4 + 1] = rnd();
        pos[o4 + 2] = 0;
        pos[o4 + 3] = s;
        attr[o2] = 1.25 + rnd() * 1.3;
        attr[o2 + 1] = 1;
      } else {
        pos[o4] = rnd();
        pos[o4 + 1] = rnd();
        pos[o4 + 2] = 0;
        pos[o4 + 3] = s;
        attr[o2] = 1.2 + rnd() * 2.1;
        attr[o2 + 1] = 2;
      }
    }

    this.vao = gl.createVertexArray();
    gl.bindVertexArray(this.vao);

    const b1 = gl.createBuffer()!;
    gl.bindBuffer(gl.ARRAY_BUFFER, b1);
    gl.bufferData(gl.ARRAY_BUFFER, pos, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0);

    const b2 = gl.createBuffer()!;
    gl.bindBuffer(gl.ARRAY_BUFFER, b2);
    gl.bufferData(gl.ARRAY_BUFFER, attr, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 0, 0);

    this.bufs = [b1, b2];
    gl.bindVertexArray(null);
  }

  private startLoop() {
    const tick = (now: number) => {
      if (this.disposed) return;
      const dt = Math.min(0.05, Math.max(0.001, (now - this.lastT) / 1000));
      this.lastT = now;

      const alpha = 1 - Math.exp(-dt / 0.36);
      const tgt = ORB_PARAMS[this.targetState];
      for (let i = 0; i < 16; i++) this.cur[i] += (tgt[i] - this.cur[i]) * alpha;

      // Calm 64 BPM idle, gently faster (~92 BPM) when speaking/thinking
      const bpm =
        this.targetState === 'hard' ? 104
          : this.targetState === 'speak' ? 88 + this.amp * 18
            : this.targetState === 'listen' ? 74
              : 64;
      this.beatPhase += dt * (bpm / 60);

      // Smoothly blend live emotional voice tone
      const toneEase = 1 - Math.exp(-dt / 0.45);
      this.toneMix += (this.targetToneMix - this.toneMix) * toneEase;
      for (let i = 0; i < 3; i++) {
        this.toneRgb[i] += (this.targetToneRgb[i] - this.toneRgb[i]) * toneEase;
      }

      if (this.fallback) {
        this.fallback.renderFrame(now, dt, this.cur, this.amp, this.listen, this.targetState);
      } else {
        this.renderGl(now);
      }
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  private renderGl(now: number) {
    const gl = this.gl;
    const bloom = this.bloom;
    if (!gl || !bloom || !this.prog) return;
    const { w, h } = syncCanvasSize(this.canvas);
    if (!bloom.resize(w, h) || !bloom.scene) return;

    const t = now * 0.001;
    const beat = heartbeatPulse(this.beatPhase);
    const [, , spin, , , , , , , glitch, bright, , , energy, flush, scatter] = this.cur;

    gl.bindFramebuffer(gl.FRAMEBUFFER, bloom.scene.fbo);
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);

    gl.useProgram(this.prog);
    gl.uniformMatrix4fv(this.locs.uProj, false, createProjMatrix(w / h, 2.95));
    gl.uniform1f(this.locs.uTime, t);
    gl.uniform1f(this.locs.uBeat, beat);
    gl.uniform1f(this.locs.uSpin, spin);
    gl.uniform1f(this.locs.uEnergy, energy);
    gl.uniform1f(this.locs.uAmp, this.amp);
    gl.uniform1f(this.locs.uListen, this.listen);
    gl.uniform1f(this.locs.uFlush, flush);
    gl.uniform1f(this.locs.uScatter, scatter);
    gl.uniform1f(this.locs.uGlitch, glitch);
    gl.uniform1f(this.locs.uPointScale, Math.max(0.75, w / 650));
    gl.uniform4f(this.locs.uBands, this.bands[0], this.bands[1], this.bands[2], this.bands[3]);
    gl.uniform3f(this.locs.uPrimary, this.primaryRgb[0], this.primaryRgb[1], this.primaryRgb[2]);
    gl.uniform3f(this.locs.uBlush, this.blushRgb[0], this.blushRgb[1], this.blushRgb[2]);
    gl.uniform3f(this.locs.uGold, this.goldRgb[0], this.goldRgb[1], this.goldRgb[2]);
    gl.uniform3f(this.locs.uToneCol, this.toneRgb[0], this.toneRgb[1], this.toneRgb[2]);
    gl.uniform1f(this.locs.uToneMix, this.toneMix);
    gl.uniform1f(this.locs.uBright, bright * 0.94);

    gl.bindVertexArray(this.vao);
    gl.drawArrays(gl.POINTS, 0, TOTAL_PARTICLES);
    gl.bindVertexArray(null);

    bloom.composite({
      w,
      h,
      time: t,
      glitch,
      spread: 1.9,
      bloomHalfGain: 0.92,
      bloomQuarterGain: 1.32,
      chromatic: 0.0014,
      vignetteStart: 0.76,
      exposure: 1.06,
    });
  }

  public dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.rafId);
    if (this.fallback) {
      this.fallback.dispose();
      return;
    }
    const gl = this.gl;
    if (gl) {
      this.bloom?.dispose();
      for (const b of this.bufs) gl.deleteBuffer(b);
      if (this.vao) gl.deleteVertexArray(this.vao);
      if (this.prog) gl.deleteProgram(this.prog);
    }
  }
}
