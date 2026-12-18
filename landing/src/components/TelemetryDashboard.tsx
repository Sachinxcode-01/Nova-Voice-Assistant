import { useRef, useState } from 'react';
import gsap from 'gsap';
import {
  Activity,
  Cpu,
  Eye,
  Layers,
  Mic,
  MousePointerClick,
  ShieldCheck,
  Terminal,
} from 'lucide-react';
import { PINNED_MOMENTS } from '../data/novaData';
import { TOOL_SUITE_CATEGORIES } from '../data/tools201Data';
import { AnimatedHeading } from './AnimatedHeading';

const DASHBOARD_METRICS = [
  {
    id: 'tools',
    label: 'Assistant Tools',
    value: '201',
    unit: 'modules',
    detail: 'Registered in agent.py',
    pct: 100,
    color: '#3ee6ff',
    icon: Cpu,
  },
  {
    id: 'suites',
    label: 'Tool Suites',
    value: '10',
    unit: 'domains',
    detail: 'VS Code to Excel & Vision',
    pct: 90,
    color: '#3dffa8',
    icon: Layers,
  },
  {
    id: 'voices',
    label: 'Audio Profiles',
    value: '8',
    unit: 'voices',
    detail: 'English, Hindi & Hinglish',
    pct: 80,
    color: '#ffc247',
    icon: Mic,
  },
  {
    id: 'security',
    label: 'Local Isolation',
    value: '127.0.0.1',
    unit: 'DPAPI',
    detail: 'SID-bound vault + ACLs',
    pct: 96,
    color: '#2f9bff',
    icon: ShieldCheck,
  },
] as const;

const MOMENT_ICONS = [Mic, Eye, MousePointerClick, Activity] as const;

export function TelemetryDashboard() {
  const [activeIdx, setActiveIdx] = useState(0);
  const detailRef = useRef<HTMLDivElement | null>(null);
  const activeMoment = PINNED_MOMENTS[activeIdx] ?? PINNED_MOMENTS[0];

  const handleSelectMoment = (idx: number) => {
    setActiveIdx(idx);
    if (
      detailRef.current &&
      !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      gsap.fromTo(
        detailRef.current,
        { opacity: 0.4, y: 8 },
        {
          opacity: 1,
          y: 0,
          duration: 0.3,
          ease: 'power2.out',
          clearProps: 'transform,opacity',
        }
      );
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
          <AnimatedHeading
            as="h2"
            id="telemetry-heading"
            text="Live architecture and desktop execution dashboard."
            highlightWords={['execution', 'dashboard.']}
            className="section-head__title"
          />
          <p className="section-head__lead lead">
            Inspect verified system metrics, active audio-to-tool pipelines, and safety fallbacks across every Nova runtime layer.
          </p>
        </div>

        {/* KPI Telemetry Row (Gauges + Bullet Bars) */}
        <div className="kpi-grid" role="region" aria-label="Nova runtime capabilities">
          {DASHBOARD_METRICS.map((metric) => {
            const Icon = metric.icon;
            const r = 20;
            const circ = 2 * Math.PI * r;
            const dashOffset = circ * (1 - metric.pct / 100);
            return (
              <div key={metric.id} className="kpi-card">
                <div className="kpi-card__top">
                  <span className="kpi-card__icon" style={{ color: metric.color }}>
                    <Icon size={18} strokeWidth={1.85} aria-hidden="true" />
                  </span>
                  <svg
                    viewBox="0 0 48 48"
                    width={44}
                    height={44}
                    className="kpi-gauge"
                    aria-hidden="true"
                  >
                    <circle cx="24" cy="24" r={r} className="kpi-gauge__track" />
                    <circle
                      cx="24"
                      cy="24"
                      r={r}
                      className="kpi-gauge__arc"
                      stroke={metric.color}
                      strokeDasharray={circ}
                      strokeDashoffset={dashOffset}
                    />
                  </svg>
                </div>

                <div className="kpi-card__value-row">
                  <span className="kpi-card__value">{metric.value}</span>
                  <span className="kpi-card__unit">{metric.unit}</span>
                </div>
                <div className="kpi-card__label">{metric.label}</div>
                <div className="kpi-card__detail">{metric.detail}</div>

                <div className="kpi-bullet" aria-hidden="true">
                  <span
                    className="kpi-bullet__fill"
                    style={{
                      width: `${metric.pct}%`,
                      backgroundColor: metric.color,
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>

        {/* Interactive Operations Console + Runtime Layers */}
        <div className="ops-console">
          <div className="ops-console__sidebar" role="tablist" aria-label="Runtime pipeline layers">
            <div className="ops-console__sidebar-head">
              <Terminal size={15} strokeWidth={1.85} aria-hidden="true" />
              <span>Runtime Pipeline Layers</span>
            </div>
            {PINNED_MOMENTS.map((moment, idx) => {
              const Icon = MOMENT_ICONS[idx] ?? Cpu;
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
                    <Icon size={17} strokeWidth={1.85} aria-hidden="true" />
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
              <div>
                <div className="ops-console__badge">
                  <span className="live-pulse-dot" aria-hidden="true" />
                  <span>Active Module Inspection</span>
                </div>
                <h3 className="ops-console__title">{activeMoment.title}</h3>
              </div>
              <code className="ops-console__file">{activeMoment.source}</code>
            </div>

            <p className="ops-console__summary">{activeMoment.summary}</p>

            <div className="ops-telemetry-grid">
              <div className="ops-telemetry-cell">
                <span className="ops-telemetry-cell__label">Primary execution path</span>
                <span className="ops-telemetry-cell__value">{activeMoment.pipeline}</span>
              </div>
              <div className="ops-telemetry-cell">
                <span className="ops-telemetry-cell__label">Offline / safety fallback</span>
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

            {/* Suite Distribution Bar inside Dashboard */}
            <div className="ops-distribution">
              <div className="ops-distribution__head">
                <span>Tool Registry Coverage Across 10 Categories</span>
                <span className="mono-value">201 / 201 verified</span>
              </div>
              <div className="ops-suite-chips">
                {TOOL_SUITE_CATEGORIES.map((cat) => (
                  <a
                    key={cat.id}
                    href="#tools"
                    className="ops-suite-pill"
                    style={{ ['--pill-accent' as string]: cat.accent }}
                  >
                    <span
                      className="ops-suite-pill__dot"
                      style={{ backgroundColor: cat.accent }}
                      aria-hidden="true"
                    />
                    <span>{cat.shortLabel}</span>
                  </a>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
