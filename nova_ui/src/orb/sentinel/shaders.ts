import * as THREE from 'three';
import { CORE_REST, PIVOT, type SentinelPalette } from './constants';

export const BURSTS = 10;

export const DEFORM_GLSL = /* glsl */ `
uniform vec3 uPivot;
uniform float uYaw;
uniform float uPitch;
uniform float uRoll;
uniform float uBreath;

float headW(float y) {
  return smoothstep(-1.4, -0.75, y);
}

vec3 deform(vec3 p) {
  float chestW = (1.0 - smoothstep(-2.4, -1.45, p.y)) * smoothstep(-4.7, -2.7, p.y);
  p.x *= 1.0 + uBreath * 0.012 * chestW;
  p.y += uBreath * 0.016 * chestW;
  p.z += uBreath * 0.024 * chestW * (p.z > 0.0 ? 1.0 : 0.35);

  float hw = headW(p.y);
  if (hw > 0.0001) {
    float ay = uYaw * hw;
    float ap = uPitch * hw;
    float ar = uRoll * hw;
    vec3 r = p - uPivot;

    float cr = cos(ar), sr = sin(ar);
    r.xy = vec2(r.x * cr - r.y * sr, r.x * sr + r.y * cr);

    float cp = cos(ap), sp = sin(ap);
    r.yz = vec2(r.y * cp - r.z * sp, r.y * sp + r.z * cp);

    float cy = cos(ay), sy = sin(ay);
    r.xz = vec2(r.x * cy + r.z * sy, -r.x * sy + r.z * cy);

    p = r + uPivot;
  }
  return p;
}
`;

export const NOISE_GLSL = /* glsl */ `
float hash21(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}

float vnoise(vec2 p) {
  vec2 i = floor(p);
  vec2 f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  float a = hash21(i);
  float b = hash21(i + vec2(1.0, 0.0));
  float c = hash21(i + vec2(0.0, 1.0));
  float d = hash21(i + vec2(1.0, 1.0));
  return mix(mix(a, b, f.x), mix(c, d, f.x), f.y);
}

float fbm2(vec2 p) {
  float v = 0.0;
  float a = 0.5;
  for (int i = 0; i < 4; i++) {
    v += a * vnoise(p);
    p = p * 2.03 + vec2(17.1, 31.7);
    a *= 0.5;
  }
  return v;
}
`;

export const HEAT_GLSL = /* glsl */ `
uniform vec3 uCoreRest;
uniform float uCore;
uniform vec3 uColDeep;
uniform vec3 uColOrange;
uniform vec3 uColAmber;
uniform vec3 uColWhite;

float coreHeat(vec3 p) {
  vec3 d = p - uCoreRest;
  d.y *= 1.15;
  d.x *= 1.08;
  float r2 = dot(d.xy, d.xy);
  float front = smoothstep(0.18, 0.72, p.z);
  float g = exp(-r2 * 4.2) * front;
  return 1.35 * (1.0 - exp(-uCore * g * 0.95));
}

vec3 heatRamp(float t) {
  float k = clamp(t, 0.0, 1.35);
  vec3 c = mix(uColDeep, uColOrange, smoothstep(0.05, 0.42, k));
  c = mix(c, uColAmber, smoothstep(0.38, 0.80, k));
  c = mix(c, uColWhite, smoothstep(0.75, 1.25, k));
  return c;
}
`;

export interface SharedBustUniforms {
  uPivot: { value: THREE.Vector3 };
  uYaw: { value: number };
  uPitch: { value: number };
  uRoll: { value: number };
  uBreath: { value: number };
  uTime: { value: number };
  uCoreRest: { value: THREE.Vector3 };
  uCore: { value: number };
  uColDeep: { value: THREE.Color };
  uColBright: { value: THREE.Color };
  uColCrimson: { value: THREE.Color };
  uColWhite: { value: THREE.Color };
  uColAmber: { value: THREE.Color };
  uColOrange: { value: THREE.Color };
  uColGold: { value: THREE.Color };
}

export function createSharedBustUniforms(palette: SentinelPalette): SharedBustUniforms {
  return {
    uPivot: { value: PIVOT.clone() },
    uYaw: { value: 0 },
    uPitch: { value: 0 },
    uRoll: { value: 0 },
    uBreath: { value: 0 },
    uTime: { value: 0 },
    uCoreRest: { value: CORE_REST.clone() },
    uCore: { value: 0.45 },
    uColDeep: { value: palette.deep.clone() },
    uColBright: { value: palette.bright.clone() },
    uColCrimson: { value: palette.crimson.clone() },
    uColWhite: { value: palette.white.clone() },
    uColAmber: { value: palette.amber.clone() },
    uColOrange: { value: palette.orange.clone() },
    uColGold: { value: palette.gold.clone() },
  };
}

export function createDepthMat(shared: SharedBustUniforms): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    colorWrite: false,
    depthWrite: true,
    side: THREE.DoubleSide,
    polygonOffset: true,
    polygonOffsetFactor: 1,
    polygonOffsetUnits: 2,
    uniforms: shared as unknown as Record<string, THREE.IUniform>,
    vertexShader: /* glsl */ `
      ${DEFORM_GLSL}
      void main() {
        vec3 p = deform(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      void main() {
        gl_FragColor = vec4(0.0);
      }
    `,
  });
}

export function createFillMat(shared: SharedBustUniforms): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.FrontSide,
    uniforms: shared as unknown as Record<string, THREE.IUniform>,
    vertexShader: /* glsl */ `
      ${DEFORM_GLSL}
      varying vec3 vRestPos;
      varying vec3 vNormView;
      varying vec3 vViewPos;
      void main() {
        vRestPos = position;
        vec3 p = deform(position);
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        vViewPos = -mv.xyz;
        vNormView = normalize(normalMatrix * normal);
        gl_Position = projectionMatrix * mv;
      }
    `,
    fragmentShader: /* glsl */ `
      ${HEAT_GLSL}
      uniform vec3 uColCrimson;
      varying vec3 vRestPos;
      varying vec3 vNormView;
      varying vec3 vViewPos;
      void main() {
        vec3 n = normalize(vNormView);
        vec3 v = normalize(vViewPos);
        float facing = clamp(dot(n, v), 0.0, 1.0);
        float fres = pow(1.0 - facing, 2.2);
        float h = coreHeat(vRestPos);
        vec3 bodyGlow = uColCrimson * (0.04 + fres * 0.14);
        vec3 faceGlow = heatRamp(h) * (h * 0.32);
        gl_FragColor = vec4(bodyGlow + faceGlow, 1.0);
      }
    `,
  });
}

export function createDustLayerMat(
  palette: SentinelPalette,
  size: number,
  alpha: number,
  softBokeh: boolean,
): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 },
      uSize: { value: size },
      uAlpha: { value: alpha },
      uColBright: { value: palette.bright.clone() },
      uColGold: { value: palette.gold.clone() },
    },
    vertexShader: /* glsl */ `
      attribute vec3 aAttr; // x: speed, y: phase, z: colorMix (gold vs red)
      uniform float uTime;
      uniform float uSize;
      varying float vMix;
      varying float vAlpha;
      varying float vCoc;
      void main() {
        vMix = aAttr.z;
        vec3 p = position;
        float rise = mod(p.y + 8.0 + uTime * aAttr.x, 16.0) - 8.0;
        p.y = rise;
        p.x += sin(uTime * 0.45 + aAttr.y * 6.2831) * 0.35;
        p.z += cos(uTime * 0.35 + aAttr.y * 4.17) * 0.25;
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        float dist = -mv.z;
        float coc = clamp(abs(dist - 8.2) * 0.18, 0.15, 1.0);
        vCoc = coc;
        vAlpha = smoothstep(14.5, 9.0, dist) * (0.45 + 0.55 * sin(uTime * 1.1 + aAttr.y * 12.0));
        gl_Position = projectionMatrix * mv;
        gl_PointSize = uSize * (softScale(dist, coc));
      }
      float softScale(float d, float c) {
        return (11.0 / max(1.0, d)) * (1.0 + c * 0.85);
      }
    `.replace(
      'gl_PointSize = uSize * (softScale(dist, coc));',
      'gl_PointSize = uSize * (11.0 / max(1.0, dist)) * (1.0 + coc * 0.85);',
    ).replace(
      `float softScale(float d, float c) {
        return (11.0 / max(1.0, d)) * (1.0 + c * 0.85);
      }`,
      '',
    ),
    fragmentShader: /* glsl */ `
      uniform float uAlpha;
      uniform vec3 uColBright;
      uniform vec3 uColGold;
      varying float vMix;
      varying float vAlpha;
      varying float vCoc;
      void main() {
        vec2 c = gl_PointCoord - 0.5;
        float r = length(c) * 2.0;
        if (r > 1.0) discard;
        float falloff = ${softBokeh ? 'smoothstep(1.0, 0.05, r) * 0.8' : 'pow(1.0 - r, 2.0)'};
        vec3 col = mix(uColBright, uColGold, vMix);
        gl_FragColor = vec4(col, falloff * uAlpha * vAlpha * (1.0 - vCoc * 0.35));
      }
    `,
  });
}

export function createFogLayerMat(
  palette: SentinelPalette,
  intensity: number,
  scale: number,
): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 },
      uI: { value: intensity },
      uScale: { value: scale },
      uColDeep: { value: palette.deep.clone() },
      uColCrimson: { value: palette.crimson.clone() },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      ${NOISE_GLSL}
      uniform float uTime;
      uniform float uI;
      uniform float uScale;
      uniform vec3 uColDeep;
      uniform vec3 uColCrimson;
      varying vec2 vUv;
      void main() {
        vec2 p = vUv * (uScale * 10.0);
        float n1 = fbm2(p + vec2(uTime * 0.04, -uTime * 0.02));
        float n2 = fbm2(p * 1.8 - vec2(uTime * 0.03, uTime * 0.015));
        float valley = smoothstep(0.95, 0.05, vUv.y);
        float edge = smoothstep(0.0, 0.25, vUv.x) * smoothstep(1.0, 0.75, vUv.x);
        float f = pow(n1 * n2 * 1.8, 1.3) * valley * edge * uI;
        vec3 col = mix(uColDeep, uColCrimson, n2);
        gl_FragColor = vec4(col * f * 2.0, clamp(f, 0.0, 0.55));
      }
    `,
  });
}

export function createWavesMat(palette: SentinelPalette): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 },
      uEnergy: { value: 0.2 },
      uColBright: { value: palette.bright.clone() },
      uColCrimson: { value: palette.crimson.clone() },
    },
    vertexShader: /* glsl */ `
      attribute float aAngle;
      attribute float aRadius;
      varying float vA;
      varying float vR;
      void main() {
        vA = aAngle;
        vR = aRadius;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        gl_PointSize = 1.65;
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uEnergy;
      uniform vec3 uColBright;
      uniform vec3 uColCrimson;
      varying float vA;
      varying float vR;
      void main() {
        vec2 c = gl_PointCoord - 0.5;
        if (dot(c, c) > 0.25) discard;
        float side = pow(abs(cos(vA)), 1.35);
        float pulse = 0.45 + 0.55 * sin(vR * 1.3 - uTime * 1.4);
        float dotGap = step(0.18, fract(vA * 22.0));
        float a = side * pulse * dotGap * (0.14 + uEnergy * 0.24);
        vec3 col = mix(uColCrimson, uColBright, pulse);
        gl_FragColor = vec4(col, a);
      }
    `,
  });
}

export function createMountainMat(palette: SentinelPalette): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 },
      uEnergy: { value: 0.2 },
      uColDeep: { value: palette.deep.clone() },
      uColBright: { value: palette.bright.clone() },
    },
    vertexShader: /* glsl */ `
      attribute float aHeight;
      varying float vH;
      varying float vDist;
      void main() {
        vH = aHeight;
        vec4 mv = modelViewMatrix * vec4(position, 1.0);
        vDist = -mv.z;
        gl_Position = projectionMatrix * mv;
        gl_PointSize = (1.35 + aHeight * 1.35) * (9.5 / max(2.0, vDist));
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uEnergy;
      uniform vec3 uColDeep;
      uniform vec3 uColBright;
      varying float vH;
      varying float vDist;
      void main() {
        vec2 c = gl_PointCoord - 0.5;
        float d = dot(c, c);
        if (d > 0.25) discard;
        float soft = 1.0 - d * 4.0;
        float fade = smoothstep(24.0, 7.0, vDist);
        vec3 col = mix(uColDeep, uColBright, smoothstep(0.12, 0.85, vH));
        float a = (0.18 + vH * 0.52 + uEnergy * 0.16) * fade * soft;
        gl_FragColor = vec4(col, a);
      }
    `,
  });
}

export function createRiverMat(palette: SentinelPalette): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 },
      uEnergy: { value: 0.2 },
      uColOrange: { value: palette.orange.clone() },
      uColAmber: { value: palette.amber.clone() },
      uColWhite: { value: palette.white.clone() },
    },
    vertexShader: /* glsl */ `
      attribute float aFlow;
      attribute float aBranch;
      varying float vFlow;
      varying float vBranch;
      void main() {
        vFlow = aFlow;
        vBranch = aBranch;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      ${NOISE_GLSL}
      uniform float uTime;
      uniform float uEnergy;
      uniform vec3 uColOrange;
      uniform vec3 uColAmber;
      uniform vec3 uColWhite;
      varying float vFlow;
      varying float vBranch;
      void main() {
        float charge = 0.5 + 0.5 * sin(vFlow * 16.0 - uTime * 3.8 + vBranch * 9.0);
        float bucket = floor(uTime * 3.4 + vBranch * 23.0);
        float strike = step(0.985, hash21(vec2(bucket, vBranch * 37.0)));
        float bright = pow(charge, 2.2) * (0.35 + uEnergy * 0.55) + strike * 1.4;
        vec3 col = mix(uColOrange, uColAmber, charge);
        col = mix(col, uColWhite, clamp(strike * 0.95 + pow(charge, 5.0) * 0.45, 0.0, 1.0));
        gl_FragColor = vec4(col, clamp(0.14 + bright * 0.68, 0.0, 0.98));
      }
    `,
  });
}

export function createContourMat(shared: SharedBustUniforms): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      ...(shared as unknown as Record<string, THREE.IUniform>),
      uRipple: { value: 0 },
      uRipplePhase: { value: 0 },
      uEnergy: { value: 0.2 },
      uBands: { value: new THREE.Vector4(0, 0, 0, 0) },
    },
    vertexShader: /* glsl */ `
      ${DEFORM_GLSL}
      ${HEAT_GLSL}
      attribute vec3 aNormal;
      attribute vec4 aContour; // x: lineWeight, y: maskHead, z: bandIdx, w: seed
      uniform float uTime;
      uniform float uRipple;
      uniform float uRipplePhase;
      uniform float uEnergy;
      uniform vec4 uBands;
      varying float vHeat;
      varying float vFres;
      varying float vLine;
      varying float vBandBoost;

      void main() {
        vec3 base = position;
        vec3 norm = normalize(aNormal);

        float dc = length(base.xy - uCoreRest.xy);
        float front = smoothstep(0.12, 0.72, base.z);
        float gFace = exp(-dc * dc * 3.8) * front;

        // 4-band speech waveform displacement inside the face glow
        float bIdx = aContour.z;
        float bVal = bIdx < 0.5 ? uBands.x : (bIdx < 1.5 ? uBands.y : (bIdx < 2.5 ? uBands.z : uBands.w));
        float waveDisp = sin(base.x * 22.0 + base.y * 14.0 + uTime * 16.0) * bVal * gFace * 0.042;
        float rippleWave = sin(dc * 15.0 - uRipplePhase) * uRipple * gFace * 0.025;
        base += norm * (waveDisp + rippleWave);

        vec3 p = deform(base);
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        vec3 nView = normalize(normalMatrix * norm);
        vec3 vDir = normalize(-mv.xyz);
        float facing = clamp(dot(nView, vDir), 0.0, 1.0);

        vFres = pow(1.0 - facing, 2.0);
        vHeat = coreHeat(base);
        vLine = aContour.x;
        vBandBoost = bVal * gFace;

        gl_Position = projectionMatrix * mv;
        gl_PointSize = (1.15 + vFres * 0.85 + vHeat * 0.75 + vBandBoost * 1.1) * (8.4 / max(1.0, -mv.z));
      }
    `,
    fragmentShader: /* glsl */ `
      ${HEAT_GLSL}
      uniform vec3 uColBright;
      uniform vec3 uColCrimson;
      uniform float uEnergy;
      varying float vHeat;
      varying float vFres;
      varying float vLine;
      varying float vBandBoost;

      void main() {
        vec2 c = gl_PointCoord - 0.5;
        float d = dot(c, c);
        if (d > 0.25) discard;
        float soft = 1.0 - d * 4.0;
        vec3 baseCol = mix(uColCrimson, uColBright, clamp(vFres * 0.85 + vLine * 0.35, 0.0, 1.0));
        vec3 hotCol = heatRamp(vHeat + vBandBoost * 0.65);
        vec3 col = mix(baseCol, hotCol, clamp(vHeat * 0.92 + vBandBoost * 0.5, 0.0, 1.0));
        float alpha = (0.20 + vLine * 0.36 + vFres * 0.44 + vHeat * 0.48 + uEnergy * 0.14) * soft;
        gl_FragColor = vec4(col, clamp(alpha, 0.0, 0.98));
      }
    `,
  });
}

export function createDispersionSparkMat(shared: SharedBustUniforms): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      ...(shared as unknown as Record<string, THREE.IUniform>),
      uEnergy: { value: 0.25 },
    },
    vertexShader: /* glsl */ `
      ${DEFORM_GLSL}
      attribute vec3 aNormal;
      attribute vec4 aSpark; // x: phase, y: speed, z: colorMix (gold 12%), w: reach
      uniform float uTime;
      uniform float uEnergy;
      varying float vMix;
      varying float vAlpha;
      void main() {
        vMix = aSpark.z;
        float life = fract(aSpark.x + uTime * aSpark.y * (0.45 + uEnergy * 1.1));
        vec3 curl = vec3(
          sin(position.y * 5.0 + uTime * 1.9 + aSpark.x * 6.28),
          cos(position.x * 4.2 + uTime * 1.4),
          sin(position.z * 5.5 + uTime * 1.7)
        ) * 0.06 * life;
        vec3 p = position + normalize(aNormal) * (life * aSpark.w * (0.55 + uEnergy * 0.8)) + curl;
        p = deform(p);
        vec4 mv = modelViewMatrix * vec4(p, 1.0);
        vAlpha = sin(life * 3.1415926) * (0.35 + uEnergy * 0.55);
        gl_Position = projectionMatrix * mv;
        gl_PointSize = (1.1 + (1.0 - life) * 1.4) * (8.5 / max(1.0, -mv.z));
      }
    `,
    fragmentShader: /* glsl */ `
      uniform vec3 uColBright;
      uniform vec3 uColGold;
      varying float vMix;
      varying float vAlpha;
      void main() {
        vec2 c = gl_PointCoord - 0.5;
        float d = dot(c, c);
        if (d > 0.25) discard;
        vec3 col = mix(uColBright, uColGold, vMix);
        gl_FragColor = vec4(col, (1.0 - d * 4.0) * vAlpha);
      }
    `,
  });
}

export function createSynapseMat(shared: SharedBustUniforms): THREE.ShaderMaterial {
  const bursts = new Float32Array(BURSTS);
  const dirs = new Float32Array(BURSTS);
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      ...(shared as unknown as Record<string, THREE.IUniform>),
      uBursts: { value: bursts },
      uBurstDirs: { value: dirs },
      uFire: { value: 0 },
      uBaseGlow: { value: 0.22 },
    },
    vertexShader: /* glsl */ `
      ${DEFORM_GLSL}
      attribute float aDist;
      attribute float aDepth;
      varying float vDist;
      varying float vDepth;
      void main() {
        vDist = aDist;
        vDepth = aDepth;
        vec3 p = deform(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      ${NOISE_GLSL}
      uniform float uTime;
      uniform float uBursts[${BURSTS}];
      uniform float uBurstDirs[${BURSTS}];
      uniform float uFire;
      uniform float uBaseGlow;
      uniform vec3 uColDeep;
      uniform vec3 uColAmber;
      uniform vec3 uColGold;
      uniform vec3 uColWhite;
      varying float vDist;
      varying float vDepth;

      void main() {
        float pulse = 0.0;
        for (int i = 0; i < ${BURSTS}; i++) {
          float b = uBursts[i];
          if (b >= 0.0) {
            float d = abs(vDist - b);
            float w = exp(-d * d * 55.0);
            pulse = max(pulse, w);
          }
        }
        float flicker = 0.8 + 0.2 * hash21(vec2(floor(uTime * 24.0), vDist * 19.0));
        float base = uBaseGlow * (1.0 - vDepth * 0.16);
        float glow = base + pulse * 1.15 + uFire * flicker * 0.55 * (0.4 + 0.6 * sin(vDist * 14.0 - uTime * 9.0));
        vec3 col = mix(uColDeep, uColGold, smoothstep(0.05, 0.55, glow));
        col = mix(col, uColAmber, smoothstep(0.45, 0.95, glow));
        col = mix(col, uColWhite, smoothstep(0.9, 1.45, glow));
        gl_FragColor = vec4(col, clamp(glow * 0.85, 0.06, 0.98));
      }
    `,
  });
}

export function createHazeSpriteMat(palette: SentinelPalette): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 },
      uIntensity: { value: 0.45 },
      uColDeep: { value: palette.deep.clone() },
      uColOrange: { value: palette.orange.clone() },
      uColAmber: { value: palette.amber.clone() },
      uColWhite: { value: palette.white.clone() },
    },
    vertexShader: /* glsl */ `
      varying vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      ${NOISE_GLSL}
      uniform float uTime;
      uniform float uIntensity;
      uniform vec3 uColDeep;
      uniform vec3 uColOrange;
      uniform vec3 uColAmber;
      uniform vec3 uColWhite;
      varying vec2 vUv;
      void main() {
        vec2 p = (vUv - 0.5) * 2.0;
        float r = length(p);
        if (r > 1.0) discard;
        float n = fbm2(p * 2.4 + vec2(uTime * 0.28, -uTime * 0.22));
        float g = exp(-r * r * 3.6) * (0.72 + 0.48 * n) * smoothstep(1.0, 0.25, r);
        float k = g * uIntensity;
        vec3 col = mix(uColDeep, uColOrange, smoothstep(0.05, 0.4, k));
        col = mix(col, uColAmber, smoothstep(0.35, 0.78, k));
        col = mix(col, uColWhite, smoothstep(0.75, 1.25, k));
        gl_FragColor = vec4(col, clamp(k * 0.85, 0.0, 0.95));
      }
    `,
  });
}

export function createRadarMat(palette: SentinelPalette): THREE.ShaderMaterial {
  return new THREE.ShaderMaterial({
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    uniforms: {
      uTime: { value: 0 },
      uRadarAlpha: { value: 0 },
      uColBright: { value: palette.bright.clone() },
      uColGold: { value: palette.gold.clone() },
      uColWhite: { value: palette.white.clone() },
    },
    vertexShader: /* glsl */ `
      attribute float aAngle;
      attribute float aRing;
      varying float vA;
      varying float vRing;
      void main() {
        vA = aAngle;
        vRing = aRing;
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      uniform float uTime;
      uniform float uRadarAlpha;
      uniform vec3 uColBright;
      uniform vec3 uColGold;
      uniform vec3 uColWhite;
      varying float vA;
      varying float vRing;
      void main() {
        if (uRadarAlpha <= 0.005) discard;
        float dir = mod(vRing, 2.0) < 0.5 ? 1.0 : -1.0;
        float rot = vA + uTime * (0.45 + vRing * 0.14) * dir;
        float seg = step(0.18, fract((rot / 6.2831853) * (3.0 + vRing)));
        float scan = exp(-pow(mod(rot - uTime * 1.8 * dir + 6.2831853, 6.2831853), 2.0) * 1.8);
        vec3 col = mix(uColBright, uColGold, scan * 0.7);
        col = mix(col, uColWhite, pow(scan, 2.4) * 0.6);
        float a = uRadarAlpha * (0.25 * seg + 0.75 * scan);
        gl_FragColor = vec4(col, clamp(a, 0.0, 0.95));
      }
    `,
  });
}
