import { hexToRgb } from '../lib/theme';
import type { OrbState } from '../types/ultron';
import { ORB_PARAMS } from './orbParams';

interface ShellNode {
  x: number;
  y: number;
  z: number;
  r: number;
  neighbors: number[];
  fire: number;
}

interface Spark {
  x: number;
  y: number;
  z: number;
  vx: number;
  vy: number;
  vz: number;
  life: number;
}

/**
 * Classic Web Fallback (Canvas 2D neural filament sphere):
 * - 700 Fibonacci-spiral shell nodes (r = 0.72..1.04) + 220 inner nodes
 * - Each linked to 3 nearest neighbors
 * - 90 ambient sparks
 * - 3 depth layers with additive `lighter` blending
 * - Quadratic bezier glow strands, branching impulse currents (`fire()`), white-hot core
 */
export class ClassicOrb {
  private canvas: HTMLCanvasElement;
  private ctx: CanvasRenderingContext2D | null;
  private nodes: ShellNode[] = [];
  private sparks: Spark[] = [];
  private rgb: [number, number, number] = [1, 0.165, 0.122];
  private rafId = 0;
  private disposed = false;
  private standalone = false;
  private state: OrbState = 'idle';
  private cur = [...ORB_PARAMS.idle];
  private amp = 0;
  private listen = 0;
  private lastT = performance.now();

  constructor(canvas: HTMLCanvasElement, standalone = false) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.standalone = standalone;
    this.buildNodes();
    this.buildSparks();
    if (this.standalone) this.startLoop();
  }

  public setAccentHex(hex: string) {
    this.rgb = hexToRgb(hex);
  }

  public setState(s: OrbState) {
    this.state = s;
  }

  public setAudio(amp: number, listen: number) {
    this.amp = amp;
    this.listen = listen;
  }

  private buildNodes() {
    const shell = 700;
    const inner = 220;
    const total = shell + inner;
    const ga = Math.PI * (3 - Math.sqrt(5));
    const list: ShellNode[] = [];

    for (let i = 0; i < total; i++) {
      const isShell = i < shell;
      const idx = isShell ? i : i - shell;
      const count = isShell ? shell : inner;
      const y = 1 - (idx / Math.max(1, count - 1)) * 2;
      const radiusAtY = Math.sqrt(Math.max(0, 1 - y * y));
      const theta = ga * idx;
      const r = isShell
        ? 0.72 + ((i * 73) % 100) / 100 * 0.32
        : 0.18 + ((i * 47) % 100) / 100 * 0.50;
      list.push({
        x: Math.cos(theta) * radiusAtY * r,
        y: y * r,
        z: Math.sin(theta) * radiusAtY * r,
        r,
        neighbors: [],
        fire: 0,
      });
    }

    for (let i = 0; i < total; i++) {
      const a = list[i];
      const near: { j: number; d: number }[] = [];
      for (let j = 0; j < total; j++) {
        if (i === j) continue;
        const b = list[j];
        const dx = a.x - b.x, dy = a.y - b.y, dz = a.z - b.z;
        near.push({ j, d: dx * dx + dy * dy + dz * dz });
      }
      near.sort((p, q) => p.d - q.d);
      a.neighbors = near.slice(0, 3).map((x) => x.j);
    }

    this.nodes = list;
  }

  private buildSparks() {
    this.sparks = Array.from({ length: 90 }, (_, i) => {
      const ang = (i / 90) * Math.PI * 2;
      const rad = 0.8 + (i % 7) * 0.08;
      return {
        x: Math.cos(ang) * rad,
        y: ((i % 13) - 6) * 0.12,
        z: Math.sin(ang) * rad,
        vx: (Math.random() - 0.5) * 0.15,
        vy: (Math.random() - 0.5) * 0.15,
        vz: (Math.random() - 0.5) * 0.15,
        life: Math.random(),
      };
    });
  }

  public fire(seedIdx?: number) {
    const idx = seedIdx ?? Math.floor(Math.random() * this.nodes.length);
    const node = this.nodes[idx];
    if (!node) return;
    node.fire = 1.0;
    for (const nb of node.neighbors) {
      if (this.nodes[nb]) this.nodes[nb].fire = Math.max(this.nodes[nb].fire, 0.72);
    }
  }

  private startLoop() {
    const tick = (now: number) => {
      if (this.disposed) return;
      const dt = Math.min(0.05, Math.max(0.001, (now - this.lastT) / 1000));
      this.lastT = now;
      const alpha = 1 - Math.exp(-dt / 0.32);
      const tgt = ORB_PARAMS[this.state];
      for (let i = 0; i < 16; i++) this.cur[i] += (tgt[i] - this.cur[i]) * alpha;
      this.renderFrame(now, dt, this.cur, this.amp, this.listen, this.state);
      this.rafId = requestAnimationFrame(tick);
    };
    this.rafId = requestAnimationFrame(tick);
  }

  public renderFrame(
    now: number,
    dt: number,
    params: number[],
    amp: number,
    listen: number,
    _state: OrbState,
  ) {
    const ctx = this.ctx;
    if (!ctx) return;

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const rect = this.canvas.getBoundingClientRect();
    const w = Math.max(200, Math.round((rect.width || 440) * dpr));
    const h = Math.max(200, Math.round((rect.height || 440) * dpr));
    if (this.canvas.width !== w || this.canvas.height !== h) {
      this.canvas.width = w;
      this.canvas.height = h;
    }

    const t = now * 0.001;
    const [, , spin, , fireAmt, pulse, , , , , bright, core] = params;

    ctx.clearRect(0, 0, w, h);
    ctx.save();
    ctx.globalCompositeOperation = 'lighter';

    const cx = w * 0.5;
    const cy = h * 0.5;
    const radius = Math.min(w, h) * 0.37 * (1 + amp * 0.14 + listen * 0.07);
    const [rCol, gCol, bCol] = [
      Math.round(this.rgb[0] * 255),
      Math.round(this.rgb[1] * 255),
      Math.round(this.rgb[2] * 255),
    ];

    // White-hot center core reacting to voice loudness
    const coreRad = radius * (0.28 + core * 0.32 + amp * 0.25);
    const cg = ctx.createRadialGradient(cx, cy, 0, cx, cy, coreRad);
    cg.addColorStop(0, `rgba(255,248,242,${Math.min(0.95, 0.35 + core * 0.5 + amp * 0.4)})`);
    cg.addColorStop(0.35, `rgba(${rCol},${gCol},${bCol},${Math.min(0.85, 0.25 + fireAmt * 0.5)})`);
    cg.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.fillStyle = cg;
    ctx.beginPath();
    ctx.arc(cx, cy, coreRad, 0, Math.PI * 2);
    ctx.fill();

    // Update branching impulse currents
    if (Math.random() < (0.04 + pulse * 0.07 + amp * 0.15) * dt * 60) {
      this.fire();
    }
    for (let i = 0; i < this.nodes.length; i++) {
      const n = this.nodes[i];
      if (n.fire > 0.01) {
        n.fire = Math.max(0, n.fire - dt * 1.8);
        if (n.fire > 0.65) {
          for (const nb of n.neighbors) {
            if (Math.random() < 0.05) {
              this.nodes[nb].fire = Math.max(this.nodes[nb].fire, n.fire * 0.8);
            }
          }
        }
      }
    }

    const ay = t * (0.25 + spin * 0.35);
    const ax = Math.sin(t * 0.4) * 0.25;
    const cay = Math.cos(ay), say = Math.sin(ay);
    const cax = Math.cos(ax), sax = Math.sin(ax);

    const proj = this.nodes.map((n) => {
      const x1 = n.x * cay + n.z * say;
      const z1 = -n.x * say + n.z * cay;
      const y2 = n.y * cax - z1 * sax;
      const z2 = n.y * sax + z1 * cax;
      const persp = 2.6 / (2.6 - z2);
      return {
        sx: cx + x1 * radius * persp,
        sy: cy + y2 * radius * persp,
        z: z2,
        fire: n.fire,
      };
    });

    // 3 depth layers
    const layers = [
      { minZ: -1.5, maxZ: -0.25, alpha: 0.12 },
      { minZ: -0.25, maxZ: 0.35, alpha: 0.26 },
      { minZ: 0.35, maxZ: 1.5, alpha: 0.45 },
    ];

    ctx.lineWidth = Math.max(0.8, dpr * 0.85);
    for (const layer of layers) {
      for (let i = 0; i < this.nodes.length; i += 2) {
        const p = proj[i];
        if (p.z < layer.minZ || p.z >= layer.maxZ) continue;
        for (const nb of this.nodes[i].neighbors) {
          const q = proj[nb];
          const hot = Math.max(p.fire, q.fire);
          const a = Math.min(0.95, (layer.alpha * bright + hot * 0.6) * 0.45);
          ctx.strokeStyle = hot > 0.3
            ? `rgba(255,230,210,${a})`
            : `rgba(${rCol},${gCol},${bCol},${a})`;
          ctx.beginPath();
          ctx.moveTo(p.sx, p.sy);
          const mx = (p.sx + q.sx) * 0.5 + (cx - (p.sx + q.sx) * 0.5) * 0.08;
          const my = (p.sy + q.sy) * 0.5 + (cy - (p.sy + q.sy) * 0.5) * 0.08;
          ctx.quadraticCurveTo(mx, my, q.sx, q.sy);
          ctx.stroke();
        }
      }
    }

    // 90 ambient sparks
    for (const sp of this.sparks) {
      sp.life += dt * (0.4 + spin * 0.4);
      if (sp.life > 1) sp.life = 0;
      const sx = cx + (sp.x * cay + sp.z * say) * radius * 1.15;
      const sy = cy + (sp.y + Math.sin(t + sp.life * 6.28) * 0.08) * radius * 1.15;
      const a = Math.sin(sp.life * Math.PI) * 0.65 * bright;
      ctx.fillStyle = `rgba(${rCol},${gCol},${bCol},${a})`;
      ctx.beginPath();
      ctx.arc(sx, sy, 1.4 * dpr, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.restore();
  }

  public dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.rafId);
  }
}
