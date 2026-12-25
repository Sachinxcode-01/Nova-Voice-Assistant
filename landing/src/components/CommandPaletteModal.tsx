import { useEffect, useMemo, useRef, useState } from 'react';
import { CornerDownLeft, Cpu, Search, Terminal, X } from 'lucide-react';
import {
  ALL_375_TOOLS,
  TOOL_SUITE_CATEGORIES,
  type AssistantToolItem,
} from '../data/tools201Data';
import { NAV_ITEMS, type NavSectionItem } from './Navbar';

const PALETTE_SECTIONS: NavSectionItem[] = [
  ...NAV_ITEMS,
  { id: 'setup', label: 'Setup, Process & Usage', hash: '#setup' },
  { id: 'faq', label: 'FAQ', hash: '#faq' },
  { id: 'install', label: 'Download v2.1 & SHA-256', hash: '#install' },
  { id: 'mobile', label: 'Nova for Mobile (Coming Soon)', hash: '#mobile' },
  { id: 'legal', label: 'GDPR & Legal Suite', hash: '#legal' },
];

interface CommandPaletteModalProps {
  open: boolean;
  onClose: () => void;
  onSelectTool: (tool: AssistantToolItem) => void;
  onSelectSection: (hash: string) => void;
}

export function CommandPaletteModal({
  open,
  onClose,
  onSelectTool,
  onSelectSection,
}: CommandPaletteModalProps) {
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (open) {
      setQuery('');
      setActiveIndex(0);
      window.requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  const categoryNameMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const c of TOOL_SUITE_CATEGORIES) map[c.id] = c.shortLabel;
    return map;
  }, []);

  const results = useMemo(() => {
    const q = query.trim().toLowerCase();
    const matchingSections = PALETTE_SECTIONS.filter(
      (n) => !q || n.label.toLowerCase().includes(q) || n.hash.toLowerCase().includes(q)
    ).map((n) => ({ kind: 'section' as const, section: n }));

    const matchingTools = (
      q
        ? ALL_375_TOOLS.filter(
            (t) =>
              t.name.toLowerCase().includes(q) ||
              t.module.toLowerCase().includes(q) ||
              t.description.toLowerCase().includes(q) ||
              t.args.some((a) => a.toLowerCase().includes(q))
          )
        : ALL_375_TOOLS.slice(0, 12)
    )
      .slice(0, 18)
      .map((t) => ({ kind: 'tool' as const, tool: t }));

    return q ? [...matchingTools, ...matchingSections] : [...matchingTools, ...matchingSections];
  }, [query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  if (!open) return null;

  const activateItem = (item: (typeof results)[number]) => {
    if (item.kind === 'tool') {
      onSelectTool(item.tool);
    } else {
      onSelectSection(item.section.hash);
    }
    onClose();
  };

  return (
    <div
      className="cmdk-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Quick search 422 assistant tools and sections"
      onClick={onClose}
    >
      <div className="cmdk-dialog" onClick={(e) => e.stopPropagation()}>
        <div className="cmdk-input-wrap">
          <Search size={17} strokeWidth={1.85} className="cmdk-icon" aria-hidden="true" />
          <input
            ref={inputRef}
            type="search"
            className="cmdk-input"
            placeholder="Jump to any of 422 tools or sections (e.g. summarize, video, flashcard, pdf, rag, antigravity)..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                e.preventDefault();
                onClose();
              } else if (e.key === 'ArrowDown') {
                e.preventDefault();
                setActiveIndex((i) => (results.length ? (i + 1) % results.length : 0));
              } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                setActiveIndex((i) =>
                  results.length ? (i - 1 + results.length) % results.length : 0
                );
              } else if (e.key === 'Enter' && results[activeIndex]) {
                e.preventDefault();
                activateItem(results[activeIndex]);
              }
            }}
          />
          <button
            type="button"
            className="cmdk-close"
            aria-label="Close quick jump"
            onClick={onClose}
          >
            <X size={16} strokeWidth={1.85} />
          </button>
        </div>

        <div className="cmdk-list" role="listbox" aria-label="Quick jump results">
          {results.length === 0 ? (
            <div className="cmdk-empty">No matching tools or sections found.</div>
          ) : (
            results.map((item, idx) => {
              const isActive = idx === activeIndex;
              if (item.kind === 'tool') {
                const { tool } = item;
                return (
                  <button
                    key={`tool-${tool.id}`}
                    type="button"
                    role="option"
                    aria-selected={isActive}
                    className={`cmdk-item ${isActive ? 'cmdk-item--active' : ''}`}
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => activateItem(item)}
                  >
                    <span className="cmdk-item__left">
                      <Cpu size={15} strokeWidth={1.85} className="cmdk-item__icon" aria-hidden="true" />
                      <span className="cmdk-item__body">
                        <span className="cmdk-item__title">{tool.name}</span>
                        <span className="cmdk-item__sub">{tool.description}</span>
                      </span>
                    </span>
                    <span className="cmdk-item__meta">
                      <span>{categoryNameMap[tool.categoryId] ?? 'Tool'}</span>
                      <CornerDownLeft size={13} aria-hidden="true" />
                    </span>
                  </button>
                );
              }
              const { section } = item;
              return (
                <button
                  key={`sec-${section.id}`}
                  type="button"
                  role="option"
                  aria-selected={isActive}
                  className={`cmdk-item ${isActive ? 'cmdk-item--active' : ''}`}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => activateItem(item)}
                >
                  <span className="cmdk-item__left">
                    <Terminal size={15} strokeWidth={1.85} className="cmdk-item__icon" aria-hidden="true" />
                    <span className="cmdk-item__body">
                      <span className="cmdk-item__title">{section.label}</span>
                      <span className="cmdk-item__sub">Jump to {section.hash}</span>
                    </span>
                  </span>
                  <span className="cmdk-item__meta">
                    <span>Section</span>
                    <CornerDownLeft size={13} aria-hidden="true" />
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
