interface NovaBrandLogoProps {
  size?: number;
}

export function NovaBrandLogo({ size = 18 }: NovaBrandLogoProps) {
  return (
    <svg
      viewBox="0 0 16 18"
      width={Math.round((size * 16) / 18)}
      height={size}
      fill="currentColor"
      aria-hidden="true"
      className="kindred-brand-svg"
    >
      <path d="M1.5 0h3.5L11.1 11.8V0h3.4V18h-3.5L4.9 6.2V18H1.5Z" />
    </svg>
  );
}
