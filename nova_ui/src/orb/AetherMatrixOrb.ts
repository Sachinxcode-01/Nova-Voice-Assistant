import { hexToRgb } from '../lib/theme';
import type { GraphicsSettings, OrbState } from '../types/ultron';
import { ClassicOrb } from './ClassicOrb';
import { ORB_PARAMS } from './orbParams';
import {
  compileProgram,
  createBloomPipeline,
  createProjMatrix,
  initWebgl2Hdr,
  syncCanvasSize,
  type BloomPipeline,
  type OrbEngine,
} from './sharedWebgl';

/**
 * Edition 04 — Aether Matrix (Procedural GPU Shader Particle Core)
 *
 * Uses pure GPU `gl_VertexID` deterministic hashing — zero CPU/VRAM seed
 * buffers — enabling instant scaling from 60k (Eco) up to 1,048,576 (1M+ Ultra)
 * audio-reactive particles with adaptive resolution, power-saving FPS cap,
 * holographic orbital rings, volumetric glow, and reduced-motion support.
 */
const QUALITY_PARTICLES = {
  eco: 60_000,
  balanced: 150_000,
  high: 400_000,
  ultra: 1_048_576,
} as const;

const AETHER_VERT = `#version 300 es
precision highp float;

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
uniform float uCount;
uniform float uMotion;
uniform vec4 uBands;

out float vShift;
out float vGlow;
out float vLayer;
out float vRand;

uint hashU(uint x) {
  x ^= x >> 16;
  x *= 0x7feb352du;
  x ^= x >> 15;
  x *= 0x846ca68bu;
  x ^= x >> 16;
  return x;
}

float rand01(uint id, uint salt) {
  return float(hashU(id * 747796405u + salt * 2891336453u)) * (1.0 / 4294967296.0);
}

vec3 rotY(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(c * p.x + s * p.z, p.y, -s * p.x + c * p.z);
}
vec3 rotX(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(p.x, c * p.y - s * p.z, s * p.y + c * p.z);
}

vec3 curlFlow(vec3 p, float t) {
  return vec3(
    sin(p.y * 3.4 + t * 1.1) * cos(p.z * 2.9 - t * 0.8),
    sin(p.z * 3.2 + t * 0.9) * cos(p.x * 3.1 + t * 0.7),
    sin(p.x * 3.0 - t * 1.0) * cos(p.y * 3.5 + t * 0.6)
  );
}

void main() {
  uint id = uint(gl_VertexID);
  float frac = float(id) / max(1.0, uCount);
  float r0 = rand01(id, 1u);
  float r1 = rand01(id, 2u);
  float r2 = rand01(id, 3u);
  float r3 = rand01(id, 4u);

  // 78% nebula core, 13% holographic orbital rings, 9% deep starfield halo
  float layer = frac < 0.78 ? 0.0 : (frac < 0.91 ? 1.0 : 2.0);
  vLayer = layer;
  vRand = r3;

  float bandAvg = (uBands.x + uBands.y + uBands.z + uBands.w) * 0.25;
  float audio = max(uAmp, bandAvg);
  float t = uTime * (0.38 + uSpin * 0.45) * uMotion;
  float ptSize = 1.0;
  vec3 p;

  if (layer < 0.5) {
    float u = r0 * 2.0 - 1.0;
    float th = r1 * 6.2831853;
    float sq = sqrt(max(0.0, 1.0 - u * u));
    float rad = pow(max(0.001, r2), 0.46) * 0.92;
    vec3 sPos = vec3(sq * cos(th) * rad, u * rad, sq * sin(th) * rad);
    float sr = length(sPos);

    // (2,3) Torus Knot manifold for Thinking / Speaking
    float ku = r3 * 6.2831853 + t * 0.45;
    float kr = 0.64 + 0.24 * cos(3.0 * ku);
    vec3 knot = vec3(kr * cos(2.0 * ku), 0.34 * sin(3.0 * ku), kr * sin(2.0 * ku))
      + normalize(sPos + vec3(1e-4)) * (0.09 + 0.08 * sPos.x);

    // Double-spiral galaxy disk for Executing / Tool use
    float arm = step(0.5, fract(r3 * 17.0));
    float gr = 0.14 + sqrt(r3) * 0.98;
    float ga = gr * 6.5 + arm * 3.14159265 + t * (1.25 / (gr + 0.35));
    vec3 gal = rotX(vec3(cos(ga) * gr, sPos.y * 0.12 * (1.1 - gr), sin(ga) * gr), 0.48);

    p = mix(sPos, knot, clamp(uMorph * 0.92, 0.0, 1.0));
    p = mix(p, gal, clamp(uRing, 0.0, 0.95));

    p += curlFlow(p * 1.4, t) * (0.045 + uFlow * 0.12 + audio * 0.09) * uMotion;

    float wave = sin(sr * 12.0 - uTime * 6.0 * uMotion) * 0.04 * (uListen * 0.8 + uAmp * 1.15 + uRipple * 0.6);
    p *= 1.0 + uAmp * 0.16 + uListen * 0.08 + uFlush * 0.14;
    p += normalize(p + vec3(1e-4)) * wave;

    p = rotY(p, t * 0.36);
    p = rotX(p, sin(t * 0.27) * 0.24);

    vShift = fract(0.5 + 0.5 * sin(p.y * 2.2 + p.x * 1.6 + uTime * 0.45 * uMotion) + r3 * 0.25);
    vGlow = clamp(0.42 + abs(dot(p, vec3(0.4, 0.6, 0.4))) * 0.55 + uEnergy * 0.45 + audio * 0.65, 0.0, 1.45);
    ptSize = 0.82 + r2 * 1.15;
  } else if (layer < 1.5) {
    // 4 holographic audio-reactive orbital rings
    float rIdx = floor(r3 * 4.0);
    float ang = r0 * 6.2831853 + t * (0.55 + rIdx * 0.18) * (mod(rIdx, 2.0) < 0.5 ? 1.0 : -1.0);
    float spec = rIdx < 1.0 ? uBands.x : (rIdx < 2.0 ? uBands.y : (rIdx < 3.0 ? uBands.z : uBands.w));
    float rr = 1.02 + rIdx * 0.1 + sin(ang * 8.0 + uTime * 2.8 * uMotion) * (0.025 + spec * 0.11);
    p = vec3(cos(ang) * rr, sin(ang * 2.0 + uTime * 1.1 * uMotion) * 0.055, sin(ang) * rr);
    p = rotX(p, 0.42 + rIdx * 0.55);
    p = rotY(p, t * 0.22 + rIdx * 0.9);
    vShift = fract(ang * 0.15915 + uTime * 0.15 * uMotion + rIdx * 0.25);
    vGlow = 0.56 + spec * 0.9 + uRing * 0.35;
    ptSize = 1.05 + r1 * 1.05;
  } else {
    float u = r0 * 2.0 - 1.0;
    float th = r1 * 6.2831853;
    float sq = sqrt(max(0.0, 1.0 - u * u));
    float rad = 1.05 + r2 * 0.68;
    p = vec3(sq * cos(th) * rad, u * rad, sq * sin(th) * rad);
    p = rotY(p * (1.0 + 0.07 * sin(uTime * 0.5 * uMotion + r3 * 12.0)), -t * 0.08);
    vShift = r3;
    vGlow = 0.24 + 0.32 * sin(uTime * 2.1 * uMotion + r3 * 35.0) + uFlush * 0.35;
    ptSize = 0.9 + r2 * 1.45;
  }

  if (uScatter > 0.01) {
    vec3 n = normalize(p + vec3(1e-4));
    p += n * (r3 - 0.3) * 0.48 * uScatter;
    if (uGlitch > 0.2) {
      p.x += step(0.75, fract(p.y * 9.0 + uTime * 12.0)) * (r3 - 0.5) * 0.42 * uGlitch;
    }
  }

  gl_Position = uProj * vec4(p, 1.0);
  float distScale = 2.95 / max(2.95 - p.z, 0.65);
  // Attenuate point size subtly at higher densities to maintain crisp HDR structure.
  float densitySize = clamp(sqrt(150000.0 / max(60000.0, uCount)), 0.55, 1.15);
  gl_PointSize = max(1.0, ptSize * densitySize * uPointScale * distScale * (1.0 + audio * 0.26));
}
`;

const AETHER_FRAG = `#version 300 es
precision highp float;
in float vShift;
in float vGlow;
in float vLayer;
in float vRand;

uniform vec3 uColA;
uniform vec3 uColB;
uniform vec3 uColC;
uniform float uBright;
uniform float uCore;
uniform float uGlitch;
uniform float uDensityAlpha;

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

  float layerGain = vLayer < 0.5 ? 0.28 : (vLayer < 1.5 ? 0.38 : 0.21);
  float alpha = falloff * clamp(vGlow, 0.08, 1.45) * layerGain * uBright * uDensityAlpha;
  fragColor = vec4(col * alpha, alpha);
}
`;

export class AetherMatrixOrb implements OrbEngine {
  private canvas: HTMLCanvasElement;
  private gl: WebGL2RenderingContext | null = null;
  private bloom: BloomPipeline | null = null;
  private prog: WebGLProgram | null = null;
  private vao: WebGLVertexArrayObject | null = null;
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
  private lastRenderT = 0;

  private gfx: GraphicsSettings = {
    quality: 'auto',
    adaptiveResolution: true,
    powerSaving: false,
    reducedMotion: false,
  };
  private frameMsEma = 16.6;
  private resScale = 1.0;
  private autoTierIndex = 2; // starts at high (400k), adapts up to 1M+ or down to 60k
  private autoTierCooldown = 0;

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

  public setGraphics(settings: GraphicsSettings) {
    this.gfx = { ...settings };
    if (!settings.adaptiveResolution) {
      this.resScale = 1.0;
    }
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

  private resolveParticleCount(): number {
    if (this.gfx.powerSaving) return QUALITY_PARTICLES.eco;
    switch (this.gfx.quality) {
      case 'eco':
        return QUALITY_PARTICLES.eco;
      case 'balanced':
        return QUALITY_PARTICLES.balanced;
      case 'high':
        return QUALITY_PARTICLES.high;
      case 'ultra':
        return QUALITY_PARTICLES.ultra;
      case 'auto':
      default: {
        const tiers = [
          QUALITY_PARTICLES.eco,
          QUALITY_PARTICLES.balanced,
          QUALITY_PARTICLES.high,
          QUALITY_PARTICLES.ultra,
        ];
        return tiers[Math.max(0, Math.min(tiers.length - 1, this.autoTierIndex))];
      }
    }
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

    this.canvas.addEventListener('webglcontextlost', (e) => {
      e.preventDefault();
    });
    this.canvas.addEventListener('webglcontextrestored', () => {
      if (!this.disposed) this.init();
    });

    for (const name of [
      'uProj', 'uTime', 'uMorph', 'uRing', 'uSpin', 'uFlow', 'uRipple', 'uAmp',
      'uListen', 'uEnergy', 'uFlush', 'uScatter', 'uGlitch', 'uPointScale',
      'uCount', 'uMotion', 'uBands', 'uColA', 'uColB', 'uColC', 'uBright',
      'uCore', 'uDensityAlpha',
    ]) {
      this.locs[name] = gl.getUniformLocation(prog, name);
    }
    this.vao = gl.createVertexArray();
    this.startLoop();
  }

  private updateAdaptiveBudget(dtMs: number) {
    this.frameMsEma = this.frameMsEma * 0.92 + dtMs * 0.08;
    if (this.autoTierCooldown > 0) {
      this.autoTierCooldown -= dtMs;
      return;
    }
    if (this.gfx.adaptiveResolution) {
      if (this.frameMsEma > 28) {
        this.resScale = Math.max(0.55, this.resScale - 0.05);
      } else if (this.frameMsEma < 14 && this.resScale < 1.0) {
        this.resScale = Math.min(1.0, this.resScale + 0.03);
      }
    }
    if (this.gfx.quality === 'auto' && !this.gfx.powerSaving) {
      if (this.frameMsEma > 30 && this.autoTierIndex > 0) {
        this.autoTierIndex--;
        this.autoTierCooldown = 2500;
      } else if (this.frameMsEma < 13 && this.autoTierIndex < 3) {
        this.autoTierIndex++;
        this.autoTierCooldown = 3500;
      }
    }
  }

  private startLoop() {
    const tick = (now: number) => {
      if (this.disposed) return;
      const minInterval = this.gfx.powerSaving ? 33 : 0;
      if (minInterval > 0 && now - this.lastRenderT < minInterval) {
        this.rafId = requestAnimationFrame(tick);
        return;
      }
      const dtMs = Math.min(100, Math.max(1, now - this.lastT));
      const dt = Math.min(0.05, dtMs / 1000);
      this.lastT = now;
      this.lastRenderT = now;

      this.updateAdaptiveBudget(dtMs);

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
    if (document.hidden) return;
    const rect = this.canvas.getBoundingClientRect();
    if (rect.width < 2 || rect.height < 2) return;
    const effScale = this.gfx.powerSaving ? Math.min(0.75, this.resScale) : this.resScale;
    const { w, h } = syncCanvasSize(this.canvas, 256, effScale);
    if (!bloom.resize(w, h) || !bloom.scene) return;

    const count = this.resolveParticleCount();
    const densityAlpha = Math.max(0.26, Math.min(1.15, Math.pow(130_000 / count, 0.38)));
    const motion = this.gfx.reducedMotion ? 0.02 : 1.0;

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
    gl.uniform1f(this.locs.uGlitch, this.gfx.reducedMotion ? 0 : glitch);
    gl.uniform1f(this.locs.uPointScale, Math.max(0.75, w / 660));
    gl.uniform1f(this.locs.uCount, count);
    gl.uniform1f(this.locs.uMotion, motion);
    gl.uniform4f(this.locs.uBands, this.bands[0], this.bands[1], this.bands[2], this.bands[3]);
    gl.uniform3f(this.locs.uColA, this.colA[0], this.colA[1], this.colA[2]);
    gl.uniform3f(this.locs.uColB, this.colB[0], this.colB[1], this.colB[2]);
    gl.uniform3f(this.locs.uColC, this.colC[0], this.colC[1], this.colC[2]);
    gl.uniform1f(this.locs.uBright, bright * 0.9);
    gl.uniform1f(this.locs.uCore, core);
    gl.uniform1f(this.locs.uDensityAlpha, densityAlpha);

    gl.bindVertexArray(this.vao);
    gl.drawArrays(gl.POINTS, 0, count);
    gl.bindVertexArray(null);

    bloom.composite({
      w,
      h,
      time: t,
      glitch: this.gfx.reducedMotion ? 0 : glitch,
      spread: this.gfx.powerSaving ? 1.2 : 1.65,
      bloomHalfGain: 0.85,
      bloomQuarterGain: 1.2,
      chromatic: this.gfx.reducedMotion ? 0.0 : 0.0026 + glitch * 0.009,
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
      if (this.vao) gl.deleteVertexArray(this.vao);
      if (this.prog) gl.deleteProgram(this.prog);
    }
  }
}
