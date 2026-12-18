import { useCallback, useEffect, useRef, useState, type CSSProperties } from 'react';
import gsap from 'gsap';
import {
  ListVideo,
  Loader2,
  Pause,
  Play,
  SkipForward,
  Sparkles,
  Square,
  Volume2,
} from 'lucide-react';
import { VOICE_PROFILES } from '../data/novaData';
import { trackEvent } from '../utils/analytics';
import { assetUrl } from '../utils/routing';

function formatTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return '0:00';
  const total = Math.floor(seconds);
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${secs.toString().padStart(2, '0')}`;
}

export function VoiceProfilesPanel() {
  const [activeVoiceName, setActiveVoiceName] = useState<string>(VOICE_PROFILES[0].name);
  const [isPlaying, setIsPlaying] = useState(false);
  const [isBuffering, setIsBuffering] = useState(false);
  const [isTouringAll, setIsTouringAll] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [audioError, setAudioError] = useState<string | null>(null);

  const audioRef = useRef<HTMLAudioElement | null>(null);
  const detailRef = useRef<HTMLDivElement | null>(null);
  const tourRef = useRef(false);
  const activeVoiceRef = useRef(activeVoiceName);
  const loadedVoiceRef = useRef<string | null>(null);

  tourRef.current = isTouringAll;
  activeVoiceRef.current = activeVoiceName;

  const currentIndex = Math.max(
    0,
    VOICE_PROFILES.findIndex((v) => v.name === activeVoiceName)
  );
  const currentVoice = VOICE_PROFILES[currentIndex] ?? VOICE_PROFILES[0];

  const animateDetailSwap = useCallback(() => {
    const el = detailRef.current;
    if (!el || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    gsap.fromTo(
      el,
      { opacity: 0.45, y: 6 },
      { opacity: 1, y: 0, duration: 0.24, ease: 'power2.out', clearProps: 'transform,opacity' }
    );
  }, []);

  const startVoicePlayback = useCallback(
    async (voiceName: string, keepTour = false) => {
      const profile =
        VOICE_PROFILES.find((v) => v.name === voiceName) ?? VOICE_PROFILES[0];
      const audio = audioRef.current;
      if (!audio) return;

      if (!keepTour) {
        setIsTouringAll(false);
      }

      setAudioError(null);

      if (activeVoiceRef.current !== profile.name) {
        setActiveVoiceName(profile.name);
        animateDetailSwap();
      }

      const src = assetUrl(profile.audioPath);
      if (loadedVoiceRef.current !== profile.name) {
        loadedVoiceRef.current = profile.name;
        audio.src = src;
        audio.currentTime = 0;
        setCurrentTime(0);
        setDuration(0);
      } else if (audio.ended || audio.currentTime >= (audio.duration || 0) - 0.05) {
        audio.currentTime = 0;
      }

      setIsBuffering(true);
      try {
        await audio.play();
        setIsPlaying(true);
        setIsBuffering(false);
        trackEvent('voice_preview_play', {
          profile: profile.name,
          mode: keepTour ? 'tour_all' : 'single',
        });
      } catch (err) {
        setIsPlaying(false);
        setIsBuffering(false);
        setIsTouringAll(false);
        const msg = err instanceof Error ? err.message : '';
        if (msg.toLowerCase().includes('notallowed') || msg.toLowerCase().includes('interact')) {
          setAudioError('Click Play to audition this voice in your browser.');
        } else {
          setAudioError(`Unable to play ${profile.name} audio preview right now.`);
        }
      }
    },
    [animateDetailSwap]
  );

  useEffect(() => {
    const audio = new Audio();
    audio.preload = 'metadata';
    audioRef.current = audio;

    const onLoadedMetadata = () => {
      if (Number.isFinite(audio.duration)) {
        setDuration(audio.duration);
      }
    };
    const onTimeUpdate = () => {
      setCurrentTime(audio.currentTime);
      if (Number.isFinite(audio.duration) && audio.duration > 0) {
        setDuration(audio.duration);
      }
    };
    const onWaiting = () => setIsBuffering(true);
    const onPlaying = () => {
      setIsBuffering(false);
      setIsPlaying(true);
    };
    const onPause = () => {
      setIsBuffering(false);
      setIsPlaying(false);
    };
    const onError = () => {
      setIsBuffering(false);
      setIsPlaying(false);
      setIsTouringAll(false);
      setAudioError(`Could not load audio preview for ${activeVoiceRef.current}.`);
    };
    const onEnded = () => {
      setIsPlaying(false);
      setIsBuffering(false);
      if (tourRef.current) {
        const idx = VOICE_PROFILES.findIndex((v) => v.name === activeVoiceRef.current);
        if (idx >= 0 && idx < VOICE_PROFILES.length - 1) {
          const next = VOICE_PROFILES[idx + 1];
          void startVoicePlayback(next.name, true);
          return;
        }
        setIsTouringAll(false);
      }
      setCurrentTime(audio.duration || 0);
    };

    audio.addEventListener('loadedmetadata', onLoadedMetadata);
    audio.addEventListener('timeupdate', onTimeUpdate);
    audio.addEventListener('waiting', onWaiting);
    audio.addEventListener('playing', onPlaying);
    audio.addEventListener('pause', onPause);
    audio.addEventListener('error', onError);
    audio.addEventListener('ended', onEnded);

    return () => {
      audio.pause();
      audio.src = '';
      audio.removeEventListener('loadedmetadata', onLoadedMetadata);
      audio.removeEventListener('timeupdate', onTimeUpdate);
      audio.removeEventListener('waiting', onWaiting);
      audio.removeEventListener('playing', onPlaying);
      audio.removeEventListener('pause', onPause);
      audio.removeEventListener('error', onError);
      audio.removeEventListener('ended', onEnded);
    };
  }, [startVoicePlayback]);

  const handleTogglePlay = () => {
    const audio = audioRef.current;
    if (!audio) return;

    if (isPlaying) {
      setIsTouringAll(false);
      audio.pause();
      return;
    }

    void startVoicePlayback(currentVoice.name, false);
  };

  const handlePillClick = (name: string) => {
    trackEvent('voice_profile_select', { profile: name });
    if (name === activeVoiceName && isPlaying) {
      setIsTouringAll(false);
      audioRef.current?.pause();
      return;
    }
    void startVoicePlayback(name, false);
  };

  const handleNextVoice = () => {
    const next = VOICE_PROFILES[(currentIndex + 1) % VOICE_PROFILES.length];
    trackEvent('voice_profile_select', { profile: next.name });
    void startVoicePlayback(next.name, isTouringAll);
  };

  const handleTogglePlayAll = () => {
    if (isTouringAll) {
      setIsTouringAll(false);
      audioRef.current?.pause();
      return;
    }
    const startFrom =
      currentIndex === VOICE_PROFILES.length - 1 && !isPlaying
        ? VOICE_PROFILES[0].name
        : currentVoice.name;
    setIsTouringAll(true);
    void startVoicePlayback(startFrom, true);
  };

  const handleSeek = (value: number) => {
    const audio = audioRef.current;
    if (!audio || !Number.isFinite(duration) || duration <= 0) return;
    if (loadedVoiceRef.current !== currentVoice.name) return;
    audio.currentTime = value;
    setCurrentTime(value);
  };

  const progressPct =
    duration > 0 ? Math.min(100, Math.max(0, (currentTime / duration) * 100)) : 0;

  return (
    <div className="voice-panel">
      <div className="voice-panel__head">
        <span className="voice-panel__badge">
          <Volume2 size={15} strokeWidth={1.85} aria-hidden="true" />
          <span>
            {isPlaying ? `Previewing · ${currentVoice.name}` : 'Gemini Native Audio'}
          </span>
        </span>
        <div
          className={`eq-bars ${isPlaying ? 'eq-bars--active' : 'eq-bars--paused'}`}
          aria-hidden="true"
        >
          <span />
          <span />
          <span />
          <span />
        </div>
      </div>

      <div className="voice-panel__intro">
        <div>
          <h3>Eight calibrated voice profiles</h3>
          <p style={{ color: 'var(--color-muted)' }}>
            Audition all eight Gemini Live voices used inside Nova&apos;s LiveKit Realtime pipeline across English, Hindi, and Hinglish.
          </p>
        </div>

        <button
          type="button"
          className="chip-btn voice-tour-btn"
          aria-pressed={isTouringAll}
          onClick={handleTogglePlayAll}
        >
          {isTouringAll ? (
            <Square size={12} strokeWidth={2.1} aria-hidden="true" />
          ) : (
            <ListVideo size={13} strokeWidth={1.9} aria-hidden="true" />
          )}
          <span>{isTouringAll ? 'Stop tour' : 'Listen to all 8'}</span>
        </button>
      </div>

      <div className="voice-pills" role="group" aria-label="Gemini voice profiles">
        {VOICE_PROFILES.map((profile, idx) => {
          const isSelected = activeVoiceName === profile.name;
          const isThisPlaying = isSelected && isPlaying;
          return (
            <button
              key={profile.name}
              type="button"
              className={`chip-btn ${isThisPlaying ? 'chip-btn--playing' : ''}`}
              aria-pressed={isSelected}
              aria-label={`Select and preview ${profile.name} (${idx + 1} of ${VOICE_PROFILES.length})`}
              onClick={() => handlePillClick(profile.name)}
            >
              {isThisPlaying ? (
                <span className="voice-pill-dot" aria-hidden="true" />
              ) : null}
              <span>{profile.name}</span>
            </button>
          );
        })}
      </div>

      <div ref={detailRef} className="voice-detail">
        <div className="voice-detail__top">
          <div className="voice-detail__identity">
            <span className="voice-detail__name">{currentVoice.name}</span>
            <span className="voice-detail__index">
              {String(currentIndex + 1).padStart(2, '0')} / {String(VOICE_PROFILES.length).padStart(2, '0')}
            </span>
          </div>
          <span className="voice-detail__tag">
            <Sparkles size={13} strokeWidth={1.85} aria-hidden="true" />
            <span>{isPlaying ? 'Playing Sample' : 'Active Profile'}</span>
          </span>
        </div>

        <p>{currentVoice.character}</p>

        <blockquote className="voice-transcript">
          &ldquo;{currentVoice.sampleTranscript}&rdquo;
        </blockquote>

        <div className="voice-player" role="region" aria-label={`${currentVoice.name} voice preview player`}>
          <button
            type="button"
            className="voice-player__btn"
            onClick={handleTogglePlay}
            aria-label={isPlaying ? `Pause ${currentVoice.name} preview` : `Play ${currentVoice.name} preview`}
          >
            {isBuffering ? (
              <Loader2 size={15} strokeWidth={2.1} className="icon-spin" aria-hidden="true" />
            ) : isPlaying ? (
              <Pause size={15} strokeWidth={2.1} aria-hidden="true" />
            ) : (
              <Play size={15} strokeWidth={2.1} aria-hidden="true" />
            )}
          </button>

          <div className="voice-player__track-wrap">
            <input
              type="range"
              min={0}
              max={duration > 0 ? duration : 1}
              step={0.05}
              value={duration > 0 ? Math.min(currentTime, duration) : 0}
              onChange={(e) => handleSeek(parseFloat(e.currentTarget.value))}
              className="voice-player__range"
              style={{ '--voice-progress': `${progressPct}%` } as CSSProperties}
              aria-label={`Seek ${currentVoice.name} audio preview`}
              disabled={loadedVoiceRef.current !== currentVoice.name || duration <= 0}
            />
          </div>

          <span className="voice-player__time">
            {formatTime(loadedVoiceRef.current === currentVoice.name ? currentTime : 0)}
            {' / '}
            {formatTime(loadedVoiceRef.current === currentVoice.name ? duration : 0)}
          </span>

          <button
            type="button"
            className="voice-player__next"
            onClick={handleNextVoice}
            aria-label="Preview next voice profile"
            title="Next voice"
          >
            <SkipForward size={14} strokeWidth={2} aria-hidden="true" />
          </button>
        </div>

        {audioError ? (
          <p className="voice-player__error" role="status">
            {audioError}
          </p>
        ) : null}

        <div className="voice-detail__meta-row">
          <span className="moment-meta">{currentVoice.languages}</span>
          <span className="moment-meta">{currentVoice.engine}</span>
        </div>
      </div>
    </div>
  );
}
