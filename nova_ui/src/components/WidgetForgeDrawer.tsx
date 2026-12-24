import {
  Clock,
  ExternalLink,
  LayoutGrid,
  ListChecks,
  Pin,
  RefreshCw,
  Sparkles,
  Table2,
  Timer,
  Trash2,
  Wand2,
  X,
} from 'lucide-solid';
import { For, Show, createSignal, onMount } from 'solid-js';
import { ultronStore } from '../state/ultronStore';
import type { ForgedWidget } from '../types/ultron';

const QUICK_TYPES = ['auto', 'timer', 'countdown', 'checklist', 'table'] as const;

function formatCreatedAt(ts?: number): string {
  if (!ts) return '';
  const deltaMin = Math.floor((Date.now() - ts * 1000) / 60000);
  if (deltaMin < 1) return 'just now';
  if (deltaMin < 60) return `${deltaMin}m ago`;
  const hrs = Math.floor(deltaMin / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

function WidgetTypeIcon(props: { type: ForgedWidget['widget_type'] }) {
  switch (props.type) {
    case 'timer':
      return <Timer size={14} />;
    case 'countdown':
      return <Clock size={14} />;
    case 'checklist':
      return <ListChecks size={14} />;
    case 'table':
      return <Table2 size={14} />;
    default:
      return <LayoutGrid size={14} />;
  }
}

export function WidgetForgeDrawer() {
  const [loading, setLoading] = createSignal(false);
  const [busyId, setBusyId] = createSignal<string | null>(null);
  const [forging, setForging] = createSignal(false);
  const [promptInput, setPromptInput] = createSignal('');
  const [selectedType, setSelectedType] = createSignal<(typeof QUICK_TYPES)[number]>('auto');
  const [editingId, setEditingId] = createSignal<string | null>(null);
  const [refineText, setRefineText] = createSignal('');
  const [statusMsg, setStatusMsg] = createSignal('');
  const [errorMsg, setErrorMsg] = createSignal('');

  const baseUrl = () => ultronStore.getBackendHttpBase();

  const refreshWidgets = async () => {
    setLoading(true);
    setErrorMsg('');
    try {
      const res = await fetch(`${baseUrl()}/api/widgets`);
      if (!res.ok) {
        setErrorMsg('Could not load saved widgets.');
        return;
      }
      const data = await res.json();
      if (Array.isArray(data.widgets)) {
        ultronStore.setForgedWidgets(data.widgets);
      }
    } catch (err) {
      setErrorMsg(`Bridge unreachable: ${String(err)}`);
    } finally {
      setLoading(false);
    }
  };

  onMount(() => {
    void refreshWidgets();
  });

  const handleForge = async (e?: Event) => {
    e?.preventDefault();
    const text = promptInput().trim();
    if (!text) return;
    setForging(true);
    setErrorMsg('');
    setStatusMsg('');
    try {
      const res = await fetch(`${baseUrl()}/api/widgets`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          request: text,
          widget_type: selectedType(),
          launch: true,
        }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Could not forge widget.');
      } else {
        setPromptInput('');
        if (data.widget) {
          ultronStore.setForgedWidgets((prev) => [
            data.widget as ForgedWidget,
            ...prev.filter((w) => w.widget_id !== data.widget.widget_id),
          ]);
        }
        setStatusMsg('Window launched — hot-swapping live widget as soon as it finishes.');
      }
    } catch (err) {
      setErrorMsg(`Forge failed: ${String(err)}`);
    } finally {
      setForging(false);
    }
  };

  const handleRefine = async (widget: ForgedWidget, e?: Event) => {
    e?.preventDefault();
    const instr = refineText().trim();
    if (!instr) return;
    setBusyId(widget.widget_id);
    setErrorMsg('');
    setStatusMsg('');
    try {
      const res = await fetch(`${baseUrl()}/api/widgets/${encodeURIComponent(widget.widget_id)}/refine`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ instruction: instr }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Could not update widget.');
      } else {
        setEditingId(null);
        setRefineText('');
        if (data.widget) {
          ultronStore.setForgedWidgets((prev) =>
            prev.map((w) => (w.widget_id === widget.widget_id ? { ...w, ...data.widget } : w)),
          );
        }
        setStatusMsg(`Updated "${widget.title}" live.`);
      }
    } catch (err) {
      setErrorMsg(`Update failed: ${String(err)}`);
    } finally {
      setBusyId(null);
    }
  };

  const handleReopen = async (widget: ForgedWidget) => {
    setBusyId(widget.widget_id);
    setErrorMsg('');
    setStatusMsg('');
    try {
      const res = await fetch(`${baseUrl()}/api/widgets/${encodeURIComponent(widget.widget_id)}/launch`, {
        method: 'POST',
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Could not reopen widget.');
      } else {
        setStatusMsg(`Opened "${widget.title}"`);
      }
    } catch (err) {
      setErrorMsg(`Open failed: ${String(err)}`);
    } finally {
      setBusyId(null);
    }
  };

  const handleTogglePin = async (widget: ForgedWidget) => {
    setBusyId(widget.widget_id);
    setErrorMsg('');
    try {
      const nextPinned = !widget.is_pinned;
      const res = await fetch(`${baseUrl()}/api/widgets/${encodeURIComponent(widget.widget_id)}/pin`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_pinned: nextPinned }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Could not update pin state.');
      } else {
        ultronStore.setForgedWidgets((prev) =>
          prev.map((w) =>
            w.widget_id === widget.widget_id ? { ...w, is_pinned: nextPinned ? 1 : 0 } : w,
          ),
        );
      }
    } catch (err) {
      setErrorMsg(`Pin update failed: ${String(err)}`);
    } finally {
      setBusyId(null);
    }
  };

  const handleDelete = async (widget: ForgedWidget) => {
    setBusyId(widget.widget_id);
    setErrorMsg('');
    setStatusMsg('');
    try {
      const res = await fetch(`${baseUrl()}/api/widgets/${encodeURIComponent(widget.widget_id)}`, {
        method: 'DELETE',
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Could not delete widget.');
      } else {
        ultronStore.setForgedWidgets((prev) => prev.filter((w) => w.widget_id !== widget.widget_id));
        setStatusMsg(`Deleted "${widget.title}"`);
      }
    } catch (err) {
      setErrorMsg(`Delete failed: ${String(err)}`);
    } finally {
      setBusyId(null);
    }
  };

  return (
    <>
      <div
        class="fixed inset-x-0 bottom-0 z-40"
        style={{
          top: 'var(--nova-safety-h, 0px)',
          background: 'rgba(5, 2, 3, 0.45)',
          'backdrop-filter': 'blur(3px)',
        }}
        onClick={() => ultronStore.setWidgetsOpen(false)}
      />

      <aside
        role="dialog"
        aria-label="Live Widget Forge"
        class="fixed right-0 bottom-0 z-50 flex w-full max-w-105 flex-col"
        style={{
          top: 'var(--nova-safety-h, 0px)',
          background: 'linear-gradient(180deg, rgba(22, 6, 8, 0.96) 0%, rgba(10, 3, 4, 0.98) 100%)',
          'border-left': '1px solid rgba(255, 42, 31, 0.35)',
          'box-shadow': '-16px 0 48px rgba(0, 0, 0, 0.65)',
          color: 'var(--text)',
        }}
      >
        {/* Header */}
        <div
          class="flex items-center justify-between px-5 py-4"
          style={{ 'border-bottom': '1px solid rgba(255, 42, 31, 0.22)' }}
        >
          <div class="flex items-center gap-2.5">
            <div
              class="flex h-8 w-8 items-center justify-center rounded-lg"
              style={{
                background: 'rgba(255, 42, 31, 0.14)',
                border: '1px solid rgba(255, 42, 31, 0.4)',
                color: '#fbbf24',
              }}
            >
              <LayoutGrid size={17} />
            </div>
            <div>
              <h2 class="text-sm font-bold tracking-wide" style={{ color: '#ffe8e4' }}>
                Widgets
              </h2>
              <p class="text-[11px]" style={{ color: 'var(--muted)' }}>
                Live hot-swap · {ultronStore.forgedWidgets().length} saved
              </p>
            </div>
          </div>

          <div class="flex items-center gap-1">
            <button
              type="button"
              aria-label="Refresh widgets"
              title="Refresh list"
              disabled={loading()}
              onClick={() => void refreshWidgets()}
              class="rounded-lg p-1.5 transition hover:bg-white/10 cursor-pointer disabled:opacity-40"
              style={{ color: 'var(--muted)' }}
            >
              <RefreshCw size={15} class={loading() ? 'animate-spin' : ''} />
            </button>
            <button
              type="button"
              aria-label="Close widgets drawer"
              onClick={() => ultronStore.setWidgetsOpen(false)}
              class="rounded-lg p-1.5 transition hover:bg-white/10 cursor-pointer"
              style={{ color: 'var(--muted)' }}
            >
              <X size={18} />
            </button>
          </div>
        </div>

        {/* Live Forge Form */}
        <form
          onSubmit={(e) => void handleForge(e)}
          class="px-5 py-3 space-y-2"
          style={{ 'border-bottom': '1px solid rgba(255, 42, 31, 0.16)' }}
        >
          <div class="flex gap-2">
            <input
              type="text"
              placeholder="Forge a 25m Pomodoro, checklist, table…"
              value={promptInput()}
              onInput={(e) => setPromptInput(e.currentTarget.value)}
              class="flex-1 rounded-lg px-3 py-2 text-xs outline-none"
              style={{
                background: 'rgba(0,0,0,0.45)',
                border: '1px solid rgba(255, 42, 31, 0.28)',
                color: '#ffe8e4',
              }}
            />
            <button
              type="submit"
              disabled={forging() || !promptInput().trim()}
              class="inline-flex items-center gap-1 rounded-lg px-3 py-2 text-xs font-semibold cursor-pointer disabled:opacity-45"
              style={{
                background: 'linear-gradient(135deg, #ff2a1f 0%, #f59e0b 100%)',
                color: '#070203',
              }}
            >
              <Sparkles size={13} />
              {forging() ? '…' : 'Forge'}
            </button>
          </div>
          <div class="flex flex-wrap gap-1.5">
            <For each={QUICK_TYPES}>
              {(kind) => (
                <button
                  type="button"
                  onClick={() => setSelectedType(kind)}
                  class="rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider transition cursor-pointer"
                  style={{
                    background:
                      selectedType() === kind
                        ? 'rgba(251, 191, 36, 0.2)'
                        : 'rgba(255, 255, 255, 0.04)',
                    border:
                      selectedType() === kind
                        ? '1px solid rgba(251, 191, 36, 0.55)'
                        : '1px solid rgba(255, 255, 255, 0.1)',
                    color: selectedType() === kind ? '#fde68a' : 'var(--muted)',
                  }}
                >
                  {kind}
                </button>
              )}
            </For>
          </div>
        </form>

        {/* Body */}
        <div class="flex-1 overflow-y-auto px-5 py-4 space-y-3">
          <Show when={statusMsg()}>
            <div class="text-[11px]" style={{ color: '#fbbf24' }}>
              {statusMsg()}
            </div>
          </Show>
          <Show when={errorMsg()}>
            <div
              class="rounded-lg px-3 py-2 text-[11px]"
              style={{
                background: 'rgba(255, 42, 31, 0.14)',
                border: '1px solid rgba(255, 42, 31, 0.45)',
                color: '#fca5a5',
              }}
            >
              {errorMsg()}
            </div>
          </Show>

          <Show
            when={ultronStore.forgedWidgets().length > 0}
            fallback={
              <div
                class="rounded-xl p-5 text-center space-y-2 text-xs"
                style={{
                  background: 'rgba(0,0,0,0.28)',
                  border: '1px dashed rgba(255, 42, 31, 0.28)',
                  color: 'var(--muted)',
                }}
              >
                <p>No widgets forged yet.</p>
                <p class="text-[11px]">
                  Forge one above, or ask Nova:{' '}
                  <span style={{ color: '#fbbf24' }}>“Clone this screen region into a widget”</span>.
                </p>
              </div>
            }
          >
            <For each={ultronStore.forgedWidgets()}>
              {(widget) => (
                <article
                  class="rounded-xl p-3 space-y-2.5"
                  style={{
                    background: 'rgba(18, 4, 6, 0.72)',
                    border:
                      widget.status === 'forging'
                        ? '1px solid rgba(251, 191, 36, 0.55)'
                        : '1px solid rgba(255, 42, 31, 0.24)',
                  }}
                >
                  <div class="flex items-start justify-between gap-2">
                    <div class="flex min-w-0 items-center gap-2">
                      <span
                        class="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg"
                        style={{
                          background: 'rgba(251, 191, 36, 0.12)',
                          border: '1px solid rgba(251, 191, 36, 0.26)',
                          color: '#fbbf24',
                        }}
                      >
                        <WidgetTypeIcon type={widget.widget_type} />
                      </span>
                      <div class="min-w-0">
                        <div class="flex items-center gap-1.5">
                          <span class="truncate text-xs font-semibold" style={{ color: '#ffe8e4' }} title={widget.title}>
                            {widget.title}
                          </span>
                          <Show when={widget.status === 'forging'}>
                            <span
                              class="shrink-0 rounded px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider animate-pulse"
                              style={{ background: 'rgba(251, 191, 36, 0.18)', color: '#fbbf24' }}
                            >
                              Forging…
                            </span>
                          </Show>
                          <Show when={widget.status === 'error'}>
                            <span
                              class="shrink-0 rounded px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wider"
                              style={{ background: 'rgba(255, 42, 31, 0.2)', color: '#fca5a5' }}
                            >
                              Error
                            </span>
                          </Show>
                        </div>
                        <div class="flex items-center gap-2 text-[10.5px]" style={{ color: 'var(--muted)' }}>
                          <span class="uppercase tracking-wider" style={{ color: '#fbbf24' }}>
                            {widget.widget_type}
                          </span>
                          <span>{`${widget.width}×${widget.height}`}</span>
                          <span>{formatCreatedAt(widget.created_at)}</span>
                        </div>
                      </div>
                    </div>

                    <button
                      type="button"
                      disabled={busyId() === widget.widget_id}
                      aria-label={widget.is_pinned ? `Unpin ${widget.title}` : `Pin ${widget.title}`}
                      title={widget.is_pinned ? 'Pinned' : 'Unpinned'}
                      onClick={() => void handleTogglePin(widget)}
                      class="shrink-0 rounded-md p-1.5 transition hover:bg-white/10 cursor-pointer disabled:opacity-40"
                      style={{
                        color: widget.is_pinned ? '#fbbf24' : 'var(--muted)',
                        border: widget.is_pinned
                          ? '1px solid rgba(251, 191, 36, 0.35)'
                          : '1px solid transparent',
                      }}
                    >
                      <Pin size={12} />
                    </button>
                  </div>

                  <div class="flex items-center justify-end gap-1.5">
                    <button
                      type="button"
                      disabled={busyId() === widget.widget_id || widget.status === 'forging'}
                      onClick={() => {
                        if (editingId() === widget.widget_id) {
                          setEditingId(null);
                        } else {
                          setEditingId(widget.widget_id);
                          setRefineText('');
                        }
                      }}
                      class="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] transition hover:bg-white/10 cursor-pointer disabled:opacity-40"
                      style={{
                        border:
                          editingId() === widget.widget_id
                            ? '1px solid rgba(251, 191, 36, 0.5)'
                            : '1px solid rgba(255, 255, 255, 0.12)',
                        color: editingId() === widget.widget_id ? '#fde68a' : 'var(--muted)',
                      }}
                    >
                      <Wand2 size={11} />
                      Edit
                    </button>
                    <button
                      type="button"
                      disabled={busyId() === widget.widget_id}
                      onClick={() => void handleReopen(widget)}
                      class="inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-semibold transition hover:bg-white/10 cursor-pointer disabled:opacity-40"
                      style={{
                        background: 'rgba(255, 42, 31, 0.16)',
                        border: '1px solid rgba(255, 42, 31, 0.42)',
                        color: '#ffe8e4',
                      }}
                    >
                      <ExternalLink size={11} />
                      Open
                    </button>
                    <button
                      type="button"
                      disabled={busyId() === widget.widget_id}
                      aria-label={`Delete ${widget.title}`}
                      onClick={() => void handleDelete(widget)}
                      class="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] transition hover:bg-red-500/20 cursor-pointer disabled:opacity-40"
                      style={{
                        border: '1px solid rgba(255, 255, 255, 0.12)',
                        color: 'var(--muted)',
                      }}
                    >
                      <Trash2 size={11} />
                      Delete
                    </button>
                  </div>

                  {/* Inline real-time edit/refine bar */}
                  <Show when={editingId() === widget.widget_id}>
                    <form onSubmit={(e) => void handleRefine(widget, e)} class="flex gap-1.5 pt-1">
                      <input
                        type="text"
                        placeholder="e.g. switch to 10 min + add break button"
                        value={refineText()}
                        onInput={(e) => setRefineText(e.currentTarget.value)}
                        class="flex-1 rounded-md px-2.5 py-1.5 text-[11px] outline-none"
                        style={{
                          background: 'rgba(0,0,0,0.45)',
                          border: '1px solid rgba(251, 191, 36, 0.35)',
                          color: '#ffe8e4',
                        }}
                      />
                      <button
                        type="submit"
                        disabled={busyId() === widget.widget_id || !refineText().trim()}
                        class="rounded-md px-2.5 py-1.5 text-[11px] font-semibold cursor-pointer disabled:opacity-45"
                        style={{
                          background: '#f59e0b',
                          color: '#090304',
                        }}
                      >
                        {busyId() === widget.widget_id ? '…' : 'Apply'}
                      </button>
                    </form>
                  </Show>
                </article>
              )}
            </For>
          </Show>
        </div>
      </aside>
    </>
  );
}
