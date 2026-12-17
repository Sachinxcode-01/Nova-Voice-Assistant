import { For, Show, createEffect, createMemo, createSignal, onCleanup, onMount } from 'solid-js';
import { ultronStore } from '../../state/ultronStore';

type GestureStatus = 'Gestures on' | 'Gestures loading…' | 'Gestures off' | 'Gestures failed';

interface DetectedObject {
  label: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export function VisionMode() {
  const [camStatus, setCamStatus] = createSignal<'on' | 'starting' | 'none'>('starting');
  const [gestureEnabled, setGestureEnabled] = createSignal(true);
  const [gestureStatus, setGestureStatus] = createSignal<GestureStatus>('Gestures loading…');
  const [miniMode, setMiniMode] = createSignal(false);
  const [pipWindow, setPipWindow] = createSignal<Window | null>(null);
  const [hintsVisible, setHintsVisible] = createSignal(true);
  const [dragPos, setDragPos] = createSignal({ x: window.innerWidth - 344, y: window.innerHeight - 224 });
  const [detectedObjects, setDetectedObjects] = createSignal<DetectedObject[]>([]);
  const [stoppedFeedbackAt, setStoppedFeedbackAt] = createSignal(0);

  let videoRef: HTMLVideoElement | undefined;
  let canvasRef: HTMLCanvasElement | undefined;
  let stream: MediaStream | null = null;
  let rafId = 0;
  let recognizer: unknown = null;
  let holdPalmStart = 0;
  let holdPointStart = 0;
  let lastAskAt = 0;

  onMount(async () => {
    const hintTimer = window.setTimeout(() => setHintsVisible(false), 10000);

    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false,
      });
      if (videoRef) {
        videoRef.srcObject = stream;
        await videoRef.play().catch(() => {});
      }
      setCamStatus('on');
    } catch {
      setCamStatus('none');
      setGestureStatus('Gestures off');
    }

    // Initialize MediaPipe GestureRecognizer lazily
    initMediaPipe();

    const loop = () => {
      drawOverlay();
      rafId = requestAnimationFrame(loop);
    };
    rafId = requestAnimationFrame(loop);

    onCleanup(() => {
      window.clearTimeout(hintTimer);
      cancelAnimationFrame(rafId);
      if (stream) stream.getTracks().forEach((t) => t.stop());
      if (pipWindow()) {
        try { pipWindow()?.close(); } catch {}
      }
    });
  });

  async function initMediaPipe() {
    if (!gestureEnabled()) {
      setGestureStatus('Gestures off');
      return;
    }
    setGestureStatus('Gestures loading…');
    try {
      const vision = await import('@mediapipe/tasks-vision');
      const fileset = await vision.FilesetResolver.forVisionTasks(
        'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.22-rc.20250304/wasm',
      );
      recognizer = await vision.GestureRecognizer.createFromOptions(fileset, {
        baseOptions: {
          modelAssetPath:
            'https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task',
          delegate: 'GPU',
        },
        runningMode: 'VIDEO',
        numHands: 2,
      });
      setGestureStatus('Gestures on');
    } catch {
      recognizer = null;
      setGestureStatus('Gestures failed');
    }
  }

  function toggleGestures() {
    const next = !gestureEnabled();
    setGestureEnabled(next);
    if (!next) {
      setGestureStatus('Gestures off');
    } else if (recognizer) {
      setGestureStatus('Gestures on');
    } else {
      initMediaPipe();
    }
  }

  function drawOverlay() {
    const canvas = canvasRef;
    const video = videoRef;
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const w = window.innerWidth;
    const h = window.innerHeight;
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    ctx.clearRect(0, 0, w, h);

    const acc = getComputedStyle(document.documentElement).getPropertyValue('--acc').trim() || '#ff2a1f';

    // Draw detected object corner brackets + labels
    for (const obj of detectedObjects()) {
      const bx = obj.x * w;
      const by = obj.y * h;
      const bw = obj.w * w;
      const bh = obj.h * h;
      const cLen = 14;
      ctx.strokeStyle = acc;
      ctx.lineWidth = 2;
      ctx.beginPath();
      // Top-left
      ctx.moveTo(bx, by + cLen); ctx.lineTo(bx, by); ctx.lineTo(bx + cLen, by);
      // Top-right
      ctx.moveTo(bx + bw - cLen, by); ctx.lineTo(bx + bw, by); ctx.lineTo(bx + bw, by + cLen);
      // Bottom-left
      ctx.moveTo(bx, by + bh - cLen); ctx.lineTo(bx, by + bh); ctx.lineTo(bx + cLen, by + bh);
      // Bottom-right
      ctx.moveTo(bx + bw - cLen, by + bh); ctx.lineTo(bx + bw, by + bh); ctx.lineTo(bx + bw, by + bh - cLen);
      ctx.stroke();

      ctx.font = '12px "Cascadia Mono", Consolas, monospace';
      const tw = ctx.measureText(obj.label).width + 16;
      ctx.fillStyle = 'rgba(8,3,4,0.84)';
      ctx.beginPath();
      ctx.roundRect(bx, Math.max(8, by - 28), tw, 22, 6);
      ctx.fill();
      ctx.fillStyle = '#ffe8e4';
      ctx.fillText(obj.label, bx + 8, Math.max(23, by - 13));
    }

    // Hand tracking via MediaPipe
    const now = performance.now();
    if (gestureEnabled() && recognizer && video && video.readyState >= 2) {
      try {
        const res = (recognizer as { recognizeForVideo: (v: HTMLVideoElement, t: number) => any }).recognizeForVideo(video, now);
        const landmarks = res?.landmarks as { x: number; y: number }[][] | undefined;
        const gestures = res?.gestures as { categoryName: string; score: number }[][] | undefined;

        if (landmarks && landmarks.length > 0) {
          const tipIndices = [4, 8, 12, 16, 20];
          for (const hand of landmarks) {
            for (const ti of tipIndices) {
              const pt = hand[ti];
              if (!pt) continue;
              // Video is mirrored via scaleX(-1)
              const px = (1 - pt.x) * w;
              const py = pt.y * h;
              ctx.save();
              ctx.shadowColor = acc;
              ctx.shadowBlur = 14;
              ctx.fillStyle = '#ffe8e4';
              ctx.beginPath();
              ctx.arc(px, py, 5, 0, Math.PI * 2);
              ctx.fill();
              ctx.restore();
            }
          }

          const topGesture = gestures?.[0]?.[0]?.categoryName ?? '';
          const busy = ultronStore.phase() === 'thinking' || ultronStore.phase() === 'speaking';

          if (topGesture === 'Open_Palm' && busy) {
            if (!holdPalmStart) holdPalmStart = now;
            const prog = Math.min(1, (now - holdPalmStart) / 600);
            drawHoldChip(ctx, w * 0.5, h * 0.25, prog, '✋ Hold to stop', acc);
            if (prog >= 1) {
              holdPalmStart = 0;
              ultronStore.interruptAssistant();
              setStoppedFeedbackAt(now);
            }
          } else {
            holdPalmStart = 0;
          }

          if (topGesture === 'Pointing_Up' && now - lastAskAt > 2500) {
            if (!holdPointStart) holdPointStart = now;
            const prog = Math.min(1, (now - holdPointStart) / 900);
            drawHoldChip(ctx, w * 0.5, h * 0.25, prog, '☝ Hold to ask', acc);
            if (prog >= 1) {
              holdPointStart = 0;
              lastAskAt = now;
              askWhatIsThis();
            }
          } else if (topGesture !== 'Pointing_Up') {
            holdPointStart = 0;
          }
        } else {
          holdPalmStart = 0;
          holdPointStart = 0;
        }
      } catch {
        // ignore transient frame errors
      }
    }

    if (stoppedFeedbackAt() > 0 && now - stoppedFeedbackAt() < 1200) {
      drawHoldChip(ctx, w * 0.5, h * 0.25, 1, '✓ Stopped', '#5fe08a');
    }
  }

  function drawHoldChip(
    ctx: CanvasRenderingContext2D,
    cx: number,
    cy: number,
    progress: number,
    label: string,
    color: string,
  ) {
    ctx.save();
    ctx.font = '13px "Cascadia Mono", Consolas, monospace';
    const tw = ctx.measureText(label).width + 44;
    ctx.fillStyle = 'rgba(8,3,4,0.85)';
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.roundRect(cx - tw / 2, cy - 18, tw, 36, 999);
    ctx.fill();
    ctx.stroke();

    // Progress ring
    ctx.beginPath();
    ctx.arc(cx - tw / 2 + 18, cy, 8, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * progress);
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.5;
    ctx.stroke();

    ctx.fillStyle = '#ffe8e4';
    ctx.fillText(label, cx - tw / 2 + 34, cy + 4);
    ctx.restore();
  }

  async function askWhatIsThis() {
    ultronStore.pushTranscript('user', 'What is this?');
    if (!videoRef) {
      ultronStore.sendCommand('What is this?');
      return;
    }
    try {
      const snap = document.createElement('canvas');
      snap.width = 640;
      snap.height = 360;
      const sctx = snap.getContext('2d');
      if (sctx) {
        sctx.drawImage(videoRef, 0, 0, snap.width, snap.height);
        const frame = snap.toDataURL('image/jpeg', 0.78);
        ultronStore.sendWs('vision_query', { query: 'What is in front of the camera? Identify and describe it clearly.', frame });
      }
    } catch {
      // ignore
    }
  }

  async function toggleMini() {
    if (miniMode()) {
      if (pipWindow()) {
        try { pipWindow()?.close(); } catch {}
        setPipWindow(null);
      }
      setMiniMode(false);
      return;
    }

    const docPip = (window as unknown as { documentPictureInPicture?: { requestWindow: (opts: { width: number; height: number }) => Promise<Window> } }).documentPictureInPicture;
    if (docPip) {
      try {
        const w = await docPip.requestWindow({ width: 320, height: 200 });
        w.document.body.style.cssText = 'margin:0;background:#000;overflow:hidden;position:relative;font-family:monospace;';
        const vid = w.document.createElement('video');
        vid.autoplay = true;
        vid.muted = true;
        vid.srcObject = stream;
        vid.style.cssText = 'width:100%;height:100%;object-fit:cover;transform:scaleX(-1);';
        const badge = w.document.createElement('div');
        badge.textContent = `${((ultronStore.settings().assistantName || 'Nova').trim() || 'Nova').toUpperCase()} · VISION`;
        badge.style.cssText = 'position:absolute;top:8px;left:8px;padding:3px 8px;border-radius:999px;background:rgba(8,3,4,.8);color:#ffe8e4;font-size:10px;';
        const backBtn = w.document.createElement('button');
        backBtn.textContent = '⤢ Back';
        backBtn.style.cssText = 'position:absolute;top:8px;right:40px;padding:3px 8px;border-radius:6px;background:rgba(8,3,4,.8);color:#ffe8e4;border:1px solid #ff2a1f;cursor:pointer;font-size:11px;';
        backBtn.onclick = () => w.close();
        const closeBtn = w.document.createElement('button');
        closeBtn.textContent = '✕';
        closeBtn.style.cssText = 'position:absolute;top:8px;right:8px;padding:3px 8px;border-radius:6px;background:rgba(8,3,4,.8);color:#ffe8e4;border:1px solid #ff2a1f;cursor:pointer;font-size:11px;';
        closeBtn.onclick = () => { w.close(); ultronStore.setVisionOpen(false); };
        w.document.body.append(vid, badge, backBtn, closeBtn);
        w.addEventListener('pagehide', () => {
          setPipWindow(null);
          setMiniMode(false);
        });
        setPipWindow(w);
        setMiniMode(true);
        return;
      } catch {
        // fallback to in-page draggable mini card
      }
    }
    setMiniMode(true);
  }

  // Draggable in-page mini card handler
  const onMiniPointerDown = (e: PointerEvent) => {
    if ((e.target as HTMLElement).tagName === 'BUTTON') return;
    const startX = e.clientX - dragPos().x;
    const startY = e.clientY - dragPos().y;
    const onMove = (me: PointerEvent) => {
      setDragPos({
        x: Math.max(8, Math.min(window.innerWidth - 328, me.clientX - startX)),
        y: Math.max(8, Math.min(window.innerHeight - 208, me.clientY - startY)),
      });
    };
    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
  };

  // Expose object label updates from backend if emitted
  createEffect(() => {
    // Keep clean hook for future vision bounding boxes
    setDetectedObjects((prev) => prev);
  });

  const lastCaptions = createMemo(() =>
    ultronStore.transcript().filter((m) => m.who !== 'system').slice(-2),
  );

  const badgeText = createMemo(() => {
    if (camStatus() === 'on') return 'VISION · camera on';
    if (camStatus() === 'starting') return 'VISION · starting camera';
    return 'VISION · no camera';
  });

  return (
    <Show
      when={!miniMode()}
      fallback={
        <Show when={!pipWindow()}>
          <div
            class="jv-vis-page"
            style={{ left: `${dragPos().x}px`, top: `${dragPos().y}px` }}
            onPointerDown={onMiniPointerDown}
          >
            <video
              ref={(el) => {
                videoRef = el;
                if (stream) el.srcObject = stream;
              }}
              class="jv-vis-video"
              autoplay
              muted
              playsinline
            />
            <div class="jv-vis-badge" style={{ top: '8px', left: '8px', 'font-size': '10px', padding: '3px 8px' }}>
              {`${((ultronStore.settings().assistantName || 'Nova').trim() || 'Nova').toUpperCase()} · VISION`}
            </div>
            <div style={{ position: 'absolute', top: '8px', right: '8px', display: 'flex', gap: '4px', 'z-index': 5 }}>
              <button type="button" class="jv-vis-btn" style={{ padding: '4px 8px' }} onClick={toggleMini}>
                ⤢ Back
              </button>
              <button
                type="button"
                class="jv-vis-btn"
                style={{ padding: '4px 8px' }}
                onClick={() => ultronStore.setVisionOpen(false)}
              >
                ✕
              </button>
            </div>
          </div>
        </Show>
      }
    >
      <div class="jv-vis-root">
        <video ref={videoRef} class="jv-vis-video" autoplay muted playsinline />
        <div
          class="jv-vis-vignette"
          classList={{
            listening: ultronStore.phase() === 'listening',
            thinking: ultronStore.phase() === 'thinking',
            speaking: ultronStore.phase() === 'speaking',
          }}
        />
        <canvas ref={canvasRef} class="jv-vis-marks" />

        <div class="jv-vis-badge">
          <span class="jv-vis-rec" />
          <span>{badgeText()}</span>
        </div>

        <div class="jv-vis-bar">
          <button type="button" class="jv-vis-btn" onClick={toggleMini}>
            {miniMode() ? '⤢ Full screen' : '⧉ Mini'}
          </button>
          <button type="button" class="jv-vis-btn" onClick={toggleGestures}>
            {gestureStatus()}
          </button>
          <button
            type="button"
            class="jv-vis-btn"
            onClick={() => ultronStore.setVisionOpen(false)}
          >
            ✕ Exit vision
          </button>
        </div>

        <Show when={hintsVisible()}>
          <div class="jv-vis-hints">
            <span>✋ hold while I talk: stop</span>
            <span>☝ hold: “what is this?”</span>
          </div>
        </Show>

        <div class="jv-captions">
          <For each={lastCaptions()}>
            {(cap) => (
              <div
                class="jv-cap-line"
                classList={{
                  'jv-cap-ultron': cap.who === 'ultron',
                  'jv-cap-user': cap.who === 'user',
                }}
              >
                {cap.text}
              </div>
            )}
          </For>
        </div>
      </div>
    </Show>
  );
}
