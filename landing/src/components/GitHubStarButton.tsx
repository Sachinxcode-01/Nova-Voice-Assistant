import { useEffect, useState } from 'react';
import { REPO_URL } from '../data/novaData';
import { trackEvent } from '../utils/analytics';

interface GitHubStarButtonProps {
  source?: string;
  compact?: boolean;
}

const GITHUB_REPO_API = 'https://api.github.com/repos/Sachinxcode-01/Nova-Voice-Assistant';

export function GitHubStarButton({
  source = 'navbar',
  compact = false,
}: GitHubStarButtonProps) {
  const [stars, setStars] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    const ctrl = new AbortController();
    fetch(GITHUB_REPO_API, {
      signal: ctrl.signal,
      headers: { Accept: 'application/vnd.github+json' },
    })
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (active && data && typeof data.stargazers_count === 'number' && data.stargazers_count > 0) {
          setStars(data.stargazers_count);
        }
      })
      .catch(() => {
        // Ignore network/rate-limit errors; render clean button without invented count
      });

    return () => {
      active = false;
      ctrl.abort();
    };
  }, []);

  return (
    <a
      href={REPO_URL}
      target="_blank"
      rel="noopener noreferrer"
      className={`gh-star-pill ${compact ? 'gh-star-pill--compact' : ''}`}
      aria-label="Star Nova Voice Assistant on GitHub"
      onClick={() => trackEvent('cta_github_star_click', { source })}
    >
      {/* Official GitHub Octocat Invertocat SVG */}
      <svg
        viewBox="0 0 24 24"
        width="17"
        height="17"
        fill="currentColor"
        className="gh-star-pill__octocat"
        aria-hidden="true"
      >
        <path
          fillRule="evenodd"
          clipRule="evenodd"
          d="M12 2C6.477 2 2 6.484 2 12.017c0 4.425 2.865 8.18 6.839 9.504.5.092.682-.217.682-.483 0-.237-.008-.868-.013-1.703-2.782.605-3.369-1.343-3.369-1.343-.454-1.158-1.11-1.466-1.11-1.466-.908-.62.069-.608.069-.608 1.003.07 1.53 1.032 1.53 1.032.892 1.53 2.341 1.088 2.91.832.092-.647.35-1.088.636-1.338-2.22-.253-4.555-1.113-4.555-4.951 0-1.093.39-1.988 1.029-2.688-.103-.253-.446-1.272.098-2.65 0 0 .84-.27 2.75 1.026A9.564 9.564 0 0112 6.844c.85.004 1.705.115 2.504.337 1.909-1.296 2.747-1.027 2.747-1.027.546 1.379.202 2.398.1 2.651.64.7 1.028 1.595 1.028 2.688 0 3.848-2.339 4.695-4.566 4.943.359.309.678.92.678 1.855 0 1.338-.012 2.419-.012 2.747 0 .268.18.58.688.482A10.019 10.019 0 0022 12.017C22 6.484 17.522 2 12 2z"
        />
      </svg>

      <span className="gh-star-pill__label">GitHub</span>

      {stars !== null && (
        <span className="gh-star-pill__count">{stars.toLocaleString()}</span>
      )}

      {/* Star Icon (fills warm gold on hover) */}
      <svg
        viewBox="0 0 24 24"
        width="15"
        height="15"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.9"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="gh-star-pill__star"
        aria-hidden="true"
      >
        <polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2" />
      </svg>
    </a>
  );
}
