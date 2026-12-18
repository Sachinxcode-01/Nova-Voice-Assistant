export function NovaLogoSvg(props: { size?: number }) {
  const size = () => props.size ?? 24;
  return (
    <span
      class="nova-ws-logo"
      style={{ width: `${size()}px`, height: `${size()}px` }}
      aria-hidden="true"
    >
      <svg viewBox="0 0 48 48" width={size()} height={size()} fill="none">
        <defs>
          <radialGradient id="wsNovaCore" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stop-color="#ffffff" stop-opacity="0.98" />
            <stop offset="48%" stop-color="#3ee6ff" stop-opacity="0.9" />
            <stop offset="100%" stop-color="#2f9bff" stop-opacity="0.18" />
          </radialGradient>
        </defs>
        <circle
          cx="24"
          cy="24"
          r="21"
          stroke="var(--color-accent)"
          stroke-width="1.3"
          stroke-dasharray="6 4"
          stroke-opacity="0.65"
          class="nova-ws-orbit-cw"
        />
        <ellipse
          cx="24"
          cy="24"
          rx="18"
          ry="8.5"
          transform="rotate(-28 24 24)"
          stroke="#3ee6ff"
          stroke-width="1.35"
          stroke-opacity="0.72"
          class="nova-ws-orbit-ccw"
        />
        <circle cx="24" cy="24" r="7.5" fill="url(#wsNovaCore)" class="nova-ws-core" />
        <circle cx="24" cy="24" r="3" fill="#ffffff" />
        <circle cx="40.5" cy="15.5" r="2.2" fill="#3dffa8" class="nova-ws-orbit-cw" />
      </svg>
    </span>
  );
}
