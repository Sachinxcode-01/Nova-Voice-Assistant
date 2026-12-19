import { ArrowRight, Clock3, Laptop, Mic, Smartphone } from 'lucide-react';
import { trackEvent } from '../utils/analytics';

interface MobileRoadmapSectionProps {
  onRequestNotify?: () => void;
}

const PLANNED_PILLARS = [
  {
    icon: Mic,
    title: 'Gemini Live audio on the go',
    detail:
      'Low-latency LiveKit WebRTC voice turns with the same eight calibrated voice profiles and English, Hindi, and Hinglish fluency.',
  },
  {
    icon: Laptop,
    title: 'Companion handoff to Windows',
    detail:
      'Exploring secure per-device room linking so mobile voice intents can trigger or monitor tasks running on your Windows desktop.',
  },
  {
    icon: Clock3,
    title: 'Platform & timeline still undecided',
    detail:
      'We have decided to build Nova for mobile, while Android vs. iOS rollout order, offline capabilities, and release dates remain TBD.',
  },
] as const;

export function MobileRoadmapSection({ onRequestNotify }: MobileRoadmapSectionProps) {
  return (
    <section
      id="mobile"
      className="section section--compact"
      aria-labelledby="mobile-heading"
    >
      <div className="container mobile-roadmap-grid js-reveal">
        <div className="mobile-roadmap-copy">
          <div className="mobile-status-pill">
            <span className="mobile-status-pill__dot" aria-hidden="true" />
            <Smartphone size={14} strokeWidth={1.85} aria-hidden="true" />
            <span>Mobile Edition · Coming Soon · Release TBD</span>
          </div>

          <h2 id="mobile-heading" className="mobile-roadmap-title">
            <span className="head-mute">Nova for Mobile,</span>
            {' '}coming soon.
          </h2>

          <p className="lead mobile-roadmap-lead">
            We have decided to bring Nova Voice Assistant to mobile. Exact platform rollout, companion features, and launch dates are still under active evaluation.
          </p>

          <ul className="mobile-pillar-list">
            {PLANNED_PILLARS.map((item) => {
              const Icon = item.icon;
              return (
                <li key={item.title} className="mobile-pillar-row">
                  <span className="mobile-pillar-row__icon" aria-hidden="true">
                    <Icon size={16} strokeWidth={1.85} />
                  </span>
                  <div>
                    <h3 className="mobile-pillar-row__title">{item.title}</h3>
                    <p className="mobile-pillar-row__desc">{item.detail}</p>
                  </div>
                </li>
              );
            })}
          </ul>

          <div className="mobile-roadmap-actions">
            <a
              href="#contact"
              className="btn btn--primary"
              onClick={() => {
                trackEvent('mobile_roadmap_feedback_click');
                onRequestNotify?.();
              }}
            >
              <span>Share mobile feature requests</span>
              <ArrowRight size={15} strokeWidth={2} aria-hidden="true" />
            </a>
            <span className="mobile-tbd-note">Android &amp; iOS · Final scope undecided</span>
          </div>
        </div>

        {/* Minimalist Mobile Concept Card */}
        <div className="mobile-concept-card" aria-label="Nova Mobile concept preview">
          <div className="mobile-concept-card__head">
            <span className="mobile-concept-card__label">Concept preview · Scope TBD</span>
            <span className="mobile-concept-card__badge">In Planning</span>
          </div>

          <div className="mobile-phone-frame">
            <div className="mobile-phone-notch" aria-hidden="true" />
            <div className="mobile-phone-screen">
              <div className="mobile-phone-top">
                <span className="mobile-phone-brand">Nova Mobile</span>
                <span className="mobile-phone-state">Preview</span>
              </div>

              <div className="mobile-phone-orb-shell" aria-hidden="true">
                <div className="mobile-phone-orb-ring" />
                <div className="mobile-phone-orb-core" />
                <div className="eq-bars eq-bars--light">
                  <span />
                  <span />
                  <span />
                  <span />
                </div>
              </div>

              <div className="mobile-phone-prompt">
                <span className="mobile-phone-prompt__tag">Concept</span>
                <p>Voice assistant &amp; companion controls designed for mobile screens.</p>
              </div>

              <div className="mobile-platform-pills">
                <span className="mobile-platform-chip">
                  <span>Android</span>
                  <span className="mobile-platform-chip__status">Evaluating</span>
                </span>
                <span className="mobile-platform-chip">
                  <span>iOS</span>
                  <span className="mobile-platform-chip__status">Evaluating</span>
                </span>
              </div>
            </div>
          </div>

          <div className="mobile-concept-card__foot">
            <span>Windows v2.0.0 is available now</span>
            <span>Mobile dates not yet set</span>
          </div>
        </div>
      </div>
    </section>
  );
}
