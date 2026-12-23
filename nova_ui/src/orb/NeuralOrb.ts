import { themeHueAngleRad } from '../lib/theme';
import type { OrbState } from '../types/ultron';
import { ClassicOrb } from './ClassicOrb';
import { ORB_PARAMS } from './orbParams';
import { PresenceBodyController } from './presenceBody';
import type { PresenceState } from './sharedWebgl';

const REF_GRAIN_DENSITY = 288000 / (1080 * 1080);
const REF_DUST_DENSITY = 12000 / (1080 * 1080);

const GRAIN_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec4 aSeed;   // x,y,z unit sphere + rand
layout(location = 1) in vec2 aAttr;   // size, kind (0=grain, 1=dust, 2=ring)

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
uniform float uSinceWake;
uniform float uSinceDone;
uniform float uScatter;
uniform float uGlitch;
uniform float uPointScale;

out float vKind;
out float vHeat;
out float vEdge;
out float vRand;

vec3 rotY(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(c*p.x + s*p.z, p.y, -s*p.x + c*p.z);
}
vec3 rotX(vec3 p, float a) {
  float c = cos(a), s = sin(a);
  return vec3(p.x, c*p.y - s*p.z, s*p.y + c*p.z);
}

void main() {
  vKind = aAttr.y;
  vRand = aSeed.w;
  vec3 p = aSeed.xyz;
  float r = length(p);
  vec3 n = p / max(r, 1e-4);

  if (vKind > 1.5) {
    // Gyroscope counter-rotating rings
    float ringIdx = floor(aSeed.w * 3.0);
    float ang = aSeed.x * 6.2831853 + uTime * (0.7 + ringIdx * 0.35) * (ringIdx == 1.0 ? -1.0 : 1.0);
    float rr = 1.02 + ringIdx * 0.14;
    vec3 rp = vec3(cos(ang) * rr, sin(ang) * rr, (aSeed.y - 0.5) * 0.04);
    if (ringIdx == 0.0) rp = rotX(rp, 0.95 + sin(uTime * 0.4) * 0.25);
    else if (ringIdx == 1.0) rp = rotY(rotX(rp, -0.75), uTime * 0.3);
    else rp = rotX(rotY(rp, 1.1), 0.45);
    p = mix(n * 0.88, rp, uRing);
    vHeat = 0.65 * uRing;
    vEdge = uRing;
  } else {
    float t = uTime * (0.45 + uSpin * 0.55);
    p = rotY(p, t * 0.55 + aSeed.w * 0.25);
    p = rotX(p, sin(t * 0.35) * 0.35);

    // Kneading sphere -> curled sheets morph
    float curl = sin(p.y * 5.2 + t * 1.4) * cos(p.x * 4.7 - t * 1.1)
               + cos(p.z * 5.8 + t * 0.9) * 0.55;
    vec3 sheet = vec3(
      p.x + sin(p.y * 4.0 + t) * 0.28,
      p.y * (0.82 + 0.25 * sin(p.z * 3.5 + t)),
      p.z + cos(p.x * 4.0 - t) * 0.28
    );
    p = mix(p, normalize(sheet) * (0.88 + curl * 0.16), uMorph);

    // Flow drift
    p += n * (sin(p.x * 6.0 + uTime * 2.2) * cos(p.y * 6.0 - uTime * 1.8)) * 0.08 * uFlow;

    // Voice-reactive ripples & swell
    float voiceWave = sin(r * 14.0 - uTime * 6.5) * 0.05 * (uRipple * 0.4 + uListen * 0.9 + uAmp * 1.1);
    float swell = 1.0 + (uAmp * 0.19 + uListen * 0.11);
    p *= swell;
    p += n * voiceWave;

    // Surface flush / shock ring (wake / done)
    float shockT = min(uSinceWake, uSinceDone);
    if (shockT < 1.8 && uFlush > 0.01) {
      float waveR = shockT * 1.35;
      float band = exp(-pow((r - waveR) * 5.5, 2.0));
      p += n * band * 0.24 * uFlush;
      vHeat = max(band * uFlush, 0.0);
    } else {
      vHeat = 0.0;
    }

    // Error scatter + glitch bands
    if (uScatter > 0.01) {
      float bandG = step(0.75, fract(p.y * 9.0 + uTime * 13.0));
      p.x += (aSeed.w - 0.5) * 0.55 * uGlitch * bandG;
      p += n * (aSeed.w - 0.3) * 0.42 * uScatter;
    }

    if (vKind > 0.5) {
      // Ambient dust cloud
      p *= 1.35 + 0.18 * sin(uTime * 0.7 + aSeed.w * 12.0);
    }

    vHeat = clamp(vHeat + (1.0 - smoothstep(0.1, 0.95, r)) * 0.55 + abs(curl) * 0.32 * uMorph + uEnergy * 0.28, 0.0, 1.5);
    vEdge = smoothstep(0.35, 1.05, r);
  }

  vec4 mv = vec4(p, 1.0);
  gl_Position = uProj * mv;
  float distScale = 2.6 / max(2.6 - p.z, 0.6);
  gl_PointSize = max(1.0, aAttr.x * uPointScale * distScale * (1.0 + uAmp * 0.4));
}
`;

const GRAIN_FRAG = `#version 300 es
precision highp float;
in float vKind;
in float vHeat;
in float vEdge;
in float vRand;

uniform float uFire;
uniform float uHeat;
uniform float uEmber;
uniform float uBright;
uniform float uCore;
uniform float uEnergy;
uniform float uGlitch;

out vec4 fragColor;

void main() {
  vec2 c = gl_PointCoord - 0.5;
  float d2 = dot(c, c);
  if (d2 > 0.25) discard;
  float falloff = exp(-d2 * 15.0);

  // Base red / ember / core palette (hue-rotated in composite pass)
  vec3 deepRed  = vec3(0.85, 0.08, 0.05);
  vec3 hotRed   = vec3(1.00, 0.25, 0.12);
  vec3 amber    = vec3(1.00, 0.62, 0.16);
  vec3 whiteHot = vec3(1.00, 0.92, 0.85);

  vec3 col = mix(deepRed, hotRed, clamp(vHeat, 0.0, 1.0));
  col = mix(col, amber, clamp(uEmber * 0.85 + uEnergy * 0.45 * vRand, 0.0, 0.9));
  col = mix(col, whiteHot, clamp((1.0 - vEdge) * uCore * 0.8 + uHeat * 0.35 * vHeat, 0.0, 0.85));

  if (vKind > 1.5) {
    col = mix(hotRed, whiteHot, 0.45);
  } else if (vKind > 0.5) {
    col *= 0.45;
  }

  float alpha = falloff * (0.14 + uFire * 0.38) * uBright;
  if (vKind > 1.5) alpha *= 1.4;
  if (uGlitch > 0.5 && fract(vRand * 37.0) > 0.82) {
    col = vec3(1.0, 0.25, 0.25);
    alpha *= 1.5;
  }

  fragColor = vec4(col * alpha, alpha);
}
`;

const NEURON_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec3 aPos;
layout(location = 1) in float aIntensity;
uniform mat4 uProj;
out float vInt;
void main() {
  vInt = aIntensity;
  gl_Position = uProj * vec4(aPos, 1.0);
  gl_PointSize = 3.2 + aIntensity * 4.5;
}
`;

const NEURON_FRAG = `#version 300 es
precision highp float;
in float vInt;
uniform float uBright;
out vec4 fragColor;
void main() {
  vec3 col = mix(vec3(1.0, 0.28, 0.14), vec3(1.0, 0.95, 0.82), clamp(vInt, 0.0, 1.0));
  float a = clamp(vInt, 0.0, 1.0) * 0.55 * uBright;
  fragColor = vec4(col * a, a);
}
`;

const QUAD_VERT = `#version 300 es
precision highp float;
layout(location = 0) in vec2 aPos;
out vec2 vUv;
void main() {
  vUv = aPos * 0.5 + 0.5;
  gl_Position = vec4(aPos, 0.0, 1.0);
}
`;

const BLUR_FRAG = `#version 300 es
precision highp float;
in vec2 vUv;
uniform sampler2D uTex;
uniform vec2 uDir;
out vec4 fragColor;
void main() {
  vec2 texel = 1.0 / vec2(textureSize(uTex, 0));
  float w[5] = float[](0.227027, 0.1945946, 0.1216216, 0.054054, 0.016216);
  vec3 sum = texture(uTex, vUv).rgb * w[0];
  for (int i = 1; i < 5; i++) {
    vec2 off = uDir * texel * float(i) * 1.6;
    sum += texture(uTex, vUv + off).rgb * w[i];
    sum += texture(uTex, vUv - off).rgb * w[i];
  }
  fragColor = vec4(sum, 1.0);
}
`;

const COMPOSITE_FRAG = `#version 300 es
precision highp float;
in vec2 vUv;
uniform sampler2D uScene;
uniform sampler2D uBloomHalf;
uniform sampler2D uBloomQuarter;
uniform float uHueAngle;
uniform float uTime;
uniform float uGlitch;

out vec4 fragColor;

vec3 rotateHueYIQ(vec3 col, float angle) {
  float c = cos(angle), s = sin(angle);
  float Y = dot(col, vec3(0.299, 0.587, 0.114));
  float I = dot(col, vec3(0.596, -0.274, -0.322));
  float Q = dot(col, vec3(0.211, -0.523, 0.312));
  float Ir = I * c - Q * s;
  float Qr = I * s + Q * c;
  return clamp(vec3(
    Y + 0.956 * Ir + 0.621 * Qr,
    Y - 0.272 * Ir - 0.647 * Qr,
    Y - 1.106 * Ir + 1.703 * Qr
  ), 0.0, 4.0);
}

void main() {
  vec2 uv = vUv;
  if (uGlitch > 0.2) {
    float band = step(0.84, fract(uv.y * 18.0 + uTime * 9.0));
    uv.x += (sin(uTime * 61.0 + uv.y * 40.0) * 0.03) * band * uGlitch;
  }

  vec3 base = texture(uScene, uv).rgb;
  vec3 b1   = texture(uBloomHalf, uv).rgb;
  vec3 b2   = texture(uBloomQuarter, uv).rgb;
  vec3 hdr  = base + b1 * 0.85 + b2 * 1.15;

  // ACES-like tone-map ramp
  vec3 mapped = (hdr * (2.51 * hdr + 0.03)) / (hdr * (2.43 * hdr + 0.59) + 0.14);
  mapped = rotateHueYIQ(mapped, uHueAngle);

  // Radial circular vignette
  float dist = length(vUv - 0.5) * 2.0;
  float mask = 1.0 - smoothstep(0.76, 1.0, dist);
  float alpha = clamp(max(mapped.r, max(mapped.g, mapped.b)) * 1.35 * mask, 0.0, 1.0);
  fragColor = vec4(mapped * mask, alpha);
}
`;

interface FboTarget {
  fbo: WebGLFramebuffer;
  tex: WebGLTexture;
  w: number;
  h: number;
}

interface NeuronNode {
  pos: [number, number, number];
  neighbors: number[];
  fire: number;
}

export class NeuralOrbRenderer {
  private canvas: HTMLCanvasElement;
  private gl: WebGL2RenderingContext | null = null;
  private fallback: ClassicOrb | null = null;
  private rafId = 0;
  private disposed = false;

  private grainProg: WebGLProgram | null = null;
  private neuronProg: WebGLProgram | null = null;
  private blurProg: WebGLProgram | null = null;
  private compProg: WebGLProgram | null = null;

  private grainVao: WebGLVertexArrayObject | null = null;
  private grainCount = 0;
  private quadVao: WebGLVertexArrayObject | null = null;
  private neuronVao: WebGLVertexArrayObject | null = null;
  private neuronVbo: WebGLBuffer | null = null;

  private sceneFbo: FboTarget | null = null;
  private halfFboA: FboTarget | null = null;
  private halfFboB: FboTarget | null = null;
  private quarterFboA: FboTarget | null = null;
  private quarterFboB: FboTarget | null = null;

  private neurons: NeuronNode[] = [];
  private neuronLineVerts = new Float32Array(230 * 3 * 2 * 4);

  // State + smooth exponential easing
  private targetState: OrbState = 'idle';
  private cur = [...ORB_PARAMS.idle];
  private amp = 0;
  private listen = 0;
  private body = new PresenceBodyController();
  private simTime = 0;
  private hueAngle = 0;
  private wakeAt = 0;
  private doneAt = 0;
  private lastT = performance.now();

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    this.init();
  }

  public setState(state: OrbState) {
    if (state !== this.targetState) {
      if (state === 'wake') this.wakeAt = performance.now();
      if (state === 'listen') this.body.triggerSpeechOnsetNod();
      if (state === 'success') this.doneAt = performance.now();
      this.targetState = state;
    }
  }

  public setAudio(amp: number, listen: number) {
    this.amp = Math.max(0, Math.min(1, amp));
    this.listen = Math.max(0, Math.min(1, listen));
  }

  public setPresence(state: PresenceState) {
    this.body.setPresence(state);
  }

  public setAccentHex(hex: string) {
    this.hueAngle = themeHueAngleRad(hex);
    if (this.fallback) this.fallback.setAccentHex(hex);
  }

  public isFallback(): boolean {
    return this.fallback !== null;
  }

  private init() {
    const gl = this.canvas.getContext('webgl2', {
      alpha: true,
      antialias: false,
      premultipliedAlpha: true,
      powerPreference: 'high-performance',
    });

    const hasFloat = gl ? gl.getExtension('EXT_color_buffer_float') : null;
    if (!gl || !hasFloat) {
      this.fallback = new ClassicOrb(this.canvas);
      this.startLoop();
      return;
    }

    this.gl = gl;
    this.grainProg = this.compileProgram(gl, GRAIN_VERT, GRAIN_FRAG);
    this.neuronProg = this.compileProgram(gl, NEURON_VERT, NEURON_FRAG);
    this.blurProg = this.compileProgram(gl, QUAD_VERT, BLUR_FRAG);
    this.compProg = this.compileProgram(gl, QUAD_VERT, COMPOSITE_FRAG);

    if (!this.grainProg || !this.neuronProg || !this.blurProg || !this.compProg) {
      this.gl = null;
      this.fallback = new ClassicOrb(this.canvas);
      this.startLoop();
      return;
    }

    this.buildGeometry(gl);
    this.buildNeurons();
    this.resizeTargets();
    this.startLoop();
  }

  private compileShader(gl: WebGL2RenderingContext, type: number, src: string): WebGLShader | null {
    const sh = gl.createShader(type);
    if (!sh) return null;
    gl.shaderSource(sh, src);
    gl.compileShader(sh);
    if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) {
      console.warn('Orb shader error:', gl.getShaderInfoLog(sh));
      gl.deleteShader(sh);
      return null;
    }
    return sh;
  }

  private compileProgram(gl: WebGL2RenderingContext, vs: string, fs: string): WebGLProgram | null {
    const v = this.compileShader(gl, gl.VERTEX_SHADER, vs);
    const f = this.compileShader(gl, gl.FRAGMENT_SHADER, fs);
    if (!v || !f) return null;
    const p = gl.createProgram();
    if (!p) return null;
    gl.attachShader(p, v);
    gl.attachShader(p, f);
    gl.linkProgram(p);
    gl.deleteShader(v);
    gl.deleteShader(f);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) {
      console.warn('Orb link error:', gl.getProgramInfoLog(p));
      gl.deleteProgram(p);
      return null;
    }
    return p;
  }

  private buildGeometry(gl: WebGL2RenderingContext) {
    const area = Math.max(480 * 480, 760 * 760);
    const grains = Math.min(115000, Math.max(60000, Math.round(area * REF_GRAIN_DENSITY)));
    const dust = Math.min(6000, Math.max(3000, Math.round(area * REF_DUST_DENSITY)));
    const rings = 4200;
    const total = grains + dust + rings;
    this.grainCount = total;

    const seeds = new Float32Array(total * 4);
    const attrs = new Float32Array(total * 2);

    let seed = 1337;
    const rnd = () => {
      seed = (seed * 16807) % 2147483647;
      return (seed - 1) / 2147483646;
    };

    for (let i = 0; i < total; i++) {
      let x = 0, y = 0, z = 0, r = 0, size = 1.6, kind = 0;
      if (i < grains) {
        const u = rnd() * 2 - 1;
        const theta = rnd() * Math.PI * 2;
        const s = Math.sqrt(1 - u * u);
        r = Math.pow(rnd(), 0.42) * 0.94;
        x = s * Math.cos(theta) * r;
        y = s * Math.sin(theta) * r;
        z = u * r;
        size = 1.2 + rnd() * 1.9;
        kind = 0;
      } else if (i < grains + dust) {
        const u = rnd() * 2 - 1;
        const theta = rnd() * Math.PI * 2;
        const s = Math.sqrt(1 - u * u);
        r = 0.7 + rnd() * 0.45;
        x = s * Math.cos(theta) * r;
        y = s * Math.sin(theta) * r;
        z = u * r;
        size = 1.0 + rnd() * 1.4;
        kind = 1;
      } else {
        x = rnd();
        y = rnd();
        z = 0;
        size = 1.5 + rnd() * 1.1;
        kind = 2;
      }
      const o4 = i * 4;
      seeds[o4] = x;
      seeds[o4 + 1] = y;
      seeds[o4 + 2] = z;
      seeds[o4 + 3] = rnd();
      const o2 = i * 2;
      attrs[o2] = size;
      attrs[o2 + 1] = kind;
    }

    this.grainVao = gl.createVertexArray();
    gl.bindVertexArray(this.grainVao);

    const b1 = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, b1);
    gl.bufferData(gl.ARRAY_BUFFER, seeds, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 4, gl.FLOAT, false, 0, 0);

    const b2 = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, b2);
    gl.bufferData(gl.ARRAY_BUFFER, attrs, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 0, 0);

    // Fullscreen quad VAO
    this.quadVao = gl.createVertexArray();
    gl.bindVertexArray(this.quadVao);
    const qb = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, qb);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

    // Dynamic neuron lines VAO
    this.neuronVao = gl.createVertexArray();
    gl.bindVertexArray(this.neuronVao);
    this.neuronVbo = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, this.neuronVbo);
    gl.bufferData(gl.ARRAY_BUFFER, this.neuronLineVerts.byteLength, gl.DYNAMIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 16, 0);
    gl.enableVertexAttribArray(1);
    gl.vertexAttribPointer(1, 1, gl.FLOAT, false, 16, 12);

    gl.bindVertexArray(null);
  }

  private buildNeurons() {
    const nCount = 230;
    const ga = Math.PI * (3 - Math.sqrt(5));
    const nodes: NeuronNode[] = [];
    for (let i = 0; i < nCount; i++) {
      const y = 1 - (i / (nCount - 1)) * 2;
      const rr = Math.sqrt(Math.max(0, 1 - y * y));
      const theta = ga * i;
      const rad = 0.55 + (i % 5) * 0.08;
      nodes.push({
        pos: [Math.cos(theta) * rr * rad, y * rad, Math.sin(theta) * rr * rad],
        neighbors: [],
        fire: 0,
      });
    }
    for (let i = 0; i < nCount; i++) {
      const a = nodes[i].pos;
      const dists: { idx: number; d: number }[] = [];
      for (let j = 0; j < nCount; j++) {
        if (i === j) continue;
        const b = nodes[j].pos;
        const dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
        dists.push({ idx: j, d: dx * dx + dy * dy + dz * dz });
      }
      dists.sort((p, q) => p.d - q.d);
      nodes[i].neighbors = dists.slice(0, 3).map((x) => x.idx);
    }
    this.neurons = nodes;
  }

  private createFbo(gl: WebGL2RenderingContext, w: number, h: number): FboTarget | null {
    const tex = gl.createTexture();
    const fbo = gl.createFramebuffer();
    if (!tex || !fbo) return null;
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);

    gl.bindFramebuffer(gl.FRAMEBUFFER, fbo);
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return { fbo, tex, w, h };
  }

  private resizeTargets() {
    const gl = this.gl;
    if (!gl) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = this.canvas.getBoundingClientRect();
    const w = Math.max(256, Math.round((rect.width || 480) * dpr));
    const h = Math.max(256, Math.round((rect.height || 480) * dpr));
    if (this.canvas.width === w && this.canvas.height === h && this.sceneFbo) return;
    this.canvas.width = w;
    this.canvas.height = h;

    for (const f of [this.sceneFbo, this.halfFboA, this.halfFboB, this.quarterFboA, this.quarterFboB]) {
      if (f) {
        gl.deleteFramebuffer(f.fbo);
        gl.deleteTexture(f.tex);
      }
    }
    this.sceneFbo = this.createFbo(gl, w, h);
    this.halfFboA = this.createFbo(gl, Math.max(64, w >> 1), Math.max(64, h >> 1));
    this.halfFboB = this.createFbo(gl, Math.max(64, w >> 1), Math.max(64, h >> 1));
    this.quarterFboA = this.createFbo(gl, Math.max(32, w >> 2), Math.max(32, h >> 2));
    this.quarterFboB = this.createFbo(gl, Math.max(32, w >> 2), Math.max(32, h >> 2));
  }

  private makeProjMatrix(aspect: number): Float32Array {
    const fov = 0.78;
    const f = 1 / Math.tan(fov / 2);
    const near = 0.1, far = 20.0;
    const zTrans = -2.75;
    // Perspective * Translate(0, 0, zTrans)
    return new Float32Array([
      f / aspect, 0, 0, 0,
      0, f, 0, 0,
      0, 0, (far + near) / (near - far), -1,
      0, 0, ((far + near) / (near - far)) * zTrans + (2 * far * near) / (near - far), -zTrans,
    ]);
  }

  private startLoop() {
    const tick = (now: number) => {
      if (this.disposed) return;
      const dt = Math.min(0.05, Math.max(0.001, (now - this.lastT) / 1000));
      this.lastT = now;

      // Exponential easing tau = 0.32s
      const alpha = 1 - Math.exp(-dt / 0.32);
      const tgt = ORB_PARAMS[this.targetState];
      for (let i = 0; i < 16; i++) {
        this.cur[i] += (tgt[i] - this.cur[i]) * alpha;
      }

      if (this.fallback) {
        this.fallback.renderFrame(now, dt, this.cur, this.amp, this.listen, this.targetState);
      } else {
        this.renderGl(now, dt);
      }
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  private renderGl(now: number, dt: number) {
    const gl = this.gl;
    if (!gl || !this.sceneFbo || !this.halfFboA || !this.halfFboB || !this.quarterFboA || !this.quarterFboB) return;
    this.resizeTargets();

    const sample = this.body.step(now);
    this.simTime += dt * sample.breathRate;
    const t = this.simTime;
    const [morph, ring, spin, flow, fire, pulse, heat, ember, ripple, glitch, bright, core, , energy, flush, scatter] = this.cur;

    const proj = this.makeProjMatrix(this.canvas.width / Math.max(1, this.canvas.height));

    // 1. Render grains + neurons into HDR sceneFbo
    gl.bindFramebuffer(gl.FRAMEBUFFER, this.sceneFbo.fbo);
    gl.viewport(0, 0, this.sceneFbo.w, this.sceneFbo.h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);

    gl.useProgram(this.grainProg);
    gl.uniformMatrix4fv(gl.getUniformLocation(this.grainProg!, 'uProj'), false, proj);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uTime'), t);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uMorph'), morph);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uRing'), ring);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uSpin'), spin);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uFlow'), flow * sample.turbulence);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uFire'), fire);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uHeat'), heat);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uEmber'), ember);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uRipple'), ripple);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uGlitch'), glitch);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uBright'), bright + sample.nudgePulse * 0.25);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uCore'), core);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uEnergy'), energy);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uFlush'), flush);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uScatter'), scatter);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uAmp'), Math.min(1.0, this.amp + (sample.nodScale - 1.0) * 1.6));
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uListen'), this.listen);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uSinceWake'), this.wakeAt ? (now - this.wakeAt) * 0.001 : 99.0);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uSinceDone'), this.doneAt ? (now - this.doneAt) * 0.001 : 99.0);
    gl.uniform1f(gl.getUniformLocation(this.grainProg!, 'uPointScale'), Math.max(0.75, this.sceneFbo.w / 620));

    gl.bindVertexArray(this.grainVao);
    gl.drawArrays(gl.POINTS, 0, this.grainCount);

    // 2. CPU-simulated 230 firing neurons/synapses
    const fireProb = (0.015 + pulse * 0.04 + this.amp * 0.06) * dt * 60;
    const rotA = t * (0.25 + spin * 0.35);
    const ca = Math.cos(rotA), sa = Math.sin(rotA);
    let vIdx = 0;
    for (let i = 0; i < this.neurons.length; i++) {
      const n = this.neurons[i];
      n.fire = Math.max(0, n.fire - dt * 1.9);
      if (Math.random() < fireProb * 0.08) n.fire = 1.0;
      if (n.fire > 0.72) {
        for (const nb of n.neighbors) {
          if (Math.random() < 0.08) this.neurons[nb].fire = Math.max(this.neurons[nb].fire, n.fire * 0.85);
        }
      }
      if (n.fire > 0.04) {
        const ax = ca * n.pos[0] + sa * n.pos[2];
        const ay = n.pos[1];
        const az = -sa * n.pos[0] + ca * n.pos[2];
        for (const nb of n.neighbors) {
          if (vIdx + 8 >= this.neuronLineVerts.length) break;
          const b = this.neurons[nb].pos;
          const bx = ca * b[0] + sa * b[2];
          const by = b[1];
          const bz = -sa * b[0] + ca * b[2];
          this.neuronLineVerts[vIdx++] = ax;
          this.neuronLineVerts[vIdx++] = ay;
          this.neuronLineVerts[vIdx++] = az;
          this.neuronLineVerts[vIdx++] = n.fire;
          this.neuronLineVerts[vIdx++] = bx;
          this.neuronLineVerts[vIdx++] = by;
          this.neuronLineVerts[vIdx++] = bz;
          this.neuronLineVerts[vIdx++] = Math.max(n.fire * 0.65, this.neurons[nb].fire);
        }
      }
    }

    if (vIdx > 0) {
      gl.useProgram(this.neuronProg);
      gl.uniformMatrix4fv(gl.getUniformLocation(this.neuronProg!, 'uProj'), false, proj);
      gl.uniform1f(gl.getUniformLocation(this.neuronProg!, 'uBright'), bright);
      gl.bindVertexArray(this.neuronVao);
      gl.bindBuffer(gl.ARRAY_BUFFER, this.neuronVbo);
      gl.bufferSubData(gl.ARRAY_BUFFER, 0, this.neuronLineVerts.subarray(0, vIdx));
      gl.drawArrays(gl.LINES, 0, vIdx / 4);
    }

    // 3. Half & quarter-res Gaussian bloom passes
    gl.disable(gl.BLEND);
    gl.useProgram(this.blurProg);
    gl.bindVertexArray(this.quadVao);

    const blurPass = (srcTex: WebGLTexture, dst: FboTarget, dx: number, dy: number) => {
      gl.bindFramebuffer(gl.FRAMEBUFFER, dst.fbo);
      gl.viewport(0, 0, dst.w, dst.h);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, srcTex);
      gl.uniform1i(gl.getUniformLocation(this.blurProg!, 'uTex'), 0);
      gl.uniform2f(gl.getUniformLocation(this.blurProg!, 'uDir'), dx, dy);
      gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    };

    blurPass(this.sceneFbo.tex, this.halfFboA, 1, 0);
    blurPass(this.halfFboA.tex, this.halfFboB, 0, 1);
    blurPass(this.halfFboB.tex, this.quarterFboA, 1, 0);
    blurPass(this.quarterFboA.tex, this.quarterFboB, 0, 1);

    // 4. Composite + Tone Map + YIQ Hue Rotation to screen
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, this.canvas.width, this.canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.useProgram(this.compProg);

    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, this.sceneFbo.tex);
    gl.uniform1i(gl.getUniformLocation(this.compProg!, 'uScene'), 0);

    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, this.halfFboB.tex);
    gl.uniform1i(gl.getUniformLocation(this.compProg!, 'uBloomHalf'), 1);

    gl.activeTexture(gl.TEXTURE2);
    gl.bindTexture(gl.TEXTURE_2D, this.quarterFboB.tex);
    gl.uniform1i(gl.getUniformLocation(this.compProg!, 'uBloomQuarter'), 2);

    gl.uniform1f(gl.getUniformLocation(this.compProg!, 'uHueAngle'), this.hueAngle);
    gl.uniform1f(gl.getUniformLocation(this.compProg!, 'uTime'), t);
    gl.uniform1f(gl.getUniformLocation(this.compProg!, 'uGlitch'), glitch);

    gl.bindVertexArray(this.quadVao);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }

  public dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.rafId);
    if (this.fallback) this.fallback.dispose();
  }
}
