interface NovaBrandLogoProps {
  size?: number;
  accentColor?: string;
}

export function NovaBrandLogo({
  size = 34,
  accentColor = 'var(--color-accent)',
}: NovaBrandLogoProps) {
  return (
    <span
      className="nova-logo-wrap"
      style={{ width: size, height: size, ['--logo-accent' as string]: accentColor }}
      aria-hidden="true"
    >
      <svg
        viewBox="0 0 48 48"
        width={size}
        height={size}
        fill="none"
        className="nova-logo-svg"
      >
        <defs>
          <radialGradient id="novaCoreGrad" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#ffffff" stopOpacity="0.98" />
            <stop offset="45%" stopColor="#3ee6ff" stopOpacity="0.92" />
            <stop offset="100%" stopColor="#2f9bff" stopOpacity="0.2" />
          </radialGradient>
          <linearGradient id="novaRingGrad" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="#3ee6ff" />
            <stop offset="50%" stopColor="#3dffa8" />
            <stop offset="100%" stopColor="#ffc247" />
          </linearGradient>
        </defs>

        {/* Outer dashed telemetry ring */}
        <circle
          cx="24"
          cy="24"
          r="21"
          stroke="url(#novaRingGrad)"
          strokeWidth="1.25"
          strokeDasharray="6 4"
          strokeOpacity="0.65"
          className="nova-logo-orbit-outer"
        />

        {/* Tilted orbital ellipse */}
        <ellipse
          cx="24"
          cy="24"
          rx="18"
          ry="8.5"
          transform="rotate(-28 24 24)"
          stroke="#3ee6ff"
          strokeWidth="1.35"
          strokeOpacity="0.72"
          className="nova-logo-orbit-inner"
        />
        <ellipse
          cx="24"
          cy="24"
          rx="18"
          ry="8.5"
          transform="rotate(32 24 24)"
          stroke="#ffc247"
          strokeWidth="1.1"
          strokeOpacity="0.48"
          className="nova-logo-orbit-counter"
        />

        {/* Inner glowing neural core */}
        <circle cx="24" cy="24" r="7.5" fill="url(#novaCoreGrad)" className="nova-logo-core" />
        <circle cx="24" cy="24" r="3" fill="#ffffff" />

        {/* Orbital satellite node */}
        <circle cx="40.5" cy="15.5" r="2.2" fill="#3dffa8" className="nova-logo-node" />
      </svg>
    </span>
  );
}
