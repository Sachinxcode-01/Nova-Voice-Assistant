import type { GraphicsSettings, OrbState } from '../types/ultron';
import type { VoiceToneState } from '../lib/voiceTone';

export interface PresenceState {
  mood: string;
  intensity: number;
  night_mode: boolean;
  nudge_pulse: boolean;
}

export interface OrbEngine {
  setState(state: OrbState): void;
  setAudio(amp: number, listen: number): void;
  setAudioBands?(bands: [number, number, number, number]): void;
  setTone?(tone: VoiceToneState): void;
  setPresence?(state: PresenceState): void;
  setGraphics?(settings: GraphicsSettings): void;
  setAccentHex(hex: string): void;
  dispose(): void;
}

export interface FboTarget {
  fbo: WebGLFramebuffer;
  tex: WebGLTexture;
  w: number;
  h: number;
}

export const FULLSCREEN_QUAD_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec2 aPos;
out vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}
`;

export const GAUSSIAN_BLUR_FRAG = `#version 300 es
precision highp float;
in vec2 vUv;
uniform sampler2D uTex;
uniform vec2 uDir;
uniform float uSpread;
out vec4 fragColor;
void main() {
  vec2 texel = 1.0 / vec2(textureSize(uTex, 0));
  float w[5] = float[](0.227027, 0.1945946, 0.1216216, 0.054054, 0.016216);
  vec3 sum = texture(uTex, vUv).rgb * w[0];
  for (int i = 1; i < 5; i++) {
    vec2 off = uDir * texel * float(i) * uSpread;
    sum += texture(uTex, vUv + off).rgb * w[i];
    sum += texture(uTex, vUv - off).rgb * w[i];
  }
  fragColor = vec4(sum, 1.0);
}
`;

export const HDR_COMPOSITE_FRAG = `#version 300 es
precision highp float;
in vec2 vUv;
uniform sampler2D uScene;
uniform sampler2D uBloomHalf;
uniform sampler2D uBloomQuarter;
uniform float uTime;
uniform float uGlitch;
uniform float uBloomHalfGain;
uniform float uBloomQuarterGain;
uniform float uAlphaGain;
uniform float uChromatic;
uniform float uVignetteStart;
uniform float uExposure;

out vec4 fragColor;

void main() {
  vec2 uv = vUv;
  if (uGlitch > 0.15) {
    float band = step(0.84, fract(uv.y * 19.0 + uTime * 10.0));
    uv.x += sin(uTime * 61.0 + uv.y * 42.0) * 0.025 * band * uGlitch;
  }

  vec2 delta = (uv - 0.5) * uChromatic;
  vec3 base;
  if (uChromatic > 0.0005) {
    base.r = texture(uScene, clamp(uv + delta, 0.0, 1.0)).r;
    base.g = texture(uScene, uv).g;
    base.b = texture(uScene, clamp(uv - delta, 0.0, 1.0)).b;
  } else {
    base = texture(uScene, uv).rgb;
  }

  vec3 b1 = texture(uBloomHalf, uv).rgb;
  vec3 b2 = texture(uBloomQuarter, uv).rgb;
  vec3 hdr = (base + b1 * uBloomHalfGain + b2 * uBloomQuarterGain) * uExposure;

  // ACES Filmic tone mapping
  vec3 mapped = clamp((hdr * (2.51 * hdr + 0.03)) / (hdr * (2.43 * hdr + 0.59) + 0.14), 0.0, 1.0);

  // Soft circular vignette
  float dist = length(vUv - 0.5) * 2.0;
  float mask = 1.0 - smoothstep(uVignetteStart, 1.02, dist);
  float lum = max(mapped.r, max(mapped.g, mapped.b));
  float alpha = clamp(lum * uAlphaGain * mask, 0.0, 1.0);
  fragColor = vec4(mapped * mask, alpha);
}
`;

/** Deterministic PRNG for repeatable high-density particle distributions. */
export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function createProjMatrix(aspect: number, zDist = 2.95, fovRad = 0.76): Float32Array {
  const f = 1 / Math.tan(fovRad / 2);
  const near = 0.1;
  const far = 24.0;
  const zTrans = -zDist;
  return new Float32Array([
    f / Math.max(0.2, aspect), 0, 0, 0,
    0, f, 0, 0,
    0, 0, (far + near) / (near - far), -1,
    0, 0, ((far + near) / (near - far)) * zTrans + (2 * far * near) / (near - far), -zTrans,
  ]);
}

export function compileShader(gl: WebGL2RenderingContext, type: number, src: string, label: string): WebGLShader | null {
  const sh = gl.createShader(type);
  if (!sh) return null;
  gl.shaderSource(sh, src);
  gl.compileShader(sh);
  if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
    console.warn(`[${label}] shader error:`, gl.getShaderInfoLog(sh));
    gl.deleteShader(sh);
    return null;
  }
  return sh;
}

export function compileProgram(gl: WebGL2RenderingContext, vs: string, fs: string, label: string): WebGLProgram | null {
  const v = compileShader(gl, gl.VERTEX_SHADER, vs, label);
  const f = compileShader(gl, gl.FRAGMENT_SHADER, fs, label);
  if (!v || !f) {
    if (v) gl.deleteShader(v);
    if (f) gl.deleteShader(f);
    return null;
  }
  const prog = gl.createProgram();
  if (!prog) {
    gl.deleteShader(v);
    gl.deleteShader(f);
    return null;
  }
  gl.attachShader(prog, v);
  gl.attachShader(prog, f);
  gl.linkProgram(prog);
  gl.deleteShader(v);
  gl.deleteShader(f);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) {
    console.warn(`[${label}] link error:`, gl.getProgramInfoLog(prog));
    gl.deleteProgram(prog);
    return null;
  }
  return prog;
}

export function createHdrFbo(gl: WebGL2RenderingContext, w: number, h: number): FboTarget | null {
  const tex = gl.createTexture();
  const fbo = gl.createFramebuffer();
  if (!tex || !fbo) {
    if (tex) gl.deleteTexture(tex);
    if (fbo) gl.deleteFramebuffer(fbo);
    return null;
  }
  gl.bindTexture(gl.TEXTURE_2D, tex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
  const ok = gl.checkFramebufferStatus(gl.FRAMEBUFFER) === gl.FRAMEBUFFER_COMPLETE;
  gl.bindFramebuffer(gl.FRAMEBUFFER, null);
  if (!ok) {
    gl.deleteFramebuffer(fbo);
    gl.deleteTexture(tex);
    return null;
  }
  return { fbo, tex, w, h };
}

export interface BloomPipeline {
  scene: FboTarget | null;
  halfA: FboTarget | null;
  halfB: FboTarget | null;
  quarterA: FboTarget | null;
  quarterB: FboTarget | null;
  quadVao: WebGLVertexArrayObject | null;
  quadVbo: WebGLBuffer | null;
  blurProg: WebGLProgram | null;
  compProg: WebGLProgram | null;
  resize: (w: number, h: number) => boolean;
  composite: (opts: {
    w: number;
    h: number;
    time: number;
    glitch: number;
    spread?: number;
    bloomHalfGain?: number;
    bloomQuarterGain?: number;
    alphaGain?: number;
    chromatic?: number;
    vignetteStart?: number;
    exposure?: number;
  }) => void;
  dispose: () => void;
}

export function createBloomPipeline(gl: WebGL2RenderingContext, label: string): BloomPipeline | null {
  const blurProg = compileProgram(gl, FULLSCREEN_QUAD_VERT, GAUSSIAN_BLUR_FRAG, `${label}:blur`);
  const compProg = compileProgram(gl, FULLSCREEN_QUAD_VERT, HDR_COMPOSITE_FRAG, `${label}:comp`);
  if (!blurProg || !compProg) {
    if (blurProg) gl.deleteProgram(blurProg);
    if (compProg) gl.deleteProgram(compProg);
    return null;
  }

  const quadVao = gl.createVertexArray();
  const quadVbo = gl.createBuffer();
  gl.bindVertexArray(quadVao);
  gl.bindBuffer(gl.ARRAY_BUFFER, quadVbo);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.bindVertexArray(null);

  const blurLocs = {
    uTex: gl.getUniformLocation(blurProg, 'uTex'),
    uDir: gl.getUniformLocation(blurProg, 'uDir'),
    uSpread: gl.getUniformLocation(blurProg, 'uSpread'),
  };
  const compLocs = {
    uScene: gl.getUniformLocation(compProg, 'uScene'),
    uBloomHalf: gl.getUniformLocation(compProg, 'uBloomHalf'),
    uBloomQuarter: gl.getUniformLocation(compProg, 'uBloomQuarter'),
    uTime: gl.getUniformLocation(compProg, 'uTime'),
    uGlitch: gl.getUniformLocation(compProg, 'uGlitch'),
    uBloomHalfGain: gl.getUniformLocation(compProg, 'uBloomHalfGain'),
    uBloomQuarterGain: gl.getUniformLocation(compProg, 'uBloomQuarterGain'),
    uAlphaGain: gl.getUniformLocation(compProg, 'uAlphaGain'),
    uChromatic: gl.getUniformLocation(compProg, 'uChromatic'),
    uVignetteStart: gl.getUniformLocation(compProg, 'uVignetteStart'),
    uExposure: gl.getUniformLocation(compProg, 'uExposure'),
  };

  let curW = 0;
  let curH = 0;
  const pipeline: BloomPipeline = {
    scene: null,
    halfA: null,
    halfB: null,
    quarterA: null,
    quarterB: null,
    quadVao,
    quadVbo,
    blurProg,
    compProg,
    resize(w: number, h: number): boolean {
      if (
        w === curW &&
        h === curH &&
        pipeline.scene &&
        pipeline.halfA &&
        pipeline.halfB &&
        pipeline.quarterA &&
        pipeline.quarterB
      ) {
        return true;
      }
      const releaseTargets = () => {
        for (const f of [pipeline.scene, pipeline.halfA, pipeline.halfB, pipeline.quarterA, pipeline.quarterB]) {
          if (f) {
            gl.deleteFramebuffer(f.fbo);
            gl.deleteTexture(f.tex);
          }
        }
        pipeline.scene = null;
        pipeline.halfA = null;
        pipeline.halfB = null;
        pipeline.quarterA = null;
        pipeline.quarterB = null;
        curW = 0;
        curH = 0;
      };
      releaseTargets();
      pipeline.scene = createHdrFbo(gl, w, h);
      pipeline.halfA = createHdrFbo(gl, Math.max(64, w >> 1), Math.max(64, h >> 1));
      pipeline.halfB = createHdrFbo(gl, Math.max(64, w >> 1), Math.max(64, h >> 1));
      pipeline.quarterA = createHdrFbo(gl, Math.max(32, w >> 2), Math.max(32, h >> 2));
      pipeline.quarterB = createHdrFbo(gl, Math.max(32, w >> 2), Math.max(32, h >> 2));
      if (
        !pipeline.scene ||
        !pipeline.halfA ||
        !pipeline.halfB ||
        !pipeline.quarterA ||
        !pipeline.quarterB
      ) {
        releaseTargets();
        return false;
      }
      curW = w;
      curH = h;
      return true;
    },
    composite(opts) {
      if (!pipeline.scene || !pipeline.halfA || !pipeline.halfB || !pipeline.quarterA || !pipeline.quarterB) return;
      const spread = opts.spread ?? 1.6;
      gl.disable(gl.BLEND);
      gl.useProgram(blurProg);
      gl.bindVertexArray(quadVao);

      const blurPass = (srcTex: WebGLTexture, dst: FboTarget, dx: number, dy: number, sp: number) => {
        gl.bindFramebuffer(gl.FRAMEBUFFER, dst.fbo);
        gl.viewport(0, 0, dst.w, dst.h);
        gl.activeTexture(gl.TEXTURE0);
        gl.bindTexture(gl.TEXTURE_2D, srcTex);
        gl.uniform1i(blurLocs.uTex, 0);
        gl.uniform2f(blurLocs.uDir, dx, dy);
        gl.uniform1f(blurLocs.uSpread, sp);
        gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      };

      blurPass(pipeline.scene.tex, pipeline.halfA, 1, 0, spread);
      blurPass(pipeline.halfA.tex, pipeline.halfB, 0, 1, spread);
      blurPass(pipeline.halfB.tex, pipeline.quarterA, 1, 0, spread * 1.15);
      blurPass(pipeline.quarterA.tex, pipeline.quarterB, 0, 1, spread * 1.15);

      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
      gl.viewport(0, 0, opts.w, opts.h);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT);
      gl.useProgram(compProg);

      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, pipeline.scene.tex);
      gl.uniform1i(compLocs.uScene, 0);

      gl.activeTexture(gl.TEXTURE1);
      gl.bindTexture(gl.TEXTURE_2D, pipeline.halfB.tex);
      gl.uniform1i(compLocs.uBloomHalf, 1);

      gl.activeTexture(gl.TEXTURE2);
      gl.bindTexture(gl.TEXTURE_2D, pipeline.quarterB.tex);
      gl.uniform1i(compLocs.uBloomQuarter, 2);

      gl.uniform1f(compLocs.uTime, opts.time);
      gl.uniform1f(compLocs.uGlitch, opts.glitch);
      gl.uniform1f(compLocs.uBloomHalfGain, opts.bloomHalfGain ?? 0.85);
      gl.uniform1f(compLocs.uBloomQuarterGain, opts.bloomQuarterGain ?? 1.15);
      gl.uniform1f(compLocs.uAlphaGain, opts.alphaGain ?? 1.35);
      gl.uniform1f(compLocs.uChromatic, opts.chromatic ?? 0.002);
      gl.uniform1f(compLocs.uVignetteStart, opts.vignetteStart ?? 0.78);
      gl.uniform1f(compLocs.uExposure, opts.exposure ?? 1.0);

      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
      gl.bindVertexArray(null);
    },
    dispose() {
      for (const f of [pipeline.scene, pipeline.halfA, pipeline.halfB, pipeline.quarterA, pipeline.quarterB]) {
        if (f) {
          gl.deleteFramebuffer(f.fbo);
          gl.deleteTexture(f.tex);
        }
      }
      if (quadVao) gl.deleteVertexArray(quadVao);
      if (quadVbo) gl.deleteBuffer(quadVbo);
      gl.deleteProgram(blurProg);
      gl.deleteProgram(compProg);
    },
  };
  return pipeline;
}

export function initWebgl2Hdr(canvas: HTMLCanvasElement): WebGL2RenderingContext | null {
  const gl = canvas.getContext('webgl2', {
    alpha: true,
    antialias: false,
    premultipliedAlpha: true,
    powerPreference: 'high-performance',
  });
  if (!gl) return null;
  if (!gl.getExtension('EXT_color_buffer_float')) return null;
  return gl;
}

export function syncCanvasSize(
  canvas: HTMLCanvasElement,
  minPx = 256,
  resolutionScale = 1.0,
): { w: number; h: number } {
  const dpr = Math.min(window.devicePixelRatio || 1, 2) * Math.max(0.5, Math.min(1.0, resolutionScale));
  const rect = canvas.getBoundingClientRect();
  const w = Math.max(minPx, Math.round((rect.width || 480) * dpr));
  const h = Math.max(minPx, Math.round((rect.height || 480) * dpr));
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  return { w, h };
}
