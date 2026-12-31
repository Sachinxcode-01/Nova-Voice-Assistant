"""Zero-reconnect Dynamic Tool Pack selector & meta-dispatcher for Nova.

Gemini Live restarts the WebSocket session whenever `Agent.update_tools()` is
called (`_mark_restart_needed()`). To get a big latency/token reduction *without*
dropping the voice link mid-conversation, Nova supports compact tool mode:

- Default (`NOVA_COMPACT_TOOLS=0`): all registered tools are passed directly.
- Compact (`NOVA_COMPACT_TOOLS=1` or `NOVA_TOOL_PACKS=core,pdf,...`): only the
  selected packs (always including `core`) are sent to Gemini, plus two tiny
  meta-tools (`list_packed_tools`, `run_packed_tool`) that invoke any deferred
  specialist tool in-process with zero reconnect.
"""

from __future__ import annotations

import inspect
import json
import os
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from livekit.agents import function_tool

# Prefix/name rules mapping specialist tools to named packs.
# Anything not matched here stays in `core` so essential everyday tools are always live.
_PACK_RULES: Tuple[Tuple[str, Callable[[str], bool]], ...] = (
    ("vscode", lambda n: n.startswith("vscode_")),
    ("antigravity", lambda n: n.startswith("antigravity_")),
    (
        "github",
        lambda n: n.startswith("github_") or n == "generate_daily_standup",
    ),
    (
        "vision",
        lambda n: n
        in {
            "deep_object_analysis",
            "analyze_screen_code",
            "understand_screen_context",
            "pin_analysis_as_widget",
            "execute_screen_step",
        },
    ),
    (
        "productivity",
        lambda n: n
        in {
            "start_focus_session",
            "focus_session_status",
            "finish_focus_session",
            "log_expense",
            "expense_summary",
            "export_expenses_csv",
            "delete_expense",
            "track_habit",
            "habit_status",
            "pin_habits_widget",
            "save_snippet",
            "find_snippets",
            "copy_snippet",
            "delete_snippet",
            "save_bookmark",
            "list_bookmarks",
            "mark_bookmark_read",
            "delete_bookmark",
            "add_journal_entry",
            "journal_recap",
            "export_journal_markdown",
            "calculate_expression",
            "convert_unit",
            "convert_currency",
            "weekly_review",
            "run_env_doctor",
        },
    ),
    (
        "excel",
        lambda n: n
        in {
            "create_excel_file", "open_excel_file", "save_excel_changes", "save_as_excel",
            "enter_data", "enter_row", "enter_column", "enter_table", "go_to_cell",
            "move_cell", "switch_sheet", "select_range", "select_entire",
            "delete_cell_data", "clipboard_action", "undo_redo", "find_and_replace",
            "format_cells", "auto_fit_columns", "add_border", "insert_formula",
            "calculate_and_write_sum", "sort_data", "toggle_filter",
            "insert_row_or_column", "delete_row_or_column", "freeze_panes",
        },
    ),
    (
        "pdf",
        lambda n: (
            n.endswith("_pdf")
            or n.startswith("pdf_")
            or n in {"merge_pdfs", "solve_pdf_questions", "convert_image_format", "test_converters"}
        ),
    ),
    (
        "media",
        lambda n: n
        in {
            "video_to_audio", "convert_video", "convert_audio", "video_to_gif",
            "compress_video", "trim_media", "merge_media", "edit_video_audio",
            "extract_video_frames", "images_to_video", "transform_video",
            "add_subtitles", "get_media_info", "batch_convert_media",
            "download_youtube", "get_youtube_info",
            "open_vlc", "vlc_play", "vlc_pause", "vlc_next", "vlc_previous",
            "vlc_volume_up", "vlc_volume_down", "vlc_fullscreen", "vlc_stop",
            "open_spotify", "spotify_next", "spotify_previous", "spotify_play_song",
            "spotify_play_liked", "spotify_pause", "spotify_search_play_quick",
            "open_loggy3", "loggy3_start", "loggy3_stop", "loggy3_open_sessions",
            "loggy3_open_account", "sing_custom_song", "play_generated_song",
            "queue_song", "control_song_playback", "narrate_story_or_pdf",
            "translate_text_or_audio", "summarize_meeting", "toggle_soundscape",
        },
    ),
    (
        "messaging",
        lambda n: n.startswith("telegram_")
        or n.startswith("discord_")
        or n in {
            "open_telegram", "open_discord", "send_media_to_whatsapp",
            "start_telegram_bridge", "stop_telegram_bridge", "telegram_bridge_status",
        },
    ),
    (
        "shopping_maps",
        lambda n: n
        in {
            "search_products", "add_to_cart", "track_product_price",
            "shop_from_screen", "check_order_status",
            "search_places", "preview_place_3d", "get_route_briefing",
            "find_along_route", "send_route_via_whatsapp",
        },
    ),
    (
        "study",
        lambda n: n
        in {
            "track_topic", "mark_topic_complete", "add_topic_note",
            "add_flashcard", "get_due_flashcards", "review_flashcard",
            "get_student_progress_summary", "get_all_students",
            "generate_progress_report", "start_coach_session", "record_coach_score",
        },
    ),
    (
        "security",
        lambda n: n
        in {
            "recon_scope", "recon_scan", "recon_report", "scan_system_for_viruses",
            "list_startup_apps", "set_startup_app", "clean_temp_files",
            "system_health_check", "get_app_usage",
        },
    ),
    (
        "continuity",
        lambda n: n.endswith("_continuity_bridge")
        or n.endswith("_continuity_device")
        or n in {
            "continuity_bridge_status", "send_to_phone", "get_phone_inbox",
            "send_screenshot_to_phone", "open_wormhole", "close_wormhole",
            "list_wormholes", "forge_widget", "update_widget",
            "clone_screen_to_widget", "list_widgets", "close_widget",
            "peel_screen_region", "nova_browser_open", "nova_browser_click",
            "nova_browser_type", "nova_browser_read", "follow_me_handoff",
        },
    ),
)

_REGISTRY: Dict[str, Any] = {}
_PACK_INDEX: Dict[str, List[str]] = {}


def tool_name_of(tool: Any) -> str:
    """Resolve the registered tool name for a FunctionTool or plain callable."""
    info = getattr(tool, "info", None)
    if info is not None and getattr(info, "name", None):
        return str(info.name)
    name = getattr(tool, "name", None)
    if name:
        return str(name)
    fn = getattr(tool, "__wrapped__", tool)
    return str(getattr(fn, "__name__", tool))


def classify_tool(name: str) -> str:
    for pack, pred in _PACK_RULES:
        if pred(name):
            return pack
    return "core"


def build_pack_index(tools: Iterable[Any]) -> Dict[str, List[str]]:
    """Group tools by pack name and refresh the in-process dispatch registry."""
    _REGISTRY.clear()
    packs: Dict[str, List[str]] = {}
    for tool in tools:
        name = tool_name_of(tool)
        _REGISTRY[name] = tool
        pack = classify_tool(name)
        packs.setdefault(pack, []).append(name)
    _PACK_INDEX.clear()
    for k, v in packs.items():
        _PACK_INDEX[k] = sorted(v)
    return dict(_PACK_INDEX)


def parse_enabled_packs(raw: Optional[str] = None) -> Optional[set[str]]:
    """Return enabled pack names (always including 'core'), or None when all tools stay live."""
    spec = (raw if raw is not None else os.getenv("NOVA_TOOL_PACKS", "")).strip().lower()
    compact = os.getenv("NOVA_COMPACT_TOOLS", "0").strip().lower() in ("1", "true", "yes", "on")
    if not spec:
        return {"core"} if compact else None
    if spec == "all":
        return None
    chosen = {p.strip() for p in spec.split(",") if p.strip()}
    chosen.add("core")
    return chosen


def select_active_tools(
    all_tools: List[Any], *, raw_packs: Optional[str] = None
) -> Tuple[List[Any], Dict[str, Any]]:
    """Select active tools for Gemini Live and index deferred tools for zero-reconnect dispatch."""
    packs = build_pack_index(all_tools)
    enabled = parse_enabled_packs(raw_packs)
    if enabled is None:
        return list(all_tools), {
            "compact": False,
            "active": len(all_tools),
            "total": len(all_tools),
            "deferred": 0,
            "packs": {k: len(v) for k, v in sorted(packs.items())},
        }

    active = [t for t in all_tools if classify_tool(tool_name_of(t)) in enabled]
    # Add compact meta-dispatchers so Gemini can still invoke any deferred tool seamlessly.
    active.extend([list_packed_tools, run_packed_tool])
    deferred = len(all_tools) - (len(active) - 2)
    return active, {
        "compact": True,
        "enabled_packs": sorted(enabled),
        "active": len(active),
        "total": len(all_tools),
        "deferred": deferred,
        "packs": {k: len(v) for k, v in sorted(packs.items())},
    }


@function_tool()
async def list_packed_tools(pack: str = "") -> str:
    """List specialist tool packs (or tool names inside one pack) callable via run_packed_tool."""
    if not _PACK_INDEX:
        return "No tool packs indexed yet."
    p = (pack or "").strip().lower()
    if p:
        names = _PACK_INDEX.get(p)
        if not names:
            return f"Unknown pack '{pack}'. Available packs: {', '.join(sorted(_PACK_INDEX))}."
        return f"Pack '{p}' ({len(names)} tools): " + ", ".join(names)
    summary = [f"{k}: {len(v)}" for k, v in sorted(_PACK_INDEX.items())]
    return "Available tool packs — " + ", ".join(summary)


@function_tool()
async def run_packed_tool(tool_name: str, args_json: str = "{}") -> str:
    """Execute any specialist tool by exact name with JSON object arguments (zero reconnect)."""
    name = (tool_name or "").strip()
    if not name:
        return "❌ Provide a tool_name."
    if name in ("run_packed_tool", "list_packed_tools"):
        return "❌ Cannot call meta-dispatcher recursively."
    tool = _REGISTRY.get(name)
    if tool is None:
        return f"❌ Tool '{name}' not found. Call list_packed_tools to inspect available names."
    try:
        parsed = json.loads(args_json) if (args_json or "").strip() else {}
    except json.JSONDecodeError as exc:
        return f"❌ Invalid args_json: {exc}"
    if not isinstance(parsed, dict):
        return "❌ args_json must be a JSON object (e.g. '{\"file_path\": \"...\"}')."
    try:
        res = tool(**parsed)
        if inspect.isawaitable(res):
            res = await res
        return str(res)
    except Exception as exc:
        return f"❌ Error running '{name}': {exc}"
