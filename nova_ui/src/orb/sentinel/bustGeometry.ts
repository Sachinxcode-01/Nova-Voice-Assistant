import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { mergeGeometries, mergeVertices } from 'three/examples/jsm/utils/BufferGeometryUtils.js';

/** Solve 6x6 linear system Ax = b via partial-pivot Gaussian elimination. */
function solve6x6(A: number[][], b: number[]): number[] | null {
  const n = 6;
  const M = A.map((row, i) => [...row, b[i]]);
  for (let col = 0; col < n; col++) {
    let piv = col;
    for (let r = col + 1; r < n; r++) {
      if (Math.abs(M[r][col]) > Math.abs(M[piv][col])) piv = r;
    }
    if (Math.abs(M[piv][col]) < 1e-10) return null;
    if (piv !== col) [M[col], M[piv]] = [M[piv], M[col]];
    const diag = M[col][col];
    for (let j = col; j <= n; j++) M[col][j] /= diag;
    for (let r = 0; r < n; r++) {
      if (r === col) continue;
      const f = M[r][col];
      for (let j = col; j <= n; j++) M[r][j] -= f * M[col][j];
    }
  }
  return M.map((row) => row[n]);
}

function buildAdjacency(vertCount: number, index: THREE.BufferAttribute): Set<number>[] {
  const adj: Set<number>[] = Array.from({ length: vertCount }, () => new Set<number>());
  for (let i = 0; i < index.count; i += 3) {
    const a = index.getX(i);
    const b = index.getX(i + 1);
    const c = index.getX(i + 2);
    adj[a].add(b); adj[a].add(c);
    adj[b].add(a); adj[b].add(c);
    adj[c].add(a); adj[c].add(b);
  }
  return adj;
}

/**
 * Fit quadratic height caps (basis = [1, u, v, u^2, uv, v^2]) around face and ears,
 * untangle interior UVs via 1,500-iteration Tutte harmonic embedding, blend cleanly,
 * and run 15 iterations of umbrella Laplacian smoothing on cap seams.
 */
function featurelessLPS(geo: THREE.BufferGeometry): THREE.BufferGeometry {
  const pos = geo.getAttribute('position') as THREE.BufferAttribute;
  const idx = geo.getIndex();
  if (!idx) return geo;

  const vCount = pos.count;
  const adj = buildAdjacency(vCount, idx);

  interface CapSpec {
    inMask: (x: number, y: number, z: number) => boolean;
    uvOf: (x: number, y: number, z: number) => [number, number];
    heightOf: (x: number, y: number, z: number) => number;
    applyHeight: (i: number, h: number, blend: number) => void;
  }

  const caps: CapSpec[] = [
    // Face cap (eyes + nose + mouth)
    {
      inMask: (x, y, z) => z > 0.25 && Math.abs(x) < 0.44 && y > -0.60 && y < 0.46,
      uvOf: (x, y) => [x, y],
      heightOf: (_x, _y, z) => z,
      applyHeight: (i, h, blend) => {
        const curZ = pos.getZ(i);
        pos.setZ(i, curZ * (1 - blend) + h * blend);
      },
    },
    // Left ear cap
    {
      inMask: (x, y, z) => x < -0.44 && y > -0.34 && y < 0.34 && z > -0.26 && z < 0.22,
      uvOf: (_x, y, z) => [z, y],
      heightOf: (x) => -x,
      applyHeight: (i, h, blend) => {
        const curX = pos.getX(i);
        pos.setX(i, curX * (1 - blend) + (-h) * blend);
      },
    },
    // Right ear cap
    {
      inMask: (x, y, z) => x > 0.44 && y > -0.34 && y < 0.34 && z > -0.26 && z < 0.22,
      uvOf: (_x, y, z) => [z, y],
      heightOf: (x) => x,
      applyHeight: (i, h, blend) => {
        const curX = pos.getX(i);
        pos.setX(i, curX * (1 - blend) + h * blend);
      },
    },
  ];

  const seamSet = new Set<number>();

  for (const cap of caps) {
    const inside = new Uint8Array(vCount);
    for (let i = 0; i < vCount; i++) {
      if (cap.inMask(pos.getX(i), pos.getY(i), pos.getZ(i))) inside[i] = 1;
    }

    const interior: number[] = [];
    const boundary: number[] = [];
    for (let i = 0; i < vCount; i++) {
      if (!inside[i]) continue;
      let onBorder = false;
      for (const nb of adj[i]) {
        if (!inside[nb]) {
          onBorder = true;
          break;
        }
      }
      if (onBorder) {
        boundary.push(i);
        seamSet.add(i);
      } else {
        interior.push(i);
      }
    }
    if (interior.length < 6 || boundary.length < 6) continue;

    // Tutte harmonic UV embedding (1,500 relaxation iterations)
    const uArr = new Float64Array(vCount);
    const vArr = new Float64Array(vCount);
    for (let i = 0; i < vCount; i++) {
      const [u, v] = cap.uvOf(pos.getX(i), pos.getY(i), pos.getZ(i));
      uArr[i] = u;
      vArr[i] = v;
    }
    for (let it = 0; it < 1500; it++) {
      for (const vi of interior) {
        const nbrs = adj[vi];
        if (nbrs.size === 0) continue;
        let su = 0;
        let sv = 0;
        for (const nb of nbrs) {
          su += uArr[nb];
          sv += vArr[nb];
        }
        uArr[vi] = su / nbrs.size;
        vArr[vi] = sv / nbrs.size;
      }
    }

    // Collect boundary + 1-ring exterior collar for quadratic cap fit
    const collar = new Set<number>(boundary);
    for (const bi of boundary) {
      for (const nb of adj[bi]) {
        if (!inside[nb]) {
          collar.add(nb);
          seamSet.add(nb);
        }
      }
    }

    const A = Array.from({ length: 6 }, () => new Array(6).fill(0));
    const bVec = new Array(6).fill(0);
    for (const ci of collar) {
      const u = uArr[ci];
      const v = vArr[ci];
      const h = cap.heightOf(pos.getX(ci), pos.getY(ci), pos.getZ(ci));
      const basis = [1, u, v, u * u, u * v, v * v];
      for (let r = 0; r < 6; r++) {
        bVec[r] += basis[r] * h;
        for (let c = 0; c < 6; c++) A[r][c] += basis[r] * basis[c];
      }
    }
    for (let d = 0; d < 6; d++) A[d][d] += 1e-6;
    const coeff = solve6x6(A, bVec);
    if (!coeff) continue;

    // Harmonic depth weight so cap seam blends smoothly
    const depthW = new Float64Array(vCount);
    for (const vi of interior) depthW[vi] = 1.0;
    for (let it = 0; it < 20; it++) {
      for (const vi of interior) {
        const nbrs = adj[vi];
        if (nbrs.size === 0) continue;
        let s = 0;
        for (const nb of nbrs) s += depthW[nb];
        depthW[vi] = s / nbrs.size;
      }
    }

    for (const vi of interior) {
      const u = uArr[vi];
      const v = vArr[vi];
      const hFit =
        coeff[0] +
        coeff[1] * u +
        coeff[2] * v +
        coeff[3] * u * u +
        coeff[4] * u * v +
        coeff[5] * v * v;
      const blend = Math.min(1, Math.max(0.35, depthW[vi] * 1.45));
      cap.applyHeight(vi, hFit, blend);
    }
  }

  // 15 iterations of umbrella Laplacian smoothing on cap seams
  const seamList = Array.from(seamSet);
  const tmp = new Float32Array(vCount * 3);
  for (let it = 0; it < 15; it++) {
    tmp.set(pos.array as Float32Array);
    for (const vi of seamList) {
      const nbrs = adj[vi];
      if (nbrs.size === 0) continue;
      let sx = 0, sy = 0, sz = 0;
      for (const nb of nbrs) {
        sx += tmp[nb * 3];
        sy += tmp[nb * 3 + 1];
        sz += tmp[nb * 3 + 2];
      }
      const inv = 1 / nbrs.size;
      const alpha = 0.45;
      pos.setXYZ(
        vi,
        tmp[vi * 3] * (1 - alpha) + sx * inv * alpha,
        tmp[vi * 3 + 1] * (1 - alpha) + sy * inv * alpha,
        tmp[vi * 3 + 2] * (1 - alpha) + sz * inv * alpha,
      );
    }
  }

  return geo;
}

/** Clip geometry at y >= yMin and extrude a 90-row superellipse torso smoothly to y = -4.7. */
function clipAndExtrudeTorso(headGeo: THREE.BufferGeometry): THREE.BufferGeometry {
  const pos = headGeo.getAttribute('position') as THREE.BufferAttribute;
  const idx = headGeo.getIndex()!;
  const yCut = -0.94;

  // Remap kept vertices (y >= yCut)
  const keepMap = new Int32Array(pos.count).fill(-1);
  const verts: number[] = [];
  for (let i = 0; i < pos.count; i++) {
    if (pos.getY(i) >= yCut) {
      keepMap[i] = verts.length / 3;
      verts.push(pos.getX(i), pos.getY(i), pos.getZ(i));
    }
  }

  const indices: number[] = [];
  for (let i = 0; i < idx.count; i += 3) {
    const a = keepMap[idx.getX(i)];
    const b = keepMap[idx.getX(i + 1)];
    const c = keepMap[idx.getX(i + 2)];
    if (a >= 0 && b >= 0 && c >= 0) {
      indices.push(a, b, c);
    }
  }

  // Sample neck cross-section around yCut to anchor the 90-row torso loft smoothly
  const segs = 128;
  const rows = 90;
  const yTop = yCut + 0.04;
  const yBot = -4.7;

  // Measure actual neck profile near y = -0.94
  const neckRadii = new Float32Array(segs).fill(0.41);
  const neckCenterZ = -0.08;
  const sums = new Float32Array(segs);
  const counts = new Uint16Array(segs);
  for (let i = 0; i < pos.count; i++) {
    const yy = pos.getY(i);
    if (yy >= yCut - 0.08 && yy <= yCut + 0.14) {
      const x = pos.getX(i);
      const z = pos.getZ(i) - neckCenterZ;
      const r = Math.hypot(x, z);
      const ang = ((Math.atan2(z, x) % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2);
      const bin = Math.min(segs - 1, Math.floor((ang / (Math.PI * 2)) * segs));
      sums[bin] += r;
      counts[bin]++;
    }
  }
  for (let s = 0; s < segs; s++) {
    if (counts[s] > 0) neckRadii[s] = Math.max(0.32, Math.min(0.55, sums[s] / counts[s]));
  }
  // Smooth neck radii ring
  for (let pass = 0; pass < 4; pass++) {
    const copy = neckRadii.slice();
    for (let s = 0; s < segs; s++) {
      neckRadii[s] = 0.25 * copy[(s - 1 + segs) % segs] + 0.5 * copy[s] + 0.25 * copy[(s + 1) % segs];
    }
  }

  const baseIdx = verts.length / 3;
  for (let r = 0; r < rows; r++) {
    const t = r / (rows - 1); // 0 at yTop (-0.90), 1 at yBot (-4.7)
    const y = yTop + (yBot - yTop) * t;

    // Slim neck around y = -1.13, ~37 deg trapezius slope, rounded deltoids, arms
    const slimNeck = Math.exp(-Math.pow((y + 1.13) / 0.26, 2)) * 0.055;
    const trapT = Math.max(0, Math.min(1, (-1.22 - y) / 0.86)); // ~37° slope over 0.86 height
    const trapSmooth = trapT * trapT * (3 - 2 * trapT);
    const deltoid = Math.exp(-Math.pow((y + 2.15) / 0.62, 2)) * 0.22;
    const armFade = y < -2.2 ? Math.max(0.84, 1 - (-2.2 - y) * 0.055) : 1.0;

    const rx = (0.41 - slimNeck + trapSmooth * 0.92 + deltoid) * armFade;
    const rz = (0.37 - slimNeck * 0.8 + trapSmooth * 0.34 + deltoid * 0.22) * (y < -2.4 ? 0.96 : 1.0);
    const zCenter = neckCenterZ + trapSmooth * 0.12;
    const expN = 2.0 + trapSmooth * 0.6;

    for (let s = 0; s < segs; s++) {
      const ang = (s / segs) * Math.PI * 2;
      const ca = Math.cos(ang);
      const sa = Math.sin(ang);
      const seX = Math.sign(ca) * Math.pow(Math.abs(ca), 2 / expN);
      const seZ = Math.sign(sa) * Math.pow(Math.abs(sa), 2 / expN);

      const blendScan = Math.max(0, 1 - t * 6.5);
      const targetR = neckRadii[s];
      const px = seX * (rx * (1 - blendScan) + targetR * blendScan);
      const pz = zCenter + seZ * (rz * (1 - blendScan) + targetR * 0.92 * blendScan);

      // Subtle clavicle + chest sternum relief on front
      const front = Math.max(0, sa);
      const chestBulge = Math.exp(-Math.pow((y + 2.35) / 0.72, 2)) * front * 0.09;
      verts.push(px, y, pz + chestBulge);
    }
  }

  for (let r = 0; r < rows - 1; r++) {
    for (let s = 0; s < segs; s++) {
      const sNext = (s + 1) % segs;
      const a = baseIdx + r * segs + s;
      const b = baseIdx + r * segs + sNext;
      const c = baseIdx + (r + 1) * segs + s;
      const d = baseIdx + (r + 1) * segs + sNext;
      indices.push(a, c, b, b, c, d);
    }
  }

  const out = new THREE.BufferGeometry();
  out.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
  out.setIndex(indices);
  out.computeVertexNormals();
  return out;
}

/** Procedural fallback bust: buildHead (170x192, n=2.3) + buildNeck + buildTorso (110x168, n=2.4). */
export function buildFallbackBustGeo(): THREE.BufferGeometry {
  const parts: THREE.BufferGeometry[] = [];

  // 1. buildHead(): 170x192 superellipse loft (n=2.3, crown y=0.985 to chin -0.975)
  {
    const rows = 170;
    const cols = 192;
    const n = 2.3;
    const verts: number[] = [];
    const idx: number[] = [];
    for (let r = 0; r < rows; r++) {
      const v = r / (rows - 1);
      const y = 0.985 + (-0.975 - 0.985) * v;
      const lat = v * Math.PI;
      const profile = Math.pow(Math.max(0, Math.sin(lat)), 0.78);
      const jawTaper = y < -0.2 ? 1 - Math.min(0.32, (-0.2 - y) * 0.42) : 1;
      const rx = 0.56 * profile * jawTaper;
      const rz = 0.68 * profile * (y < -0.25 ? 0.92 : 1.0);
      const zOff = 0.14 - v * 0.08;
      for (let c = 0; c < cols; c++) {
        const th = (c / cols) * Math.PI * 2;
        const ct = Math.cos(th);
        const st = Math.sin(th);
        const x = Math.sign(ct) * Math.pow(Math.abs(ct), 2 / n) * rx;
        const z = zOff + Math.sign(st) * Math.pow(Math.abs(st), 2 / n) * rz;
        verts.push(x, y, z);
      }
    }
    for (let r = 0; r < rows - 1; r++) {
      for (let c = 0; c < cols; c++) {
        const cn = (c + 1) % cols;
        const a = r * cols + c;
        const b = r * cols + cn;
        const d = (r + 1) * cols + cn;
        const e = (r + 1) * cols + c;
        idx.push(a, e, b, b, e, d);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
    g.setIndex(idx);
    parts.push(g);
  }

  // 2. buildNeck(): cylinder (rTop=0.40, rBot=0.47, h=1.35, zScale=0.9, translated (0,-1.22,-0.1))
  {
    const g = new THREE.CylinderGeometry(0.40, 0.47, 1.35, 72, 24, true);
    g.scale(1, 1, 0.9);
    g.translate(0, -1.22, -0.1);
    // Match attribute layout (position-only) with buildHead/buildTorso so mergeGeometries succeeds.
    g.deleteAttribute('normal');
    g.deleteAttribute('uv');
    parts.push(g);
  }

  // 3. buildTorso(): 110x168 superellipse loft (n=2.4) from y=-1.30 to -4.10 with subtle chest bulge
  {
    const rows = 110;
    const cols = 168;
    const n = 2.4;
    const verts: number[] = [];
    const idx: number[] = [];
    for (let r = 0; r < rows; r++) {
      const t = r / (rows - 1);
      const y = -1.30 + (-4.10 - -1.30) * t;
      const trap = Math.min(1, t / 0.28);
      const trapS = trap * trap * (3 - 2 * trap);
      const rx = 0.44 + trapS * 1.02 - Math.max(0, t - 0.35) * 0.28;
      const rz = 0.39 + trapS * 0.30;
      for (let c = 0; c < cols; c++) {
        const th = (c / cols) * Math.PI * 2;
        const ct = Math.cos(th);
        const st = Math.sin(th);
        const x = Math.sign(ct) * Math.pow(Math.abs(ct), 2 / n) * rx;
        const front = Math.max(0, st);
        const chestBulge = Math.exp(-Math.pow((y + 2.35) / 0.65, 2)) * front * 0.11;
        const z = Math.sign(st) * Math.pow(Math.abs(st), 2 / n) * rz + chestBulge;
        verts.push(x, y, z);
      }
    }
    for (let r = 0; r < rows - 1; r++) {
      for (let c = 0; c < cols; c++) {
        const cn = (c + 1) % cols;
        const a = r * cols + c;
        const b = r * cols + cn;
        const d = (r + 1) * cols + cn;
        const e = (r + 1) * cols + c;
        idx.push(a, e, b, b, e, d);
      }
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
    g.setIndex(idx);
    parts.push(g);
  }

  const merged = mergeGeometries(parts, false);
  if (!merged) {
    throw new Error('Failed to merge fallback bust geometries');
  }
  merged.computeVertexNormals();
  return merged;
}

/** Load bundled /assets/LeePerrySmith.glb, merge, run featurelessLPS, and extrude torso. */
export async function loadAndBuildBustGeo(): Promise<THREE.BufferGeometry> {
  try {
    const loader = new GLTFLoader();
    const gltf = await loader.loadAsync('/assets/LeePerrySmith.glb');
    const geos: THREE.BufferGeometry[] = [];
    gltf.scene.updateMatrixWorld(true);
    gltf.scene.traverse((obj) => {
      const m = obj as THREE.Mesh;
      if (m.isMesh && m.geometry) {
        const cloned = m.geometry.clone();
        cloned.applyMatrix4(m.matrixWorld);
        // Strip non-position attributes before merging
        for (const key of Object.keys(cloned.attributes)) {
          if (key !== 'position') cloned.deleteAttribute(key);
        }
        geos.push(cloned.toNonIndexed());
      }
    });

    if (geos.length === 0) return buildFallbackBustGeo();

    const mergedRaw = mergeGeometries(geos, false);
    if (!mergedRaw) return buildFallbackBustGeo();
    const welded = mergeVertices(mergedRaw, 1e-4);

    // Normalize LeePerrySmith so crown ~ +0.985, chin ~ -0.94, front face centered at z = 0.84
    const pos = welded.getAttribute('position') as THREE.BufferAttribute;
    let sumX = 0;
    let frontZMax = -Infinity;
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const y = pos.getY(i);
      const z = pos.getZ(i);
      sumX += x;
      if (Math.abs(x) < 0.25 && y > 0.4 && y < 1.4 && z > frontZMax) frontZMax = z;
    }
    const meanX = sumX / pos.count;
    const scale = 0.36;
    const yShift = -0.45;
    const zShift = 0.84 - frontZMax * scale + 0.08;
    for (let i = 0; i < pos.count; i++) {
      pos.setXYZ(
        i,
        (pos.getX(i) - meanX) * scale,
        pos.getY(i) * scale + yShift,
        pos.getZ(i) * scale + zShift,
      );
    }

    const smoothed = featurelessLPS(welded);
    return clipAndExtrudeTorso(smoothed);
  } catch {
    return buildFallbackBustGeo();
  }
}

/**
 * Generate ~160,000 topographic contour micro-beads across the bust:
 * - Head (y > -1.0): undulating horizontal rings (D = 28) fading cleanly at jawline
 * - Neck/Shoulders/Chest: field lines (sN^1.35 * 16) fanning down shoulders + nested chest arches (p.y < -1.9)
 */
export function buildContours(bustGeo: THREE.BufferGeometry): THREE.BufferGeometry {
  const TARGET = 160000;
  const posAttr = bustGeo.getAttribute('position') as THREE.BufferAttribute;
  const normAttr = bustGeo.getAttribute('normal') as THREE.BufferAttribute;
  const idx = bustGeo.getIndex()!;

  const triCount = idx.count / 3;
  const headPositions: number[] = [];
  const headNormals: number[] = [];
  const headMeta: number[] = [];

  const bodyPositions: number[] = [];
  const bodyNormals: number[] = [];
  const bodyMeta: number[] = [];

  const D_HEAD = 28;
  const headLevels: number[] = [];
  for (let i = 0; i < D_HEAD; i++) {
    headLevels.push(-0.98 + (i / (D_HEAD - 1)) * 1.94);
  }

  // Intersect triangles with undulating head planes and torso field lines
  const emitCrossing = (
    scalarA: number,
    scalarB: number,
    scalarC: number,
    ax: number, ay: number, az: number, anx: number, any: number, anz: number,
    bx: number, by: number, bz: number, bnx: number, bny: number, bnz: number,
    cx: number, cy: number, cz: number, cnx: number, cny: number, cnz: number,
    level: number,
    isHead: boolean,
    weight: number,
    bandIdx: number,
  ) => {
    const pts: [number, number, number, number, number, number][] = [];
    const checkEdge = (
      s0: number, s1: number,
      x0: number, y0: number, z0: number, nx0: number, ny0: number, nz0: number,
      x1: number, y1: number, z1: number, nx1: number, ny1: number, nz1: number,
    ) => {
      if ((s0 < level && s1 >= level) || (s1 < level && s0 >= level)) {
        const t = (level - s0) / (s1 - s0);
        pts.push([
          x0 + (x1 - x0) * t,
          y0 + (y1 - y0) * t,
          z0 + (z1 - z0) * t,
          nx0 + (nx1 - nx0) * t,
          ny0 + (ny1 - ny0) * t,
          nz0 + (nz1 - nz0) * t,
        ]);
      }
    };
    checkEdge(scalarA, scalarB, ax, ay, az, anx, any, anz, bx, by, bz, bnx, bny, bnz);
    checkEdge(scalarB, scalarC, bx, by, bz, bnx, bny, bnz, cx, cy, cz, cnx, cny, cnz);
    checkEdge(scalarC, scalarA, cx, cy, cz, cnx, cny, cnz, ax, ay, az, anx, any, anz);

    if (pts.length >= 2) {
      const p0 = pts[0];
      const p1 = pts[1];
      const segLen = Math.hypot(p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]);
      const steps = Math.max(2, Math.min(18, Math.ceil(segLen * 115)));
      const dstPos = isHead ? headPositions : bodyPositions;
      const dstNorm = isHead ? headNormals : bodyNormals;
      const dstMeta = isHead ? headMeta : bodyMeta;
      for (let s = 0; s < steps; s++) {
        const u = (s + 0.5) / steps;
        dstPos.push(
          p0[0] + (p1[0] - p0[0]) * u,
          p0[1] + (p1[1] - p0[1]) * u,
          p0[2] + (p1[2] - p0[2]) * u,
        );
        dstNorm.push(
          p0[3] + (p1[3] - p0[3]) * u,
          p0[4] + (p1[4] - p0[4]) * u,
          p0[5] + (p1[5] - p0[5]) * u,
        );
        dstMeta.push(weight, isHead ? 1 : 0, bandIdx, Math.random());
      }
    }
  };

  for (let t = 0; t < triCount; t++) {
    const ia = idx.getX(t * 3);
    const ib = idx.getX(t * 3 + 1);
    const ic = idx.getX(t * 3 + 2);

    const ax = posAttr.getX(ia), ay = posAttr.getY(ia), az = posAttr.getZ(ia);
    const bx = posAttr.getX(ib), by = posAttr.getY(ib), bz = posAttr.getZ(ib);
    const cx = posAttr.getX(ic), cy = posAttr.getY(ic), cz = posAttr.getZ(ic);

    const anx = normAttr.getX(ia), any = normAttr.getY(ia), anz = normAttr.getZ(ia);
    const bnx = normAttr.getX(ib), bny = normAttr.getY(ib), bnz = normAttr.getZ(ib);
    const cnx = normAttr.getX(ic), cny = normAttr.getY(ic), cnz = normAttr.getZ(ic);

    const avgY = (ay + by + cy) / 3;

    if (avgY > -1.04) {
      // Undulating horizontal rings (D = 28) fading cleanly at the jawline
      const uA = ay + 0.028 * Math.sin(ax * 3.1) * Math.cos(az * 2.4);
      const uB = by + 0.028 * Math.sin(bx * 3.1) * Math.cos(bz * 2.4);
      const uC = cy + 0.028 * Math.sin(cx * 3.1) * Math.cos(cz * 2.4);
      const minU = Math.min(uA, uB, uC);
      const maxU = Math.max(uA, uB, uC);
      const jawFade = Math.max(0.15, Math.min(1, (avgY + 1.0) / 0.28));
      for (let li = 0; li < headLevels.length; li++) {
        const lv = headLevels[li];
        if (lv >= minU && lv <= maxU) {
          emitCrossing(
            uA, uB, uC,
            ax, ay, az, anx, any, anz,
            bx, by, bz, bnx, bny, bnz,
            cx, cy, cz, cnx, cny, cnz,
            lv, true, jawFade, li % 4,
          );
        }
      }
    }

    if (avgY <= -0.88) {
      // Shoulder/neck field lines: sN^1.35 * 16 fanning down shoulders
      const fieldFn = (x: number, y: number) => {
        const sN = Math.max(0, Math.min(1.6, Math.abs(x) * 0.72 + (-0.9 - y) * 0.14));
        return Math.pow(sN, 1.35) * 16.0;
      };
      const fA = fieldFn(ax, ay);
      const fB = fieldFn(bx, by);
      const fC = fieldFn(cx, cy);
      const minF = Math.floor(Math.min(fA, fB, fC));
      const maxF = Math.ceil(Math.max(fA, fB, fC));
      for (let lv = minF; lv <= maxF; lv += 0.5) {
        if (lv >= Math.min(fA, fB, fC) && lv <= Math.max(fA, fB, fC)) {
          emitCrossing(
            fA, fB, fC,
            ax, ay, az, anx, any, anz,
            bx, by, bz, bnx, bny, bnz,
            cx, cy, cz, cnx, cny, cnz,
            lv, false, 0.85, Math.abs(Math.round(lv)) % 4,
          );
        }
      }

      // Nested chest arches (p.y < -1.9)
      if (avgY < -1.9) {
        const archFn = (x: number, y: number) => Math.hypot(x * 0.95, (y + 2.35) * 1.15) * 7.5;
        const rA = archFn(ax, ay);
        const rB = archFn(bx, by);
        const rC = archFn(cx, cy);
        const minR = Math.floor(Math.min(rA, rB, rC));
        const maxR = Math.ceil(Math.max(rA, rB, rC));
        for (let lv = minR; lv <= maxR; lv += 0.65) {
          if (lv >= Math.min(rA, rB, rC) && lv <= Math.max(rA, rB, rC)) {
            emitCrossing(
              rA, rB, rC,
              ax, ay, az, anx, any, anz,
              bx, by, bz, bnx, bny, bnz,
              cx, cy, cz, cnx, cny, cnz,
              lv, false, 0.72, Math.abs(Math.round(lv)) % 4,
            );
          }
        }
      }
    }
  }

  // Combine and resample/fill to exact ~160,000 contour micro-beads
  const totalHead = headPositions.length / 3;
  const totalBody = bodyPositions.length / 3;
  const totalRaw = totalHead + totalBody;

  const outPos = new Float32Array(TARGET * 3);
  const outNorm = new Float32Array(TARGET * 3);
  const outMeta = new Float32Array(TARGET * 4);

  let seed = 1337;
  const rnd = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };

  for (let i = 0; i < TARGET; i++) {
    if (totalRaw > 0) {
      const pick = Math.floor((i / TARGET) * totalRaw);
      if (pick < totalHead) {
        const j = pick * 3;
        const k = pick * 4;
        const jitter = i >= totalRaw ? (rnd() - 0.5) * 0.004 : 0;
        outPos[i * 3] = headPositions[j] + jitter;
        outPos[i * 3 + 1] = headPositions[j + 1] + jitter;
        outPos[i * 3 + 2] = headPositions[j + 2];
        outNorm[i * 3] = headNormals[j];
        outNorm[i * 3 + 1] = headNormals[j + 1];
        outNorm[i * 3 + 2] = headNormals[j + 2];
        outMeta[i * 4] = headMeta[k];
        outMeta[i * 4 + 1] = headMeta[k + 1];
        outMeta[i * 4 + 2] = headMeta[k + 2];
        outMeta[i * 4 + 3] = rnd();
      } else {
        const bi = pick - totalHead;
        const j = bi * 3;
        const k = bi * 4;
        const jitter = i >= totalRaw ? (rnd() - 0.5) * 0.005 : 0;
        outPos[i * 3] = bodyPositions[j] + jitter;
        outPos[i * 3 + 1] = bodyPositions[j + 1] + jitter;
        outPos[i * 3 + 2] = bodyPositions[j + 2];
        outNorm[i * 3] = bodyNormals[j];
        outNorm[i * 3 + 1] = bodyNormals[j + 1];
        outNorm[i * 3 + 2] = bodyNormals[j + 2];
        outMeta[i * 4] = bodyMeta[k];
        outMeta[i * 4 + 1] = bodyMeta[k + 1];
        outMeta[i * 4 + 2] = bodyMeta[k + 2];
        outMeta[i * 4 + 3] = rnd();
      }
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(outPos, 3));
  geo.setAttribute('aNormal', new THREE.BufferAttribute(outNorm, 3));
  geo.setAttribute('aContour', new THREE.BufferAttribute(outMeta, 4));
  return geo;
}

/** 18,000 dispersion sparks weighted toward crown, temples, silhouette edge, and deltoid tops. */
export function buildParticles(bustGeo: THREE.BufferGeometry): THREE.BufferGeometry {
  const COUNT = 18000;
  const posAttr = bustGeo.getAttribute('position') as THREE.BufferAttribute;
  const normAttr = bustGeo.getAttribute('normal') as THREE.BufferAttribute;
  const idx = bustGeo.getIndex()!;
  const triCount = idx.count / 3;

  const outPos = new Float32Array(COUNT * 3);
  const outNorm = new Float32Array(COUNT * 3);
  const outSpark = new Float32Array(COUNT * 4);

  let seed = 9001;
  const rnd = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };

  let filled = 0;
  let guard = 0;
  while (filled < COUNT && guard < COUNT * 14) {
    guard++;
    const ti = Math.floor(rnd() * triCount) * 3;
    const ia = idx.getX(ti);
    const ib = idx.getX(ti + 1);
    const ic = idx.getX(ti + 2);

    let r1 = rnd();
    let r2 = rnd();
    if (r1 + r2 > 1) { r1 = 1 - r1; r2 = 1 - r2; }
    const r0 = 1 - r1 - r2;

    const x = posAttr.getX(ia) * r0 + posAttr.getX(ib) * r1 + posAttr.getX(ic) * r2;
    const y = posAttr.getY(ia) * r0 + posAttr.getY(ib) * r1 + posAttr.getY(ic) * r2;
    const z = posAttr.getZ(ia) * r0 + posAttr.getZ(ib) * r1 + posAttr.getZ(ic) * r2;

    const nx = normAttr.getX(ia) * r0 + normAttr.getX(ib) * r1 + normAttr.getX(ic) * r2;
    const ny = normAttr.getY(ia) * r0 + normAttr.getY(ib) * r1 + normAttr.getY(ic) * r2;
    const nz = normAttr.getZ(ia) * r0 + normAttr.getZ(ib) * r1 + normAttr.getZ(ic) * r2;

    // Weight toward crown, temples, silhouette edge, and deltoid tops
    const crownW = y > 0.52 ? 1.0 : 0.0;
    const templeW = Math.abs(x) > 0.42 && y > -0.1 && y < 0.6 ? 0.9 : 0.0;
    const silW = Math.abs(nz) < 0.35 ? 0.85 : 0.0;
    const deltoidW = Math.abs(x) > 0.78 && y > -2.35 && y < -1.38 ? 0.95 : 0.0;
    const weight = Math.min(1, 0.14 + Math.max(crownW, templeW, silW, deltoidW));

    if (rnd() > weight) continue;

    outPos[filled * 3] = x;
    outPos[filled * 3 + 1] = y;
    outPos[filled * 3 + 2] = z;
    outNorm[filled * 3] = nx;
    outNorm[filled * 3 + 1] = ny;
    outNorm[filled * 3 + 2] = nz;

    outSpark[filled * 4] = rnd(); // phase
    outSpark[filled * 4 + 1] = 0.18 + rnd() * 0.42; // speed
    outSpark[filled * 4 + 2] = rnd() < 0.12 ? 1.0 : 0.0; // 12% gold, 88% bright crimson
    outSpark[filled * 4 + 3] = 0.18 + rnd() * 0.42; // reach
    filled++;
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(outPos, 3));
  geo.setAttribute('aNormal', new THREE.BufferAttribute(outNorm, 3));
  geo.setAttribute('aSpark', new THREE.BufferAttribute(outSpark, 4));
  return geo;
}
