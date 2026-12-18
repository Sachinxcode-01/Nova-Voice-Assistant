import { useEffect, useRef, useState } from 'react';
import gsap from 'gsap';
import {
  Check,
  CheckCircle2,
  Copy,
  Download,
  ExternalLink,
  FileCheck2,
  HardDriveDownload,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import {
  DIRECT_INSTALLER_URL,
  INSTALLER_FILENAME,
  INSTALLER_SHA256,
  INSTALLER_SIZE_LABEL,
  RELEASE_URL,
} from '../data/novaData';
import type { AppRoute } from '../utils/routing';

interface InstallerDownloadCardProps {
  externalTriggerCount: number;
  onDownloadStart: (source: string) => void;
  onNavigate: (route: AppRoute, hash?: string) => void;
}

const DOWNLOAD_PHASES = [
  { id: 'cdn', label: 'GitHub Release CDN handshake', threshold: 20 },
  { id: 'stream', label: `Streaming ${INSTALLER_FILENAME} (${INSTALLER_SIZE_LABEL})`, threshold: 62 },
  { id: 'sha', label: 'Matching SHA-256 & DPAPI manifest', threshold: 90 },
  { id: 'ready', label: 'Download triggered — run Setup Wizard', threshold: 100 },
] as const;

const WIZARD_PREVIEW_STEPS = [
  { num: '01', title: 'DPAPI Vault Init', detail: 'Encrypts GOOGLE_API_KEY under your Windows SID' },
  { num: '02', title: 'LiveKit Room Bind', detail: 'Binds private device_id room over WebRTC' },
  { num: '03', title: 'Voiceprint & Ready', detail: 'Calibrates mic RMS and launches Neural Orb HUD' },
] as const;

export function InstallerDownloadCard({
  externalTriggerCount,
  onDownloadStart,
  onNavigate,
}: InstallerDownloadCardProps) {
  const cardRef = useRef<HTMLDivElement | null>(null);
  const progressCircleRef = useRef<SVGCircleElement | null>(null);
  const barFillRef = useRef<HTMLDivElement | null>(null);
  const tweenRef = useRef<gsap.core.Tween | null>(null);

  const [tab, setTab] = useState<'package' | 'preview'>('package');
  const [phaseState, setPhaseState] = useState<'idle' | 'downloading' | 'complete'>('idle');
  const [progress, setProgress] = useState(0);
  const [copiedHash, setCopiedHash] = useState(false);

  const radius = 34;
  const circumference = 2 * Math.PI * radius;

  const runDownloadAnimation = () => {
    tweenRef.current?.kill();
    setTab('package');
    setPhaseState('downloading');

    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduceMotion) {
      setProgress(100);
      setPhaseState('complete');
      return;
    }

    const state = { pct: 0 };
    setProgress(0);

    tweenRef.current = gsap.to(state, {
      pct: 100,
      duration: 2.2,
      ease: 'power2.inOut',
      onUpdate: () => {
        const rounded = Math.round(state.pct);
        setProgress(rounded);
        if (progressCircleRef.current) {
          progressCircleRef.current.style.strokeDashoffset = String(
            circumference * (1 - state.pct / 100)
          );
        }
        if (barFillRef.current) {
          barFillRef.current.style.transform = `scaleX(${state.pct / 100})`;
        }
      },
      onComplete: () => {
        setProgress(100);
        setPhaseState('complete');
        if (cardRef.current) {
          gsap.fromTo(
            cardRef.current,
            { boxShadow: '0 0 0 0 rgba(61, 255, 168, 0.35)' },
            {
              boxShadow: '0 0 36px 0 rgba(61, 255, 168, 0.14)',
              duration: 0.7,
              ease: 'power2.out',
              clearProps: 'boxShadow',
            }
          );
        }
      },
    });
  };

  useEffect(() => {
    if (externalTriggerCount > 0) {
      runDownloadAnimation();
    }
    return () => {
      tweenRef.current?.kill();
    };
  }, [externalTriggerCount]);

  useEffect(() => {
    if (tab !== 'preview' || !cardRef.current) return;
    if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    gsap.fromTo(
      cardRef.current.querySelectorAll('.js-wizard-preview-item'),
      { y: 10, opacity: 0 },
      { y: 0, opacity: 1, duration: 0.35, stagger: 0.08, ease: 'power3.out', clearProps: 'transform,opacity' }
    );
  }, [tab]);

  const handleCopySha256 = async () => {
    try {
      if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        await navigator.clipboard.writeText(INSTALLER_SHA256);
        setCopiedHash(true);
        window.setTimeout(() => setCopiedHash(false), 2400);
      }
    } catch {
      setCopiedHash(false);
    }
  };

  return (
    <div ref={cardRef} className={`installer-card installer-card--${phaseState}`}>
      <div className="installer-card__top">
        <div className="installer-gauge" aria-hidden="true">
          <svg viewBox="0 0 84 84" className="installer-gauge__svg">
            <circle cx="42" cy="42" r={radius} className="installer-gauge__track" />
            <circle
              ref={progressCircleRef}
              cx="42"
              cy="42"
              r={radius}
              className={`installer-gauge__arc ${
                phaseState === 'idle' ? 'installer-gauge__arc--idle' : ''
              }`}
              strokeDasharray={circumference}
              strokeDashoffset={
                phaseState === 'idle'
                  ? circumference * 0.72
                  : circumference * (1 - progress / 100)
              }
            />
          </svg>
          <span className="installer-gauge__center">
            {phaseState === 'complete' ? (
              <CheckCircle2 size={20} strokeWidth={1.9} className="installer-icon-done" />
            ) : phaseState === 'downloading' ? (
              <span className="installer-gauge__pct">{progress}%</span>
            ) : (
              <HardDriveDownload size={20} strokeWidth={1.75} />
            )}
          </span>
        </div>

        <div className="installer-card__meta">
          <div className="installer-status-pill">
            <span className="installer-status-dot" aria-hidden="true" />
            <span>
              {phaseState === 'complete'
                ? 'DIRECT DOWNLOAD READY'
                : phaseState === 'downloading'
                  ? 'STREAMING INSTALLER'
                  : 'DIRECT INSTALLER · V5.0.0'}
            </span>
          </div>
          <h3 className="installer-card__name">{INSTALLER_FILENAME}</h3>
          <div className="installer-card__specs">
            <span>Windows 10 / 11 x64</span>
            <span>·</span>
            <span>{INSTALLER_SIZE_LABEL}</span>
            <span>·</span>
            <span>Inno Setup 6</span>
          </div>
        </div>
      </div>

      <div className="installer-progress-bar" aria-hidden="true">
        <div
          ref={barFillRef}
          className="installer-progress-bar__fill"
          style={{ transform: `scaleX(${phaseState === 'idle' ? 0.08 : progress / 100})` }}
        />
      </div>

      <div className="installer-tabs" role="tablist" aria-label="Installer details">
        <button
          type="button"
          role="tab"
          className="chip-btn"
          aria-selected={tab === 'package'}
          onClick={() => setTab('package')}
        >
          <ShieldCheck size={14} strokeWidth={1.75} aria-hidden="true" />
          <span>Package &amp; SHA-256</span>
        </button>
        <button
          type="button"
          role="tab"
          className="chip-btn"
          aria-selected={tab === 'preview'}
          onClick={() => setTab('preview')}
        >
          <Sparkles size={14} strokeWidth={1.75} aria-hidden="true" />
          <span>Setup Preview</span>
        </button>
      </div>

      {tab === 'package' ? (
        <div className="installer-body">
          <ul className="installer-phases" aria-live="polite">
            {DOWNLOAD_PHASES.map((phase, idx) => {
              const prevThreshold = idx === 0 ? 0 : DOWNLOAD_PHASES[idx - 1].threshold;
              const isDone =
                phaseState === 'complete' ||
                (phaseState === 'downloading' && progress >= phase.threshold);
              const isActive =
                phaseState === 'downloading' &&
                progress >= prevThreshold &&
                progress < phase.threshold;

              return (
                <li
                  key={phase.id}
                  className={`installer-phase ${isDone ? 'installer-phase--done' : ''} ${
                    isActive ? 'installer-phase--active' : ''
                  }`}
                >
                  <span className="installer-phase__dot" aria-hidden="true" />
                  <span>{phase.label}</span>
                </li>
              );
            })}
          </ul>

          <div className="installer-hash-row">
            <code className="checksum-hash">{INSTALLER_SHA256}</code>
            <button type="button" className="btn btn--quiet" onClick={handleCopySha256}>
              {copiedHash ? (
                <Check size={16} strokeWidth={1.75} aria-hidden="true" />
              ) : (
                <Copy size={16} strokeWidth={1.75} aria-hidden="true" />
              )}
              <span>{copiedHash ? 'Copied' : 'Copy SHA-256'}</span>
            </button>
          </div>
        </div>
      ) : (
        <div className="installer-body">
          <div className="installer-wizard-preview">
            {WIZARD_PREVIEW_STEPS.map((step) => (
              <div key={step.num} className="wizard-preview-row js-wizard-preview-item">
                <span className="wizard-preview-num">{step.num}</span>
                <div>
                  <div className="wizard-preview-title">{step.title}</div>
                  <div className="wizard-preview-detail">{step.detail}</div>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="installer-card__actions">
        <a
          href={DIRECT_INSTALLER_URL}
          download={INSTALLER_FILENAME}
          className="btn btn--primary btn--download-pro"
          onClick={() => {
            onDownloadStart('installer-card');
            runDownloadAnimation();
          }}
        >
          <Download size={18} strokeWidth={1.85} aria-hidden="true" />
          <span>
            {phaseState === 'complete'
              ? 'Download Again (.exe)'
              : phaseState === 'downloading'
                ? `Downloading (${progress}%)...`
                : `Direct Download (${INSTALLER_SIZE_LABEL})`}
          </span>
        </a>

        <div className="installer-sublinks">
          <button
            type="button"
            className="installer-text-btn"
            onClick={() => onNavigate('/thank-you')}
          >
            <FileCheck2 size={14} strokeWidth={1.75} aria-hidden="true" />
            <span>Verification &amp; Setup Guide</span>
          </button>
          <a
            href={RELEASE_URL}
            target="_blank"
            rel="noopener noreferrer"
            className="installer-text-btn"
          >
            <span>GitHub Release</span>
            <ExternalLink size={13} strokeWidth={1.75} aria-hidden="true" />
          </a>
        </div>
      </div>
    </div>
  );
}
