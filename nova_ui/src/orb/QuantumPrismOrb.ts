import { hexToRgb } from '../lib/theme';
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
 * Edition 01 — Quantum Prism
 * 65,000+ GPU-accelerated particles arranged across:
 *   - 0: Geodesic crystalline outer shell (precision facets & edges)
 *   - 1: Inner double-helix harmonic data streams
 *   - 2: Audio-reactive meridian frequency rings
 *   - 3: Precision diamond dust corona
 */
const TOTAL_PARTICLES = 65536;

const PRISM_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec4 aPos;   // xyz base position, w = random seed
layout(location = 1) in vec2 aAttr;  // x = size, y = layer (0=shell,1=helix,2=ring,3=dust)

uniform mat4 uProj;
uniform float uTime;
uniform float uSpin;
uniform float uMorph;
uniform float uRing;
uniform float uRipple;
uniform float uAmp;
uniform float uListen;
uniform float uEnergy;
uniform float uFlush;
uniform float uScatter;
uniform float uGlitch;
uniform float uPointScale;
uniform vec4 uBands;

out float vLayer;
out float vGlow;
out float vSeed;

vec3 rotY(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
}
vec3 rotX(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(p.x, c * p.y - s * p.z, s * p.y + c * p.z);
}
vec3 rotZ(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(c * p.x - s * p.y, s * p.x + c * p.y, p.z);
}

void main() {
  vLayer = aAttr.y;
  vSeed = aPos.w;
  vec3 p = aPos.xyz;
  float layer = aAttr.y;
  float t = uTime * (0.4 + uSpin * 0.45);
  float bandSum = (uBands.x + uBands.y + uBands.z + uBands.w) * 0.25;
  float audio = max(uAmp, bandSum);

  if (layer < 0.5) {
    // Geodesic faceted shell with crystalline breathing & state morph
    float facetPulse = 0.04 * sin(t * 2.2 + p.y * 5.0 + p.x * 4.0) * (0.4 + uMorph * 0.9);
    float bandIdx = fract(abs(atan(p.z, p.x)) * 0.6366);
    float bandBoost = mix(uBands.x, uBands.z, bandIdx) * 0.14;
    p *= 1.0 + facetPulse + bandBoost + audio * 0.12 + uListen * 0.06;
    p = rotY(p, t * 0.55);
    p = rotX(p, 0.28 + sin(t * 0.35) * 0.18);
    vGlow = 0.42 + uMorph * 0.35 + audio * 0.55 + bandBoost * 2.2;
  } else if (layer < 1.5) {
    // Counter-rotating double-helix core
    float strand = step(0.5, aPos.w);
    float u = aPos.x; // [-1, 1] height parameter
    float angle = u * 7.5 + t * (1.8 + uMorph * 1.4) + strand * 3.14159265;
    float rad = (0.34 + 0.12 * sin(u * 4.0 + t * 2.0)) * (1.0 - 0.35 * u * u) * (1.0 + audio * 0.22);
    p = vec3(cos(angle) * rad, u * 0.78, sin(angle) * rad);
    p = rotZ(p, 0.35 + sin(t * 0.25) * 0.15);
    p = rotY(p, -t * 0.35);
    vGlow = 0.65 + uEnergy * 0.55 + audio * 0.45;
  } else if (layer < 2.5) {
    // 3 precision gyroscopic spectrum rings
    float rIdx = floor(aPos.w * 3.0);
    float ang = aPos.x * 6.2831853 + t * (rIdx == 1.0 ? -0.9 : 0.75 + rIdx * 0.25);
    float spec = rIdx == 0.0 ? uBands.x : (rIdx == 1.0 ? uBands.y : uBands.w);
    float rr = 0.98 + rIdx * 0.14 + sin(ang * 12.0 + uTime * 3.0) * (0.015 + spec * 0.08 + uRipple * 0.03);
    p = vec3(cos(ang) * rr, sin(ang) * rr, (aPos.y - 0.5) * 0.025);
    if (rIdx == 0.0) p = rotX(p, 1.15 + uRing * 0.35);
    else if (rIdx == 1.0) p = rotY(rotX(p, -0.82), t * 0.4);
    else p = rotX(rotY(p, 1.25), 0.38 + sin(t * 0.3) * 0.2);
    vGlow = 0.55 + uRing * 0.5 + spec * 0.75;
  } else {
    // Crisp ambient diamond dust
    float drift = sin(uTime * 0.6 + aPos.w * 18.0) * 0.06;
    p = rotY(p * (1.0 + drift + uFlush * 0.14), t * 0.12);
    vGlow = 0.25 + 0.3 * sin(uTime * 2.5 + aPos.w * 40.0) + uFlush * 0.4;
  }

  if (uScatter > 0.01) {
    vec3 n = normalize(p + vec3(1e-4));
    p += n * (aPos.w - 0.35) * 0.45 * uScatter;
    if (uGlitch > 0.2) {
      p.x += step(0.72, fract(p.y * 8.0 + uTime * 11.0)) * (aPos.w - 0.5) * 0.42 * uGlitch;
    }
  }

  gl_Position = uProj * vec4(p, 1.0);
  float distScale = 2.95 / max(2.95 - p.z, 0.7);
  gl_PointSize = max(1.0, aAttr.x * uPointScale * distScale * (1.0 + audio * 0.35));
}
`;

const PRISM_FRAG = `#version 300 es
precision highp float;
in float vLayer;
in float vGlow;
in float vSeed;

uniform vec3 uPrimary;    // Quantum cyan / active theme
uniform vec3 uSecondary;  // Electric indigo harmony
uniform float uBright;
uniform float uCore;
uniform float uGlitch;

out vec4 fragColor;

void main() {
  vec2 c = gl_PointCoord - 0.5;
  float d2 = dot(c, c);
  if (d2 > 0.25) discard;
  float falloff = exp(-d2 * 17.0);
  vec3 whiteIce = vec3(0.88, 0.96, 1.0);

  vec3 col = mix(uSecondary, uPrimary, smoothstep(0.05, 0.85, vSeed));
  if (vLayer > 0.5 && vLayer < 1.5) {
    col = mix(uPrimary, whiteIce, 0.45 + 0.35 * sin(vSeed * 12.0));
  } else if (vLayer > 1.5 && vLayer < 2.5) {
    col = mix(uPrimary, whiteIce, 0.5);
  } else if (vLayer < 0.5) {
    col = mix(col, whiteIce, clamp((vGlow - 0.55) * 0.85 + uCore * 0.35, 0.0, 0.82));
  }

  if (uGlitch > 0.4 && fract(vSeed * 41.0) > 0.8) {
    col = vec3(1.0, 0.32, 0.42);
  }

  float alpha = falloff * clamp(vGlow, 0.08, 1.4) * (vLayer > 2.5 ? 0.28 : 0.42) * uBright;
  fragColor = vec4(col * alpha, alpha);
}
`;

export class QuantumPrismOrb implements OrbEngine {
  private canvas: HTMLCanvasElement;
  private gl: WebGL2RenderingContext | null = null;
  private bloom: BloomPipeline | null = null;
  private prog: WebGLProgram | null = null;
  private vao: WebGLVertexArrayObject | null = null;
  private bufs: WebGLBuffer[] = [];
  private fallback: ClassicOrb | null = null;

  private locs: Record<string, WebGLUniformLocation | null> = {};
  private primaryRgb: [number, number, number] = hexToRgb('#38bdf8');
  private secondaryRgb: [number, number, number] = hexToRgb('#6366f1');
  private targetState: OrbState = 'idle';
  private cur = [...ORB_PARAMS.idle];
  private amp = 0;
  private listen = 0;
  private bands: [number, number, number, number] = [0, 0, 0, 0];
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

  public setAccentHex(hex: string) {
    this.primaryRgb = hexToRgb(hex);
    // Keep crisp indigo companion when using default sapphire, else harmonize slightly deeper/cooler
    if (hex.toLowerCase() === '#38bdf8') {
      this.secondaryRgb = hexToRgb('#6366f1');
    } else {
      this.secondaryRgb = [
        Math.min(1, this.primaryRgb[0] * 0.45 + 0.16),
        Math.min(1, this.primaryRgb[1] * 0.35 + 0.18),
        Math.min(1, this.primaryRgb[2] * 0.85 + 0.25),
      ];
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
    const prog = compileProgram(gl, PRISM_VERT, PRISM_FRAG, 'QuantumPrism');
    const bloom = createBloomPipeline(gl, 'QuantumPrism');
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
      'uProj', 'uTime', 'uSpin', 'uMorph', 'uRing', 'uRipple', 'uAmp', 'uListen',
      'uEnergy', 'uFlush', 'uScatter', 'uGlitch', 'uPointScale', 'uBands',
      'uPrimary', 'uSecondary', 'uBright', 'uCore',
    ]) {
      this.locs[name] = gl.getUniformLocation(prog, name);
    }

    this.buildGeometry(gl);
    this.startLoop();
  }

  private buildGeometry(gl: WebGL2RenderingContext) {
    const rnd = mulberry32(202601);
    const shellCount = 43000;
    const helixCount = 10000;
    const ringCount = 7536;
    const pos = new Float32Array(TOTAL_PARTICLES * 4);
    const attr = new Float32Array(TOTAL_PARTICLES * 2);

    // Subtle icosahedron-like faceted snapping directions for geodesic lattice look
    const phi = (1 + Math.sqrt(5)) / 2;
    const icoDirs = [
      [-1, phi, 0], [1, phi, 0], [-1, -phi, 0], [1, -phi, 0],
      [0, -1, phi], [0, 1, phi], [0, -1, -phi], [0, 1, -phi],
      [phi, 0, -1], [phi, 0, 1], [-phi, 0, -1], [-phi, 0, 1],
    ].map(([x, y, z]) => {
      const l = Math.hypot(x, y, z);
      return [x / l, y / l, z / l] as const;
    });

    for (let i = 0; i < TOTAL_PARTICLES; i++) {
      const o4 = i * 4;
      const o2 = i * 2;
      const s = rnd();
      if (i < shellCount) {
        // Quantized latitude/longitude geodesic bands + faceted radial modulation
        const bandMode = i % 3 === 0;
        let x: number, y: number, z: number;
        if (bandMode) {
          const latSteps = 22;
          const li = Math.floor(rnd() * latSteps);
          const lat = ((li + 0.5) / latSteps) * Math.PI - Math.PI / 2;
          const lon = rnd() * Math.PI * 2;
          x = Math.cos(lat) * Math.cos(lon);
          y = Math.sin(lat);
          z = Math.cos(lat) * Math.sin(lon);
        } else {
          const u = rnd() * 2 - 1;
          const th = rnd() * Math.PI * 2;
          const sq = Math.sqrt(1 - u * u);
          x = sq * Math.cos(th);
          y = u;
          z = sq * Math.sin(th);
        }
        let maxDot = 0;
        for (const d of icoDirs) {
          const dp = x * d[0] + y * d[1] + z * d[2];
          if (dp > maxDot) maxDot = dp;
        }
        const r = (bandMode ? 0.84 : 0.78) + (1 - maxDot) * 0.16 + (rnd() - 0.5) * 0.04;
        pos[o4] = x * r;
        pos[o4 + 1] = y * r;
        pos[o4 + 2] = z * r;
        pos[o4 + 3] = s;
        attr[o2] = bandMode ? 1.55 + rnd() * 1.15 : 1.05 + rnd() * 1.2;
        attr[o2 + 1] = 0;
      } else if (i < shellCount + helixCount) {
        pos[o4] = rnd() * 2 - 1; // height u
        pos[o4 + 1] = rnd();
        pos[o4 + 2] = 0;
        pos[o4 + 3] = s;
        attr[o2] = 1.4 + rnd() * 1.6;
        attr[o2 + 1] = 1;
      } else if (i < shellCount + helixCount + ringCount) {
        pos[o4] = rnd();
        pos[o4 + 1] = rnd();
        pos[o4 + 2] = 0;
        pos[o4 + 3] = s;
        attr[o2] = 1.4 + rnd() * 1.1;
        attr[o2 + 1] = 2;
      } else {
        const u = rnd() * 2 - 1;
        const th = rnd() * Math.PI * 2;
        const sq = Math.sqrt(1 - u * u);
        const r = 1.06 + rnd() * 0.62;
        pos[o4] = sq * Math.cos(th) * r;
        pos[o4 + 1] = u * r;
        pos[o4 + 2] = sq * Math.sin(th) * r;
        pos[o4 + 3] = s;
        attr[o2] = 1.0 + rnd() * 1.6;
        attr[o2 + 1] = 3;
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

      const alpha = 1 - Math.exp(-dt / 0.28);
      const tgt = ORB_PARAMS[this.targetState];
      for (let i = 0; i < 16; i++) this.cur[i] += (tgt[i] - this.cur[i]) * alpha;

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
    const [morph, ring, spin, , , , , , ripple, glitch, bright, core, , energy, flush, scatter] = this.cur;

    gl.bindFramebuffer(gl.FRAMEBUFFER, bloom.scene.fbo);
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);

    gl.useProgram(this.prog);
    gl.uniformMatrix4fv(this.locs.uProj, false, createProjMatrix(w / h, 2.95));
    gl.uniform1f(this.locs.uTime, t);
    gl.uniform1f(this.locs.uSpin, spin);
    gl.uniform1f(this.locs.uMorph, morph);
    gl.uniform1f(this.locs.uRing, ring);
    gl.uniform1f(this.locs.uRipple, ripple);
    gl.uniform1f(this.locs.uAmp, this.amp);
    gl.uniform1f(this.locs.uListen, this.listen);
    gl.uniform1f(this.locs.uEnergy, energy);
    gl.uniform1f(this.locs.uFlush, flush);
    gl.uniform1f(this.locs.uScatter, scatter);
    gl.uniform1f(this.locs.uGlitch, glitch);
    gl.uniform1f(this.locs.uPointScale, Math.max(0.8, w / 640));
    gl.uniform4f(this.locs.uBands, this.bands[0], this.bands[1], this.bands[2], this.bands[3]);
    gl.uniform3f(this.locs.uPrimary, this.primaryRgb[0], this.primaryRgb[1], this.primaryRgb[2]);
    gl.uniform3f(this.locs.uSecondary, this.secondaryRgb[0], this.secondaryRgb[1], this.secondaryRgb[2]);
    gl.uniform1f(this.locs.uBright, bright * 0.92);
    gl.uniform1f(this.locs.uCore, core);

    gl.bindVertexArray(this.vao);
    gl.drawArrays(gl.POINTS, 0, TOTAL_PARTICLES);
    gl.bindVertexArray(null);

    bloom.composite({
      w,
      h,
      time: t,
      glitch,
      spread: 1.5,
      bloomHalfGain: 0.72,
      bloomQuarterGain: 0.95,
      chromatic: 0.0028 + glitch * 0.009,
      vignetteStart: 0.8,
      exposure: 1.05,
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
