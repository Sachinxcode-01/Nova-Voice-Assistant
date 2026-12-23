import {
  Camera,
  Check,
  Copy,
  ExternalLink,
  Globe,
  MapPin,
  Navigation,
  QrCode,
  Route,
  Star,
  X,
} from 'lucide-solid';
import { For, Show, createEffect, createMemo, createSignal, onMount } from 'solid-js';
import { ultronStore } from '../state/ultronStore';
import type { MapPlace, MapState } from '../types/ultron';

type MapsTab = '2d' | '3d' | 'arrival' | 'qr';

interface MapsConfigResponse {
  ok: boolean;
  hasKey: boolean;
  hasBrowserKey: boolean;
  apiKey: string;
  lastMap?: MapState | null;
}

declare global {
  interface Window {
    google?: {
      maps?: {
        importLibrary?: (name: string) => Promise<Record<string, any>>;
      };
    };
    __novaMapsLoader?: Promise<void>;
  }
}

function loadGoogleMapsSdk(apiKey: string): Promise<void> {
  if (window.google?.maps?.importLibrary) return Promise.resolve();
  if (window.__novaMapsLoader) return window.__novaMapsLoader;
  window.__novaMapsLoader = new Promise<void>((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>('script[data-nova-gmaps]');
    if (existing) {
      existing.addEventListener('load', () => resolve(), { once: true });
      existing.addEventListener('error', () => reject(new Error('Google Maps script failed')), { once: true });
      return;
    }
    const s = document.createElement('script');
    s.dataset.novaGmaps = '1';
    s.async = true;
    s.defer = true;
    s.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}&v=weekly&loading=async`;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error('Google Maps script failed to load'));
    document.head.appendChild(s);
  });
  return window.__novaMapsLoader;
}

function buildFallbackSvgPath(points: [number, number][], w = 460, h = 210, pad = 22): string {
  if (points.length < 2) return '';
  let minLat = Infinity;
  let maxLat = -Infinity;
  let minLng = Infinity;
  let maxLng = -Infinity;
  for (const [lat, lng] of points) {
    if (lat < minLat) minLat = lat;
    if (lat > maxLat) maxLat = lat;
    if (lng < minLng) minLng = lng;
    if (lng > maxLng) maxLng = lng;
  }
  const latSpan = Math.max(0.002, maxLat - minLat);
  const lngSpan = Math.max(0.002, maxLng - minLng);
  return points
    .map(([lat, lng], idx) => {
      const x = pad + ((lng - minLng) / lngSpan) * (w - pad * 2);
      const y = h - pad - ((lat - minLat) / latSpan) * (h - pad * 2);
      return `${idx === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
}

function projectPoint(
  lat: number,
  lng: number,
  points: [number, number][],
  w = 460,
  h = 210,
  pad = 22,
): { x: number; y: number } {
  let minLat = Infinity;
  let maxLat = -Infinity;
  let minLng = Infinity;
  let maxLng = -Infinity;
  for (const [plat, plng] of points) {
    if (plat < minLat) minLat = plat;
    if (plat > maxLat) maxLat = plat;
    if (plng < minLng) minLng = plng;
    if (plng > maxLng) maxLng = plng;
  }
  const latSpan = Math.max(0.002, maxLat - minLat);
  const lngSpan = Math.max(0.002, maxLng - minLng);
  return {
    x: pad + ((lng - minLng) / lngSpan) * (w - pad * 2),
    y: h - pad - ((lat - minLat) / latSpan) * (h - pad * 2),
  };
}

export function MapsDrawer() {
  const [tab, setTab] = createSignal<MapsTab>('2d');
  const [mapsConfig, setMapsConfig] = createSignal<MapsConfigResponse | null>(null);
  const [sdkReady, setSdkReady] = createSignal(false);
  const [sdkError, setSdkError] = createSignal('');
  const [copied, setCopied] = createSignal(false);
  const [streetViewFailed, setStreetViewFailed] = createSignal(false);

  let map2dRef: HTMLDivElement | undefined;
  let map3dContainerRef: HTMLDivElement | undefined;

  const state = createMemo(() => ultronStore.mapState());
  const backendBase = () => ultronStore.getBackendHttpBase();

  const streetViewSrc = createMemo(() => {
    const raw = state()?.streetViewUrl || '';
    if (!raw) return '';
    return raw.startsWith('http') ? raw : `${backendBase()}${raw}`;
  });

  const allPreviewPoints = createMemo<[number, number][]>(() => {
    const st = state();
    if (!st) return [];
    const pts: [number, number][] = [];
    if (st.route?.polylineSample?.length) {
      for (const p of st.route.polylineSample) pts.push(p);
    }
    if (st.route?.start) pts.push([st.route.start.lat, st.route.start.lng]);
    if (st.route?.end) pts.push([st.route.end.lat, st.route.end.lng]);
    for (const pl of st.places ?? []) {
      if (typeof pl.lat === 'number' && typeof pl.lng === 'number') {
        pts.push([pl.lat, pl.lng]);
      }
    }
    if (pts.length === 0 && st.center) pts.push([st.center.lat, st.center.lng]);
    return pts;
  });

  onMount(async () => {
    try {
      const resp = await fetch(`${backendBase()}/maps/config`);
      if (resp.ok) {
        const cfg = (await resp.json()) as MapsConfigResponse;
        setMapsConfig(cfg);
        if (cfg.lastMap && !ultronStore.mapState()) {
          ultronStore.setMapState(cfg.lastMap);
        }
        if (cfg.hasBrowserKey && cfg.apiKey) {
          await loadGoogleMapsSdk(cfg.apiKey);
          setSdkReady(true);
        }
      }
    } catch (err) {
      setSdkError(String(err));
    }
  });

  // Switch active tab automatically when agent emits a new mode
  createEffect(() => {
    const st = state();
    setStreetViewFailed(false);
    if (!st) return;
    if (st.mode === 'preview_3d') setTab('3d');
    else setTab('2d');
  });

  // Render interactive Google Maps 2D map when browser key is available
  createEffect(() => {
    const ready = sdkReady();
    const currentTab = tab();
    const st = state();
    if (!ready || currentTab !== '2d' || !map2dRef || !st) return;
    const importLib = window.google?.maps?.importLibrary;
    if (!importLib) return;

    void (async () => {
      try {
        const mapsLib = await importLib('maps');
        const center = st.center ?? st.route?.end ?? { lat: 12.9716, lng: 77.5946 };
        const map = new mapsLib.Map(map2dRef, {
          center,
          zoom: st.zoom ?? 13,
          mapTypeControl: false,
          streetViewControl: false,
          fullscreenControl: false,
          styles: [
            { elementType: 'geometry', stylers: [{ color: '#0d1822' }] },
            { elementType: 'labels.text.fill', stylers: [{ color: '#8ea8bd' }] },
            { elementType: 'labels.text.stroke', stylers: [{ color: '#08121a' }] },
            { featureType: 'road', elementType: 'geometry', stylers: [{ color: '#1b3144' }] },
            { featureType: 'water', elementType: 'geometry', stylers: [{ color: '#061118' }] },
          ],
        });

        if (st.route?.polylineSample?.length) {
          const path = st.route.polylineSample.map(([lat, lng]) => ({ lat, lng }));
          new mapsLib.Polyline({
            path,
            strokeColor: '#3ee6ff',
            strokeOpacity: 0.92,
            strokeWeight: 4,
            map,
          });
          const bounds = new mapsLib.LatLngBounds();
          for (const pt of path) bounds.extend(pt);
          map.fitBounds(bounds, 36);
        } else if (st.places?.length) {
          const bounds = new mapsLib.LatLngBounds();
          let count = 0;
          for (const pl of st.places) {
            if (typeof pl.lat === 'number' && typeof pl.lng === 'number') {
              bounds.extend({ lat: pl.lat, lng: pl.lng });
              count += 1;
            }
          }
          if (count > 1) map.fitBounds(bounds, 44);
        }

        const markerLib = await importLib('marker').catch(() => null);
        if (markerLib?.AdvancedMarkerElement) {
          for (const pl of st.places ?? []) {
            if (typeof pl.lat === 'number' && typeof pl.lng === 'number') {
              new markerLib.AdvancedMarkerElement({
                map,
                position: { lat: pl.lat, lng: pl.lng },
                title: pl.name,
              });
            }
          }
        }
      } catch (err) {
        setSdkError(String(err));
      }
    })();
  });

  // Render <gmp-map-3d> fly-over preview when browser key is available
  createEffect(() => {
    const ready = sdkReady();
    const currentTab = tab();
    const st = state();
    if (!ready || currentTab !== '3d' || !map3dContainerRef || !st) return;
    const importLib = window.google?.maps?.importLibrary;
    if (!importLib) return;

    const target = st.center ?? st.route?.end ?? { lat: 12.9716, lng: 77.5946 };
    const range = st.camera?.range ?? 650;
    const tilt = st.camera?.tilt ?? 62;
    const heading = st.camera?.heading ?? 25;

    void (async () => {
      try {
        await importLib('maps3d');
        if (!map3dContainerRef) return;
        map3dContainerRef.innerHTML = '';
        const el = document.createElement('gmp-map-3d');
        el.setAttribute('mode', 'hybrid');
        el.setAttribute('center', `${target.lat},${target.lng},20`);
        el.setAttribute('range', String(range));
        el.setAttribute('tilt', String(tilt));
        el.setAttribute('heading', String(heading));
        el.style.width = '100%';
        el.style.height = '100%';
        el.style.display = 'block';
        el.style.borderRadius = '12px';
        map3dContainerRef.appendChild(el);
      } catch (err) {
        setSdkError(String(err));
      }
    })();
  });

  const copyLink = async () => {
    const link = state()?.deepLink || state()?.qrTarget || '';
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  const renderPlaceCard = (place: MapPlace) => (
    <div
      style={{
        padding: '10px 12px',
        'border-radius': '12px',
        background: 'rgba(255,255,255,0.035)',
        border: '1px solid rgba(255,255,255,0.08)',
        display: 'grid',
        gap: '4px',
      }}
    >
      <div style={{ display: 'flex', 'align-items': 'center', 'justify-content': 'space-between', gap: '8px' }}>
        <strong style={{ 'font-size': '13px', color: 'var(--text)' }}>{place.name}</strong>
        <Show when={typeof place.rating === 'number'}>
          <span
            style={{
              display: 'inline-flex',
              'align-items': 'center',
              gap: '3px',
              'font-size': '11.5px',
              color: '#ffc247',
              'white-space': 'nowrap',
            }}
          >
            <Star size={11} />
            {place.rating}
            <Show when={place.ratingCount}>
              <span style={{ color: 'var(--muted)' }}>({place.ratingCount})</span>
            </Show>
          </span>
        </Show>
      </div>
      <div style={{ display: 'flex', 'flex-wrap': 'wrap', gap: '8px', 'font-size': '11px', color: 'var(--muted)' }}>
        <Show when={place.category}>
          <span>{place.category}</span>
        </Show>
        <Show when={place.openNow === true}>
          <span style={{ color: '#5fe08a' }}>Open now</span>
        </Show>
        <Show when={place.openNow === false}>
          <span style={{ color: '#ff6b6b' }}>Closed</span>
        </Show>
        <Show when={typeof place.detourMinutes === 'number'}>
          <span style={{ color: '#3ee6ff' }}>{`+${place.detourMinutes} min detour`}</span>
        </Show>
      </div>
      <Show when={place.vibeSummary}>
        <div style={{ 'font-size': '12px', color: 'var(--text)', 'line-height': '1.4', opacity: 0.9 }}>
          {place.vibeSummary}
        </div>
      </Show>
      <Show when={place.address}>
        <div style={{ 'font-size': '11px', color: 'var(--muted)' }}>{place.address}</div>
      </Show>
    </div>
  );

  return (
    <>
      <div class="jv-drawer-backdrop" onClick={() => ultronStore.setMapsOpen(false)} />
      <aside class="jv-drawer jv-actions" aria-label="Maps & navigation">
        <div class="jv-drawer-head">
          <div>
            <h2>{state()?.title || 'Maps & Routes'}</h2>
            <div style={{ 'font-size': '11.5px', color: 'var(--muted)', 'margin-top': '2px' }}>
              {state()?.subtitle ||
                (state()?.route
                  ? `${state()!.route!.durationText} · ${state()!.route!.distanceText}`
                  : 'Voice-driven Google Maps, 3D preview & phone handoff')}
            </div>
          </div>
          <button
            type="button"
            class="jv-icon"
            aria-label="Close maps drawer"
            onClick={() => ultronStore.setMapsOpen(false)}
          >
            <X size={18} />
          </button>
        </div>

        <Show when={state()?.commuteAlert}>
          {(alert) => (
            <div
              role="alert"
              style={{
                padding: '10px 12px',
                'border-radius': '12px',
                'margin-bottom': '12px',
                background: 'rgba(255, 194, 71, 0.14)',
                border: '1px solid rgba(255, 194, 71, 0.45)',
                color: '#ffe29d',
                'font-size': '12.5px',
                'line-height': '1.4',
              }}
            >
              <strong style={{ display: 'block', 'margin-bottom': '2px' }}>
                {`Commute Alert · Leave in ${alert().leaveInMin} min`}
              </strong>
              {alert().message}
            </div>
          )}
        </Show>

        {/* View Tabs */}
        <div style={{ display: 'grid', 'grid-template-columns': 'repeat(4, 1fr)', gap: '6px', 'margin-bottom': '12px' }}>
          {(
            [
              { id: '2d', label: '2D Map', icon: MapPin },
              { id: '3d', label: '3D View', icon: Globe },
              { id: 'arrival', label: 'Arrival', icon: Camera },
              { id: 'qr', label: 'Phone QR', icon: QrCode },
            ] as const
          ).map((t) => {
            const Icon = t.icon;
            return (
              <button
                type="button"
                onClick={() => setTab(t.id)}
                style={{
                  display: 'flex',
                  'align-items': 'center',
                  'justify-content': 'center',
                  gap: '5px',
                  padding: '8px 6px',
                  'border-radius': '10px',
                  border: tab() === t.id ? '1px solid var(--acc)' : '1px solid rgba(255,255,255,0.1)',
                  background: tab() === t.id ? 'rgba(62, 230, 255, 0.12)' : 'rgba(255,255,255,0.03)',
                  color: tab() === t.id ? 'var(--text)' : 'var(--muted)',
                  cursor: 'pointer',
                  'font-size': '11.5px',
                  'font-weight': 600,
                }}
              >
                <Icon size={13} />
                {t.label}
              </button>
            );
          })}
        </div>

        <Show
          when={state()}
          fallback={
            <div
              style={{
                padding: '28px 18px',
                'text-align': 'center',
                'border-radius': '14px',
                border: '1px dashed rgba(255,255,255,0.14)',
                color: 'var(--muted)',
                'font-size': '13px',
                'line-height': '1.6',
              }}
            >
              <Navigation size={26} style={{ margin: '0 auto 10px', opacity: 0.7 }} />
              <div>Ask Nova things like:</div>
              <div style={{ color: 'var(--text)', 'margin-top': '8px', 'font-size': '12.5px' }}>
                “Find a quiet cafe near me open now”
              </div>
              <div style={{ color: 'var(--text)', 'font-size': '12.5px' }}>
                “Show me a 3D preview of Brigade Road”
              </div>
              <div style={{ color: 'var(--text)', 'font-size': '12.5px' }}>
                “Route to Electronic City with toll trade-offs”
              </div>
              <div style={{ color: 'var(--text)', 'font-size': '12.5px' }}>
                “Find a petrol pump on my way to the station”
              </div>
            </div>
          }
        >
          {(st) => (
            <div style={{ display: 'grid', gap: '12px' }}>
              {/* 2D Map View */}
              <Show when={tab() === '2d'}>
                <Show
                  when={sdkReady() && !sdkError()}
                  fallback={
                    <div
                      style={{
                        'border-radius': '12px',
                        border: '1px solid rgba(255,255,255,0.1)',
                        background: 'radial-gradient(circle at 30% 25%, #112a3d 0%, #07131c 75%)',
                        padding: '10px',
                      }}
                    >
                      <svg viewBox="0 0 460 210" style={{ width: '100%', height: '210px', display: 'block' }}>
                        <defs>
                          <pattern id="novaMapGrid" width="28" height="28" patternUnits="userSpaceOnUse">
                            <path d="M 28 0 L 0 0 0 28" fill="none" stroke="rgba(62,230,255,0.08)" stroke-width="1" />
                          </pattern>
                        </defs>
                        <rect width="460" height="210" fill="url(#novaMapGrid)" rx="8" />
                        <Show when={(st().route?.polylineSample?.length ?? 0) >= 2}>
                          <path
                            d={buildFallbackSvgPath(st().route!.polylineSample!)}
                            fill="none"
                            stroke="#3ee6ff"
                            stroke-width="3.5"
                            stroke-linecap="round"
                            stroke-linejoin="round"
                          />
                        </Show>
                        <For each={allPreviewPoints().length > 0 ? st().places ?? [] : []}>
                          {(pl) => {
                            if (typeof pl.lat !== 'number' || typeof pl.lng !== 'number') return null;
                            const pt = projectPoint(pl.lat, pl.lng, allPreviewPoints());
                            return (
                              <g>
                                <circle cx={pt.x} cy={pt.y} r="6" fill="#ff4d5e" stroke="#fff" stroke-width="1.5" />
                              </g>
                            );
                          }}
                        </For>
                        <Show when={st().route?.start && allPreviewPoints().length > 0}>
                          {(() => {
                            const s = st().route!.start!;
                            const pt = projectPoint(s.lat, s.lng, allPreviewPoints());
                            return <circle cx={pt.x} cy={pt.y} r="6.5" fill="#5fe08a" stroke="#061118" stroke-width="2" />;
                          })()}
                        </Show>
                        <Show when={st().route?.end && allPreviewPoints().length > 0}>
                          {(() => {
                            const e = st().route!.end!;
                            const pt = projectPoint(e.lat, e.lng, allPreviewPoints());
                            return <circle cx={pt.x} cy={pt.y} r="7" fill="#ff2a1f" stroke="#fff" stroke-width="2" />;
                          })()}
                        </Show>
                      </svg>
                      <Show when={!mapsConfig()?.hasBrowserKey}>
                        <div style={{ 'font-size': '11px', color: 'var(--muted)', 'margin-top': '6px' }}>
                          Schematic preview active — add a browser-restricted <code>GOOGLE_MAPS_API_KEY</code> for live interactive map tiles &amp; 3D fly-overs.
                        </div>
                      </Show>
                    </div>
                  }
                >
                  <div
                    ref={map2dRef}
                    style={{
                      width: '100%',
                      height: '250px',
                      'border-radius': '12px',
                      overflow: 'hidden',
                      border: '1px solid rgba(255,255,255,0.12)',
                    }}
                  />
                </Show>
              </Show>

              {/* 3D Fly-Over View (<gmp-map-3d>) */}
              <Show when={tab() === '3d'}>
                <Show
                  when={sdkReady() && !sdkError()}
                  fallback={
                    <div
                      style={{
                        height: '240px',
                        'border-radius': '12px',
                        border: '1px solid rgba(255,255,255,0.1)',
                        background: 'rgba(255,255,255,0.03)',
                        display: 'grid',
                        'place-items': 'center',
                        padding: '18px',
                        'text-align': 'center',
                        color: 'var(--muted)',
                        'font-size': '12.5px',
                      }}
                    >
                      <div>
                        <Globe size={28} style={{ margin: '0 auto 8px', opacity: 0.7 }} />
                        <div>Photorealistic 3D Fly-Over uses <code>&lt;gmp-map-3d&gt;</code>.</div>
                        <div style={{ 'margin-top': '6px', 'font-size': '11.5px' }}>
                          Set <code>GOOGLE_MAPS_API_KEY</code> (with Maps JavaScript API + Map Tiles enabled) in <code>.env</code>.
                        </div>
                      </div>
                    </div>
                  }
                >
                  <div
                    ref={map3dContainerRef}
                    style={{
                      width: '100%',
                      height: '260px',
                      'border-radius': '12px',
                      overflow: 'hidden',
                      border: '1px solid rgba(255,255,255,0.12)',
                    }}
                  />
                </Show>
              </Show>

              {/* Street View Arrival Card */}
              <Show when={tab() === 'arrival'}>
                <div
                  style={{
                    'border-radius': '12px',
                    overflow: 'hidden',
                    border: '1px solid rgba(255,255,255,0.12)',
                    background: 'rgba(255,255,255,0.03)',
                  }}
                >
                  <Show
                    when={streetViewSrc() && !streetViewFailed()}
                    fallback={
                      <div style={{ padding: '26px 16px', 'text-align': 'center', color: 'var(--muted)', 'font-size': '12px' }}>
                        <Camera size={24} style={{ margin: '0 auto 8px', opacity: 0.65 }} />
                        <div>Street View entrance preview unavailable for this location.</div>
                      </div>
                    }
                  >
                    <img
                      src={streetViewSrc()}
                      alt={`Street View of ${st().title}`}
                      onError={() => setStreetViewFailed(true)}
                      style={{ width: '100%', height: '200px', 'object-fit': 'cover', display: 'block' }}
                    />
                  </Show>
                  <Show when={st().route}>
                    {(rt) => (
                      <div style={{ padding: '10px 12px', display: 'flex', 'justify-content': 'space-between', 'font-size': '12.5px' }}>
                        <strong>{rt().durationText}</strong>
                        <span style={{ color: 'var(--muted)' }}>
                          {rt().distanceText}
                          {rt().trafficDelayMin && rt().trafficDelayMin! >= 3
                            ? ` · +${rt().trafficDelayMin} min traffic`
                            : ' · Light traffic'}
                        </span>
                      </div>
                    )}
                  </Show>
                </div>
              </Show>

              {/* Phone Handoff QR Code */}
              <Show when={tab() === 'qr'}>
                <div
                  style={{
                    padding: '16px',
                    'border-radius': '12px',
                    border: '1px solid rgba(255,255,255,0.12)',
                    background: 'rgba(255,255,255,0.03)',
                    display: 'grid',
                    'justify-items': 'center',
                    gap: '10px',
                    'text-align': 'center',
                  }}
                >
                  <Show
                    when={st().qrDataUrl}
                    fallback={
                      <div style={{ color: 'var(--muted)', 'font-size': '12px' }}>
                        QR unavailable for this link — use Copy or Open below.
                      </div>
                    }
                  >
                    <img
                      src={st().qrDataUrl}
                      alt="Scan to open route on phone"
                      style={{
                        width: '188px',
                        height: '188px',
                        'border-radius': '10px',
                        background: '#fff',
                        padding: '8px',
                      }}
                    />
                  </Show>
                  <div style={{ 'font-size': '12px', color: 'var(--muted)' }}>
                    Scan with your phone camera, or ask Nova: “Send this route link to my WhatsApp”.
                  </div>
                  <div style={{ display: 'flex', gap: '8px' }}>
                    <button
                      type="button"
                      onClick={() => void copyLink()}
                      style={{
                        display: 'inline-flex',
                        'align-items': 'center',
                        gap: '6px',
                        padding: '7px 12px',
                        'border-radius': '8px',
                        border: '1px solid rgba(255,255,255,0.18)',
                        background: 'rgba(255,255,255,0.06)',
                        color: 'var(--text)',
                        cursor: 'pointer',
                        'font-size': '12px',
                      }}
                    >
                      <Show when={copied()} fallback={<Copy size={13} />}>
                        <Check size={13} />
                      </Show>
                      {copied() ? 'Copied' : 'Copy Link'}
                    </button>
                    <Show when={st().deepLink}>
                      <a
                        href={st().deepLink}
                        target="_blank"
                        rel="noreferrer"
                        style={{
                          display: 'inline-flex',
                          'align-items': 'center',
                          gap: '6px',
                          padding: '7px 12px',
                          'border-radius': '8px',
                          background: 'var(--acc)',
                          color: '#061118',
                          'font-weight': 700,
                          'text-decoration': 'none',
                          'font-size': '12px',
                        }}
                      >
                        <ExternalLink size={13} />
                        Open Maps
                      </a>
                    </Show>
                  </div>
                </div>
              </Show>

              {/* Primary Route & Trade-offs */}
              <Show when={st().route}>
                {(rt) => (
                  <div
                    style={{
                      padding: '10px 12px',
                      'border-radius': '12px',
                      background: 'rgba(62, 230, 255, 0.07)',
                      border: '1px solid rgba(62, 230, 255, 0.25)',
                      display: 'grid',
                      gap: '5px',
                    }}
                  >
                    <div style={{ display: 'flex', 'align-items': 'center', 'justify-content': 'space-between' }}>
                      <span style={{ display: 'inline-flex', 'align-items': 'center', gap: '6px', 'font-weight': 600, 'font-size': '13px' }}>
                        <Route size={14} />
                        {rt().label}
                      </span>
                      <span style={{ 'font-size': '13px', color: '#3ee6ff', 'font-weight': 700 }}>
                        {`${rt().durationText} · ${rt().distanceText}`}
                      </span>
                    </div>
                    <Show when={rt().summary}>
                      <div style={{ 'font-size': '11.5px', color: 'var(--muted)' }}>{`Via ${rt().summary}`}</div>
                    </Show>
                    <For each={st().tradeoffs ?? []}>
                      {(line) => (
                        <div style={{ 'font-size': '11.5px', color: 'var(--text)', opacity: 0.9 }}>
                          {`• ${line}`}
                        </div>
                      )}
                    </For>
                  </div>
                )}
              </Show>

              {/* Places / Along-Route Stops */}
              <Show when={(st().places?.length ?? 0) > 0}>
                <div style={{ display: 'grid', gap: '8px' }}>
                  <For each={st().places!}>{(place) => renderPlaceCard(place)}</For>
                </div>
              </Show>
            </div>
          )}
        </Show>
      </aside>
    </>
  );
}
