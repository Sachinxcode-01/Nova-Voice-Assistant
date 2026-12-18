# ruff: noqa: E402 — env/vault and warning filters must run before importing prompts/Tools/google.genai
import asyncio
import importlib
import json
import logging
import os
import sys
import time
import warnings
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

if os.name == "nt":
    try:
        import ctypes
        ctypes.windll.kernel32.SetConsoleOutputCP(65001)
        ctypes.windll.kernel32.SetConsoleCP(65001)
    except Exception:
        pass
for _stream in (sys.stdout, sys.stderr):
    try:
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# =========================
# ENV + WARNING HYGIENE
# =========================
warnings.filterwarnings("ignore", category=FutureWarning, module=r"google\.api_core.*")

load_dotenv()
try:
    _vault_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nova_ui")
    if os.path.isdir(_vault_dir) and _vault_dir not in sys.path:
        sys.path.insert(0, _vault_dir)
    try:
        from nova_ui.security_vault import load_vault_secrets, refresh_windows_env
    except ImportError:
        _sv = importlib.import_module("security_vault")
        load_vault_secrets = _sv.load_vault_secrets
        refresh_windows_env = _sv.refresh_windows_env

    refresh_windows_env()
    for _vk, _vv in load_vault_secrets().items():
        if _vk and _vv and not os.environ.get(_vk):
            os.environ[_vk] = _vv
except Exception:
    pass

logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger("nova.agent")
logger.setLevel(logging.INFO)

# =========================
# LIVEKIT & GOOGLE IMPORTS
# =========================
from google.genai import types as genai_types
from livekit import agents
from livekit.agents import Agent, AgentSession
from livekit.agents.voice import room_io

try:
    from livekit.plugins import noise_cancellation
except Exception:
    noise_cancellation = None

try:
    from livekit.plugins.google.realtime import RealtimeModel
    network_available = True
except ImportError as _imp_err:
    print(f"Warning: Google RealtimeModel unavailable: {_imp_err}")
    RealtimeModel = None
    network_available = False

# =========================
# PROMPTS
# =========================
from prompts import (
    build_agent_instruction,
    build_session_instruction,
    get_memory_path,
)

# =========================
# TOOLS (ALL)
# =========================
from Tools.manage_windows import manage_window, list_windows
from Tools.search_web import search_web
from Tools.send_whatsapp_message import send_whatsapp_message
from Tools.send_email import send_email
from Tools.system_power_action import system_power_action
from Tools.type_user_message_auto import type_user_message_auto
from Tools.write_in_notepad import write_in_notepad
from Tools.desktop_control import desktop_control
from Tools.scroll_content import scroll_content
from Tools.code_handler import fix_code_error
from Tools.file_searching import find_and_open, list_folder
from Tools.press_key import press_key, use_smart_clipboard
from Tools.open_app import open_app
from Tools.scan_system_for_viruses import scan_system_for_viruses
from Tools.time_volume_bright import (
    control_screen_brightness,
    control_system_volume,
    get_current_volume,
    get_system_status,
    get_time_info,
    get_weather,
    get_system_info_deep,
)
from Tools.multi_task import execute_multi_task
from Tools.generate_ai_image import generate_ai_image
from Tools.code_generator import generate_and_type_code, run_file_in_vscode
from Tools.news_provider import get_top_news
from Tools.youtube_videos import play_media
from Tools.reminder import set_reminder, view_reminders, cancel_reminder
from Tools.schedule_task import schedule_task, view_scheduled_tasks, cancel_scheduled_task
from Tools.screen_short import screen_short
from Tools.pdf_reader import solve_pdf_questions
from Tools.send_media_whatsapp import send_media_to_whatsapp
from Tools.excel_data_entery import (
    create_excel_file,
    open_excel_file,
    save_excel_changes,
    save_as_excel,
    enter_data,
    enter_row,
    enter_column,
    enter_table,
    go_to_cell,
    move_cell,
    switch_sheet,
    select_range,
    select_entire,
    delete_cell_data,
    clipboard_action,
    undo_redo,
    find_and_replace,
    format_cells,
    auto_fit_columns,
    add_border,
    insert_formula,
    calculate_and_write_sum,
    sort_data,
    toggle_filter,
    insert_row_or_column,
    delete_row_or_column,
    freeze_panes,
)
from Tools.word_to_pdf import (
    word_to_pdf,
    image_to_pdf,
    excel_to_pdf,
    ppt_to_pdf,
    convert_image_format,
    test_converters,
)
from Tools.click_on_text import (
    click_on_screen_text,
    find_all_text_on_screen,
    verify_ocr_setup,
)
from Tools.create_folder import (
    create_here,
    create_batch,
    delete_item,
    move_item,
    search_files,
    open_common_folder,
    open_folder,
    open_path_in_explorer,
    rename_item,
)
from Tools.camera_analysis import camera_analysis
from Tools.screen_analyzer import (
    analyze_screen,
    read_screen_text,
    describe_screen,
    check_for_errors,
    list_available_models,
    switch_vision_model,
    set_capture_region,
    clear_capture_region,
)
from Tools.image_analysis import (
    analyze_local_image,
    extract_text_from_image,
    describe_image_for_accessibility,
    identify_objects_in_image,
)
from Tools.spotify import (
    open_spotify,
    spotify_next,
    spotify_previous,
    spotify_play_song,
    spotify_play_liked,
    spotify_pause,
    spotify_search_play_quick,
)
from Tools.bytune import (
    open_bytune,
    bytune_play,
    bytune_pause,
    bytune_next,
    bytune_previous,
    bytune_play_song,
    bytune_play_liked,
    bytune_search_play_quick,
)
from Tools.vlc import (
    open_vlc,
    vlc_play,
    vlc_pause,
    vlc_next,
    vlc_previous,
    vlc_volume_up,
    vlc_volume_down,
    vlc_fullscreen,
    vlc_stop,
)
from Tools.discord import (
    open_discord,
    discord_mute,
    discord_deafen,
    discord_push_to_talk,
    discord_toggle_screen_share,
)
from Tools.loggy3 import (
    open_loggy3,
    loggy3_start,
    loggy3_stop,
    loggy3_open_sessions,
    loggy3_open_account,
)
from Tools.telegram import (
    open_telegram,
    telegram_search,
    telegram_send_message,
    telegram_open_saved_messages,
    telegram_open_archived,
    telegram_navigate_next,
    telegram_navigate_prev,
    telegram_reply_message,
    telegram_edit_last_message,
    telegram_attach_file,
    telegram_mute_chat,
    telegram_new_chat,
)
from Tools.set_wallpaper import set_wallpaper
from Tools.user_choice import (
    add_user_instruction,
    set_user_preference,
    update_instruction_usage,
    save_user_instructions,
    save_user_preferences,
    load_user_instructions,
    load_user_preferences,
    generate_instructions_report,
    get_current_preferences,
    clear_all_preferences,
    deactivate_instruction,
)
from Tools.student_progeess import (
    generate_progress_report,
    add_topic_note,
    get_all_students,
    get_student_progress_summary,
    track_topic,
    mark_topic_complete,
)
from Tools.webScrping import web_scraper
from Tools.vs_code_contoller import (
    vscode_open_folder_new_window,
    vscode_open_file_quick,
    vscode_explain_current_code,
    vscode_get_current_file_path,
    vscode_replace_code,
    vscode_append_code,
    vscode_search_project,
    vscode_go_to_symbol,
    vscode_format_code,
    vscode_install_python_packages,
    vscode_create_venv,
    vscode_comment_lines,
    vscode_uncomment_lines,
    vscode_copy_lines,
    vscode_duplicate_lines,
    vscode_find_replace,
    vscode_git_commit_push,
    vscode_open_recent,
    vscode_go_to_line,
    vscode_save_file,
    vscode_save_all,
    vscode_close_tab,
    vscode_split_editor,
    vscode_toggle_sidebar,
    vscode_toggle_terminal,
    vscode_run_file,
    vscode_debug_file,
    vscode_open_extensions,
    vscode_install_extension,
    vscode_list_extensions,
    vscode_open_settings,
    vscode_open_keybindings,
    vscode_zen_mode,
    vscode_new_terminal,
    vscode_run_terminal_command,
    vscode_reveal_in_explorer,
    vscode_rename_symbol,
    vscode_insert_line,
    vscode_move_line,
    vscode_select_all_occurrences,
    vscode_fold_code,
    vscode_toggle_line_comment,
    vscode_toggle_block_comment,
    vscode_undo,
    vscode_redo,
    vscode_git_status,
    vscode_git_pull,
    vscode_git_log,
    vscode_new_file,
    vscode_open_file_by_path,
    vscode_read_lines,
    vscode_insert_code_at_line,
    vscode_file_stats,
    vscode_search_in_file,
    vscode_list_symbols,
    vscode_rename_variable,
    vscode_add_import,
    vscode_diff_files,
    vscode_run_python_file,
    vscode_create_file_with_content,
    vscode_zoom,
    vscode_toggle_word_wrap,
    vscode_run_tests,
    vscode_show_problems,
    vscode_show_output,
    vscode_add_cursor_above,
    vscode_add_cursor_below,
    vscode_git_new_branch,
    vscode_git_switch_branch,
    vscode_git_branches,
    vscode_insert_snippet,
    vscode_open_live_server,
    vscode_peek_definition,
    vscode_go_to_definition,
    vscode_trigger_intellisense,
    vscode_toggle_minimap,
    vscode_change_language,
)
from Tools.website_maker import create_website
from Tools.notification_monitor import get_active_notifications


def _get_log_path() -> str:
    if getattr(sys, "frozen", False):
        d = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "NovaVoiceAssistant" / "logs"
        d.mkdir(parents=True, exist_ok=True)
        return str(d / "chat_log.txt")
    return "chat_log.txt"


# =========================
# MAIN AGENT
# =========================
class UltimateAdvancedNova(Agent):
    def __init__(self):
        import tools

        tools.assistant_instance = self

        self._reminders: Dict[str, Dict[str, Any]] = {}
        self._reminder_task: Optional[asyncio.Task] = None
        self._reminder_counter = 0

        self._scheduled_tasks: Dict[str, Dict[str, Any]] = {}
        self._scheduler_task: Optional[asyncio.Task] = None
        self._schedule_counter = 0

        self._current_session: Optional[AgentSession] = None
        self._chat_log_path = _get_log_path()
        self._memory_path = get_memory_path()

        self._seen_notifications: set = set()
        self._notifications_primed = False
        self._notification_task: Optional[asyncio.Task] = None

        tool_list = [
            search_web,
            get_time_info,
            open_app,
            get_system_info_deep,
            get_weather,
            manage_window,
            list_windows,
            play_media,
            press_key,
            write_in_notepad,
            desktop_control,
            scroll_content,
            send_whatsapp_message,
            send_email,
            use_smart_clipboard,
            list_folder,
            open_folder,
            find_and_open,
            system_power_action,
            get_top_news,
            execute_multi_task,
            generate_ai_image,
            generate_and_type_code,
            run_file_in_vscode,
            screen_short,
            type_user_message_auto,
            scan_system_for_viruses,
            control_system_volume,
            get_current_volume,
            control_screen_brightness,
            get_system_status,
            fix_code_error,
            set_reminder,
            view_reminders,
            cancel_reminder,
            schedule_task,
            view_scheduled_tasks,
            cancel_scheduled_task,
            solve_pdf_questions,
            send_media_to_whatsapp,
            create_excel_file,
            open_excel_file,
            save_excel_changes,
            save_as_excel,
            enter_data,
            enter_row,
            enter_column,
            enter_table,
            go_to_cell,
            move_cell,
            switch_sheet,
            select_range,
            select_entire,
            delete_cell_data,
            clipboard_action,
            undo_redo,
            find_and_replace,
            format_cells,
            auto_fit_columns,
            add_border,
            insert_formula,
            calculate_and_write_sum,
            sort_data,
            toggle_filter,
            insert_row_or_column,
            delete_row_or_column,
            freeze_panes,
            word_to_pdf,
            image_to_pdf,
            excel_to_pdf,
            ppt_to_pdf,
            convert_image_format,
            test_converters,
            create_here,
            # Vision & screen intelligence
            analyze_screen,
            read_screen_text,
            describe_screen,
            check_for_errors,
            list_available_models,
            switch_vision_model,
            set_capture_region,
            clear_capture_region,
            camera_analysis,
            analyze_local_image,
            extract_text_from_image,
            describe_image_for_accessibility,
            identify_objects_in_image,
            # Media & Spotify
            open_spotify,
            spotify_next,
            spotify_previous,
            spotify_play_song,
            spotify_play_liked,
            spotify_pause,
            spotify_search_play_quick,
            # Media & ByTune
            open_bytune,
            bytune_play,
            bytune_pause,
            bytune_next,
            bytune_previous,
            bytune_play_song,
            bytune_play_liked,
            bytune_search_play_quick,
            # Media & VLC
            open_vlc,
            vlc_play,
            vlc_pause,
            vlc_next,
            vlc_previous,
            vlc_volume_up,
            vlc_volume_down,
            vlc_fullscreen,
            vlc_stop,
            # Communication & Discord
            open_discord,
            discord_mute,
            discord_deafen,
            discord_push_to_talk,
            discord_toggle_screen_share,
            # Loggy3 recording
            open_loggy3,
            loggy3_start,
            loggy3_stop,
            loggy3_open_sessions,
            loggy3_open_account,
            # Telegram messaging
            open_telegram,
            telegram_search,
            telegram_send_message,
            telegram_open_saved_messages,
            telegram_open_archived,
            telegram_navigate_next,
            telegram_navigate_prev,
            telegram_reply_message,
            telegram_edit_last_message,
            telegram_attach_file,
            telegram_mute_chat,
            telegram_new_chat,
            set_wallpaper,
            # Preferences & student progress
            set_user_preference,
            add_user_instruction,
            update_instruction_usage,
            save_user_instructions,
            save_user_preferences,
            load_user_instructions,
            load_user_preferences,
            generate_instructions_report,
            get_current_preferences,
            clear_all_preferences,
            deactivate_instruction,
            track_topic,
            mark_topic_complete,
            add_topic_note,
            get_student_progress_summary,
            get_all_students,
            generate_progress_report,
            # VS Code
            vscode_open_folder_new_window,
            vscode_open_file_quick,
            vscode_explain_current_code,
            vscode_get_current_file_path,
            vscode_replace_code,
            vscode_append_code,
            vscode_search_project,
            vscode_go_to_symbol,
            vscode_format_code,
            vscode_install_python_packages,
            vscode_create_venv,
            vscode_comment_lines,
            vscode_uncomment_lines,
            vscode_copy_lines,
            vscode_duplicate_lines,
            vscode_find_replace,
            vscode_git_commit_push,
            vscode_open_recent,
            vscode_go_to_line,
            vscode_save_file,
            vscode_save_all,
            vscode_close_tab,
            vscode_split_editor,
            vscode_toggle_sidebar,
            vscode_toggle_terminal,
            vscode_run_file,
            vscode_debug_file,
            vscode_open_extensions,
            vscode_install_extension,
            vscode_list_extensions,
            vscode_open_settings,
            vscode_open_keybindings,
            vscode_zen_mode,
            vscode_new_terminal,
            vscode_run_terminal_command,
            vscode_reveal_in_explorer,
            vscode_rename_symbol,
            vscode_insert_line,
            vscode_move_line,
            vscode_select_all_occurrences,
            vscode_fold_code,
            vscode_toggle_line_comment,
            vscode_toggle_block_comment,
            vscode_undo,
            vscode_redo,
            vscode_git_status,
            vscode_git_pull,
            vscode_git_log,
            vscode_new_file,
            vscode_open_file_by_path,
            vscode_read_lines,
            vscode_insert_code_at_line,
            vscode_file_stats,
            vscode_search_in_file,
            vscode_list_symbols,
            vscode_rename_variable,
            vscode_add_import,
            vscode_diff_files,
            vscode_run_python_file,
            vscode_create_file_with_content,
            vscode_zoom,
            vscode_toggle_word_wrap,
            vscode_run_tests,
            vscode_show_problems,
            vscode_show_output,
            vscode_add_cursor_above,
            vscode_add_cursor_below,
            vscode_git_new_branch,
            vscode_git_switch_branch,
            vscode_git_branches,
            vscode_insert_snippet,
            vscode_open_live_server,
            vscode_peek_definition,
            vscode_go_to_definition,
            vscode_trigger_intellisense,
            vscode_toggle_minimap,
            vscode_change_language,
            # Web & OCR click & file ops
            create_website,
            web_scraper,
            click_on_screen_text,
            find_all_text_on_screen,
            verify_ocr_setup,
            create_batch,
            delete_item,
            move_item,
            search_files,
            open_common_folder,
            open_path_in_explorer,
            rename_item,
        ]

        super().__init__(
            instructions=build_agent_instruction(),
            tools=tool_list,
            llm=self._init_llm(),
        )
        print(f"Nova initialized with {len(tool_list)} tools", flush=True)

    def _init_llm(self):
        if not network_available or RealtimeModel is None:
            return None
        api_key = os.getenv("GOOGLE_API_KEY", "").strip()
        if not api_key:
            print("Warning: GOOGLE_API_KEY is not set; voice LLM disabled until configured.", flush=True)
            return None

        model_name = os.getenv("NOVA_GEMINI_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025").strip()
        voice_name = os.getenv("NOVA_VOICE", "Charon").strip() or "Charon"

        try:
            pause_ms = int(os.getenv("NOVA_PAUSE_MS", "300").strip() or "300")
        except ValueError:
            pause_ms = 300
        # Fast endpointing: shorter pause for quicker human-like response
        silence_ms = max(150, min(800, pause_ms if os.getenv("NOVA_PAUSE_MS") else 300))
        proactive = os.getenv("NOVA_PROACTIVE", "0").strip().lower() in ("1", "true", "yes")

        return RealtimeModel(
            model=model_name,
            api_key=api_key,
            voice=voice_name,
            temperature=0.75,
            max_output_tokens=1024,
            # Affective dialog lets Gemini hear the user's tone and match emotion.
            enable_affective_dialog=True,
            proactivity=proactive,
            thinking_config=genai_types.ThinkingConfig(
                thinking_budget=0,
                include_thoughts=False,
            ),
            context_window_compression=genai_types.ContextWindowCompressionConfig(
                sliding_window=genai_types.SlidingWindow(),
            ),
            realtime_input_config=genai_types.RealtimeInputConfig(
                automatic_activity_detection=genai_types.AutomaticActivityDetection(
                    disabled=False,
                    start_of_speech_sensitivity=genai_types.StartSensitivity.START_SENSITIVITY_HIGH,
                    end_of_speech_sensitivity=genai_types.EndSensitivity.END_SENSITIVITY_HIGH,
                    prefix_padding_ms=80,
                    silence_duration_ms=silence_ms,
                )
            ),
        )

    # =========================
    # MEMORY PERSISTENCE
    # =========================

    def append_memory_turn(self, role: str, content: str) -> None:
        text = (content or "").strip()
        if not text or role not in ("user", "assistant"):
            return
        try:
            p = Path(self._memory_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            data: List[Dict[str, Any]] = []
            if p.exists():
                try:
                    loaded = json.loads(p.read_text(encoding="utf-8"))
                    if isinstance(loaded, list):
                        data = loaded
                except Exception:
                    data = []
            data.append(
                {
                    "role": role,
                    "content": text,
                    "timestamp": datetime.now().isoformat(),
                }
            )
            # Keep memory lean (last 200 turns)
            if len(data) > 200:
                data = data[-200:]
            p.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            logger.debug(f"Memory save skipped: {e}")

    # =========================
    # SESSION + NOTIFICATIONS
    # =========================

    def set_session(self, session: AgentSession):
        self._current_session = session

        if os.getenv("NOVA_NOTIFICATIONS", "1").strip().lower() not in ("0", "false", "no"):
            if self._notification_task is None or self._notification_task.done():
                self._notification_task = asyncio.create_task(self._monitor_notifications())

    async def _monitor_notifications(self):
        """Poll Windows notifications every 4s and announce only newly arrived ones."""
        while True:
            try:
                notifications = await asyncio.to_thread(get_active_notifications)
                if not self._notifications_primed:
                    for notif in notifications:
                        nid = f"{notif.get('app','')}|{notif.get('title','')}|{notif.get('body','')}"
                        self._seen_notifications.add(nid)
                    self._notifications_primed = True
                else:
                    for notif in notifications:
                        nid = f"{notif.get('app','')}|{notif.get('title','')}|{notif.get('body','')}"
                        if nid not in self._seen_notifications:
                            self._seen_notifications.add(nid)
                            await self._trigger_notification(notif)

                if len(self._seen_notifications) > 150:
                    self._seen_notifications = set(list(self._seen_notifications)[-75:])

                await asyncio.sleep(4)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Notification monitor paused: {e}")
                await asyncio.sleep(12)

    async def _trigger_notification(self, notif: dict):
        app = notif.get("app", "System")
        title = notif.get("title", "")
        body = notif.get("body", "")
        if not title and not body:
            return

        instruction = (
            f"A new {app} notification just arrived from '{title}': '{body}'. "
            f"Tell the user naturally in one brief spoken sentence in their language."
        )
        if self._current_session:
            try:
                await self._current_session.generate_reply(instructions=instruction)
            except Exception as e:
                logger.debug(f"Failed to announce notification: {e}")
        await self._log_conversation("System", f"Notification [{app}]: {title} — {body}")

    # =========================
    # REMINDER SYSTEM
    # =========================

    def add_reminder(
        self,
        reminder_text: str,
        reminder_time: datetime,
        reminder_type: str = "message",
    ) -> str:
        reminder_id = f"reminder_{self._reminder_counter}"
        self._reminder_counter += 1
        self._reminders[reminder_id] = {
            "text": reminder_text,
            "time": reminder_time,
            "type": reminder_type,
            "created": datetime.now(),
        }
        if self._reminder_task is None or self._reminder_task.done():
            self._reminder_task = asyncio.create_task(self._monitor_reminders())
        return reminder_id

    def get_reminders(self) -> Dict[str, Dict[str, Any]]:
        return self._reminders.copy()

    def cancel_reminder(self, reminder_id: str) -> bool:
        return self._reminders.pop(reminder_id, None) is not None

    async def _monitor_reminders(self):
        while True:
            try:
                now = datetime.now()
                due = [
                    (rid, r)
                    for rid, r in list(self._reminders.items())
                    if now >= r["time"]
                ]
                for reminder_id, reminder in due:
                    await self._trigger_reminder(reminder_id, reminder)
                    self._reminders.pop(reminder_id, None)
                if not self._reminders:
                    break
                await asyncio.sleep(2)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Reminder loop error: {e}")
                await asyncio.sleep(5)

    async def _trigger_reminder(self, reminder_id: str, reminder: Dict[str, Any]):
        text = reminder["text"]
        instruction = (
            f"The user's reminder is due right now: \"{text}\". "
            f"Speak up warmly and clearly to remind them in their preferred language."
        )
        if self._current_session:
            try:
                await self._current_session.generate_reply(instructions=instruction)
            except Exception as e:
                logger.debug(f"Failed to deliver reminder: {e}")
        await self._log_conversation("System", f"Reminder triggered [{reminder_id}]: {text}")

    # =========================
    # SCHEDULED TASKS SYSTEM
    # =========================

    def add_scheduled_task(
        self,
        task_description: str,
        schedule_time: datetime,
        tool_name: str,
        tool_parameters: str = "",
    ) -> str:
        task_id = f"task_{self._schedule_counter}"
        self._schedule_counter += 1
        self._scheduled_tasks[task_id] = {
            "task_description": task_description,
            "schedule_time": schedule_time,
            "tool_name": tool_name,
            "tool_parameters": tool_parameters,
            "created": datetime.now(),
        }
        if self._scheduler_task is None or self._scheduler_task.done():
            self._scheduler_task = asyncio.create_task(self._monitor_scheduled_tasks())
        return task_id

    def get_scheduled_tasks(self) -> Dict[str, Dict[str, Any]]:
        return self._scheduled_tasks.copy()

    def cancel_scheduled_task(self, task_id: str) -> bool:
        return self._scheduled_tasks.pop(task_id, None) is not None

    async def _monitor_scheduled_tasks(self):
        while True:
            try:
                now = datetime.now()
                due = [
                    (tid, t)
                    for tid, t in list(self._scheduled_tasks.items())
                    if now >= t["schedule_time"]
                ]
                for task_id, task in due:
                    self._scheduled_tasks.pop(task_id, None)
                    await self._run_scheduled_task(task_id, task)
                if not self._scheduled_tasks:
                    break
                await asyncio.sleep(2)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Scheduler loop error: {e}")
                await asyncio.sleep(5)

    async def _run_scheduled_task(self, task_id: str, task: Dict[str, Any]):
        desc = task.get("task_description", "")
        tool_name = task.get("tool_name", "")
        params = task.get("tool_parameters", "")
        instruction = (
            f"Scheduled task '{desc}' is due now (suggested tool: {tool_name}, params: {params}). "
            f"Execute it using the matching tool and briefly confirm to the user."
        )
        if self._current_session:
            try:
                await self._current_session.generate_reply(instructions=instruction)
            except Exception as e:
                logger.debug(f"Failed to run scheduled task {task_id}: {e}")
        await self._log_conversation("System", f"Scheduled task [{task_id}]: {desc}")

    async def _emit_bridge_event(self, payload: Dict[str, Any]) -> None:
        bridge = os.getenv("NOVA_BRIDGE_URL", "http://127.0.0.1:8787").rstrip("/")
        try:
            import aiohttp
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=1.0)) as s:
                await s.post(f"{bridge}/agent/event", json=payload)
        except Exception:
            pass

    async def _log_conversation(self, sender: str, message: str) -> None:
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        try:
            with open(self._chat_log_path, "a", encoding="utf-8") as f:
                f.write(f"[{timestamp}] {sender}: {message}\n")
        except IOError:
            pass


# =========================
# ENTRYPOINT
# =========================
async def entrypoint(ctx: agents.JobContext):
    print("Starting Nova...", flush=True)

    agent = UltimateAdvancedNova()
    if agent.llm is None:
        raise RuntimeError(
            "GOOGLE_API_KEY is missing or RealtimeModel failed to initialize. "
            "Set GOOGLE_API_KEY in Nova settings or .env."
        )

    allow_barge_in = os.getenv("NOVA_BARGE_IN", "1").strip().lower() not in ("0", "false", "no")
    try:
        pause_raw = int(os.getenv("NOVA_PAUSE_MS", "300").strip() or "300")
    except ValueError:
        pause_raw = 300
    endpoint_delay = max(0.2, min(0.8, pause_raw / 1000.0))

    session = AgentSession(
        turn_handling={
            # Quick back-and-forth like a real conversation, with a safe maximum wait.
            "endpointing": {
                "min_delay": endpoint_delay,
                "max_delay": max(0.8, endpoint_delay * 2.0),
            },
            "interruption": {
                "enabled": allow_barge_in,
                "min_duration": 0.15,
                "resume_false_interruption": True,
            },
            "preemptive_generation": {"enabled": True},
        },
        user_away_timeout=None,
    )

    stop_event = asyncio.Event()

    @session.on("close")
    def _on_session_close(_ev):
        stop_event.set()

    @ctx.room.on("disconnected")
    def _on_room_disconnected(*_args):
        stop_event.set()

    @session.on("agent_state_changed")
    def _on_state_changed(ev):
        try:
            st = str(getattr(ev, "new_state", "") or "").lower()
            if st in ("listening", "thinking", "speaking", "idle"):
                asyncio.create_task(agent._emit_bridge_event({"type": "agent_state", "state": st}))
        except Exception:
            pass

    @session.on("function_tools_executed")
    def _on_tools_executed(ev):
        try:
            calls = getattr(ev, "function_calls", None) or []
            outputs = getattr(ev, "function_call_outputs", None) or []
            for idx, call in enumerate(calls):
                name = str(getattr(call, "name", "tool"))
                args = str(getattr(call, "arguments", "{}"))
                out_obj = outputs[idx] if idx < len(outputs) else None
                res_txt = str(getattr(out_obj, "output", "") or "Done")[:400]
                print(f"🛠️ [TOOL] {name}({args[:120]}) -> {res_txt[:160]}", flush=True)
                asyncio.create_task(agent._emit_bridge_event({
                    "type": "tool_event",
                    "item": {
                        "id": f"tool-{int(time.time()*1000)}-{idx}",
                        "name": name,
                        "args": args,
                        "result": res_txt,
                        "ts": int(time.time() * 1000),
                        "channel": "voice",
                        "status": "done",
                    },
                }))
        except Exception:
            pass

    @session.on("conversation_item_added")
    def _on_item_added(ev):
        try:
            item = getattr(ev, "item", None)
            if not item:
                return
            role = getattr(item, "role", "")
            text = getattr(item, "text_content", None)
            if callable(text):
                text = text()
            if not text and hasattr(item, "content"):
                c = item.content
                if isinstance(c, list):
                    text = " ".join(str(x) for x in c if isinstance(x, str))
                elif isinstance(c, str):
                    text = c
            if role in ("user", "assistant") and text:
                clean_text = str(text).strip()
                who = "user" if role == "user" else "ultron"
                # Formatted chat turn is printed via bridge /agent/event -> _log_chat_turn
                agent.append_memory_turn(role, clean_text)
                asyncio.create_task(agent._emit_bridge_event({
                    "type": "transcript",
                    "item": {
                        "id": f"lk-{int(time.time()*1000)}",
                        "who": who,
                        "text": clean_text,
                        "ts": int(time.time() * 1000),
                    },
                }))
        except Exception:
            pass

    @ctx.room.on("data_received")
    def _on_room_data(packet):
        try:
            topic = getattr(packet, "topic", "")
            raw = bytes(getattr(packet, "data", b"") or b"").decode("utf-8", errors="replace")
            if topic == "lk.control" and raw:
                payload = json.loads(raw)
                if payload.get("type") == "interrupt":
                    print("[CONTROL] Interrupt signal received from UI", flush=True)
                    asyncio.create_task(session.interrupt())
        except Exception:
            pass

    room_options = room_io.RoomOptions(
        audio_input=True,
        text_input=True,
        audio_output=True,
        text_output=True,
        close_on_disconnect=True,
    )
    if noise_cancellation is not None:
        try:
            # BVC removes background noise so Nova hears the human voice clearly.
            room_options = room_io.RoomOptions(
                audio_input=room_io.AudioInputOptions(
                    noise_cancellation=noise_cancellation.BVC(),
                ),
                text_input=True,
                audio_output=True,
                text_output=True,
                close_on_disconnect=True,
            )
        except Exception as _nc_err:
            logger.debug(f"Noise cancellation unavailable: {_nc_err}")

    await session.start(
        room=ctx.room,
        agent=agent,
        room_options=room_options,
    )

    agent.set_session(session)
    await ctx.connect()
    await agent._emit_bridge_event(
        {
            "type": "agent_runtime",
            "livekitConnected": True,
            "aiConnected": agent.llm is not None,
            "voice": os.getenv("NOVA_VOICE", "Charon").strip() or "Charon",
            "model": os.getenv("NOVA_GEMINI_MODEL", "gemini-2.5-flash-native-audio-preview-12-2025").strip(),
            "room": getattr(ctx.room, "name", os.getenv("NOVA_ROOM", "nova-room")),
        }
    )
    await session.generate_reply(instructions=build_session_instruction())
    print("🎙️ Nova is LIVE & READY (listening in real time)", flush=True)

    try:
        await stop_event.wait()
    except asyncio.CancelledError:
        pass
    finally:
        print("Nova stopped", flush=True)
        for task in (agent._notification_task, agent._reminder_task, agent._scheduler_task):
            if task and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        try:
            await session.aclose()
        except Exception:
            pass


# =========================
# RUNNER
# =========================
if __name__ == "__main__":
    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name=os.getenv("NOVA_AGENT_NAME", "").strip(),
            load_threshold=float("inf"),
            num_idle_processes=1,
            port=0,
        )
    )
