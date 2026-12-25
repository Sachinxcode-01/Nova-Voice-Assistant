import { useEffect, useMemo, useRef, useState } from 'react';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
import {
  Brain,
  Check,
  ChevronDown,
  ChevronUp,
  Code2,
  Copy,
  Eye,
  FileText,
  FolderKanban,
  GitBranch,
  Layers,
  Map,
  Monitor,
  Music2,
  Play,
  Radio,
  Search,
  Shield,
  Smartphone,
  Table2,
  Terminal,
  X,
  type LucideIcon,
} from 'lucide-react';
import {
  ALL_375_TOOLS,
  TOOL_SUITE_CATEGORIES,
  type AssistantToolItem,
  type ToolCategoryIconKey,
} from '../data/tools201Data';
import { trackEvent } from '../utils/analytics';
import { AnimatedHeading } from './AnimatedHeading';

const CATEGORY_ICONS: Record<ToolCategoryIconKey, LucideIcon> = {
  code: Code2,
  git: GitBranch,
  table: Table2,
  eye: Eye,
  monitor: Monitor,
  folder: FolderKanban,
  file: FileText,
  music: Music2,
  brain: Brain,
  radio: Radio,
  smartphone: Smartphone,
  search: Search,
  map: Map,
  shield: Shield,
};

interface ToolsCatalogSectionProps {
  focusedTool?: AssistantToolItem | null;
  onSimulateTool?: (tool: AssistantToolItem) => void;
}

export function ToolsCatalogSection({
  focusedTool,
  onSimulateTool,
}: ToolsCatalogSectionProps) {
  const [selectedCategoryId, setSelectedCategoryId] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [copiedToolName, setCopiedToolName] = useState<string | null>(null);
  const [selectedTool, setSelectedTool] = useState<AssistantToolItem>(ALL_375_TOOLS[0]);
  const [expandedAll, setExpandedAll] = useState(false);
  const gridRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const id = window.requestAnimationFrame(() => ScrollTrigger.refresh());
    return () => window.cancelAnimationFrame(id);
  }, []);

  useEffect(() => {
    if (focusedTool) {
      setSelectedCategoryId(focusedTool.categoryId);
      setSelectedTool(focusedTool);
      setSearchQuery('');
    }
  }, [focusedTool]);

  const categoryCounts = useMemo(() => {
    const map: Record<string, number> = {};
    for (const cat of TOOL_SUITE_CATEGORIES) map[cat.id] = 0;
    for (const tool of ALL_375_TOOLS) {
      map[tool.categoryId] = (map[tool.categoryId] ?? 0) + 1;
    }
    return map;
  }, []);

  const filteredTools = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return ALL_375_TOOLS.filter((tool) => {
      if (selectedCategoryId !== 'all' && tool.categoryId !== selectedCategoryId) {
        return false;
      }
      if (!q) return true;
      return (
        tool.name.toLowerCase().includes(q) ||
        tool.module.toLowerCase().includes(q) ||
        tool.description.toLowerCase().includes(q) ||
        tool.args.some((arg) => arg.toLowerCase().includes(q))
      );
    });
  }, [selectedCategoryId, searchQuery]);

  const groupedByCategory = useMemo(() => {
    return TOOL_SUITE_CATEGORIES.map((cat) => ({
      category: cat,
      tools: filteredTools.filter((t) => t.categoryId === cat.id),
    })).filter((group) => group.tools.length > 0);
  }, [filteredTools]);

  const activeCategoryMeta =
    TOOL_SUITE_CATEGORIES.find((c) => c.id === selectedCategoryId) ??
    TOOL_SUITE_CATEGORIES.find((c) => c.id === selectedTool.categoryId) ??
    TOOL_SUITE_CATEGORIES[0];

  const handleSelectCategory = (id: string) => {
    setSelectedCategoryId(id);
    trackEvent('tool_category_select', { category: id });
    if (
      gridRef.current &&
      !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      gsap.fromTo(
        gridRef.current,
        { opacity: 0.45, y: 8 },
        {
          opacity: 1,
          y: 0,
          duration: 0.28,
          ease: 'power2.out',
          clearProps: 'transform,opacity',
        }
      );
    }
  };

  const handleCopySignature = async (tool: AssistantToolItem) => {
    const sig = `${tool.name}(${tool.args.join(', ')})`;
    try {
      await navigator.clipboard?.writeText(sig);
      setCopiedToolName(tool.name);
      window.setTimeout(() => setCopiedToolName(null), 1800);
    } catch {
      setCopiedToolName(null);
    }
  };

  return (
    <section
      id="tools"
      className="section section--compact"
      aria-labelledby="tools-heading"
    >
      <div className="container js-reveal">
        <div className="section-head">
          <AnimatedHeading
            as="h2"
            id="tools-heading"
            text="All 433 assistant tools organized by capability."
            highlightWords={['433', 'assistant', 'tools']}
            className="section-head__title"
          />
          <p className="section-head__lead lead">
            Every function registered in agent.py is indexed below across 14 specialized Windows automation suites — including AI Video &amp; File Summarizers, SM-2 Flashcards, Antigravity IDE, PDF, Media/FFmpeg, Local RAG, Continuity, Maps, Shopping, Singing, and Security.
          </p>
        </div>

        {/* Category Overview Bento Strip */}
        <div className="tools-suite-strip" role="tablist" aria-label="433 assistant tool categories">
          <button
            type="button"
            role="tab"
            aria-selected={selectedCategoryId === 'all'}
            className={`suite-filter-card ${selectedCategoryId === 'all' ? 'suite-filter-card--active' : ''}`}
            onClick={() => handleSelectCategory('all')}
          >
            <div className="suite-filter-card__top">
              <span className="suite-filter-card__icon">
                <Layers size={16} strokeWidth={1.85} aria-hidden="true" />
              </span>
              <span className="suite-filter-card__count">{ALL_375_TOOLS.length}</span>
            </div>
            <span className="suite-filter-card__name">All 433 Tools</span>
          </button>

          {TOOL_SUITE_CATEGORIES.map((cat) => {
            const Icon = CATEGORY_ICONS[cat.icon];
            const isActive = selectedCategoryId === cat.id;
            return (
              <button
                key={cat.id}
                type="button"
                role="tab"
                aria-selected={isActive}
                className={`suite-filter-card ${isActive ? 'suite-filter-card--active' : ''}`}
                onClick={() => handleSelectCategory(cat.id)}
              >
                <div className="suite-filter-card__top">
                  <span className="suite-filter-card__icon">
                    <Icon size={16} strokeWidth={1.85} aria-hidden="true" />
                  </span>
                  <span className="suite-filter-card__count">
                    {categoryCounts[cat.id] ?? 0}
                  </span>
                </div>
                <span className="suite-filter-card__name">{cat.shortLabel}</span>
              </button>
            );
          })}
        </div>

        {/* Search + Live Simulated Dispatch Panel */}
        <div className="tools-workbench">
          <div className="tools-toolbar">
            <div className="tools-search-box">
              <Search size={16} strokeWidth={1.85} className="tools-search-icon" aria-hidden="true" />
              <input
                type="search"
                className="tools-search-input"
                placeholder="Search 433 tools by name, module, or argument (e.g. summarize, flashcard, antigravity, pdf, rag)..."
                aria-label="Search 433 assistant tools"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
              />
              {searchQuery && (
                <button
                  type="button"
                  className="tools-search-clear"
                  aria-label="Clear search query"
                  onClick={() => setSearchQuery('')}
                >
                  <X size={14} strokeWidth={2} aria-hidden="true" />
                </button>
              )}
            </div>

            <div className="tools-toolbar-meta">
              <span className="tools-count-readout">
                Showing <strong>{filteredTools.length}</strong> of {ALL_375_TOOLS.length} tools
              </span>
              <button
                type="button"
                className="chip-btn"
                onClick={() => setExpandedAll((prev) => !prev)}
                aria-expanded={expandedAll}
              >
                {expandedAll ? (
                  <ChevronUp size={15} strokeWidth={1.85} aria-hidden="true" />
                ) : (
                  <ChevronDown size={15} strokeWidth={1.85} aria-hidden="true" />
                )}
                <span>{expandedAll ? 'Compact scroll view' : 'Expand full height'}</span>
              </button>
            </div>
          </div>

          {/* Live Simulated Voice Dispatch & Selected Tool Inspector */}
          <div className="tools-inspector-grid">
            <div className="terminal-well" aria-label="Simulated voice-to-tool dispatch">
              <div className="terminal-well__head">
                <Terminal size={14} strokeWidth={1.85} aria-hidden="true" />
                <span>{activeCategoryMeta.label} Dispatch Trace</span>
              </div>
              <div className="terminal-line">
                <span className="terminal-line__tag">You</span>
                <span>{activeCategoryMeta.command}</span>
              </div>
              <div className="terminal-line">
                <span className="terminal-line__tag terminal-line__tag--live">Chain</span>
                <span>{activeCategoryMeta.toolCall}</span>
              </div>
              <div className="terminal-line">
                <span className="terminal-line__tag">Nova</span>
                <span>{activeCategoryMeta.response}</span>
              </div>
            </div>

            <div className="tool-inspector-card" aria-live="polite">
              <div className="tool-inspector-card__top">
                <span className="tool-inspector-card__idx">
                  Tool #{String(selectedTool.id).padStart(3, '0')}
                </span>
                <code className="tool-inspector-card__mod">{selectedTool.module}</code>
              </div>
              <div className="tool-inspector-card__sig-row">
                <code className="tool-inspector-card__sig">
                  {selectedTool.name}({selectedTool.args.join(', ')})
                </code>
                <div className="tool-inspector-card__actions">
                  {onSimulateTool && (
                    <button
                      type="button"
                      className="chip-btn"
                      onClick={() => onSimulateTool(selectedTool)}
                    >
                      <Play size={13} strokeWidth={1.9} aria-hidden="true" />
                      <span>Simulate in Orb</span>
                    </button>
                  )}
                  <button
                    type="button"
                    className="chip-btn"
                    onClick={() => handleCopySignature(selectedTool)}
                  >
                    {copiedToolName === selectedTool.name ? (
                      <Check size={14} strokeWidth={1.85} aria-hidden="true" />
                    ) : (
                      <Copy size={14} strokeWidth={1.85} aria-hidden="true" />
                    )}
                    <span>{copiedToolName === selectedTool.name ? 'Copied' : 'Copy call'}</span>
                  </button>
                </div>
              </div>
              <p className="tool-inspector-card__desc">{selectedTool.description}</p>
            </div>
          </div>

          {/* Category-wise Tool Cards */}
          <div
            ref={gridRef}
            className={`tools-catalog-scroll ${expandedAll ? 'tools-catalog-scroll--expanded' : ''}`}
          >
            {groupedByCategory.length === 0 ? (
              <div className="tools-empty-state">
                <p>No assistant tools matched &ldquo;{searchQuery}&rdquo;.</p>
                <button
                  type="button"
                  className="btn btn--quiet"
                  onClick={() => {
                    setSearchQuery('');
                    setSelectedCategoryId('all');
                  }}
                >
                  Reset filters
                </button>
              </div>
            ) : (
              groupedByCategory.map(({ category, tools }) => {
                const CatIcon = CATEGORY_ICONS[category.icon];
                return (
                  <div key={category.id} className="tool-category-block">
                    <div className="tool-category-header">
                      <div className="tool-category-header__left">
                        <span className="tool-category-header__icon">
                          <CatIcon size={18} strokeWidth={1.85} aria-hidden="true" />
                        </span>
                        <div>
                          <h3 className="tool-category-header__title">{category.label}</h3>
                          <p className="tool-category-header__desc">{category.description}</p>
                        </div>
                      </div>
                      <span className="tool-category-header__badge">
                        {tools.length} {tools.length === 1 ? 'tool' : 'tools'}
                      </span>
                    </div>

                    <div className="tool-cards-grid">
                      {tools.map((tool) => {
                        const isSelected = selectedTool.id === tool.id;
                        return (
                          <button
                            key={tool.id}
                            type="button"
                            className={`tool-item-card ${isSelected ? 'tool-item-card--selected' : ''}`}
                            onClick={() => setSelectedTool(tool)}
                          >
                            <div className="tool-item-card__head">
                              <span className="tool-item-card__num">
                                #{String(tool.id).padStart(3, '0')}
                              </span>
                              <span className="tool-item-card__module">{tool.module}</span>
                            </div>
                            <div className="tool-item-card__name">{tool.name}</div>
                            <p className="tool-item-card__desc">{tool.description}</p>
                            {tool.args.length > 0 && (
                              <div className="tool-item-card__args">
                                {tool.args.map((arg) => (
                                  <span key={arg} className="tool-arg-chip">
                                    {arg}
                                  </span>
                                ))}
                              </div>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>
      </div>
    </section>
  );
}
