import { useEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import {
  Activity,
  Eye,
  Mic,
  MousePointerClick,
  Pause,
  Play,
} from 'lucide-react';
import { NOVA_THEMES, ORB_STATES, PINNED_MOMENTS, type OrbPreviewState } from '../data/novaData';
import { trackEvent } from '../utils/analytics';
import { NeuralOrbCanvas } from './NeuralOrbCanvas';

const MOMENT_ICONS = [Mic, Eye, MousePointerClick, Activity] as const;

const ORB_STATE_DURATIONS_MS: Record<OrbPreviewState, number> = {
  idle: 2400,
  listen: 2800,
  hard: 2400,
  tool: 3000,
  speak: 3200,
};

interface TelemetryDashboardProps {
  orbState: OrbPreviewState;
  orbThemeId: string;
  orbPaused: boolean;
  simulatedLabel: string;
  onChangeOrbState: (state: OrbPreviewState) => void;
  onChangeOrbTheme: (themeId: string) => void;
  onToggleOrbPaused: () => void;
}

export function TelemetryDashboard({
  orbState,
  orbThemeId,
  orbPaused,
  simulatedLabel,
  onChangeOrbState,
  onChangeOrbTheme,
  onToggleOrbPaused,
}: TelemetryDashboardProps) {
  const [activeIdx, setActiveIdx] = useState(0);
  const detailRef = useRef<HTMLDivElement | null>(null);
  const activeMoment = PINNED_MOMENTS[activeIdx] ?? PINNED_MOMENTS[0];
  const currentOrbSpec = ORB_STATES.find((s) => s.id === orbState) ?? ORB_STATES[0];
  const currentOrbTheme = NOVA_THEMES.find((t) => t.id === orbThemeId) ?? NOVA_THEMES[2];

  useEffect(() => {
    if (orbPaused || simulatedLabel) return undefined;

    const delay = ORB_STATE_DURATIONS_MS[orbState] ?? 2800;
    const timerId = window.setTimeout(() => {
      const stateIdx = ORB_STATES.findIndex((s) => s.id === orbState);
      const nextState = ORB_STATES[(stateIdx + 1) % ORB_STATES.length];
      const themeIdx = NOVA_THEMES.findIndex((t) => t.id === orbThemeId);
      const nextTheme = NOVA_THEMES[(themeIdx + 1) % NOVA_THEMES.length];

      onChangeOrbState(nextState.id);
      onChangeOrbTheme(nextTheme.id);
    }, delay);

    return () => window.clearTimeout(timerId);
  }, [orbPaused, orbState, orbThemeId, simulatedLabel, onChangeOrbState, onChangeOrbTheme]);

  const handleSelectMoment = (idx: number) => {
    setActiveIdx(idx);
    if (
      detailRef.current &&
      !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      gsap.fromTo(
        detailRef.current,
        { opacity: 0.4, y: 6 },
        {
          opacity: 1,
          y: 0,
          duration: 0.25,
          ease: 'power2.out',
          clearProps: 'transform,opacity',
        }
      );
      const cells = detailRef.current.querySelectorAll('.ops-telemetry-cell');
      if (cells.length > 0) {
        gsap.fromTo(
          cells,
          { opacity: 0, y: 8 },
          {
            opacity: 1,
            y: 0,
            duration: 0.32,
            stagger: 0.045,
            ease: 'power2.out',
            clearProps: 'transform,opacity',
          }
        );
      }
    }
  };

  return (
    <section
      id="telemetry"
      className="section section--compact"
      aria-labelledby="telemetry-heading"
    >
      <div className="container js-reveal">
        <div className="section-head">
          <h2 id="telemetry-heading" className="section-head__title">
            <span className="head-mute">Live architecture</span>
            {' '}and Neural Orb studio.
          </h2>
          <p className="section-head__lead lead">
            Inspect the interactive Neural Orb HUD states alongside verified Python runtime modules and fallback paths.
          </p>
        </div>

        <div className="studio-split">
          {/* Interactive Neural Orb Instrument */}
          <div className="orb-instrument" data-slot="hero-orb" data-kind="product">
            <div className="orb-instrument__header">
              <div className="orb-instrument__title-group">
                <span
                  className={`live-pulse-dot ${orbPaused ? 'live-pulse-dot--paused' : ''}`}
                  aria-hidden="true"
                />
                <span className="orb-instrument__title">Neural Orb Instrument</span>
              </div>
              <button
                type="button"
                className="chip-btn"
                aria-pressed={orbPaused}
                onClick={onToggleOrbPaused}
              >
                {orbPaused ? <Play size={14} /> : <Pause size={14} />}
                <span>{orbPaused ? 'Resume' : 'Pause'}</span>
              </button>
            </div>

            <div className="orb-canvas-wrap">
              {!orbPaused && !simulatedLabel && (
                <div className="orb-cycle-bar" aria-hidden="true">
                  <span
                    key={`${orbState}-${orbThemeId}`}
                    className="orb-cycle-bar__fill"
                    style={{
                      backgroundColor: currentOrbTheme.hex,
                      animationDuration: `${ORB_STATE_DURATIONS_MS[orbState] ?? 2800}ms`,
                    }}
                  />
                </div>
              )}
              <NeuralOrbCanvas
                orbState={orbState}
                accentHex={currentOrbTheme.hex}
                paused={orbPaused}
              />
              <div className="orb-readout" role="status" aria-live="polite">
                <span>
                  {simulatedLabel
                    ? `dispatch: ${simulatedLabel}`
                    : currentOrbSpec.telemetry}
                </span>
                <span className="orb-readout__theme">
                  <span
                    className="orb-readout__dot"
                    style={{ backgroundColor: currentOrbTheme.hex }}
                    aria-hidden="true"
                  />
                  <span>{currentOrbTheme.label}</span>
                </span>
              </div>
            </div>

            <div className="orb-controls">
              <div className="segmented-row" role="group" aria-label="Orb activity states">
                {ORB_STATES.map((spec) => (
                  <button
                    key={spec.id}
                    type="button"
                    className="chip-btn"
                    aria-pressed={orbState === spec.id}
                    onClick={() => {
                      onChangeOrbState(spec.id);
                      trackEvent('orb_state_change', { state: spec.id });
                    }}
                  >
                    {spec.label}
                  </button>
                ))}
              </div>

              <div className="theme-swatches" role="group" aria-label="HUD accent themes">
                {NOVA_THEMES.map((theme) => (
                  <button
                    key={theme.id}
                    type="button"
                    className="swatch-btn"
                    title={theme.label}
                    aria-label={`Select ${theme.label} orb theme`}
                    aria-pressed={orbThemeId === theme.id}
                    onClick={() => {
                      onChangeOrbTheme(theme.id);
                      trackEvent('orb_theme_change', { theme: theme.id });
                    }}
                  >
                    <span
                      className="swatch-dot"
                      style={{ backgroundColor: theme.hex }}
                      aria-hidden="true"
                    />
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Runtime Architecture Layers */}
          <div className="ops-console">
            <div className="ops-console__tabs" role="tablist" aria-label="Runtime pipeline layers">
              {PINNED_MOMENTS.map((moment, idx) => {
                const Icon = MOMENT_ICONS[idx] ?? Activity;
                const isSelected = idx === activeIdx;
                return (
                  <button
                    key={moment.id}
                    type="button"
                    role="tab"
                    aria-selected={isSelected}
                    className={`ops-layer-btn ${isSelected ? 'ops-layer-btn--active' : ''}`}
                    onClick={() => handleSelectMoment(idx)}
                  >
                    <span className="ops-layer-btn__icon">
                      <Icon size={15} strokeWidth={1.85} aria-hidden="true" />
                    </span>
                    <span className="ops-layer-btn__text">
                      <span className="ops-layer-btn__title">{moment.title}</span>
                      <span className="ops-layer-btn__source">{moment.source}</span>
                    </span>
                  </button>
                );
              })}
            </div>

            <div ref={detailRef} className="ops-console__main" role="tabpanel">
              <div className="ops-console__header">
                <h3 className="ops-console__title">{activeMoment.title}</h3>
                <code className="ops-console__file">{activeMoment.source}</code>
              </div>

              <p className="ops-console__summary">{activeMoment.summary}</p>

              <div className="ops-telemetry-grid">
                <div className="ops-telemetry-cell">
                  <span className="ops-telemetry-cell__label">Primary path</span>
                  <span className="ops-telemetry-cell__value">{activeMoment.pipeline}</span>
                </div>
                <div className="ops-telemetry-cell">
                  <span className="ops-telemetry-cell__label">Safety fallback</span>
                  <span className="ops-telemetry-cell__value">{activeMoment.fallback}</span>
                </div>
                <div className="ops-telemetry-cell">
                  <span className="ops-telemetry-cell__label">Runtime surface</span>
                  <span className="ops-telemetry-cell__value">{activeMoment.latencyLabel}</span>
                </div>
                <div className="ops-telemetry-cell">
                  <span className="ops-telemetry-cell__label">Operator control</span>
                  <span className="ops-telemetry-cell__value">{activeMoment.controlLabel}</span>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
