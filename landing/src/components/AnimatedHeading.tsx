import { useRef } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import { useGSAP } from '@gsap/react';

gsap.registerPlugin(ScrollTrigger, useGSAP);

interface AnimatedHeadingProps {
  as?: 'h1' | 'h2' | 'h3';
  id?: string;
  text: string;
  highlightWords?: string[];
  className?: string;
  immediate?: boolean;
  delay?: number;
}

export function AnimatedHeading({
  as: Tag = 'h2',
  id,
  text,
  highlightWords = [],
  className = '',
  immediate = false,
  delay = 0,
}: AnimatedHeadingProps) {
  const containerRef = useRef<HTMLHeadingElement | null>(null);
  const words = text.trim().split(/\s+/);
  const highlightSet = new Set(highlightWords.map((w) => w.toLowerCase()));

  useGSAP(
    () => {
      const el = containerRef.current;
      if (!el) return undefined;
      const mm = gsap.matchMedia();

      mm.add('(prefers-reduced-motion: no-preference)', () => {
        const wordEls = el.querySelectorAll<HTMLElement>('.kinetic-word');
        if (!wordEls.length) return;

        const tweenVars: gsap.TweenVars = {
          yPercent: 105,
          opacity: 0,
          rotateX: -16,
          duration: 0.72,
          stagger: 0.045,
          delay,
          ease: 'expo.out',
          clearProps: 'transform,opacity',
        };

        if (immediate) {
          gsap.from(wordEls, tweenVars);
        } else {
          gsap.from(wordEls, {
            ...tweenVars,
            scrollTrigger: {
              trigger: el,
              start: 'top 86%',
              once: true,
            },
          });
        }
      });

      return () => mm.revert();
    },
    { scope: containerRef, dependencies: [text, immediate, delay] }
  );

  return (
    <Tag
      ref={containerRef}
      id={id}
      className={`kinetic-heading ${className}`.trim()}
      aria-label={text}
    >
      <span className="kinetic-word-flow" aria-hidden="true">
        {words.map((word, idx) => {
          const clean = word.replace(/[.,!?:;]+$/, '').toLowerCase();
          const isHighlight = highlightSet.has(clean) || highlightSet.has(word.toLowerCase());
          return (
            <span key={`${word}-${idx}`} className="kinetic-word-mask">
              <span
                className={`kinetic-word ${isHighlight ? 'kinetic-word--accent' : ''}`}
              >
                {word}
              </span>
            </span>
          );
        })}
      </span>
    </Tag>
  );
}
