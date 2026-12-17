import * as THREE from 'three';

function hash2(x: number, y: number): number {
  const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453123;
  return s - Math.floor(s);
}

function vnoise2(x: number, y: number): number {
  const ix = Math.floor(x);
  const iy = Math.floor(y);
  const fx = x - ix;
  const fy = y - iy;
  const ux = fx * fx * (3 - 2 * fx);
  const uy = fy * fy * (3 - 2 * fy);
  const a = hash2(ix, iy);
  const b = hash2(ix + 1, iy);
  const c = hash2(ix, iy + 1);
  const d = hash2(ix + 1, iy + 1);
  return a + (b - a) * ux + (c - a) * uy + (a - b - c + d) * ux * uy;
}

/** 7-octave ridged multifractal noise. */
export function ridgedMF(x: number, y: number, octaves = 7): number {
  let sum = 0;
  let freq = 0.24;
  let amp = 0.55;
  let weight = 1.0;
  for (let i = 0; i < octaves; i++) {
    const n = vnoise2(x * freq + i * 11.3, y * freq + i * 7.9);
    let signal = 1.0 - Math.abs(n * 2.0 - 1.0);
    signal *= signal;
    signal *= weight;
    weight = Math.max(0.15, Math.min(1.0, signal * 1.9));
    sum += signal * amp;
    freq *= 2.07;
    amp *= 0.5;
  }
  return sum;
}

export interface MountainGeometries {
  pointsGeo: THREE.BufferGeometry;
  edgeGeo: THREE.BufferGeometry;
  riverGeo: THREE.BufferGeometry;
}

/**
 * Flanking left/right ridged multifractal particle mountains carving a dark center valley
 * behind the bust, plus up to 140+ steepest-descent branching lightning rivers.
 */
export function buildMountains(): MountainGeometries {
  const cols = 128;
  const rows = 84;
  const xMin = -12.5;
  const xMax = 12.5;
  const zMin = -14.5;
  const zMax = -2.1;

  const gridX = new Float32Array(cols * rows);
  const gridY = new Float32Array(cols * rows);
  const gridZ = new Float32Array(cols * rows);
  const gridH = new Float32Array(cols * rows);

  for (let r = 0; r < rows; r++) {
    const tz = r / (rows - 1);
    const z = zMax + (zMin - zMax) * tz;
    for (let c = 0; c < cols; c++) {
      const tx = c / (cols - 1);
      const x = xMin + (xMax - xMin) * tx;
      const idx = r * cols + c;

      // Carve dark center valley behind the bust
      const ax = Math.abs(x);
      const valley = Math.pow(Math.max(0, Math.min(1, (ax - 1.35) / 5.2)), 1.35);
      const depthMask = 0.25 + 0.75 * Math.min(1, (-z - 2.0) / 8.0);
      const ridge = ridgedMF(x + 4.2, z - 1.7, 7);
      const hNorm = Math.min(1, ridge * valley * depthMask);
      const y = -3.15 + hNorm * 3.85 + Math.max(0, ax - 4.0) * 0.14;

      gridX[idx] = x;
      gridY[idx] = y;
      gridZ[idx] = z;
      gridH[idx] = hNorm;
    }
  }

  // Particle positions
  const ptPos = new Float32Array(cols * rows * 3);
  for (let i = 0; i < cols * rows; i++) {
    ptPos[i * 3] = gridX[i];
    ptPos[i * 3 + 1] = gridY[i];
    ptPos[i * 3 + 2] = gridZ[i];
  }
  const pointsGeo = new THREE.BufferGeometry();
  pointsGeo.setAttribute('position', new THREE.BufferAttribute(ptPos, 3));
  pointsGeo.setAttribute('aHeight', new THREE.BufferAttribute(gridH, 1));

  // Faint triangular wireframe edges
  const edgePos: number[] = [];
  for (let r = 0; r < rows - 1; r++) {
    for (let c = 0; c < cols - 1; c++) {
      const i0 = r * cols + c;
      const i1 = i0 + 1;
      const i2 = i0 + cols;
      const i3 = i2 + 1;
      if (gridH[i0] < 0.03 && gridH[i1] < 0.03 && gridH[i2] < 0.03) continue;
      edgePos.push(
        gridX[i0], gridY[i0], gridZ[i0], gridX[i1], gridY[i1], gridZ[i1],
        gridX[i0], gridY[i0], gridZ[i0], gridX[i2], gridY[i2], gridZ[i2],
        gridX[i1], gridY[i1], gridZ[i1], gridX[i2], gridY[i2], gridZ[i2],
        gridX[i1], gridY[i1], gridZ[i1], gridX[i3], gridY[i3], gridZ[i3],
      );
    }
  }
  const edgeGeo = new THREE.BufferGeometry();
  edgeGeo.setAttribute('position', new THREE.Float32BufferAttribute(edgePos, 3));

  // Trace up to 148 steepest-descent rivers down slopes, merging into earlier rivers
  const riverPos: number[] = [];
  const riverFlow: number[] = [];
  const riverBranch: number[] = [];

  const claimed = new Int16Array(cols * rows).fill(-1);
  const gridRange = cols * rows;
  let seed = 7717;
  const rnd = () => {
    seed = (seed * 16807) % 2147483647;
    return (seed - 1) / 2147483646;
  };

  // Pick high mountain ridge seeds
  const candidates: number[] = [];
  for (let i = 0; i < gridRange; i++) {
    if (gridH[i] > 0.34) candidates.push(i);
  }
  for (let i = candidates.length - 1; i > 0; i--) {
    const j = Math.floor(rnd() * (i + 1));
    [candidates[i], candidates[j]] = [candidates[j], candidates[i]];
  }

  const maxRivers = 152;
  let branchCount = 0;
  const nbrOffsets = [-1, 1, -cols, cols, -cols - 1, -cols + 1, cols - 1, cols + 1];

  for (let ci = 0; ci < candidates.length && branchCount < maxRivers; ci++) {
    let cur = candidates[ci];
    if (claimed[cur] >= 0) continue;

    const path: number[] = [cur];
    const branchId = branchCount / maxRivers;
    let steps = 0;
    while (steps < 48) {
      steps++;
      let best = -1;
      let bestY = gridY[cur];
      const cr = Math.floor(cur / cols);
      const cc = cur % cols;

      for (const off of nbrOffsets) {
        const nxt = cur + off;
        if (nxt < 0 || nxt >= gridRange) continue;
        const nr = Math.floor(nxt / cols);
        const nc = nxt % cols;
        if (Math.abs(nr - cr) > 1 || Math.abs(nc - cc) > 1) continue;
        if (gridY[nxt] < bestY) {
          bestY = gridY[nxt];
          best = nxt;
        }
      }

      if (best < 0) break;
      path.push(best);
      if (claimed[best] >= 0) {
        // Merge cleanly into earlier river
        break;
      }
      cur = best;
    }

    if (path.length >= 4) {
      branchCount++;
      for (let p = 0; p < path.length - 1; p++) {
        const a = path[p];
        const b = path[p + 1];
        claimed[a] = branchCount;
        riverPos.push(
          gridX[a], gridY[a] + 0.015, gridZ[a],
          gridX[b], gridY[b] + 0.015, gridZ[b],
        );
        const f0 = p / (path.length - 1);
        const f1 = (p + 1) / (path.length - 1);
        riverFlow.push(f0, f1);
        riverBranch.push(branchId, branchId);
      }
    }
  }

  const riverGeo = new THREE.BufferGeometry();
  riverGeo.setAttribute('position', new THREE.Float32BufferAttribute(riverPos, 3));
  riverGeo.setAttribute('aFlow', new THREE.Float32BufferAttribute(riverFlow, 1));
  riverGeo.setAttribute('aBranch', new THREE.Float32BufferAttribute(riverBranch, 1));

  return { pointsGeo, edgeGeo, riverGeo };
}
