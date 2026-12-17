import * as THREE from 'three';

const MAP_W = 540;
const MAP_H = 520;
const X_MIN = -1.75;
const X_MAX = 1.75;
const Y_MIN = -4.8;
const Y_MAX = 1.15;
const Z_NEAR = 1.5;
const Z_FAR = -1.5;

/**
 * Orthographic 540x520 SurfaceMap caching bust front depth (surfZ) via GPU render target
 * so neural networks project accurately onto any bust without CPU raycasts.
 */
export class SurfaceMap {
  private surfZ = new Float32Array(MAP_W * MAP_H);

  constructor(renderer: THREE.WebGLRenderer, bustGeo: THREE.BufferGeometry) {
    this.surfZ.fill(Number.NaN);
    this.capture(renderer, bustGeo);
  }

  private capture(renderer: THREE.WebGLRenderer, bustGeo: THREE.BufferGeometry) {
    const rt = new THREE.WebGLRenderTarget(MAP_W, MAP_H, {
      minFilter: THREE.NearestFilter,
      magFilter: THREE.NearestFilter,
      type: THREE.UnsignedByteType,
      depthBuffer: true,
    });

    const orthoCam = new THREE.OrthographicCamera(X_MIN, X_MAX, Y_MAX, Y_MIN, 0.1, 10);
    orthoCam.position.set(0, 0, 3.0);
    orthoCam.lookAt(0, 0, 0);

    const depthEncodeMat = new THREE.ShaderMaterial({
      side: THREE.FrontSide,
      vertexShader: /* glsl */ `
        varying float vZ;
        void main() {
          vZ = position.z;
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
        }
      `,
      fragmentShader: /* glsl */ `
        varying float vZ;
        void main() {
          float norm = clamp((vZ - ${Z_FAR.toFixed(2)}) / ${(Z_NEAR - Z_FAR).toFixed(2)}, 0.0, 1.0);
          float r = floor(norm * 255.0) / 255.0;
          float rem1 = norm * 255.0 - floor(norm * 255.0);
          float g = floor(rem1 * 255.0) / 255.0;
          float rem2 = rem1 * 255.0 - floor(rem1 * 255.0);
          float b = floor(rem2 * 255.0) / 255.0;
          gl_FragColor = vec4(r, g, b, 1.0);
        }
      `,
    });

    const tempScene = new THREE.Scene();
    const mesh = new THREE.Mesh(bustGeo, depthEncodeMat);
    tempScene.add(mesh);

    const prevTarget = renderer.getRenderTarget();
    const prevClear = new THREE.Color();
    renderer.getClearColor(prevClear);
    const prevAlpha = renderer.getClearAlpha();

    renderer.setRenderTarget(rt);
    renderer.setClearColor(0x000000, 0);
    renderer.clear();
    renderer.render(tempScene, orthoCam);

    const buf = new Uint8Array(MAP_W * MAP_H * 4);
    renderer.readRenderTargetPixels(rt, 0, 0, MAP_W, MAP_H, buf);

    for (let i = 0; i < MAP_W * MAP_H; i++) {
      const a = buf[i * 4 + 3];
      if (a > 0) {
        const norm = (buf[i * 4] + buf[i * 4 + 1] / 255 + buf[i * 4 + 2] / 65025) / 255;
        this.surfZ[i] = Z_FAR + norm * (Z_NEAR - Z_FAR);
      }
    }

    renderer.setRenderTarget(prevTarget);
    renderer.setClearColor(prevClear, prevAlpha);
    depthEncodeMat.dispose();
    rt.dispose();
  }

  public sampleZ(x: number, y: number, fallbackZ = 0.45): number {
    const u = (x - X_MIN) / (X_MAX - X_MIN);
    const v = (y - Y_MIN) / (Y_MAX - Y_MIN);
    if (u < 0 || u > 1 || v < 0 || v > 1) return fallbackZ;
    const px = Math.min(MAP_W - 1, Math.max(0, Math.round(u * (MAP_W - 1))));
    const py = Math.min(MAP_H - 1, Math.max(0, Math.round(v * (MAP_H - 1))));
    const z = this.surfZ[py * MAP_W + px];
    return Number.isNaN(z) ? fallbackZ : z;
  }

  public hasSurface(x: number, y: number): boolean {
    const u = (x - X_MIN) / (X_MAX - X_MIN);
    const v = (y - Y_MIN) / (Y_MAX - Y_MIN);
    if (u < 0 || u > 1 || v < 0 || v > 1) return false;
    const px = Math.min(MAP_W - 1, Math.max(0, Math.round(u * (MAP_W - 1))));
    const py = Math.min(MAP_H - 1, Math.max(0, Math.round(v * (MAP_H - 1))));
    return !Number.isNaN(this.surfZ[py * MAP_W + px]);
  }
}

/**
 * Face network: 26 roots radiating outward from CORE2 = (0, -0.12),
 * lifted slightly off skin (0.008..0.036), branching up to maxDepth = 4.
 */
export function buildFaceSynapses(surface: SurfaceMap): THREE.BufferGeometry {
  const CORE_X = 0;
  const CORE_Y = -0.12;
  const ROOTS = 26;
  const MAX_DEPTH = 4;

  const pos: number[] = [];
  const dists: number[] = [];
  const depths: number[] = [];

  let seed = 4111;
  const rnd = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };

  const growBranch = (
    x: number,
    y: number,
    angle: number,
    depth: number,
    dStart: number,
    steps: number,
    stepLen: number,
  ) => {
    if (depth > MAX_DEPTH) return;
    let cx = x;
    let cy = y;
    let ang = angle;
    let dCur = dStart;

    for (let s = 0; s < steps; s++) {
      ang += (rnd() - 0.5) * 0.42;
      const nx = cx + Math.cos(ang) * stepLen;
      const ny = cy + Math.sin(ang) * stepLen;

      if (!surface.hasSurface(nx, ny) || ny < -0.92 || ny > 0.92 || Math.abs(nx) > 0.72) break;

      const lift0 = 0.008 + Math.min(0.028, dCur * 0.028);
      const dNext = Math.min(1, dCur + stepLen / 0.85);
      const lift1 = 0.008 + Math.min(0.028, dNext * 0.028);

      const z0 = surface.sampleZ(cx, cy, 0.75) + lift0;
      const z1 = surface.sampleZ(nx, ny, 0.75) + lift1;

      pos.push(cx, cy, z0, nx, ny, z1);
      dists.push(dCur, dNext);
      depths.push(depth, depth);

      if (depth < MAX_DEPTH && s >= 2 && rnd() < 0.36) {
        const forkSign = rnd() < 0.5 ? 1 : -1;
        growBranch(
          nx,
          ny,
          ang + forkSign * (0.35 + rnd() * 0.45),
          depth + 1,
          dNext,
          Math.max(3, steps - 2),
          stepLen * 0.86,
        );
      }

      cx = nx;
      cy = ny;
      dCur = dNext;
    }
  };

  for (let i = 0; i < ROOTS; i++) {
    const baseAngle = (i / ROOTS) * Math.PI * 2 + (rnd() - 0.5) * 0.14;
    growBranch(CORE_X, CORE_Y, baseAngle, 0, 0, 8 + Math.floor(rnd() * 5), 0.068);
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('aDist', new THREE.Float32BufferAttribute(dists, 1));
  geo.setAttribute('aDepth', new THREE.Float32BufferAttribute(depths, 1));
  return geo;
}

/**
 * Throat-to-chest plexus: Symmetric left/right mirrored trunks descending from upper neck (±0.3, -0.97)
 * through throat to chest node NODE2 = (0, -2.35) + 9 radial chest spokes.
 */
export function buildVeinSynapses(surface: SurfaceMap): THREE.BufferGeometry {
  const NODE_X = 0;
  const NODE_Y = -2.35;

  const pos: number[] = [];
  const dists: number[] = [];
  const depths: number[] = [];

  let seed = 8821;
  const rnd = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };

  const addCurve = (pts: [number, number][], depth: number, distFromBottom: boolean) => {
    for (let i = 0; i < pts.length - 1; i++) {
      const [x0, y0] = pts[i];
      const [x1, y1] = pts[i + 1];
      const d0 = distFromBottom ? i / (pts.length - 1) : 1 - i / (pts.length - 1);
      const d1 = distFromBottom ? (i + 1) / (pts.length - 1) : 1 - (i + 1) / (pts.length - 1);
      const z0 = surface.sampleZ(x0, y0, 0.42) + 0.018;
      const z1 = surface.sampleZ(x1, y1, 0.42) + 0.018;
      pos.push(x0, y0, z0, x1, y1, z1);
      dists.push(d0, d1);
      depths.push(depth, depth);
    }
  };

  // Symmetric left/right mirrored trunks from NODE2=(0,-2.35) up through throat to (±0.3, -0.97)
  const trunkSteps = 22;
  for (const side of [-1, 1]) {
    const mainPts: [number, number][] = [];
    const innerPts: [number, number][] = [];
    const shoulderPts: [number, number][] = [];

    for (let i = 0; i <= trunkSteps; i++) {
      const t = i / trunkSteps; // 0 at chest node, 1 at upper neck
      const y = NODE_Y + (-0.97 - NODE_Y) * t;
      const xMain = side * (0.04 + Math.sin(t * Math.PI * 0.9) * 0.24 + t * 0.26);
      mainPts.push([xMain, y]);

      const xInner = side * (0.02 + Math.sin(t * Math.PI * 1.15) * 0.14 + t * 0.14);
      innerPts.push([xInner, y]);

      if (t < 0.72) {
        const st = t / 0.72;
        const xs = side * (0.06 + st * 0.92);
        const ys = NODE_Y + 0.25 + Math.sin(st * Math.PI) * 0.32 - st * 0.15;
        shoulderPts.push([xs, ys]);
      }
    }

    addCurve(mainPts, 0, true);
    addCurve(innerPts, 1, true);
    addCurve(shoulderPts, 2, true);

    // Secondary throat/clavicle cross-branches
    for (let b = 0; b < 5; b++) {
      const idx0 = 4 + b * 3;
      const [bx0, by0] = mainPts[Math.min(trunkSteps, idx0)];
      const sub: [number, number][] = [[bx0, by0]];
      let cx = bx0;
      let cy = by0;
      for (let s = 1; s <= 5; s++) {
        cx += side * (0.07 + rnd() * 0.05);
        cy += (rnd() - 0.35) * 0.09;
        if (!surface.hasSurface(cx, cy)) break;
        sub.push([cx, cy]);
      }
      if (sub.length >= 2) addCurve(sub, 2, true);
    }
  }

  // 9 radial chest spokes from sternum NODE2 = (0, -2.35)
  const SPOKES = 9;
  for (let i = 0; i < SPOKES; i++) {
    const ang = (i / SPOKES) * Math.PI * 2 + 0.22;
    const spokePts: [number, number][] = [];
    const segs = 10;
    for (let s = 0; s <= segs; s++) {
      const r = (s / segs) * 0.62;
      const sx = NODE_X + Math.cos(ang + Math.sin(r * 4.0) * 0.15) * r;
      const sy = NODE_Y + Math.sin(ang + Math.sin(r * 4.0) * 0.15) * r * 0.85;
      if (s > 1 && !surface.hasSurface(sx, sy)) break;
      spokePts.push([sx, sy]);
    }
    if (spokePts.length >= 2) addCurve(spokePts, 1, true);
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute('aDist', new THREE.Float32BufferAttribute(dists, 1));
  geo.setAttribute('aDepth', new THREE.Float32BufferAttribute(depths, 1));
  return geo;
}

/** Concentric plexus rings [0.075, 0.12] around sternum node. */
export function buildPlexusRings(): THREE.BufferGeometry {
  const radii = [0.075, 0.12];
  const segs = 64;
  const pos: number[] = [];
  for (const r of radii) {
    for (let i = 0; i < segs; i++) {
      const a0 = (i / segs) * Math.PI * 2;
      const a1 = ((i + 1) / segs) * Math.PI * 2;
      if (i % 5 === 0) continue; // segmented cybernetic ring
      pos.push(Math.cos(a0) * r, Math.sin(a0) * r, 0, Math.cos(a1) * r, Math.sin(a1) * r, 0);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  return geo;
}
