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
 * Edition 04 — Aether Matrix (Flagship Morphing AI Core)
 * 130,000+ GPU-accelerated particles driven by procedural 3D curl-style flow
 * morphing smoothly across Sphere -> Torus Knot -> Double-Spiral Galaxy
 * based on AI state, with iridescent aurora emerald/azure/violet color shifting.
 */
const TOTAL_PARTICLES = 130000;

const AETHER_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec4 aSeed;  // xyz unit sphere / param, w=random [0..1]
layout(location = 1) in vec2 aAttr;  // x=size, y=layer (0=nebula,1=auroraRibbon,2=stars)

uniform mat4 uProj;
uniform float uTime;
uniform float uMorph;
uniform float uRing;
uniform float uSpin;
uniform float uFlow;
uniform float uRipple;
uniform float uAmp;
uniform float uListen;
uniform float uEnergy;
uniform float uFlush;
uniform float uScatter;
uniform float uGlitch;
uniform float uPointScale;
uniform vec4 uBands;

out float vShift;
out float vGlow;
out float vLayer;
out float vRand;

vec3 rotY(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
}
vec3 rotX(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(p.x, c * p.y - s * p.z, s * p.y + c * p.z);
}

// Fast trig curl-like turbulence vector on GPU
vec3 curlFlow(vec3 p, float t) {
  return vec3(
    sin(p.y * 3.4 + t * 1.1) * cos(p.z * 2.9 - t * 0.8),
    sin(p.z * 3.2 + t * 0.9) * cos(p.x * 3.1 + t * 0.7),
    sin(p.x * 3.0 - t * 1.0) * cos(p.y * 3.5 + t * 0.6)
  );
}

void main() {
  float layer = aAttr.y;
  vLayer = layer;
  vRand = aSeed.w;
  float bandAvg = (uBands.x + uBands.y + uBands.z + uBands.w) * 0.25;
  float audio = max(uAmp, bandAvg);
  float t = uTime * (0.38 + uSpin * 0.45);
  vec3 p;

  if (layer < 0.5) {
    // Shape A: Harmonic sphere core
    vec3 sPos = aSeed.xyz;
    float sr = length(sPos);

    // Shape B: (2, 3) Torus Knot manifold for thinking / speaking depth
    float ku = aSeed.w * 6.2831853 + t * 0.45;
    float kr = 0.64 + 0.24 * cos(3.0 * ku);
    vec3 knot = vec3(
      kr * cos(2.0 * ku),
      0.34 * sin(3.0 * ku),
      kr * sin(2.0 * ku)
    ) + normalize(sPos + vec3(1e-4)) * (0.09 + 0.08 * aSeed.x);

    // Shape C: Double-spiral galaxy disk for tool execution
    float arm = step(0.5, fract(aSeed.w * 17.0));
    float gr = 0.14 + sqrt(aSeed.w) * 0.98;
    float ga = gr * 6.5 + arm * 3.14159265 + t * (1.25 / (gr + 0.35));
    vec3 gal = vec3(cos(ga) * gr, (aSeed.y) * 0.12 * (1.1 - gr), sin(ga) * gr);
    gal = rotX(gal, 0.48);

    // Smooth morph blend: Sphere -> Knot (uMorph) -> Galaxy (uRing)
    p = mix(sPos, knot, clamp(uMorph * 0.92, 0.0, 1.0));
    p = mix(p, gal, clamp(uRing, 0.0, 0.95));

    // GPU curl turbulence breathing
    p += curlFlow(p * 1.4, t) * (0.045 + uFlow * 0.12 + audio * 0.09);

    // Audio wave expansion
    float wave = sin(sr * 12.0 - uTime * 6.0) * 0.04 * (uListen * 0.8 + uAmp * 1.15 + uRipple * 0.6);
    p *= 1.0 + uAmp * 0.16 + uListen * 0.08 + uFlush * 0.12;
    p += normalize(p + vec3(1e-4)) * wave;

    p = rotY(p, t * 0.36);
    p = rotX(p, sin(t * 0.27) * 0.24);

    vShift = fract(0.5 + 0.5 * sin(p.y * 2.2 + p.x * 1.6 + uTime * 0.45) + aSeed.w * 0.25);
    vGlow = clamp(0.45 + abs(dot(p, vec3(0.4, 0.6, 0.4))) * 0.55 + uEnergy * 0.45 + audio * 0.65, 0.0, 1.45);
  } else if (layer < 1.5) {
    // 4 silky aurora spectrum rings orbiting at tilted axes
    float rIdx = floor(aSeed.w * 4.0);
    float ang = aSeed.x * 6.2831853 + t * (0.55 + rIdx * 0.18) * (mod(rIdx, 2.0) < 0.5 ? 1.0 : -1.0);
    float spec = rIdx < 1.0 ? uBands.x : (rIdx < 2.0 ? uBands.y : (rIdx < 3.0 ? uBands.z : uBands.w));
    float rr = 1.0 + rIdx * 0.09 + sin(ang * 8.0 + uTime * 2.8) * (0.03 + spec * 0.11);
    p = vec3(cos(ang) * rr, sin(ang * 2.0 + uTime * 1.1) * 0.06, sin(ang) * rr);
    p = rotX(p, 0.42 + rIdx * 0.55);
    p = rotY(p, t * 0.22 + rIdx * 0.9);
    vShift = fract(ang * 0.15915 + uTime * 0.15 + rIdx * 0.25);
    vGlow = 0.58 + spec * 0.85 + uRing * 0.35;
  } else {
    // Deep iridescent starfield halo
    p = rotY(aSeed.xyz * (1.15 + 0.08 * sin(uTime * 0.5 + aSeed.w * 12.0)), -t * 0.08);
    vShift = aSeed.w;
    vGlow = 0.25 + 0.35 * sin(uTime * 2.2 + aSeed.w * 35.0) + uFlush * 0.35;
  }

  if (uScatter > 0.01) {
    vec3 n = normalize(p + vec3(1e-4));
    p += n * (aSeed.w - 0.3) * 0.5 * uScatter;
    if (uGlitch > 0.2) {
      p.x += step(0.75, fract(p.y * 9.0 + uTime * 12.0)) * (aSeed.w - 0.5) * 0.45 * uGlitch;
    }
  }

  gl_Position = uProj * vec4(p, 1.0);
  float distScale = 2.95 / max(2.95 - p.z, 0.65);
  gl_PointSize = max(1.0, aAttr.x * uPointScale * distScale * (1.0 + audio * 0.3));
}
`;

const AETHER_FRAG = `#version 300 es
precision highp float;
in float vShift;
in float vGlow;
in float vLayer;
in float vRand;

uniform vec3 uColA;    // Hyper mint (#00f5d4)
uniform vec3 uColB;    // Electric azure (#00bbf9)
uniform vec3 uColC;    // Hyper violet (#9b5de5)
uniform float uBright;
uniform float uCore;
uniform float uGlitch;

out vec4 fragColor;

void main() {
  vec2 c = gl_PointCoord - 0.5;
  float d2 = dot(c, c);
  if (d2 > 0.25) discard;
  float falloff = exp(-d2 * 16.5);

  vec3 prismWhite = vec3(0.94, 1.0, 0.99);
  vec3 col = vShift < 0.5
    ? mix(uColA, uColB, vShift * 2.0)
    : mix(uColB, uColC, (vShift - 0.5) * 2.0);
  col = mix(col, prismWhite, smoothstep(0.85, 1.38, vGlow) * (0.55 + uCore * 0.28));

  if (uGlitch > 0.4 && fract(vRand * 43.0) > 0.8) {
    col = vec3(1.0, 0.3, 0.5);
  }

  float layerGain = vLayer < 0.5 ? 0.29 : (vLayer < 1.5 ? 0.4 : 0.22);
  float alpha = falloff * clamp(vGlow, 0.08, 1.45) * layerGain * uBright;
  fragColor = vec4(col * alpha, alpha);
}
`;

export class AetherMatrixOrb implements OrbEngine {
  private canvas: HTMLCanvasElement;
  private gl: WebGL2RenderingContext | null = null;
  private bloom: BloomPipeline | null = null;
  private prog: WebGLProgram | null = null;
  private vao: WebGLVertexArrayObject | null = null;
  private bufs: WebGLBuffer[] = [];
  private fallback: ClassicOrb | null = null;

  private locs: Record<string, WebGLUniformLocation | null> = {};
  private colA: [number, number, number] = hexToRgb('#00f5d4');
  private colB: [number, number, number] = hexToRgb('#00bbf9');
  private colC: [number, number, number] = hexToRgb('#9b5de5');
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
    this.colA = hexToRgb(hex);
    if (hex.toLowerCase() === '#00f5d4') {
      this.colB = hexToRgb('#00bbf9');
      this.colC = hexToRgb('#9b5de5');
    } else {
      this.colB = [
        Math.min(1, this.colA[0] * 0.55 + 0.12),
        Math.min(1, this.colA[1] * 0.72 + 0.2),
        Math.min(1, this.colA[2] * 0.85 + 0.25),
      ];
      this.colC = [
        Math.min(1, this.colA[2] * 0.75 + 0.25),
        Math.max(0.1, this.colA[1] * 0.45),
        Math.min(1, this.colA[0] * 0.5 + 0.55),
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
    const prog = compileProgram(gl, AETHER_VERT, AETHER_FRAG, 'AetherMatrix');
    const bloom = createBloomPipeline(gl, 'AetherMatrix');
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
      'uProj', 'uTime', 'uMorph', 'uRing', 'uSpin', 'uFlow', 'uRipple', 'uAmp',
      'uListen', 'uEnergy', 'uFlush', 'uScatter', 'uGlitch', 'uPointScale',
      'uBands', 'uColA', 'uColB', 'uColC', 'uBright', 'uCore',
    ]) {
      this.locs[name] = gl.getUniformLocation(prog, name);
    }
    this.buildGeometry(gl);
    this.startLoop();
  }

  private buildGeometry(gl: WebGL2RenderingContext) {
    const rnd = mulberry32(202604);
    const nebulaCount = 104000;
    const ribbonCount = 16000;
    const seeds = new Float32Array(TOTAL_PARTICLES * 4);
    const attrs = new Float32Array(TOTAL_PARTICLES * 2);

    for (let i = 0; i < TOTAL_PARTICLES; i++) {
      const o4 = i * 4;
      const o2 = i * 2;
      const s = rnd();
      if (i < nebulaCount) {
        const u = rnd() * 2 - 1;
        const th = rnd() * Math.PI * 2;
        const sq = Math.sqrt(1 - u * u);
        const r = Math.pow(rnd(), 0.45) * 0.92;
        seeds[o4] = sq * Math.cos(th) * r;
        seeds[o4 + 1] = u * r;
        seeds[o4 + 2] = sq * Math.sin(th) * r;
        seeds[o4 + 3] = s;
        attrs[o2] = 0.92 + rnd() * 1.35;
        attrs[o2 + 1] = 0;
      } else if (i < nebulaCount + ribbonCount) {
        seeds[o4] = rnd();
        seeds[o4 + 1] = rnd();
        seeds[o4 + 2] = 0;
        seeds[o4 + 3] = s;
        attrs[o2] = 1.2 + rnd() * 1.25;
        attrs[o2 + 1] = 1;
      } else {
        const u = rnd() * 2 - 1;
        const th = rnd() * Math.PI * 2;
        const sq = Math.sqrt(1 - u * u);
        const r = 1.0 + rnd() * 0.65;
        seeds[o4] = sq * Math.cos(th) * r;
        seeds[o4 + 1] = u * r;
        seeds[o4 + 2] = sq * Math.sin(th) * r;
        seeds[o4 + 3] = s;
        attrs[o2] = 0.95 + rnd() * 1.75;
        attrs[o2 + 1] = 2;
      }
    }

    this.vao = gl.createVertexArray();
    gl.bindVertexArray(this.vao);

    const b1 = gl.createBuffer()!;
    gl.bindBuffer(gl.ARRAY_BUFFER, b1);
    gl.bufferData(gl.ARRAY_BUFFER, seeds, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0);

    const b2 = gl.createBuffer()!;
    gl.bindBuffer(gl.ARRAY_BUFFER, b2);
    gl.bufferData(gl.ARRAY_BUFFER, attrs, gl.STATIC_DRAW);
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
    const [morph, ring, spin, flow, , , , , ripple, glitch, bright, core, , energy, flush, scatter] = this.cur;

    gl.bindFramebuffer(gl.FRAMEBUFFER, bloom.scene.fbo);
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);

    gl.useProgram(this.prog);
    gl.uniformMatrix4fv(this.locs.uProj, false, createProjMatrix(w / h, 2.95));
    gl.uniform1f(this.locs.uTime, t);
    gl.uniform1f(this.locs.uMorph, morph);
    gl.uniform1f(this.locs.uRing, ring);
    gl.uniform1f(this.locs.uSpin, spin);
    gl.uniform1f(this.locs.uFlow, flow);
    gl.uniform1f(this.locs.uRipple, ripple);
    gl.uniform1f(this.locs.uAmp, this.amp);
    gl.uniform1f(this.locs.uListen, this.listen);
    gl.uniform1f(this.locs.uEnergy, energy);
    gl.uniform1f(this.locs.uFlush, flush);
    gl.uniform1f(this.locs.uScatter, scatter);
    gl.uniform1f(this.locs.uGlitch, glitch);
    gl.uniform1f(this.locs.uPointScale, Math.max(0.75, w / 660));
    gl.uniform4f(this.locs.uBands, this.bands[0], this.bands[1], this.bands[2], this.bands[3]);
    gl.uniform3f(this.locs.uColA, this.colA[0], this.colA[1], this.colA[2]);
    gl.uniform3f(this.locs.uColB, this.colB[0], this.colB[1], this.colB[2]);
    gl.uniform3f(this.locs.uColC, this.colC[0], this.colC[1], this.colC[2]);
    gl.uniform1f(this.locs.uBright, bright * 0.9);
    gl.uniform1f(this.locs.uCore, core);

    gl.bindVertexArray(this.vao);
    gl.drawArrays(gl.POINTS, 0, TOTAL_PARTICLES);
    gl.bindVertexArray(null);

    bloom.composite({
      w,
      h,
      time: t,
      glitch,
      spread: 1.65,
      bloomHalfGain: 0.85,
      bloomQuarterGain: 1.2,
      chromatic: 0.0026 + glitch * 0.009,
      vignetteStart: 0.78,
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
