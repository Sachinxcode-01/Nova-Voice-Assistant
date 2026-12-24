import {
  BookOpen,
  FileText,
  FolderPlus,
  FolderSync,
  ExternalLink,
  Search,
  Trash2,
  X,
} from 'lucide-solid';
import { For, Show, createMemo, createSignal, onMount } from 'solid-js';
import { ultronStore } from '../state/ultronStore';
import type { RagCitation } from '../types/ultron';

export function KnowledgeDrawer() {
  const [folderInput, setFolderInput] = createSignal('');
  const [queryInput, setQueryInput] = createSignal(ultronStore.ragState().lastQuery || '');
  const [busy, setBusy] = createSignal(false);
  const [searching, setSearching] = createSignal(false);
  const [statusMsg, setStatusMsg] = createSignal('');
  const [errorMsg, setErrorMsg] = createSignal('');

  const baseUrl = () => ultronStore.getBackendHttpBase();

  const refreshState = async () => {
    try {
      const res = await fetch(`${baseUrl()}/rag/state`);
      if (!res.ok) return;
      const data = await res.json();
      ultronStore.setRagState((prev) => ({
        ...prev,
        folders: Array.isArray(data.folders) ? data.folders : prev.folders,
        indexedFiles: typeof data.indexedFiles === 'number' ? data.indexedFiles : prev.indexedFiles,
        progress: data.progress || prev.progress,
        citations:
          Array.isArray(data.citations) && data.citations.length > 0
            ? data.citations
            : prev.citations,
        dbDir: data.dbDir || prev.dbDir,
        embedModel: data.embedModel || prev.embedModel,
      }));
    } catch {
      // bridge may still be starting
    }
  };

  onMount(() => {
    void refreshState();
  });

  const progressPct = createMemo(() => {
    const p = ultronStore.ragState().progress;
    if (!p || !p.total) return 0;
    return Math.min(100, Math.round((p.indexed / p.total) * 100));
  });

  const handleAddFolder = async (e?: Event) => {
    e?.preventDefault();
    const fp = folderInput().trim();
    if (!fp) return;
    setBusy(true);
    setErrorMsg('');
    setStatusMsg('');
    try {
      const res = await fetch(`${baseUrl()}/rag/folders/add`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ folderPath: fp }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Could not add folder.');
      } else {
        setFolderInput('');
        setStatusMsg('Folder added — indexing in background…');
        ultronStore.setRagState((prev) => ({
          ...prev,
          folders: Array.isArray(data.folders) ? data.folders : prev.folders,
        }));
      }
    } catch (err) {
      setErrorMsg(`Failed to add folder: ${String(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveFolder = async (folderPath: string) => {
    setErrorMsg('');
    try {
      const res = await fetch(`${baseUrl()}/rag/folders/remove`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ folderPath }),
      });
      const data = await res.json();
      if (data.ok && Array.isArray(data.folders)) {
        ultronStore.setRagState((prev) => ({ ...prev, folders: data.folders }));
      }
    } catch (err) {
      setErrorMsg(`Remove failed: ${String(err)}`);
    }
  };

  const handleReindex = async (folderPath = '') => {
    setErrorMsg('');
    setStatusMsg(folderPath ? 'Re-indexing folder…' : 'Re-indexing all watched folders…');
    try {
      const res = await fetch(`${baseUrl()}/rag/reindex`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ folderPath, force: false }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Re-index failed.');
      }
    } catch (err) {
      setErrorMsg(`Re-index failed: ${String(err)}`);
    }
  };

  const handleSearch = async (e?: Event) => {
    e?.preventDefault();
    const q = queryInput().trim();
    if (!q) return;
    setSearching(true);
    setErrorMsg('');
    try {
      const res = await fetch(`${baseUrl()}/rag/search`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: q, topK: 5 }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Search failed.');
      } else {
        ultronStore.setRagState((prev) => ({
          ...prev,
          lastQuery: q,
          citations: Array.isArray(data.citations) ? data.citations : [],
        }));
      }
    } catch (err) {
      setErrorMsg(`Search failed: ${String(err)}`);
    } finally {
      setSearching(false);
    }
  };

  const handleOpenFile = async (citation: RagCitation) => {
    setErrorMsg('');
    try {
      const res = await fetch(`${baseUrl()}/rag/open`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filePath: citation.filePath }),
      });
      const data = await res.json();
      if (!res.ok || !data.ok) {
        setErrorMsg(data.error || 'Could not open file.');
      }
    } catch (err) {
      setErrorMsg(`Open file failed: ${String(err)}`);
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
        onClick={() => ultronStore.setKnowledgeOpen(false)}
      />

      <aside
        role="dialog"
        aria-label="Local Knowledge Base"
        class="fixed right-0 bottom-0 z-50 flex w-full max-w-115 flex-col"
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
                background: 'rgba(251, 191, 36, 0.14)',
                border: '1px solid rgba(251, 191, 36, 0.35)',
                color: '#fbbf24',
              }}
            >
              <BookOpen size={17} />
            </div>
            <div>
              <h2 class="text-sm font-bold tracking-wide" style={{ color: '#ffe8e4' }}>
                Knowledge Base
              </h2>
              <p class="text-[11px]" style={{ color: 'var(--muted)' }}>
                Local Hybrid RAG · {ultronStore.ragState().indexedFiles} indexed files
              </p>
            </div>
          </div>

          <button
            type="button"
            aria-label="Close knowledge drawer"
            onClick={() => ultronStore.setKnowledgeOpen(false)}
            class="rounded-lg p-1.5 transition hover:bg-white/10 cursor-pointer"
            style={{ color: 'var(--muted)' }}
          >
            <X size={18} />
          </button>
        </div>

        {/* Scrollable Content */}
        <div class="flex-1 overflow-y-auto px-5 py-4 space-y-5">
          {/* Watched Folders Manager */}
          <section
            class="rounded-xl p-3.5 space-y-3"
            style={{
              background: 'rgba(18, 4, 6, 0.65)',
              border: '1px solid rgba(255, 42, 31, 0.22)',
            }}
          >
            <div class="flex items-center justify-between">
              <span class="text-xs font-semibold uppercase tracking-wider" style={{ color: '#fbbf24' }}>
                Watched Folders
              </span>
              <button
                type="button"
                onClick={() => void handleReindex()}
                class="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-semibold transition hover:bg-white/10 cursor-pointer"
                style={{
                  border: '1px solid rgba(251, 191, 36, 0.35)',
                  color: '#fbbf24',
                }}
              >
                <FolderSync size={12} />
                Re-index
              </button>
            </div>

            <form onSubmit={(e) => void handleAddFolder(e)} class="flex gap-2">
              <input
                type="text"
                placeholder="C:\Users\You\Documents\Notes"
                value={folderInput()}
                onInput={(e) => setFolderInput(e.currentTarget.value)}
                class="flex-1 rounded-lg px-3 py-2 text-xs outline-none"
                style={{
                  background: 'rgba(0,0,0,0.45)',
                  border: '1px solid rgba(255, 42, 31, 0.28)',
                  color: '#ffe8e4',
                }}
              />
              <button
                type="submit"
                disabled={busy()}
                class="inline-flex items-center gap-1 rounded-lg px-3 py-2 text-xs font-semibold transition cursor-pointer disabled:opacity-50"
                style={{
                  background: 'rgba(255, 42, 31, 0.22)',
                  border: '1px solid rgba(255, 42, 31, 0.5)',
                  color: '#ffe8e4',
                }}
              >
                <FolderPlus size={13} />
                Add
              </button>
            </form>

            {/* Live Progress Bar */}
            <Show when={ultronStore.ragState().progress.total > 0}>
              <div class="space-y-1">
                <div class="flex items-center justify-between text-[11px]" style={{ color: 'var(--muted)' }}>
                  <span>
                    {ultronStore.ragState().progress.status === 'indexing'
                      ? `Indexing ${ultronStore.ragState().progress.currentFile || '…'}`
                      : `Indexed ${ultronStore.ragState().progress.indexed}/${ultronStore.ragState().progress.total} files`}
                  </span>
                  <span style={{ color: '#fbbf24' }}>{progressPct()}%</span>
                </div>
                <div class="h-1.5 w-full overflow-hidden rounded-full" style={{ background: 'rgba(255,255,255,0.08)' }}>
                  <div
                    class="h-full rounded-full transition-all duration-300"
                    style={{
                      width: `${progressPct()}%`,
                      background: 'linear-gradient(90deg, #ff2a1f 0%, #fbbf24 100%)',
                    }}
                  />
                </div>
              </div>
            </Show>

            {/* Folder List */}
            <Show
              when={ultronStore.ragState().folders.length > 0}
              fallback={
                <p class="text-[11px]" style={{ color: 'var(--muted)' }}>
                  No folders watched yet. Add a folder above or ask Nova to index one.
                </p>
              }
            >
              <div class="space-y-1.5">
                <For each={ultronStore.ragState().folders}>
                  {(folder) => (
                    <div
                      class="flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-[11px]"
                      style={{
                        background: 'rgba(0,0,0,0.32)',
                        border: '1px solid rgba(255,255,255,0.08)',
                      }}
                    >
                      <span class="truncate" title={folder}>
                        {folder}
                      </span>
                      <button
                        type="button"
                        aria-label={`Remove ${folder}`}
                        onClick={() => void handleRemoveFolder(folder)}
                        class="shrink-0 rounded p-1 transition hover:bg-red-500/20 cursor-pointer"
                        style={{ color: 'var(--muted)' }}
                      >
                        <Trash2 size={12} />
                      </button>
                    </div>
                  )}
                </For>
              </div>
            </Show>
          </section>

          {/* Direct Local Search */}
          <form onSubmit={(e) => void handleSearch(e)} class="flex gap-2">
            <div class="relative flex-1">
              <Search
                size={13}
                class="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2"
                style={{ color: 'var(--muted)' }}
              />
              <input
                type="text"
                placeholder="Search local PDFs, notes & code…"
                value={queryInput()}
                onInput={(e) => setQueryInput(e.currentTarget.value)}
                class="w-full rounded-lg py-2 pl-8 pr-3 text-xs outline-none"
                style={{
                  background: 'rgba(0,0,0,0.45)',
                  border: '1px solid rgba(255, 42, 31, 0.28)',
                  color: '#ffe8e4',
                }}
              />
            </div>
            <button
              type="submit"
              disabled={searching()}
              class="rounded-lg px-3 py-2 text-xs font-semibold cursor-pointer disabled:opacity-50"
              style={{
                background: 'linear-gradient(135deg, #ff2a1f 0%, #f59e0b 100%)',
                color: '#070203',
              }}
            >
              {searching() ? '…' : 'Search'}
            </button>
          </form>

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

          {/* Source Citation Cards */}
          <section class="space-y-2.5">
            <div class="flex items-center justify-between">
              <span class="text-xs font-semibold uppercase tracking-wider" style={{ color: '#fbbf24' }}>
                Source Citations
              </span>
              <Show when={ultronStore.ragState().lastQuery}>
                <span class="max-w-50 truncate text-[10.5px]" style={{ color: 'var(--muted)' }}>
                  “{ultronStore.ragState().lastQuery}”
                </span>
              </Show>
            </div>

            <Show
              when={ultronStore.ragState().citations.length > 0}
              fallback={
                <div
                  class="rounded-xl p-5 text-center text-xs"
                  style={{
                    background: 'rgba(0,0,0,0.25)',
                    border: '1px dashed rgba(255, 42, 31, 0.25)',
                    color: 'var(--muted)',
                  }}
                >
                  Ask Nova about your local files or search above to see grounded source citations.
                </div>
              }
            >
              <For each={ultronStore.ragState().citations}>
                {(cit) => (
                  <article
                    class="rounded-xl p-3 space-y-2"
                    style={{
                      background: 'rgba(18, 4, 6, 0.72)',
                      border: '1px solid rgba(255, 42, 31, 0.24)',
                    }}
                  >
                    <div class="flex items-start justify-between gap-2">
                      <div class="flex min-w-0 items-center gap-1.5">
                        <FileText size={13} style={{ color: '#fbbf24', 'flex-shrink': 0 }} />
                        <span class="truncate text-xs font-semibold" style={{ color: '#ffe8e4' }} title={cit.fileName}>
                          {cit.fileName}
                        </span>
                      </div>
                      <div class="flex shrink-0 items-center gap-1.5">
                        <span
                          class="rounded px-1.5 py-0.5 text-[10px] font-bold"
                          style={{ background: 'rgba(251, 191, 36, 0.16)', color: '#fbbf24' }}
                        >
                          p. {cit.pageNumber}
                        </span>
                        <span
                          class="rounded px-1.5 py-0.5 text-[10px] font-bold"
                          style={{ background: 'rgba(255, 42, 31, 0.18)', color: '#fca5a5' }}
                        >
                          {Math.round(cit.score * 100)}%
                        </span>
                      </div>
                    </div>

                    <p class="line-clamp-4 text-[11.5px] leading-relaxed" style={{ color: 'var(--muted)' }}>
                      {cit.snippet}
                    </p>

                    <div class="flex justify-end">
                      <button
                        type="button"
                        onClick={() => void handleOpenFile(cit)}
                        class="inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-semibold transition hover:bg-white/10 cursor-pointer"
                        style={{
                          border: '1px solid rgba(255, 42, 31, 0.42)',
                          color: '#ffe8e4',
                        }}
                      >
                        <ExternalLink size={11} />
                        Open File
                      </button>
                    </div>
                  </article>
                )}
              </For>
            </Show>
          </section>
        </div>
      </aside>
    </>
  );
}
