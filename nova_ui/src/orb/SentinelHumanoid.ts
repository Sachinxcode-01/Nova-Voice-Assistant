import * as THREE from 'three';
import { EffectComposer } from 'three/examples/jsm/postprocessing/EffectComposer.js';
import { OutputPass } from 'three/examples/jsm/postprocessing/OutputPass.js';
import { RenderPass } from 'three/examples/jsm/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import type { Phase } from '../types/ultron';
import {
  buildContours,
  buildFallbackBustGeo,
  buildParticles,
  loadAndBuildBustGeo,
} from './sentinel/bustGeometry';
import {
  CORE_REST,
  HeadKinematics,
  NODE_REST,
  RADAR_REST,
  buildSentinelPalette,
  deformPoint,
  syntheticCadence,
  type SentinelPalette,
} from './sentinel/constants';
import { buildMountains } from './sentinel/mountains';
import { PresenceBodyController } from './presenceBody';
import type { PresenceState } from './sharedWebgl';
import {
  BURSTS,
  createContourMat,
  createDepthMat,
  createDispersionSparkMat,
  createDustLayerMat,
  createFillMat,
  createFogLayerMat,
  createHazeSpriteMat,
  createMountainMat,
  createRadarMat,
  createRiverMat,
  createSharedBustUniforms,
  createSynapseMat,
  createWavesMat,
  type SharedBustUniforms,
} from './sentinel/shaders';
import {
  SurfaceMap,
  buildFaceSynapses,
  buildPlexusRings,
  buildVeinSynapses,
} from './sentinel/synapses';

export interface SentinelBridgePayload {
  state?: Phase;
  amp?: number;
  listen?: number;
  accent?: string;
  bands?: [number, number, number, number];
}

declare global {
  interface Window {
    Sentinel?: {
      setState: (payload: SentinelBridgePayload) => void;
      getState: () => {
        state: Phase;
        amp: number;
        listen: number;
        accent: string;
        bands: [number, number, number, number];
      };
    };
  }
}

interface BurstSlot {
  active: boolean;
  progress: number;
  speed: number;
  dir: number;
  kickedCore: boolean;
}

export class SentinelHumanoidRenderer {
  private canvas: HTMLCanvasElement;
  private renderer: THREE.WebGLRenderer;
  private scene: THREE.Scene;
  private camera: THREE.PerspectiveCamera;
  private composer: EffectComposer;
  private bloomPass: UnrealBloomPass;

  private palette: SentinelPalette;
  private accentHex = '#ff2a1f';
  private shared: SharedBustUniforms;

  // Background & scene objects
  private bgCanvas: HTMLCanvasElement;
  private bgTex: THREE.CanvasTexture;
  private dustBgMat: THREE.ShaderMaterial;
  private fogMats: THREE.ShaderMaterial[] = [];
  private wavesMat: THREE.ShaderMaterial;
  private mtnMat: THREE.ShaderMaterial;
  private edgeMat: THREE.LineBasicMaterial;
  private riverMat: THREE.ShaderMaterial;
  private dustMidMat: THREE.ShaderMaterial;
  private dustFgMat: THREE.ShaderMaterial;

  // Bust & overlays
  private bustGroup = new THREE.Group();
  private contourMat: THREE.ShaderMaterial | null = null;
  private sparkMat: THREE.ShaderMaterial | null = null;
  private faceSynMat: THREE.ShaderMaterial | null = null;
  private veinSynMat: THREE.ShaderMaterial | null = null;
  private plexusMat: THREE.LineBasicMaterial | null = null;
  private plexusMesh: THREE.LineSegments | null = null;

  private coreHazeMat: THREE.ShaderMaterial;
  private coreHazeMesh: THREE.Mesh;
  private nodeGlowMat: THREE.ShaderMaterial;
  private nodeGlowMesh: THREE.Mesh;

  private radarGroup = new THREE.Group();
  private radarMat: THREE.ShaderMaterial;
  private radarDotMat: THREE.ShaderMaterial;
  private radarAlpha = 0;

  // State, kinematics & audio reactivity
  private phase: Phase = 'idle';
  private amp = 0;
  private listen = 0;
  private liveBands: [number, number, number, number] = [0, 0, 0, 0];
  private hasLiveBands = false;

  private head = new HeadKinematics();
  private lookTimer = 0;
  private nodTimer = 0;
  private nodBoost = 0;
  private thinkSign = 1;
  private thinkPulseTimer = 0.25;
  private thinkYawTimer = 0;

  private fxFast = 0;
  private fxSlow = 0;
  private coreKick = 0;
  private ripple = 0;
  private ripplePhase = 0;
  private faceBurstCooldown = 0;

  private faceBursts: BurstSlot[] = Array.from({ length: BURSTS }, () => ({
    active: false,
    progress: -1,
    speed: 1.5,
    dir: 1,
    kickedCore: false,
  }));
  private veinBursts: BurstSlot[] = Array.from({ length: BURSTS }, () => ({
    active: false,
    progress: -1,
    speed: 1.35,
    dir: 1,
    kickedCore: false,
  }));

  private disposed = false;
  private rafId = 0;
  private lastFrameMs = 0;
  private startMs = performance.now();
  private prevSimSec = 0;
  private body = new PresenceBodyController();
  private tauriUnlisten: (() => void) | null = null;

  constructor(canvas: HTMLCanvasElement) {
    this.canvas = canvas;
    this.palette = buildSentinelPalette(this.accentHex);
    this.shared = createSharedBustUniforms(this.palette);

    this.renderer = new THREE.WebGLRenderer({
      canvas,
      antialias: false,
      alpha: false,
      powerPreference: 'high-performance',
    });
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(window.innerWidth, Math.max(1, window.innerHeight), false);
    this.renderer.setClearColor(0x030102, 1);

    this.scene = new THREE.Scene();

    this.bgCanvas = document.createElement('canvas');
    this.bgCanvas.width = 512;
    this.bgCanvas.height = 512;
    this.bgTex = new THREE.CanvasTexture(this.bgCanvas);
    this.paintBackground();
    this.scene.background = this.bgTex;

    this.camera = new THREE.PerspectiveCamera(
      32,
      window.innerWidth / Math.max(1, window.innerHeight),
      0.1,
      100,
    );
    this.camera.position.set(0, -0.55, 8.2);
    this.camera.lookAt(0, -0.6, 0);

    this.composer = new EffectComposer(this.renderer);
    this.composer.addPass(new RenderPass(this.scene, this.camera));
    this.bloomPass = new UnrealBloomPass(
      new THREE.Vector2(512, 910),
      0.95,
      0.5,
      0.26,
    );
    this.composer.addPass(this.bloomPass);
    this.composer.addPass(new OutputPass());

    // Layer 1: 1,700 Drifting Background Dust
    this.dustBgMat = createDustLayerMat(this.palette, 1.0, 0.55, false);
    this.scene.add(
      this.makeDustPoints(1700, [-13, 13], [-8, 8], [-13, -2], 0.30, 0.25, this.dustBgMat, 0),
    );

    // Layer 2: 2 Atmospheric Fog Layers
    const fogSpecs = [
      { z: -9.5, w: 26, h: 15, uI: 0.13, uScale: 0.22 },
      { z: -4.6, w: 16, h: 10, uI: 0.08, uScale: 0.38 },
    ];
    for (const fs of fogSpecs) {
      const mat = createFogLayerMat(this.palette, fs.uI, fs.uScale);
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(fs.w, fs.h), mat);
      mesh.position.set(0, -1.1, fs.z);
      this.fogMats.push(mat);
      this.scene.add(mesh);
    }

    // Layer 3: 7 Background Dotted Pulse Waves
    this.wavesMat = createWavesMat(this.palette);
    this.scene.add(this.makeDottedWaves());

    // Layer 4: Ridged Multifractal Particle Mountains & Branching Lightning Rivers
    const mtnGeos = buildMountains();
    this.mtnMat = createMountainMat(this.palette);
    this.edgeMat = new THREE.LineBasicMaterial({
      color: this.palette.crimson,
      transparent: true,
      opacity: 0.3,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.riverMat = createRiverMat(this.palette);
    this.scene.add(new THREE.Points(mtnGeos.pointsGeo, this.mtnMat));
    this.scene.add(new THREE.LineSegments(mtnGeos.edgeGeo, this.edgeMat));
    this.scene.add(new THREE.LineSegments(mtnGeos.riverGeo, this.riverMat));

    // Bust container (Layer 5..7)
    this.scene.add(this.bustGroup);

    // Layer 8: Face Core Haze (1.25) & Sternum Glow (0.42)
    this.coreHazeMat = createHazeSpriteMat(this.palette);
    this.coreHazeMesh = new THREE.Mesh(new THREE.PlaneGeometry(1.25, 1.25), this.coreHazeMat);
    this.coreHazeMesh.renderOrder = 4;
    this.scene.add(this.coreHazeMesh);

    this.nodeGlowMat = createHazeSpriteMat(this.palette);
    this.nodeGlowMesh = new THREE.Mesh(new THREE.PlaneGeometry(0.42, 0.42), this.nodeGlowMat);
    this.nodeGlowMesh.renderOrder = 4;
    this.scene.add(this.nodeGlowMesh);

    // Layer 9: Listening Radar Rings (renderOrder = 5)
    this.radarMat = createRadarMat(this.palette);
    this.radarDotMat = this.makeRadarDotMat();
    this.buildRadarGroup();
    this.scene.add(this.radarGroup);

    // Layer 10: Mid (420) & Foreground Bokeh (240) Dust
    this.dustMidMat = createDustLayerMat(this.palette, 0.9, 0.40, false);
    this.scene.add(
      this.makeDustPoints(420, [-3.6, 3.6], [-4.4, 2.2], [-1.2, 1.6], 0.22, 0.35, this.dustMidMat, 0),
    );
    this.dustFgMat = createDustLayerMat(this.palette, 2.4, 0.35, true);
    this.scene.add(
      this.makeDustPoints(240, [-4.5, 4.5], [-4.2, 2.6], [1.8, 5.2], 0.28, 0.45, this.dustFgMat, 5),
    );

    // Build fallback bust synchronously so frame 1 is never empty, then upgrade to LeePerrySmith.glb
    this.applyBustGeometry(buildFallbackBustGeo());
    void this.initHighResBust();

    window.addEventListener('resize', this.onResize);
    window.addEventListener('message', this.onWindowMessage);
    this.installBridge();
    this.startLoop();
  }

  private paintBackground() {
    const ctx = this.bgCanvas.getContext('2d');
    if (!ctx) return;
    const grad = ctx.createRadialGradient(256, 200, 0, 256, 200, 400);
    const c0 = this.palette.deep.clone().lerp(new THREE.Color('#4a0a16'), 0.55);
    const c1 = this.palette.deep.clone().multiplyScalar(0.32);
    const c2 = new THREE.Color('#0d0104');
    if (this.accentHex.toLowerCase() === '#ff2a1f') {
      grad.addColorStop(0.0, '#4a0a16');
      grad.addColorStop(0.5, '#2a050e');
      grad.addColorStop(1.0, '#0d0104');
    } else {
      grad.addColorStop(0.0, `#${c0.getHexString()}`);
      grad.addColorStop(0.5, `#${c1.getHexString()}`);
      grad.addColorStop(1.0, `#${c2.getHexString()}`);
    }
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, 512, 512);
    this.bgTex.needsUpdate = true;
  }

  private makeDustPoints(
    count: number,
    xRange: [number, number],
    yRange: [number, number],
    zRange: [number, number],
    goldRatio: number,
    speedMax: number,
    mat: THREE.ShaderMaterial,
    renderOrder: number,
  ): THREE.Points {
    const pos = new Float32Array(count * 3);
    const attr = new Float32Array(count * 3);
    for (let i = 0; i < count; i++) {
      pos[i * 3] = xRange[0] + Math.random() * (xRange[1] - xRange[0]);
      pos[i * 3 + 1] = yRange[0] + Math.random() * (yRange[1] - yRange[0]);
      pos[i * 3 + 2] = zRange[0] + Math.random() * (zRange[1] - zRange[0]);
      attr[i * 3] = 0.08 + Math.random() * speedMax;
      attr[i * 3 + 1] = Math.random();
      attr[i * 3 + 2] = Math.random() < goldRatio ? 1.0 : 0.0;
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('aAttr', new THREE.BufferAttribute(attr, 3));
    const pts = new THREE.Points(geo, mat);
    pts.renderOrder = renderOrder;
    return pts;
  }

  private makeDottedWaves(): THREE.Points {
    const radii = [1.25, 1.55, 1.9, 2.3, 2.75, 3.25, 3.8];
    const segs = 720;
    const total = radii.length * segs;
    const pos = new Float32Array(total * 3);
    const ang = new Float32Array(total);
    const rad = new Float32Array(total);
    let p = 0;
    for (const r of radii) {
      for (let i = 0; i < segs; i++) {
        const a = (i / segs) * Math.PI * 2;
        pos[p * 3] = Math.cos(a) * r;
        pos[p * 3 + 1] = -0.35 + Math.sin(a) * r;
        pos[p * 3 + 2] = -0.6;
        ang[p] = a;
        rad[p] = r;
        p++;
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('aAngle', new THREE.BufferAttribute(ang, 1));
    geo.setAttribute('aRadius', new THREE.BufferAttribute(rad, 1));
    return new THREE.Points(geo, this.wavesMat);
  }

  private makeRadarDotMat(): THREE.ShaderMaterial {
    return new THREE.ShaderMaterial({
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
      uniforms: {
        uRadarAlpha: { value: 0 },
        uColWhite: { value: this.palette.white.clone() },
        uColGold: { value: this.palette.gold.clone() },
      },
      vertexShader: /* glsl */ `
        void main() {
          gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
          gl_PointSize = 6.5;
        }
      `,
      fragmentShader: /* glsl */ `
        uniform float uRadarAlpha;
        uniform vec3 uColWhite;
        uniform vec3 uColGold;
        void main() {
          if (uRadarAlpha <= 0.005) discard;
          vec2 c = gl_PointCoord - 0.5;
          float d = length(c) * 2.0;
          if (d > 1.0) discard;
          vec3 col = mix(uColGold, uColWhite, 1.0 - d);
          gl_FragColor = vec4(col, pow(1.0 - d, 1.6) * uRadarAlpha);
        }
      `,
    });
  }

  private buildRadarGroup() {
    const radii = [1.08, 1.3, 1.55, 1.82];
    const segs = 128;
    const pos: number[] = [];
    const ang: number[] = [];
    const ring: number[] = [];

    radii.forEach((r, ri) => {
      for (let i = 0; i < segs; i++) {
        const a0 = (i / segs) * Math.PI * 2;
        const a1 = ((i + 1) / segs) * Math.PI * 2;
        pos.push(Math.cos(a0) * r, Math.sin(a0) * r, 0, Math.cos(a1) * r, Math.sin(a1) * r, 0);
        ang.push(a0, a1);
        ring.push(ri, ri);
      }
    });

    const ringGeo = new THREE.BufferGeometry();
    ringGeo.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    ringGeo.setAttribute('aAngle', new THREE.Float32BufferAttribute(ang, 1));
    ringGeo.setAttribute('aRing', new THREE.Float32BufferAttribute(ring, 1));
    const lines = new THREE.LineSegments(ringGeo, this.radarMat);
    lines.renderOrder = 5;
    this.radarGroup.add(lines);

    // 8 orbiting glowing dots
    const dotPos = new Float32Array(8 * 3);
    for (let i = 0; i < 8; i++) {
      const r = radii[i % radii.length];
      const a = (i / 8) * Math.PI * 2;
      dotPos[i * 3] = Math.cos(a) * r;
      dotPos[i * 3 + 1] = Math.sin(a) * r;
      dotPos[i * 3 + 2] = 0;
    }
    const dotGeo = new THREE.BufferGeometry();
    dotGeo.setAttribute('position', new THREE.BufferAttribute(dotPos, 3));
    const dots = new THREE.Points(dotGeo, this.radarDotMat);
    dots.name = 'radarDots';
    dots.renderOrder = 5;
    this.radarGroup.add(dots);
  }

  private async initHighResBust() {
    const bustGeo = await loadAndBuildBustGeo();
    if (this.disposed) {
      bustGeo.dispose();
      return;
    }
    this.applyBustGeometry(bustGeo);
  }

  private applyBustGeometry(bustGeo: THREE.BufferGeometry) {
    // Dispose previous bust meshes cleanly
    while (this.bustGroup.children.length > 0) {
      const child = this.bustGroup.children.pop()!;
      this.bustGroup.remove(child);
      const meshLike = child as THREE.Mesh;
      meshLike.geometry?.dispose();
    }

    // 1. Depth occlusion + Heatmap Surface (bustMeshes)
    const depthMesh = new THREE.Mesh(bustGeo, createDepthMat(this.shared));
    depthMesh.renderOrder = 0;
    this.bustGroup.add(depthMesh);

    const fillMesh = new THREE.Mesh(bustGeo, createFillMat(this.shared));
    fillMesh.renderOrder = 0;
    this.bustGroup.add(fillMesh);

    // 2. ~160,000 Topographic Contour Micro-Beads (renderOrder = 1)
    this.contourMat = createContourMat(this.shared);
    const contourPts = new THREE.Points(buildContours(bustGeo), this.contourMat);
    contourPts.renderOrder = 1;
    this.bustGroup.add(contourPts);

    // 3. 3D Gold Neural Synapses & Sternum Plexus (renderOrder = 2)
    const surfaceMap = new SurfaceMap(this.renderer, bustGeo);

    this.faceSynMat = createSynapseMat(this.shared);
    const faceSyn = new THREE.LineSegments(buildFaceSynapses(surfaceMap), this.faceSynMat);
    faceSyn.renderOrder = 2;
    this.bustGroup.add(faceSyn);

    this.veinSynMat = createSynapseMat(this.shared);
    this.veinSynMat.uniforms.uBaseGlow.value = 0.28;
    const veinSyn = new THREE.LineSegments(buildVeinSynapses(surfaceMap), this.veinSynMat);
    veinSyn.renderOrder = 2;
    this.bustGroup.add(veinSyn);

    this.plexusMat = new THREE.LineBasicMaterial({
      color: this.palette.gold,
      transparent: true,
      opacity: 0.72,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    this.plexusMesh = new THREE.LineSegments(buildPlexusRings(), this.plexusMat);
    this.plexusMesh.renderOrder = 2;
    this.bustGroup.add(this.plexusMesh);

    // 4. 18,000 Dispersion Sparks (renderOrder = 3)
    this.sparkMat = createDispersionSparkMat(this.shared);
    const sparks = new THREE.Points(buildParticles(bustGeo), this.sparkMat);
    sparks.renderOrder = 3;
    this.bustGroup.add(sparks);
  }

  public setPhase(phase: Phase) {
    if (phase === 'listening' && this.phase !== 'listening') {
      this.body.triggerSpeechOnsetNod();
    }
    this.phase = phase;
  }

  public setPresence(state: PresenceState) {
    this.body.setPresence(state);
  }

  public setPointer(normX: number, normY: number) {
    this.body.setPointer(normX, normY);
  }

  public setAudio(amp: number, listen: number) {
    this.amp = Math.max(0, Math.min(1, amp));
    this.listen = Math.max(0, Math.min(1, listen));
  }

  public setAudioBands(bands: [number, number, number, number]) {
    this.liveBands = bands;
    this.hasLiveBands = bands[0] + bands[1] + bands[2] + bands[3] > 0.004;
  }

  public setAccentHex(hex: string) {
    this.accentHex = hex;
    this.palette = buildSentinelPalette(hex);
    this.paintBackground();

    this.shared.uColDeep.value.copy(this.palette.deep);
    this.shared.uColBright.value.copy(this.palette.bright);
    this.shared.uColCrimson.value.copy(this.palette.crimson);
    this.shared.uColWhite.value.copy(this.palette.white);
    this.shared.uColAmber.value.copy(this.palette.amber);
    this.shared.uColOrange.value.copy(this.palette.orange);
    this.shared.uColGold.value.copy(this.palette.gold);

    this.dustBgMat.uniforms.uColBright.value.copy(this.palette.bright);
    this.dustBgMat.uniforms.uColGold.value.copy(this.palette.gold);
    this.dustMidMat.uniforms.uColBright.value.copy(this.palette.bright);
    this.dustFgMat.uniforms.uColBright.value.copy(this.palette.bright);

    for (const fm of this.fogMats) {
      fm.uniforms.uColDeep.value.copy(this.palette.deep);
      fm.uniforms.uColCrimson.value.copy(this.palette.crimson);
    }

    this.wavesMat.uniforms.uColBright.value.copy(this.palette.bright);
    this.wavesMat.uniforms.uColCrimson.value.copy(this.palette.crimson);
    this.mtnMat.uniforms.uColDeep.value.copy(this.palette.deep);
    this.mtnMat.uniforms.uColBright.value.copy(this.palette.bright);
    this.edgeMat.color.copy(this.palette.crimson);
    this.riverMat.uniforms.uColOrange.value.copy(this.palette.orange);

    this.coreHazeMat.uniforms.uColDeep.value.copy(this.palette.deep);
    this.coreHazeMat.uniforms.uColOrange.value.copy(this.palette.orange);
    this.nodeGlowMat.uniforms.uColDeep.value.copy(this.palette.deep);
    this.nodeGlowMat.uniforms.uColOrange.value.copy(this.palette.orange);

    this.radarMat.uniforms.uColBright.value.copy(this.palette.bright);
    if (this.plexusMat) this.plexusMat.color.copy(this.palette.gold);

    const updateSynPalette = (mat: THREE.ShaderMaterial | null) => {
      if (!mat) return;
      mat.uniforms.uColDeep.value.copy(this.palette.deep);
      mat.uniforms.uColAmber.value.copy(this.palette.amber);
      mat.uniforms.uColGold.value.copy(this.palette.gold);
      mat.uniforms.uColWhite.value.copy(this.palette.white);
    };
    updateSynPalette(this.faceSynMat);
    updateSynPalette(this.veinSynMat);
    if (this.contourMat) {
      this.contourMat.uniforms.uColBright.value.copy(this.palette.bright);
      this.contourMat.uniforms.uColCrimson.value.copy(this.palette.crimson);
    }
    if (this.sparkMat) {
      this.sparkMat.uniforms.uColBright.value.copy(this.palette.bright);
    }
  }

  private onWindowMessage = (ev: MessageEvent) => {
    const d = ev.data as SentinelBridgePayload | null;
    if (!d || typeof d !== 'object') return;
    if (d.state) this.setPhase(d.state);
    if (typeof d.amp === 'number' || typeof d.listen === 'number') {
      this.setAudio(d.amp ?? this.amp, d.listen ?? this.listen);
    }
    if (Array.isArray(d.bands) && d.bands.length === 4) {
      this.setAudioBands(d.bands as [number, number, number, number]);
    }
    if (typeof d.accent === 'string') this.setAccentHex(d.accent);
  };

  private installBridge() {
    window.Sentinel = {
      setState: (payload: SentinelBridgePayload) => {
        if (payload.state) this.setPhase(payload.state);
        if (typeof payload.amp === 'number' || typeof payload.listen === 'number') {
          this.setAudio(payload.amp ?? this.amp, payload.listen ?? this.listen);
        }
        if (Array.isArray(payload.bands) && payload.bands.length === 4) {
          this.setAudioBands(payload.bands);
        }
        if (typeof payload.accent === 'string') this.setAccentHex(payload.accent);
      },
      getState: () => ({
        state: this.phase,
        amp: this.amp,
        listen: this.listen,
        accent: this.accentHex,
        bands: this.liveBands,
      }),
    };

    const w = window as unknown as {
      __TAURI__?: {
        event?: { listen?: (ev: string, cb: (e: { payload: SentinelBridgePayload }) => void) => Promise<() => void> };
      };
    };
    if (w.__TAURI__?.event?.listen) {
      w.__TAURI__.event
        .listen('sentinel-state', (e) => {
          if (e?.payload) window.Sentinel?.setState(e.payload);
        })
        .then((unlisten) => {
          this.tauriUnlisten = unlisten;
        })
        .catch(() => {});
    }
  }

  private onResize = () => {
    const w = window.innerWidth;
    const h = Math.max(1, window.innerHeight);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h, false);
    this.composer.setSize(w, h);
    this.bloomPass.setSize(512, 910);
  };

  private fireBurst(pool: BurstSlot[], speed: number, dir = 1) {
    const slot = pool.find((b) => !b.active) ?? pool[0];
    slot.active = true;
    slot.progress = dir > 0 ? 0.0 : 1.0;
    slot.speed = speed;
    slot.dir = dir;
    slot.kickedCore = false;
  }

  private stepBursts(pool: BurstSlot[], dt: number, mat: THREE.ShaderMaterial | null, onReachFace?: () => void) {
    if (!mat) return;
    const arr = mat.uniforms.uBursts.value as Float32Array;
    const dirs = mat.uniforms.uBurstDirs.value as Float32Array;
    for (let i = 0; i < pool.length; i++) {
      const b = pool[i];
      if (!b.active) {
        arr[i] = -1;
        continue;
      }
      b.progress += b.dir * b.speed * dt;
      if (b.dir > 0 && b.progress >= 0.92 && !b.kickedCore) {
        b.kickedCore = true;
        onReachFace?.();
      }
      if (b.progress < 0 || b.progress > 1.08) {
        b.active = false;
        arr[i] = -1;
      } else {
        arr[i] = b.progress;
        dirs[i] = b.dir;
      }
    }
  }

  private startLoop() {
    const tmpCore = new THREE.Vector3();
    const tmpNode = new THREE.Vector3();
    const tmpRadar = new THREE.Vector3();

    const tick = (now: number) => {
      if (this.disposed) return;
      this.rafId = requestAnimationFrame(tick);

      // Capped at ~60 FPS (min frame interval 15.5ms)
      if (this.lastFrameMs > 0 && now - this.lastFrameMs < 15.5) return;
      this.lastFrameMs = now;

      const t = (now - this.startMs) * 0.001;
      const dt = Math.min(0.05, Math.max(0.001, t - this.prevSimSec));
      this.prevSimSec = t;

      // 1. State Machine & Head Kinematics (critically damped 240Hz spring)
      if (this.phase === 'idle') {
        this.head.yaw.w = this.head.pitch.w = this.head.roll.w = 2.2;
        this.head.yaw.target = Math.sin(t * 0.42) * 0.045;
        this.head.pitch.target = Math.sin(t * 0.72) * 0.024;
        this.head.roll.target = Math.cos(t * 0.35) * 0.02;
      } else if (this.phase === 'listening') {
        this.head.yaw.w = this.head.pitch.w = this.head.roll.w = 5.5;
        this.lookTimer -= dt;
        if (this.lookTimer <= 0) {
          this.lookTimer = 1.2 + Math.random() * 1.6; // 1.2 - 2.8s
          this.head.yaw.target = (Math.random() - 0.5) * 0.16;
          this.head.roll.target = (Math.random() - 0.5) * 0.09;
        }
        this.nodTimer -= dt;
        if (this.nodTimer <= 0) {
          this.nodTimer = 2.2 + Math.random() * 2.5; // 2.2 - 4.7s
          this.nodBoost = 0.07;
        }
        this.nodBoost *= Math.exp(-dt * 5.0);
        this.head.pitch.target = -0.02 + this.nodBoost + this.listen * 0.04;
      } else if (this.phase === 'thinking') {
        this.head.yaw.w = this.head.pitch.w = this.head.roll.w = 3.0;
        this.thinkYawTimer -= dt;
        if (this.thinkYawTimer <= 0) {
          this.thinkYawTimer = 1.8 + Math.random() * 1.4;
          this.thinkSign *= -1;
        }
        this.head.yaw.target = this.thinkSign * 0.12 + Math.sin(t * 0.7) * 0.02;
        this.head.pitch.target = -0.06 + Math.sin(t * 0.9) * 0.015;
        this.head.roll.target = this.thinkSign * 0.035;

        this.thinkPulseTimer -= dt;
        if (this.thinkPulseTimer <= 0) {
          this.thinkPulseTimer = 0.18 + Math.random() * 0.26; // 0.18 - 0.44s
          this.fireBurst(this.veinBursts, 1.35 + Math.random() * 0.45, 1);
        }
      } else if (this.phase === 'speaking') {
        this.head.yaw.w = this.head.pitch.w = this.head.roll.w = 4.0;
        this.head.yaw.target = Math.sin(t * 1.15) * 0.07;
        this.head.roll.target = Math.sin(t * 0.85 + 0.7) * 0.045;
      }

      // 2. Audio Reactivity & Syllable Onset Detection
      let level = 0;
      let mid = 0;
      let bands: [number, number, number, number] = [0, 0, 0, 0];

      if (this.phase === 'speaking') {
        const syn = syntheticCadence(t);
        if (this.hasLiveBands) {
          bands = this.liveBands;
          level = Math.max(this.amp, (bands[0] + bands[1] + bands[2] + bands[3]) * 0.25);
          mid = (bands[1] + bands[2]) * 0.5;
        } else if (this.amp > 0.02) {
          level = this.amp;
          mid = this.amp * 0.85;
          bands = [
            Math.min(1, level * 1.05),
            Math.min(1, level * (0.85 + 0.2 * Math.sin(t * 11))),
            Math.min(1, level * (0.75 + 0.25 * Math.cos(t * 16))),
            Math.min(1, level * (0.65 + 0.3 * Math.sin(t * 21))),
          ];
        } else {
          level = syn.level;
          mid = syn.mid;
          bands = syn.bands;
        }

        this.fxFast += (level - this.fxFast) * Math.min(1, dt * 24.0);
        this.fxSlow += (level - this.fxSlow) * Math.min(1, dt * 5.5);

        this.faceBurstCooldown -= dt;
        if (this.fxFast - this.fxSlow > 0.1 && this.faceBurstCooldown <= 0) {
          this.faceBurstCooldown = 0.09;
          this.fireBurst(this.faceBursts, 1.85 + Math.random() * 0.5, 1);
          this.coreKick = Math.min(0.65, this.coreKick + 0.32);
          this.ripple = Math.min(1.0, this.ripple + 0.55);
        }
        if (this.fxFast > 0.7) {
          this.nodBoost = Math.max(this.nodBoost, 0.085);
        }
        this.nodBoost *= Math.exp(-dt * 6.5);
        this.head.pitch.target = this.nodBoost + mid * 0.045;
      } else {
        this.fxFast *= Math.exp(-dt * 10);
        this.fxSlow *= Math.exp(-dt * 6);
      }

      this.head.step(dt);

      // Decay kicks & step synapse bursts
      this.coreKick *= Math.exp(-dt * 7.5);
      this.ripple *= Math.exp(-dt * 3.8);
      this.ripplePhase += dt * (4.5 + level * 9.0);

      this.stepBursts(this.veinBursts, dt, this.veinSynMat, () => {
        this.coreKick = Math.min(0.75, this.coreKick + 0.36);
        this.fireBurst(this.faceBursts, 1.7, 1);
      });
      this.stepBursts(this.faceBursts, dt, this.faceSynMat);

      // 3. Radar fade (tau = 0.35s)
      const radarTarget = this.phase === 'listening' ? 1 : 0;
      this.radarAlpha += (radarTarget - this.radarAlpha) * (1 - Math.exp(-dt / 0.35));
      this.radarMat.uniforms.uTime.value = t;
      this.radarMat.uniforms.uRadarAlpha.value = this.radarAlpha;
      this.radarDotMat.uniforms.uRadarAlpha.value = this.radarAlpha;
      const dots = this.radarGroup.getObjectByName('radarDots');
      if (dots) dots.rotation.z = t * 0.65;

      // 4. Shared Bust Uniforms + Body Language (breathing, cursor gaze, speech-onset nod)
      const body = this.body.step(now);
      this.bustGroup.rotation.y = body.rotY;
      this.bustGroup.rotation.x = body.rotX;
      this.bustGroup.position.x = body.posX;
      this.bustGroup.position.y = body.posY;
      this.bustGroup.scale.setScalar(body.nodScale);

      const breath = Math.sin((t * body.breathRate * Math.PI * 2) / 4.6);
      const energy =
        (this.phase === 'speaking'
          ? 0.42 + level * 0.85
          : this.phase === 'thinking'
            ? 0.48
            : this.phase === 'listening'
              ? 0.34 + this.listen * 0.45
              : 0.22) * body.turbulence + body.nudgePulse * 0.25;

      const coreIntensity =
        (this.phase === 'speaking'
          ? 0.68 + level * 0.85
          : this.phase === 'thinking'
            ? 0.56
            : this.phase === 'listening'
              ? 0.52 + this.listen * 0.35
              : 0.38) + this.coreKick;

      this.shared.uTime.value = t;
      this.shared.uYaw.value = this.head.yaw.x;
      this.shared.uPitch.value = this.head.pitch.x;
      this.shared.uRoll.value = this.head.roll.x;
      this.shared.uBreath.value = breath;
      this.shared.uCore.value = coreIntensity;

      if (this.contourMat) {
        this.contourMat.uniforms.uTime.value = t;
        this.contourMat.uniforms.uYaw.value = this.head.yaw.x;
        this.contourMat.uniforms.uPitch.value = this.head.pitch.x;
        this.contourMat.uniforms.uRoll.value = this.head.roll.x;
        this.contourMat.uniforms.uBreath.value = breath;
        this.contourMat.uniforms.uCore.value = coreIntensity;
        this.contourMat.uniforms.uEnergy.value = energy;
        this.contourMat.uniforms.uRipple.value = this.ripple;
        this.contourMat.uniforms.uRipplePhase.value = this.ripplePhase;
        this.contourMat.uniforms.uBands.value.set(bands[0], bands[1], bands[2], bands[3]);
      }

      if (this.sparkMat) {
        this.sparkMat.uniforms.uTime.value = t;
        this.sparkMat.uniforms.uYaw.value = this.head.yaw.x;
        this.sparkMat.uniforms.uPitch.value = this.head.pitch.x;
        this.sparkMat.uniforms.uRoll.value = this.head.roll.x;
        this.sparkMat.uniforms.uBreath.value = breath;
        this.sparkMat.uniforms.uEnergy.value = energy;
      }

      for (const sm of [this.faceSynMat, this.veinSynMat]) {
        if (!sm) continue;
        sm.uniforms.uTime.value = t;
        sm.uniforms.uYaw.value = this.head.yaw.x;
        sm.uniforms.uPitch.value = this.head.pitch.x;
        sm.uniforms.uRoll.value = this.head.roll.x;
        sm.uniforms.uBreath.value = breath;
        sm.uniforms.uFire.value =
          this.phase === 'speaking' ? level : this.phase === 'thinking' ? 0.65 : 0.15;
      }

      // 5. Anchor Billboards, Plexus Rings & Radar Rings via deformPoint()
      deformPoint(tmpCore, CORE_REST, this.head.yaw.x, this.head.pitch.x, this.head.roll.x, t);
      deformPoint(tmpNode, NODE_REST, this.head.yaw.x, this.head.pitch.x, this.head.roll.x, t);
      deformPoint(tmpRadar, RADAR_REST, this.head.yaw.x, this.head.pitch.x, this.head.roll.x, t);

      this.coreHazeMesh.position.copy(tmpCore);
      this.coreHazeMesh.quaternion.copy(this.camera.quaternion);
      this.coreHazeMat.uniforms.uTime.value = t;
      this.coreHazeMat.uniforms.uIntensity.value = 0.42 + coreIntensity * 0.42;

      this.nodeGlowMesh.position.copy(tmpNode);
      this.nodeGlowMesh.quaternion.copy(this.camera.quaternion);
      this.nodeGlowMat.uniforms.uTime.value = t;
      this.nodeGlowMat.uniforms.uIntensity.value =
        0.38 + (this.phase === 'thinking' ? 0.52 : energy * 0.4);

      if (this.plexusMesh) {
        this.plexusMesh.position.copy(tmpNode);
        this.plexusMesh.rotation.z = t * (this.phase === 'thinking' ? 1.25 : 0.45);
      }

      this.radarGroup.position.copy(tmpRadar);
      this.radarGroup.rotation.y = this.head.yaw.x * 0.4;
      this.radarGroup.rotation.x = this.head.pitch.x * 0.4;

      // 6. Background Layers & Camera Parallax
      this.dustBgMat.uniforms.uTime.value = t;
      this.dustMidMat.uniforms.uTime.value = t;
      this.dustFgMat.uniforms.uTime.value = t;
      for (const fm of this.fogMats) fm.uniforms.uTime.value = t;

      this.wavesMat.uniforms.uTime.value = t;
      this.wavesMat.uniforms.uEnergy.value = energy;
      this.mtnMat.uniforms.uTime.value = t;
      this.mtnMat.uniforms.uEnergy.value = energy;
      this.riverMat.uniforms.uTime.value = t;
      this.riverMat.uniforms.uEnergy.value = energy;

      this.camera.position.set(
        this.head.yaw.x * 0.6,
        -0.55 - this.head.pitch.x * 0.35,
        8.2,
      );
      this.camera.lookAt(0, -0.6, 0);

      this.bloomPass.strength = 0.95 + level * 0.25 + (this.phase === 'thinking' ? 0.12 : 0);
      this.composer.render();
    };

    this.rafId = requestAnimationFrame(tick);
  }

  public dispose() {
    this.disposed = true;
    cancelAnimationFrame(this.rafId);
    window.removeEventListener('resize', this.onResize);
    window.removeEventListener('message', this.onWindowMessage);
    this.tauriUnlisten?.();
    if (window.Sentinel) delete window.Sentinel;
    this.bgTex.dispose();
    this.composer.dispose();
    this.renderer.dispose();
  }
}
