"""Hybrid Local RAG Document & Codebase Search ("Chat With Your PC") for Nova.

Stack (PyInstaller-safe, zero PyTorch dependency):
- Extraction: PyMuPDF (`fitz`) for PDFs, `python-docx` for `.docx`, UTF-8 reader for
  `.md`, `.txt`, `.py`, `.ts`, `.tsx`, `.json`.
- Embeddings: FastEmbed (`BAAI/bge-small-en-v1.5` ONNX model).
- Storage & Hybrid Search: LanceDB at `%LOCALAPPDATA%\\NovaVoiceAssistant\\rag_db`
  combining vector similarity + BM25 full-text search with chunk metadata
  (`file_path`, `file_name`, `page_number`, `chunk_index`, `last_modified`).
- Incremental Watching: Background `watchdog` observer re-indexes added/edited files
  in a worker thread so real-time LiveKit audio never stutters.
- 100% Offline Support: Uses local Ollama when configured/offline, with deterministic
  extractive fallback so `summarize_local_document` always works without internet.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from livekit.agents import function_tool

logger = logging.getLogger("nova.local_rag")

SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx", ".md", ".txt", ".py", ".ts", ".tsx", ".json"})
SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".next", "rag_db"})
CHUNK_TOKENS = 512
CHUNK_OVERLAP = 64
EMBED_MODEL = os.getenv("NOVA_RAG_EMBED_MODEL", "BAAI/bge-small-en-v1.5").strip() or "BAAI/bge-small-en-v1.5"
TABLE_NAME = "nova_local_rag"
BRIDGE_URL = os.getenv("NOVA_BRIDGE_URL", "http://127.0.0.1:8787").rstrip("/")

_INDEX_LOCK = threading.Lock()
_EMBEDDER: Any = None
_EMBEDDER_LOCK = threading.Lock()


def get_rag_db_dir() -> Path:
    custom = os.getenv("NOVA_RAG_DB_DIR", "").strip()
    base = Path(custom) if custom else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "NovaVoiceAssistant" / "rag_db"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _watched_path() -> Path:
    return get_rag_db_dir() / "watched_folders.json"


def _manifest_path() -> Path:
    return get_rag_db_dir() / "file_manifest.json"


def _emit_rag_event(payload: Dict[str, Any]) -> None:
    event = {"type": "rag_update", "ts": int(time.time() * 1000), **payload}

    def _post() -> None:
        try:
            headers = {"Content-Type": "application/json"}
            ipc_tok = os.getenv("NOVA_IPC_TOKEN", "")
            if ipc_tok:
                headers["X-Nova-IPC-Token"] = ipc_tok
            req = urllib.request.Request(
                f"{BRIDGE_URL}/agent/event",
                data=json.dumps(event).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=0.6):
                pass
        except Exception:
            pass

    threading.Thread(target=_post, daemon=True).start()


# ---------------------------------------------------------------------------
# Watched Folders & Incremental Manifest Persistence
# ---------------------------------------------------------------------------
def load_watched_folders() -> List[str]:
    p = _watched_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [str(x) for x in data if isinstance(x, str) and x.strip()]
    except Exception:
        pass
    return []


def save_watched_folders(folders: List[str]) -> List[str]:
    seen: set[str] = set()
    clean: List[str] = []
    for f in folders:
        norm = str(Path(f).expanduser().resolve()) if f.strip() else ""
        if norm and norm.lower() not in seen:
            seen.add(norm.lower())
            clean.append(norm)
    _watched_path().write_text(json.dumps(clean, indent=2), encoding="utf-8")
    return clean


def _load_manifest() -> Dict[str, Dict[str, Any]]:
    p = _manifest_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def _save_manifest(manifest: Dict[str, Dict[str, Any]]) -> None:
    p = _manifest_path()
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    tmp.replace(p)


def file_signature(path: Path) -> Tuple[float, str]:
    """Compute (last_modified, sha256_prefix) for incremental change detection."""
    st = path.stat()
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return float(st.st_mtime), h.hexdigest()[:20]


# ---------------------------------------------------------------------------
# Document Extraction & 512/64 Token-Aware Chunking
# ---------------------------------------------------------------------------
def extract_file_pages(path: Path) -> List[Tuple[int, str]]:
    """Return list of (page_number, text) for supported files."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        import pymupdf as fitz  # PyMuPDF

        pages: List[Tuple[int, str]] = []
        with fitz.open(str(path)) as doc:
            for idx, page in enumerate(doc, 1):
                txt = (page.get_text("text") or "").strip()
                if txt:
                    pages.append((idx, txt))
        return pages

    if ext == ".docx":
        from docx import Document

        doc = Document(str(path))
        blocks = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
                if cells:
                    blocks.append(" | ".join(cells))
        combined = "\n".join(blocks).strip()
        return [(1, combined)] if combined else []

    if ext in {".md", ".txt", ".py", ".ts", ".tsx", ".json"}:
        txt = path.read_text(encoding="utf-8", errors="replace").strip()
        return [(1, txt)] if txt else []

    return []


def chunk_text(
    text: str,
    chunk_tokens: int = CHUNK_TOKENS,
    overlap_tokens: int = CHUNK_OVERLAP,
) -> List[str]:
    """Split text into ~512-token chunks with 64-token overlap (offline-safe word tokens)."""
    words = (text or "").split()
    if not words:
        return []
    size = max(32, int(chunk_tokens))
    overlap = max(0, min(int(overlap_tokens), size - 1))
    step = max(1, size - overlap)
    chunks: List[str] = []
    for start in range(0, len(words), step):
        part = words[start : start + size]
        if part:
            chunks.append(" ".join(part))
        if start + size >= len(words):
            break
    return chunks


# ---------------------------------------------------------------------------
# Lazy FastEmbed + LanceDB Helpers
# ---------------------------------------------------------------------------
def _get_embedder():
    global _EMBEDDER
    if _EMBEDDER is not None:
        return _EMBEDDER
    with _EMBEDDER_LOCK:
        if _EMBEDDER is None:
            from fastembed import TextEmbedding  # type: ignore[import-not-found]

            _EMBEDDER = TextEmbedding(model_name=EMBED_MODEL)
    return _EMBEDDER


def _embed_texts(texts: List[str]) -> List[List[float]]:
    if not texts:
        return []
    embedder = _get_embedder()
    return [list(map(float, vec)) for vec in embedder.embed(texts)]


def _open_db():
    import lancedb  # type: ignore[import-not-found]

    return lancedb.connect(str(get_rag_db_dir()))


def _get_or_open_table(db: Any):
    try:
        names = list(db.table_names())
    except Exception:
        names = []
    if TABLE_NAME in names:
        return db.open_table(TABLE_NAME)
    return None


def _rebuild_fts_index(table: Any) -> None:
    try:
        table.create_fts_index("text", replace=True)
    except Exception as exc:
        logger.debug("BM25 FTS index skipped: %s", exc)


def _escape_sql_str(val: str) -> str:
    return (val or "").replace("'", "''")


def _iter_supported_files(folder: Path) -> List[Path]:
    found: List[Path] = []
    for dirpath, dirnames, filenames in os.walk(folder):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".git")]
        for fn in filenames:
            fp = Path(dirpath) / fn
            if fp.suffix.lower() in SUPPORTED_EXTENSIONS and fp.is_file() and not fp.is_symlink():
                found.append(fp.resolve())
    return sorted(found)


def _build_chunk_rows(
    fp: Path,
    mtime: float,
    sig_hash: str,
    embed_fn: Optional[Callable[[List[str]], List[List[float]]]] = None,
) -> List[Dict[str, Any]]:
    pages = extract_file_pages(fp)
    records: List[Dict[str, Any]] = []
    texts: List[str] = []
    chunk_idx = 0
    for page_num, page_text in pages:
        for part in chunk_text(page_text):
            rid = hashlib.sha256(f"{fp}::{page_num}::{chunk_idx}".encode("utf-8")).hexdigest()[:24]
            records.append(
                {
                    "id": rid,
                    "text": part,
                    "file_path": str(fp),
                    "file_name": fp.name,
                    "page_number": int(page_num),
                    "chunk_index": int(chunk_idx),
                    "last_modified": float(mtime),
                    "file_hash": sig_hash,
                }
            )
            texts.append(part)
            chunk_idx += 1
    if not records:
        return []
    vectors = (embed_fn or _embed_texts)(texts)
    for rec, vec in zip(records, vectors):
        rec["vector"] = vec
    return records


# ---------------------------------------------------------------------------
# Indexing, Hybrid Search & Summarization (sync cores run via to_thread)
# ---------------------------------------------------------------------------
_LAST_PROGRESS: Dict[str, Any] = {"indexed": 0, "total": 0, "status": "idle", "currentFile": ""}
_LAST_CITATIONS: List[Dict[str, Any]] = []


def index_folder_sync(
    folder_path: str,
    *,
    force: bool = False,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, Any]:
    """Recursively index supported files with incremental hash skipping."""
    global _LAST_PROGRESS
    root = Path(folder_path).expanduser().resolve()
    if not root.is_dir():
        return {"ok": False, "error": f"Folder not found: {folder_path}", "indexed": 0, "skipped": 0, "total": 0}

    files = _iter_supported_files(root)
    total = len(files)
    indexed = 0
    skipped = 0
    errors: List[str] = []

    with _INDEX_LOCK:
        folders = load_watched_folders()
        if str(root) not in folders:
            save_watched_folders([*folders, str(root)])
        manifest = _load_manifest()
        db = _open_db()
        table = _get_or_open_table(db)

        for idx, fp in enumerate(files, 1):
            key = str(fp)
            _LAST_PROGRESS = {"indexed": idx - 1, "total": total, "status": "indexing", "currentFile": fp.name}
            _emit_rag_event({"mode": "progress", **_LAST_PROGRESS})
            if progress_cb:
                progress_cb(idx - 1, total, fp.name)
            try:
                mtime, sig_hash = file_signature(fp)
                prev = manifest.get(key) or {}
                if (
                    not force
                    and prev.get("file_hash") == sig_hash
                    and abs(float(prev.get("last_modified", 0.0)) - mtime) < 1e-3
                ):
                    skipped += 1
                    continue

                rows = _build_chunk_rows(fp, mtime, sig_hash)
                if table is not None:
                    try:
                        table.delete(f"file_path = '{_escape_sql_str(key)}'")
                    except Exception:
                        pass
                if rows:
                    if table is None:
                        table = db.create_table(TABLE_NAME, data=rows)
                    else:
                        table.add(rows)
                manifest[key] = {"file_hash": sig_hash, "last_modified": mtime, "file_name": fp.name, "chunks": len(rows)}
                indexed += 1
            except Exception as exc:
                logger.warning("RAG skipped %s: %s", fp.name, exc)
                errors.append(f"{fp.name}: {exc}")

        if table is not None and indexed > 0:
            _rebuild_fts_index(table)
        _save_manifest(manifest)

    _LAST_PROGRESS = {"indexed": total, "total": total, "status": "done", "currentFile": ""}
    _emit_rag_event({"mode": "progress", **_LAST_PROGRESS})
    return {
        "ok": True,
        "folder": str(root),
        "indexed": indexed,
        "skipped": skipped,
        "total": total,
        "errors": errors[:10],
    }


def _index_single_file_sync(file_path: str) -> None:
    fp = Path(file_path).resolve()
    if not fp.is_file() or fp.suffix.lower() not in SUPPORTED_EXTENSIONS:
        return
    with _INDEX_LOCK:
        manifest = _load_manifest()
        try:
            mtime, sig_hash = file_signature(fp)
            prev = manifest.get(str(fp)) or {}
            if prev.get("file_hash") == sig_hash:
                return
            rows = _build_chunk_rows(fp, mtime, sig_hash)
            db = _open_db()
            table = _get_or_open_table(db)
            if table is not None:
                try:
                    table.delete(f"file_path = '{_escape_sql_str(str(fp))}'")
                except Exception:
                    pass
            if rows:
                if table is None:
                    table = db.create_table(TABLE_NAME, data=rows)
                else:
                    table.add(rows)
                _rebuild_fts_index(table)
            manifest[str(fp)] = {"file_hash": sig_hash, "last_modified": mtime, "file_name": fp.name, "chunks": len(rows)}
            _save_manifest(manifest)
            _emit_rag_event({"mode": "progress", "indexed": len(manifest), "total": len(manifest), "status": "done", "currentFile": fp.name})
        except Exception as exc:
            logger.debug("RAG single-file watch update failed for %s: %s", fp.name, exc)


def _remove_single_file_sync(file_path: str) -> None:
    key = str(Path(file_path).resolve())
    with _INDEX_LOCK:
        manifest = _load_manifest()
        if key not in manifest:
            return
        manifest.pop(key, None)
        _save_manifest(manifest)
        try:
            db = _open_db()
            table = _get_or_open_table(db)
            if table is not None:
                table.delete(f"file_path = '{_escape_sql_str(key)}'")
        except Exception:
            pass


def search_my_files_sync(query: str, top_k: int = 5, file_filter: str = "") -> List[Dict[str, Any]]:
    """Run hybrid (vector + BM25 FTS) search across LanceDB and return citation dicts."""
    global _LAST_CITATIONS
    clean_q = (query or "").strip()
    if not clean_q:
        return []
    k = max(1, min(int(top_k or 5), 20))
    db = _open_db()
    table = _get_or_open_table(db)
    if table is None:
        return []

    where_clause = ""
    if file_filter and file_filter.strip():
        safe = _escape_sql_str(file_filter.strip())
        where_clause = f"file_name LIKE '%{safe}%'"

    rows: List[Dict[str, Any]] = []
    # 1) Prefer hybrid search (vector + BM25 FTS)
    try:
        vec = _embed_texts([clean_q])[0]
        q = table.search(query_type="hybrid").vector(vec).text(clean_q)
        if where_clause:
            q = q.where(where_clause)
        rows = q.limit(k).to_list()
    except Exception:
        # 2) Fallback to vector search, then BM25 FTS
        try:
            vec = _embed_texts([clean_q])[0]
            q = table.search(vec)
            if where_clause:
                q = q.where(where_clause)
            rows = q.limit(k).to_list()
        except Exception:
            try:
                q = table.search(clean_q, query_type="fts")
                if where_clause:
                    q = q.where(where_clause)
                rows = q.limit(k).to_list()
            except Exception as exc:
                logger.warning("RAG search failed: %s", exc)
                return []

    citations: List[Dict[str, Any]] = []
    for rank, r in enumerate(rows, 1):
        raw_score = r.get("_relevance_score")
        if raw_score is None:
            dist = r.get("_distance")
            raw_score = (1.0 / (1.0 + float(dist))) if isinstance(dist, (int, float)) else max(0.3, 1.0 - (rank - 1) * 0.12)
        score = max(0.0, min(1.0, float(raw_score)))
        citations.append(
            {
                "id": str(r.get("id") or f"cit-{rank}"),
                "filePath": str(r.get("file_path") or ""),
                "fileName": str(r.get("file_name") or ""),
                "pageNumber": int(r.get("page_number") or 1),
                "chunkIndex": int(r.get("chunk_index") or 0),
                "score": round(score, 3),
                "snippet": str(r.get("text") or "")[:480],
            }
        )

    _LAST_CITATIONS = citations
    _emit_rag_event({"mode": "citations", "query": clean_q, "citations": citations})
    return citations


def _format_citations_for_agent(query: str, citations: List[Dict[str, Any]]) -> str:
    if not citations:
        return f"No matching excerpts found in your indexed local files for '{query}'."
    lines = [f"Found {len(citations)} relevant excerpt(s) for '{query}':"]
    for idx, c in enumerate(citations, 1):
        lines.append(
            f"[{idx}] {c['fileName']} (page {c['pageNumber']}, score {int(c['score'] * 100)}%): "
            f"{c['snippet'][:360]}"
        )
    return "\n".join(lines)


def _extractive_summary(file_name: str, chunks: List[Dict[str, Any]]) -> str:
    """Deterministic 100% offline structured summary fallback."""
    if not chunks:
        return f"No indexed content found for '{file_name}'."
    pages = sorted({int(c.get("page_number") or 1) for c in chunks})
    bullets: List[str] = []
    for c in chunks[:5]:
        first = re.split(r"(?<=[.!?])\s+", str(c.get("text") or "").strip())[0]
        if first:
            bullets.append(f"- (p. {c.get('page_number', 1)}) {first[:200]}")
    return (
        f"Summary of {file_name} ({len(chunks)} chunks across {len(pages)} page(s)):\n"
        + "\n".join(bullets)
    )


def summarize_local_document_sync(file_name: str) -> str:
    """Find matching indexed document and generate a structured summary (offline-ready)."""
    needle = (file_name or "").strip().lower()
    if not needle:
        return "Please provide a filename to summarize."

    manifest = _load_manifest()
    matched_path = ""
    matched_name = ""
    for fp, meta in manifest.items():
        name = str(meta.get("file_name") or Path(fp).name)
        if name.lower() == needle or needle in name.lower():
            matched_path = fp
            matched_name = name
            break
    if not matched_path:
        return f"Could not find '{file_name}' in your indexed local documents."

    db = _open_db()
    table = _get_or_open_table(db)
    if table is None:
        return "Local RAG database is empty. Index a folder first."
    rows = table.search().where(f"file_path = '{_escape_sql_str(matched_path)}'").limit(24).to_list()
    rows.sort(key=lambda r: (int(r.get("page_number") or 1), int(r.get("chunk_index") or 0)))
    if not rows:
        return f"No text chunks indexed for '{matched_name}'."

    context = "\n\n".join(
        f"[Page {r.get('page_number', 1)}] {str(r.get('text') or '')[:900]}" for r in rows[:12]
    )
    prompt = (
        f"Summarize the document '{matched_name}' into concise structured bullet points "
        "covering its key sections and takeaways. Cite page numbers where helpful.\n\n"
        f"{context[:10000]}"
    )

    # 1) Offline-first Ollama when requested or when no Google key is set
    offline_only = os.getenv("NOVA_RAG_OFFLINE", "0").strip().lower() in ("1", "true", "yes")
    ollama_host = os.getenv("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    ollama_model = os.getenv("NOVA_RAG_OLLAMA_MODEL", os.getenv("OLLAMA_MODEL", "llama3.2:3b")).strip()
    google_key = os.getenv("GOOGLE_API_KEY", "").strip()

    if offline_only or not google_key:
        try:
            req = urllib.request.Request(
                f"{ollama_host}/api/generate",
                data=json.dumps({"model": ollama_model, "prompt": prompt, "stream": False}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                out = str(data.get("response") or "").strip()
                if out:
                    return f"Summary of {matched_name}:\n{out}"
        except Exception as exc:
            logger.debug("Ollama offline summary unavailable: %s", exc)

    # 2) Online Gemini summarization when available
    if google_key and not offline_only:
        try:
            from google import genai

            client = genai.Client(api_key=google_key, http_options={"timeout": 25000})
            resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
            out = (resp.text or "").strip()
            if out:
                return f"Summary of {matched_name}:\n{out}"
        except Exception as exc:
            logger.debug("Gemini summary failed, using extractive fallback: %s", exc)

    # 3) Guaranteed offline extractive fallback
    return _extractive_summary(matched_name, rows)


# ---------------------------------------------------------------------------
# Background Watchdog Observer (debounced, non-blocking)
# ---------------------------------------------------------------------------
class RagFolderWatcher:
    """Watches configured folders and re-indexes changed files in a background thread."""

    def __init__(self, debounce_s: float = 1.5) -> None:
        self._debounce_s = debounce_s
        self._observer: Any = None
        self._timers: Dict[str, threading.Timer] = {}
        self._lock = threading.Lock()

    def _schedule(self, file_path: str, *, delete: bool = False) -> None:
        ext = Path(file_path).suffix.lower()
        if ext not in SUPPORTED_EXTENSIONS:
            return
        if any(part in SKIP_DIRS for part in Path(file_path).parts):
            return
        with self._lock:
            old = self._timers.pop(file_path, None)
            if old:
                old.cancel()
            fn = _remove_single_file_sync if delete else _index_single_file_sync
            t = threading.Timer(self._debounce_s, fn, args=(file_path,))
            t.daemon = True
            self._timers[file_path] = t
            t.start()

    def start(self, folders: Optional[List[str]] = None) -> bool:
        target_folders = [f for f in (folders if folders is not None else load_watched_folders()) if Path(f).is_dir()]
        if not target_folders:
            self.stop()
            return False
        try:
            from watchdog.events import FileSystemEventHandler  # type: ignore[import-not-found]
            from watchdog.observers import Observer  # type: ignore[import-not-found]
        except ImportError:
            logger.info("watchdog not installed; automatic folder re-indexing disabled.")
            return False

        watcher = self

        class _Handler(FileSystemEventHandler):
            def on_created(self, event):
                if not event.is_directory:
                    watcher._schedule(str(event.src_path))

            def on_modified(self, event):
                if not event.is_directory:
                    watcher._schedule(str(event.src_path))

            def on_deleted(self, event):
                if not event.is_directory:
                    watcher._schedule(str(event.src_path), delete=True)

            def on_moved(self, event):
                if not event.is_directory:
                    watcher._schedule(str(event.src_path), delete=True)
                    watcher._schedule(str(event.dest_path))

        self.stop()
        obs = Observer()
        handler = _Handler()
        for folder in target_folders:
            obs.schedule(handler, folder, recursive=True)
        obs.daemon = True
        obs.start()
        self._observer = obs
        return True

    def stop(self) -> None:
        with self._lock:
            for t in self._timers.values():
                t.cancel()
            self._timers.clear()
        if self._observer is not None:
            try:
                self._observer.stop()
                self._observer.join(timeout=2.0)
            except Exception:
                pass
            self._observer = None


rag_watcher = RagFolderWatcher()


def start_rag_watcher() -> bool:
    if os.getenv("NOVA_RAG_WATCH", "1").strip().lower() in ("0", "false", "no"):
        return False
    return rag_watcher.start()


def stop_rag_watcher() -> None:
    rag_watcher.stop()


# ---------------------------------------------------------------------------
# UI / Bridge Helpers for token_server.py
# ---------------------------------------------------------------------------
def get_rag_state() -> Dict[str, Any]:
    manifest = _load_manifest()
    return {
        "folders": load_watched_folders(),
        "indexedFiles": len(manifest),
        "progress": dict(_LAST_PROGRESS),
        "citations": list(_LAST_CITATIONS),
        "dbDir": str(get_rag_db_dir()),
        "embedModel": EMBED_MODEL,
    }


def add_watched_folder(folder_path: str) -> Dict[str, Any]:
    p = Path(folder_path).expanduser().resolve()
    if not p.is_dir():
        return {"ok": False, "error": f"Folder does not exist: {folder_path}"}
    folders = save_watched_folders([*load_watched_folders(), str(p)])
    start_rag_watcher()
    return {"ok": True, "folders": folders, "folder": str(p)}


def remove_watched_folder(folder_path: str) -> Dict[str, Any]:
    target = str(Path(folder_path).expanduser().resolve()).lower()
    folders = [f for f in load_watched_folders() if f.lower() != target]
    saved = save_watched_folders(folders)
    start_rag_watcher()
    return {"ok": True, "folders": saved}


def validate_open_path(file_path: str) -> Optional[Path]:
    """Ensure Open File only opens an actual file inside a watched or indexed path."""
    if not file_path:
        return None
    try:
        fp = Path(file_path).resolve()
    except OSError:
        return None
    if not fp.is_file():
        return None
    manifest = _load_manifest()
    if str(fp) in manifest:
        return fp
    for folder in load_watched_folders():
        try:
            fp.relative_to(Path(folder).resolve())
            return fp
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# LiveKit @function_tool Functions (strictly non-blocking via to_thread)
# ---------------------------------------------------------------------------
@function_tool()
async def index_folder(folder_path: str) -> str:
    """Recursively index supported documents and code files in a local folder for hybrid RAG search."""
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("rag")
    res = await asyncio.to_thread(index_folder_sync, folder_path)
    if not res.get("ok"):
        return str(res.get("error") or "Could not index folder.")
    await asyncio.to_thread(start_rag_watcher)
    return (
        f"Indexed {res['indexed']} new or updated file(s) "
        f"(skipped {res['skipped']} unchanged, {res['total']} total) in {Path(res['folder']).name}."
    )


@function_tool()
async def search_my_files(query: str, top_k: int = 5, file_filter: str = "") -> str:
    """Run hybrid semantic + BM25 search across locally indexed PDFs, docs, and source code."""
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("rag")
    citations = await asyncio.to_thread(search_my_files_sync, query, top_k, file_filter)
    return _format_citations_for_agent(query, citations)


@function_tool()
async def summarize_local_document(file_name: str) -> str:
    """Find a locally indexed document by name and return a structured summary of its key sections."""
    from Tools.thinking_filler import play_thinking_filler

    play_thinking_filler("rag")
    return await asyncio.to_thread(summarize_local_document_sync, file_name)
