"""Smart Dropzone — preview-first folder auto-organizer with an undo journal.

Sorts cluttered folders (Downloads, Desktop, …) into clean semantic
subfolders. Nothing moves blindly:

  * A dry-run plan is built first and confirmed via safety_gate.
  * Hidden files, .lnk shortcuts, desktop.ini and in-progress browser
    downloads (.crdownload / .part / .tmp) are never touched.
  * Only *top-level files* are moved — existing project folders, .git repos
    and any subdirectory are left completely alone.
  * Filename collisions are resolved humanely (name_1.ext, name_2.ext …),
    never by overwriting.
  * Every move is journaled in .nova_sort_history.json so the whole sort can
    be rolled back with undo_last_folder_sort.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import json
import logging
import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Optional

from livekit.agents import function_tool

from safety_gate import safety_gate

logger = logging.getLogger("nova.smart_dropzone")

MANIFEST_NAME = ".nova_sort_history.json"

# Friendly voice shortcuts -> Windows known-folder names.
FOLDER_ALIASES = {
    "downloads": "Downloads",
    "download": "Downloads",
    "desktop": "Desktop",
    "documents": "Documents",
    "docs": "Documents",
}

# Ordered: first matching category wins (so .ps1 lands in Installers, not Code).
_CATEGORIES: list[tuple[str, tuple[str, ...]]] = [
    ("Documents_PDF", (".pdf", ".epub", ".mobi", ".djvu")),
    (
        "Images_Media",
        (
            ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".tiff", ".tif",
            ".svg", ".ico", ".heic", ".raw", ".psd", ".ai",
        ),
    ),
    ("Installers_Executables", (".exe", ".msi", ".bat", ".cmd", ".ps1", ".apk", ".dmg", ".pkg")),
    ("Archives_ZIP", (".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso")),
    (
        "Code_Scripts",
        (
            ".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".scss",
            ".cpp", ".c", ".h", ".hpp", ".java", ".go", ".rs", ".kt", ".swift",
            ".rb", ".php", ".sql", ".sh", ".json", ".yaml", ".yml", ".toml",
            ".ini", ".cfg", ".xml", ".ipynb",
        ),
    ),
    ("Spreadsheets_Data", (".xlsx", ".xls", ".csv", ".ods", ".tsv", ".numbers", ".parquet")),
    (
        "Videos_Audio",
        (
            ".mp4", ".mov", ".mkv", ".avi", ".wmv", ".flv", ".webm",
            ".mp3", ".wav", ".flac", ".aac", ".ogg", ".wma", ".m4a", ".m4b",
        ),
    ),
    ("Others", ()),  # catch-all: everything else, still moved (safely)
]

_SKIP_NAMES = {"desktop.ini", "thumbs.db", ".ds_store"}
_SKIP_EXTS = {".lnk", ".url"}
# Browser still writing these — moving one corrupts the download.
_PARTIAL_EXTS = {".crdownload", ".part", ".tmp", ".download", ".partial"}


# ---------------------------------------------------------------------------
# Known-folder resolution (handles OneDrive-redirected Downloads/Desktop)
# ---------------------------------------------------------------------------

_KNOWN_FOLDER_GUIDS = {
    "Downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "Desktop": "B4BFCE3D-9C0B-4E73-B7D4-2C7A22BBFBB0",
    "Documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
}


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.wintypes.DWORD),
        ("Data2", ctypes.wintypes.WORD),
        ("Data3", ctypes.wintypes.WORD),
        ("Data4", ctypes.c_byte * 8),
    ]


def _guid_struct(guid_text: str) -> _GUID:
    """Parse '{374DE290-…}' GUID text into the native SHGetKnownFolderPath form."""
    hex_text = guid_text.strip("{}").replace("-", "")
    raw = uuid.UUID(hex_text).bytes_le
    return _GUID(
        int.from_bytes(raw[0:4], "little"),
        int.from_bytes(raw[4:6], "little"),
        int.from_bytes(raw[6:8], "little"),
        (ctypes.c_byte * 8).from_buffer_copy(raw[8:16]),
    )


def _known_folder_path(name: str) -> Optional[str]:
    """Ask Windows for the real known-folder path (works with OneDrive redirects)."""
    if os.name != "nt":
        return None
    guid_text = _KNOWN_FOLDER_GUIDS.get(name)
    if not guid_text:
        return None
    try:
        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        guid = _guid_struct(guid_text)
        path_ptr = ctypes.c_void_p()
        result = shell32.SHGetKnownFolderPath(
            ctypes.byref(guid), 0, None, ctypes.byref(path_ptr)
        )
        if result != 0 or not path_ptr.value:
            return None
        path = ctypes.wstring_at(path_ptr.value)
        ole32.CoTaskMemFree(path_ptr)
        return path
    except Exception as exc:
        logger.debug("known-folder lookup for %s failed: %s", name, exc)
        return None


def _resolve_folder(folder_path: str) -> Path:
    """Resolve 'downloads'/'desktop'/'documents' (or any absolute path) to a real folder."""
    key = (folder_path or "downloads").strip().strip('"').lower()
    if key in FOLDER_ALIASES:
        canonical = FOLDER_ALIASES[key]
        known = _known_folder_path(canonical)
        return Path(known) if known else Path.home() / canonical
    path = Path(folder_path).expanduser() if folder_path else Path.cwd()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path


# ---------------------------------------------------------------------------
# Scanning & planning
# ---------------------------------------------------------------------------

def _skip_reason(name: str) -> Optional[str]:
    """Why a top-level file must NOT be moved, or None when it's fair game."""
    if name.startswith(".") or name in _SKIP_NAMES:
        return "hidden/system"
    suffix = Path(name).suffix.lower()
    if suffix in _SKIP_EXTS:
        return "shortcut"
    if suffix in _PARTIAL_EXTS:
        return "download in progress"
    return None


def _categorize(name: str) -> str:
    suffix = Path(name).suffix.lower()
    for category, exts in _CATEGORIES:
        if suffix in exts:
            return category
    return "Others"


def _build_plan(root: Path) -> tuple[dict, list]:
    """Scan only top-level files. Returns ({category: [Path, …]}, skipped)."""
    plan: dict = {category: [] for category, _ in _CATEGORIES}
    skipped: list = []
    try:
        entries = sorted(os.scandir(root), key=lambda e: e.name.lower())
    except OSError as exc:
        logger.debug("scan of %s failed: %s", root, exc)
        return plan, skipped
    for entry in entries:
        try:
            # Directories are never touched: no recursion into project folders or .git.
            if not entry.is_file(follow_symlinks=False):
                continue
        except OSError:
            continue
        reason = _skip_reason(entry.name)
        if reason is not None:
            skipped.append((entry.name, reason))
            continue
        plan[_categorize(entry.name)].append(Path(entry.path))
    return plan, skipped


def _preview_message(root: Path, plan: dict, skipped: list) -> str:
    total = sum(len(files) for files in plan.values())
    parts = [f"{len(files)} {cat.replace('_', ' ').lower()} -> {cat}/" for cat, files in plan.items() if files]
    lines = [f"📂 Plan for {root} ({total} file(s)):"]
    lines.extend(f"  • {p}" for p in parts)
    if skipped:
        lines.append(f"  ⏭️ Skipping {len(skipped)} hidden/shortcut/incomplete file(s)")
    lines.append("Ask the user to confirm. After they say yes, call organize_folder again with confirmed=True.")
    return "\n".join(lines)


def _unique_destination(dst_dir: Path, name: str) -> Path:
    """Never overwrite: bump name to name_1.ext, name_2.ext … until free."""
    candidate = dst_dir / name
    if not candidate.exists():
        return candidate
    stem = Path(name).stem
    suffix = Path(name).suffix
    counter = 1
    while True:
        candidate = dst_dir / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return candidate
        counter += 1


def _write_manifest(path: Path, root: Path, moves: list) -> None:
    """Atomic journal write (temp file + os.replace) so undo never reads a torn file."""
    doc = {
        "folder": str(root),
        "timestamp": time.time(),
        "moves": moves,
    }
    tmp = path.with_suffix(".json.tmp")
    try:
        tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        logger.debug("could not write sort journal: %s", exc)


# ---------------------------------------------------------------------------
# Voice tools
# ---------------------------------------------------------------------------

@function_tool()
async def organize_folder(
    folder_path: str = "downloads", confirmed: bool = False
) -> str:
    """Preview and organize a cluttered folder into semantic subfolders (with undo).

    Two-step voice flow (never blocks silently before announcing the plan):
    1. Call with `confirmed=False` (default) to get the dry-run preview immediately.
    2. Read the summary to the user. Only after they explicitly say yes, call
       `organize_folder(folder_path=..., confirmed=True)` to move the files.

    Args:
        folder_path: 'downloads', 'desktop', 'documents' or any absolute path.
        confirmed: False to preview only (default); True to execute after user says yes.
    """
    root = _resolve_folder(folder_path)
    if not root.is_dir():
        return f"❌ Folder not found: {root}"

    plan, skipped = _build_plan(root)
    total = sum(len(files) for files in plan.values())
    if total == 0:
        return (
            f"✨ '{root.name}' is already clean — nothing to organize"
            + (f" ({len(skipped)} file(s) were skipped on purpose)." if skipped else ".")
        )

    # Step 1: non-blocking dry-run preview so Nova can read the plan aloud first.
    if not confirmed:
        return _preview_message(root, plan, skipped)

    # Respect safety_gate modes and Esc x 2 abort before moving anything.
    mode = safety_gate.get_mode()
    if mode in ("dry-run", "guide"):
        return (
            f"⚠️ Blocked by '{mode}' safety mode — nothing was moved in '{root.name}'. "
            "Switch to 'background' or 'drive' mode first."
        )
    if safety_gate.abort_event.is_set():
        return "⛔ Aborted by safety kill switch (Esc × 2) — nothing was moved."

    # Step 2: move (locked files are skipped, never overwritten; Esc x 2 stops mid-loop).
    moves: list = []
    problems: list = []
    aborted = False
    for category, files in plan.items():
        if not files:
            continue
        if safety_gate.abort_event.is_set():
            aborted = True
            break
        category_dir = root / category
        try:
            category_dir.mkdir(exist_ok=True)
        except OSError as exc:
            problems.append(f"❌ cannot create {category}/: {exc}")
            continue
        for src in files:
            if safety_gate.abort_event.is_set():
                aborted = True
                break
            dst = _unique_destination(category_dir, src.name)
            try:
                shutil.move(str(src), str(dst))
                moves.append({"from": str(src), "to": str(dst)})
            except PermissionError:
                # Typical case: browser/Office still holds the file open.
                problems.append(f"⏭️ locked: {src.name}")
            except OSError as exc:
                problems.append(f"❌ {src.name}: {exc}")
        if aborted:
            break

    if moves:
        _write_manifest(root / MANIFEST_NAME, root, moves)

    if not moves and problems:
        return (
            f"❌ Could not move any files in '{root.name}' ({len(problems)} error(s)):\n"
            + "\n".join(f"   {p}" for p in problems[:8])
        )

    status_icon = "⛔" if aborted else "✅"
    header = (
        f"{status_icon} Stopped early — organized {len(moves)} file(s) in '{root.name}'."
        if aborted
        else f"{status_icon} Organized {len(moves)} file(s) in '{root.name}'."
    )
    lines = [header]
    by_cat: dict = {}
    for move in moves:
        by_cat[Path(move["to"]).parent.name] = by_cat.get(Path(move["to"]).parent.name, 0) + 1
    if by_cat:
        lines.append("  " + ", ".join(f"{count} → {cat}" for cat, count in sorted(by_cat.items())))
    if problems:
        lines.append(f"⚠️ {len(problems)} file(s) could not be moved:")
        lines.extend(f"   {p}" for p in problems[:8])
    if moves:
        lines.append("Undo anytime with: undo_last_folder_sort")
    return "\n".join(lines)


@function_tool()
async def undo_last_folder_sort(folder_path: str = "downloads") -> str:
    """Restore every file moved by the last organize_folder run.

    Args:
        folder_path: Same folder that was organized ('downloads', 'desktop',
            'documents' or any absolute path).

    Returns:
        Summary of restored files; the journal is removed only when the
        rollback is complete so a partially-failed undo can be retried.
    """
    root = _resolve_folder(folder_path)
    manifest_path = root / MANIFEST_NAME
    if not manifest_path.is_file():
        return f"❌ No sort journal found in '{root}' — nothing to undo."

    try:
        doc = json.loads(manifest_path.read_text(encoding="utf-8"))
        moves = doc.get("moves", [])
    except (OSError, ValueError) as exc:
        return f"❌ Could not read the sort journal: {exc}"

    if not moves:
        try:
            manifest_path.unlink()
        except OSError:
            pass
        return "ℹ️ The journal is empty — nothing to undo."

    restored = 0
    renamed = 0
    failed: list = []
    for move in reversed(moves):
        src = Path(move["from"])
        dst = Path(move["to"])
        if not dst.exists():
            failed.append(f"missing: {dst.name}")
            continue
        target = _unique_destination(src.parent, src.name)
        if target != src:
            renamed += 1
        try:
            shutil.move(str(dst), str(target))
            restored += 1
        except OSError as exc:
            failed.append(f"{dst.name}: {exc}")

    if restored == len(moves) and not failed:
        try:
            manifest_path.unlink()
        except OSError:
            pass
        note = f" ({renamed} renamed because the original spot was taken)" if renamed else ""
        return f"✅ Restored {restored} file(s) to '{root.name}'{note}. Undo complete."
    return (
        f"⚠️ Restored {restored}/{len(moves)} file(s); {len(failed)} could not be moved back:\n"
        + "\n".join(f"   {f}" for f in failed[:8])
        + "\nThe journal was kept so you can retry the undo."
    )

if __name__ == "__main__":
    import asyncio

    print(asyncio.run(organize_folder("downloads")))
