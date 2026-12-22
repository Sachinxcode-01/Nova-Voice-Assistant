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
 * Edition 02 — Singularity Core
 * 95,000+ GPU-accelerated particles simulating a relativistic black hole AI core:
 *   - 0: Keplerian accretion disk with spiral density waves
 *   - 1: Gravitational lensing photon halo (warped upper/lower arch)
 *   - 2: Polar plasma jets (flare on speaking/thinking/tool)
 *   - 3: Orbital dust corona
 */
const TOTAL_PARTICLES = 95000;

const SINGULARITY_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec4 aData;  // x=radius/u, y=angle, z=thickness/sign, w=seed
layout(location = 1) in vec2 aAttr;  // x=size, y=layer

uniform mat4 uProj;
uniform float uTime;
uniform float uSpin;
uniform float uMorph;
uniform float uEnergy;
uniform float uAmp;
uniform float uListen;
uniform float uFlush;
uniform float uScatter;
uniform float uGlitch;
uniform float uPointScale;
uniform vec4 uBands;

out float vHeat;
out float vLayer;
out float vSeed;

vec3 rotX(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(p.x, c * p.y - s * p.z, s * p.y + c * p.z);
}
vec3 rotZ(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(c * p.x - s * p.y, s * p.x + c * p.y, p.z);
}

void main() {
  float layer = aAttr.y;
  vLayer = layer;
  vSeed = aData.w;
  float bandAvg = (uBands.x + uBands.y + uBands.z + uBands.w) * 0.25;
  float audio = max(uAmp, bandAvg);
  float t = uTime * (0.45 + uSpin * 0.65);
  vec3 p;

  if (layer < 0.5) {
    // Relativistic accretion disk: faster rotation near the event horizon
    float r = aData.x;
    float kepler = 1.65 / pow(max(r, 0.28), 1.35);
    float ang = aData.y + t * kepler;
    float spiral = sin(ang * 3.0 - r * 12.0 + t * 1.4) * 0.045;
    float flare = 1.0 + uBands.x * 0.14 + audio * 0.12 + uFlush * 0.12;
    float rr = (r + spiral) * flare;
    float thickness = aData.z * (0.04 + (r - 0.34) * 0.16) * (1.0 + audio * 0.55);
    p = vec3(cos(ang) * rr, thickness + sin(ang * 2.0 + t) * 0.025, sin(ang) * rr);
    p = rotX(p, 0.34 + sin(uTime * 0.22) * 0.06);
    p = rotZ(p, -0.18);
    // Doppler brightening on approaching side
    float doppler = clamp((-p.x * 0.45 + 0.55), 0.2, 1.25);
    vHeat = clamp((1.22 - r) * 1.15 * doppler + audio * 0.38, 0.0, 1.45);
  } else if (layer < 1.5) {
    // Gravitationally lensed photon sphere halo
    float ang = aData.y + t * 0.65 * aData.z;
    float rr = 0.42 + aData.x * 0.11 + audio * 0.06 + uListen * 0.04;
    float lift = sin(ang) * rr;
    p = vec3(cos(ang) * rr, lift * (0.95 + 0.12 * aData.z), (aData.w - 0.5) * 0.16);
    p = rotZ(p, -0.18);
    vHeat = clamp(0.85 + 0.35 * (1.0 - aData.x) + audio * 0.45 + uEnergy * 0.3, 0.0, 1.5);
  } else if (layer < 2.5) {
    // Bipolar relativistic jets
    float h = fract(aData.x + t * (0.38 + uMorph * 0.45 + audio * 0.5));
    float signY = aData.z;
    float cone = 0.025 + h * (0.14 + uEnergy * 0.08 + audio * 0.08);
    float ang = aData.y + h * 14.0 - t * 2.4;
    float reach = 0.35 + h * (0.72 + uMorph * 0.28 + audio * 0.42);
    p = vec3(cos(ang) * cone, signY * reach, sin(ang) * cone);
    p = rotX(p, 0.34);
    p = rotZ(p, -0.18);
    vHeat = clamp((1.0 - h) * (0.55 + uEnergy * 0.55 + audio * 0.65), 0.0, 1.4);
  } else {
    // Outer orbital stardust
    float r = aData.x;
    float ang = aData.y + t * 0.14;
    p = vec3(cos(ang) * r, aData.z * r, sin(ang) * r);
    vHeat = 0.25 + 0.35 * sin(uTime * 1.9 + aData.w * 30.0);
  }

  if (uScatter > 0.01) {
    vec3 n = normalize(p + vec3(1e-4));
    p += n * (aData.w - 0.3) * 0.48 * uScatter;
    if (uGlitch > 0.2) {
      p.x += step(0.74, fract(p.y * 10.0 + uTime * 14.0)) * (aData.w - 0.5) * 0.45 * uGlitch;
    }
  }

  gl_Position = uProj * vec4(p, 1.0);
  float distScale = 3.05 / max(3.05 - p.z, 0.65);
  gl_PointSize = max(1.0, aAttr.x * uPointScale * distScale * (1.0 + audio * 0.28));
}
`;

const SINGULARITY_FRAG = `#version 300 es
precision highp float;
in float vHeat;
in float vLayer;
in float vSeed;

uniform vec3 uPrimary;    // Molten gold
uniform vec3 uSecondary;  // Solar rose / amber edge
uniform float uBright;
uniform float uGlitch;

out vec4 fragColor;

void main() {
  vec2 c = gl_PointCoord - 0.5;
  float d2 = dot(c, c);
  if (d2 > 0.25) discard;
  float falloff = exp(-d2 * 16.0);

  vec3 whiteCore = vec3(1.0, 0.98, 0.91);
  vec3 col = mix(uSecondary, uPrimary, smoothstep(0.15, 0.72, vHeat));
  col = mix(col, whiteCore, smoothstep(0.78, 1.32, vHeat));

  if (vLayer > 1.5 && vLayer < 2.5) {
    col = mix(uPrimary, whiteCore, 0.55);
  } else if (vLayer > 2.5) {
    col = mix(uPrimary, whiteCore, 0.35) * 0.6;
  }

  if (uGlitch > 0.45 && fract(vSeed * 37.0) > 0.82) {
    col = vec3(1.0, 0.28, 0.22);
  }

  float layerGain = vLayer < 0.5 ? 0.36 : (vLayer < 1.5 ? 0.48 : (vLayer < 2.5 ? 0.32 : 0.22));
  float alpha = falloff * clamp(vHeat, 0.08, 1.4) * layerGain * uBright;
  fragColor = vec4(col * alpha, alpha);
}
`;

export class SingularityOrb implements OrbEngine {
  private canvas: HTMLCanvasElement;
  private gl: WebGL2RenderingContext | null = null;
  private bloom: BloomPipeline | null = null;
  private prog: WebGLProgram | null = null;
  private vao: WebGLVertexArrayObject | null = null;
  private bufs: WebGLBuffer[] = [];
  private fallback: ClassicOrb | null = null;

  private locs: Record<string, WebGLUniformLocation | null> = {};
  private primaryRgb: [number, number, number] = hexToRgb('#f59e0b');
  private secondaryRgb: [number, number, number] = hexToRgb('#fb7185');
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
    if (hex.toLowerCase() === '#f59e0b') {
      this.secondaryRgb = hexToRgb('#fb7185');
    } else {
      this.secondaryRgb = [
        Math.min(1, this.primaryRgb[0] * 0.9 + 0.1),
        Math.max(0.05, this.primaryRgb[1] * 0.45),
        Math.min(1, this.primaryRgb[2] * 0.6 + 0.15),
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
    const prog = compileProgram(gl, SINGULARITY_VERT, SINGULARITY_FRAG, 'Singularity');
    const bloom = createBloomPipeline(gl, 'Singularity');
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
      'uProj', 'uTime', 'uSpin', 'uMorph', 'uEnergy', 'uAmp', 'uListen', 'uFlush',
      'uScatter', 'uGlitch', 'uPointScale', 'uBands', 'uPrimary', 'uSecondary', 'uBright',
    ]) {
      this.locs[name] = gl.getUniformLocation(prog, name);
    }
    this.buildGeometry(gl);
    this.startLoop();
  }

  private buildGeometry(gl: WebGL2RenderingContext) {
    const rnd = mulberry32(202602);
    const diskCount = 62000;
    const haloCount = 15000;
    const jetCount = 11000;
    const data = new Float32Array(TOTAL_PARTICLES * 4);
    const attr = new Float32Array(TOTAL_PARTICLES * 2);

    for (let i = 0; i < TOTAL_PARTICLES; i++) {
      const o4 = i * 4;
      const o2 = i * 2;
      const s = rnd();
      if (i < diskCount) {
        const u = rnd();
        const r = 0.36 + Math.pow(u, 1.35) * 0.88;
        data[o4] = r;
        data[o4 + 1] = rnd() * Math.PI * 2;
        data[o4 + 2] = (rnd() - 0.5) * 2.0;
        data[o4 + 3] = s;
        attr[o2] = 0.95 + (1 - u) * 1.45 + rnd() * 0.65;
        attr[o2 + 1] = 0;
      } else if (i < diskCount + haloCount) {
        data[o4] = rnd();
        data[o4 + 1] = rnd() * Math.PI * 2;
        data[o4 + 2] = rnd() > 0.5 ? 1 : -1;
        data[o4 + 3] = s;
        attr[o2] = 1.15 + rnd() * 1.25;
        attr[o2 + 1] = 1;
      } else if (i < diskCount + haloCount + jetCount) {
        data[o4] = rnd();
        data[o4 + 1] = rnd() * Math.PI * 2;
        data[o4 + 2] = rnd() > 0.5 ? 1 : -1;
        data[o4 + 3] = s;
        attr[o2] = 1.1 + rnd() * 1.4;
        attr[o2 + 1] = 2;
      } else {
        data[o4] = 0.92 + rnd() * 0.68;
        data[o4 + 1] = rnd() * Math.PI * 2;
        data[o4 + 2] = (rnd() - 0.5) * 1.1;
        data[o4 + 3] = s;
        attr[o2] = 0.9 + rnd() * 1.4;
        attr[o2 + 1] = 3;
      }
    }

    this.vao = gl.createVertexArray();
    gl.bindVertexArray(this.vao);

    const b1 = gl.createBuffer()!;
    gl.bindBuffer(gl.ARRAY_BUFFER, b1);
    gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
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

      const alpha = 1 - Math.exp(-dt / 0.3);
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
    const [morph, , spin, , , , , , , glitch, bright, , , energy, flush, scatter] = this.cur;

    gl.bindFramebuffer(gl.FRAMEBUFFER, bloom.scene.fbo);
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);

    gl.useProgram(this.prog);
    gl.uniformMatrix4fv(this.locs.uProj, false, createProjMatrix(w / h, 3.05));
    gl.uniform1f(this.locs.uTime, t);
    gl.uniform1f(this.locs.uSpin, spin);
    gl.uniform1f(this.locs.uMorph, morph);
    gl.uniform1f(this.locs.uEnergy, energy);
    gl.uniform1f(this.locs.uAmp, this.amp);
    gl.uniform1f(this.locs.uListen, this.listen);
    gl.uniform1f(this.locs.uFlush, flush);
    gl.uniform1f(this.locs.uScatter, scatter);
    gl.uniform1f(this.locs.uGlitch, glitch);
    gl.uniform1f(this.locs.uPointScale, Math.max(0.75, w / 660));
    gl.uniform4f(this.locs.uBands, this.bands[0], this.bands[1], this.bands[2], this.bands[3]);
    gl.uniform3f(this.locs.uPrimary, this.primaryRgb[0], this.primaryRgb[1], this.primaryRgb[2]);
    gl.uniform3f(this.locs.uSecondary, this.secondaryRgb[0], this.secondaryRgb[1], this.secondaryRgb[2]);
    gl.uniform1f(this.locs.uBright, bright * 0.88);

    gl.bindVertexArray(this.vao);
    gl.drawArrays(gl.POINTS, 0, TOTAL_PARTICLES);
    gl.bindVertexArray(null);

    bloom.composite({
      w,
      h,
      time: t,
      glitch,
      spread: 1.75,
      bloomHalfGain: 0.88,
      bloomQuarterGain: 1.25,
      chromatic: 0.0022 + glitch * 0.008,
      vignetteStart: 0.78,
      exposure: 1.02,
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
