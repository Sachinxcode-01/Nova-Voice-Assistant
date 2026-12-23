// Auto-verified registry of all 375 Python function tools registered in agent.py

export type ToolCategoryIconKey =
  | 'code'
  | 'git'
  | 'table'
  | 'eye'
  | 'monitor'
  | 'folder'
  | 'file'
  | 'music'
  | 'brain'
  | 'radio'
  | 'smartphone'
  | 'search'
  | 'map'
  | 'shield';

export interface AssistantToolCategory {
  id: string;
  label: string;
  shortLabel: string;
  icon: ToolCategoryIconKey;
  accent: string;
  command: string;
  toolCall: string;
  response: string;
  description: string;
}

export interface AssistantToolItem {
  id: number;
  name: string;
  module: string;
  categoryId: string;
  description: string;
  args: string[];
}

export const TOOL_SUITE_CATEGORIES: AssistantToolCategory[] = [
  {
    "id": "vscode-editor",
    "label": "VS Code Editor",
    "shortLabel": "Editor & Code",
    "icon": "code",
    "accent": "#3ee6ff",
    "command": "Open main.py at line 42, rename old_handler to dispatch_turn, and format the document.",
    "toolCall": "vscode_open_file_by_path -> vscode_go_to_line -> vscode_rename_variable -> vscode_format_code",
    "response": "Opened main.py, jumped to line 42, safely refactored symbol references, and formatted file.",
    "description": "Direct AST-aware editing, multi-cursor navigation, symbol search, diffing, and AI code generation inside VS Code."
  },
  {
    "id": "vscode-git-dev",
    "label": "Git, Terminal & Dev Mode",
    "shortLabel": "Git & DevOps",
    "icon": "git",
    "accent": "#2f9bff",
    "command": "Turn on developer mode, run pytest in the integrated terminal, and check git status.",
    "toolCall": "turn_on_developer_mode -> vscode_run_tests -> vscode_git_status",
    "response": "Launched coding workspace apps, ran tests (all passing), and verified clean git index.",
    "description": "One-command developer mode, integrated terminal, venvs, Git branching/pushing, extensions, and web scaffolding."
  },
  {
    "id": "excel-automation",
    "label": "Excel & Spreadsheets",
    "shortLabel": "Excel Suite",
    "icon": "table",
    "accent": "#3dffa8",
    "command": "Create Q4_Ledger.xlsx, populate the metrics table, auto-fit columns, and write the SUM formula.",
    "toolCall": "create_excel_file -> enter_table -> auto_fit_columns -> calculate_and_write_sum",
    "response": "Workbook created with formatted headers, calculated range total, and auto-fitted columns.",
    "description": "27 granular workbook operations covering cell entry, tables, formulas, sorting, filters, styling, and pane freezing."
  },
  {
    "id": "vision-ocr",
    "label": "Screen Vision & OCR",
    "shortLabel": "Vision & OCR",
    "icon": "eye",
    "accent": "#ffc247",
    "command": "Inspect the active window for TypeScript errors and click the Restart Server text.",
    "toolCall": "check_for_errors -> find_all_text_on_screen -> click_on_screen_text",
    "response": "Identified line 84 error via OpenRouter/Gemini Vision and clicked the target OCR coordinate.",
    "description": "DPI-aware mss screen capture, webcam analysis, Tesseract OCR clicking, and OpenRouter/Ollama vision fallback."
  },
  {
    "id": "windows-control",
    "label": "Windows UI & Pilot",
    "shortLabel": "Windows UI",
    "icon": "monitor",
    "accent": "#b388ff",
    "command": "Inspect the active window, drag the divider left, and run the pilot task safely.",
    "toolCall": "inspect_active_window -> drag_mouse -> run_pilot_task",
    "response": "Verified target coordinates via Win32 UIA, moved element with pointer ripple, and halted cleanly.",
    "description": "Low-level mouse/keyboard/UIA hooks, pointer ripple overlay, closed-loop verification, Pilot Mode, and power controls."
  },
  {
    "id": "files-explorer",
    "label": "Files & Explorer",
    "shortLabel": "Files & Paths",
    "icon": "folder",
    "accent": "#3ee6ff",
    "command": "Find the quarterly spec PDF across Documents and create a release-notes folder beside it.",
    "toolCall": "search_files -> open_path_in_explorer -> create_here",
    "response": "Located matching PDF, opened Explorer directory, and created release-notes folder.",
    "description": "Fast file system search, batch creation, safe deletion with confirmation gates, renaming, and Explorer navigation."
  },
  {
    "id": "documents-pdf",
    "label": "Complete PDF Suite (31+ Tools)",
    "shortLabel": "PDF Suite",
    "icon": "file",
    "accent": "#ff4d5e",
    "command": "Merge the quarterly reports, run OCR, redact account numbers, and summarize key takeaways.",
    "toolCall": "merge_pdfs -> ocr_pdf -> redact_pdf -> summarize_pdf",
    "response": "Combined PDFs, extracted searchable text, redacted sensitive fields, and saved summary.",
    "description": "iLovePDF-style local suite: merge, split, compress, Office conversion, sign, watermark, OCR, redact, forms, translate, and AI summary."
  },
  {
    "id": "media-creative",
    "label": "Media, Video & Singing Studio",
    "shortLabel": "Media & Audio",
    "icon": "music",
    "accent": "#3dffa8",
    "command": "Convert the demo recording to MP3, sing a custom chorus, and toggle a rain soundscape.",
    "toolCall": "video_to_audio -> sing_custom_song -> toggle_soundscape",
    "response": "Exported audio via ffmpeg, queued SingingEngine WAV with karaoke sync, and started focus rain.",
    "description": "FFmpeg video/audio suite, YouTube downloads, SingingEngine + live karaoke, Spotify/ByTune/VLC, translator, meeting recap & soundscapes."
  },
  {
    "id": "memory-learning",
    "label": "Memory, Presence & Companion",
    "shortLabel": "Memory & Mood",
    "icon": "brain",
    "accent": "#ffc247",
    "command": "Remember I drink coffee at 9 AM, run my morning routine, and check in on my interview.",
    "toolCall": "remember_fact -> run_routine -> check_in_status",
    "response": "Stored persistent fact in nova.db, triggered morning routine, and checked relational continuity.",
    "description": "Human emotion engine, routines, interview coach, situational friend roasting, persistent facts, preferences, and student progress."
  },
  {
    "id": "continuity-remote",
    "label": "Continuity & Remote Control",
    "shortLabel": "Phone & Remote",
    "icon": "smartphone",
    "accent": "#3ee6ff",
    "command": "Start the continuity bridge, send this screenshot to my phone, and check Telegram remote status.",
    "toolCall": "start_continuity_bridge -> send_screenshot_to_phone -> telegram_bridge_status",
    "response": "Started TLS/QR LAN companion PWA, pushed redacted screenshot, and confirmed owner-only bot.",
    "description": "Local LAN QR/TLS/SSE phone companion PWA, Telegram & WhatsApp remote PC control with OTP/approval gates, clipboard history & error watcher."
  },
  {
    "id": "local-rag",
    "label": "Local RAG Search",
    "shortLabel": "Local RAG",
    "icon": "search",
    "accent": "#b388ff",
    "command": "Index my notes folder, search across all PDFs for billing rules, and summarize offline.",
    "toolCall": "index_folder -> search_my_files -> summarize_local_document",
    "response": "Indexed with FastEmbed ONNX + LanceDB hybrid vector/BM25 search and returned grounded citations.",
    "description": "Chat with your PC using PyMuPDF, FastEmbed ONNX, LanceDB vector + BM25 hybrid search, watchdog auto-indexing, and Ollama offline summaries."
  },
  {
    "id": "maps-shopping",
    "label": "Maps & Shopping Co-Pilot",
    "shortLabel": "Maps & Shop",
    "icon": "map",
    "accent": "#ff4d5e",
    "command": "Preview a 3D flyover to the cafe along my route and compare headphone prices on Flipkart and Amazon.",
    "toolCall": "get_route_briefing -> preview_place_3d -> search_products",
    "response": "Loaded traffic-aware route briefing, triggered 3D map preview, and opened ShoppingDrawer results.",
    "description": "Google Maps Places/Routes v2, photorealistic 3D previews, WhatsApp handoff, plus Flipkart/Amazon.in/AJIO search with strict checkout blocks."
  },
  {
    "id": "security-maint",
    "label": "Security, Voice ID & PC Care",
    "shortLabel": "Security & PC",
    "icon": "shield",
    "accent": "#3dffa8",
    "command": "Check Voice ID enrollment, run a system health check, and clean temporary files.",
    "toolCall": "voice_id_status -> system_health_check -> clean_temp_files",
    "response": "Confirmed ResNet34 speaker verification, inspected startup/RAM health, and cleaned temp cache.",
    "description": "WeSpeaker ResNet34 Voice ID, strictly scoped security recon, Playwright browser automation, startup manager, and PC maintenance."
  },
  {
    "id": "comms-telemetry",
    "label": "Comms, Tasks & Telemetry",
    "shortLabel": "Comms & System",
    "icon": "radio",
    "accent": "#2f9bff",
    "command": "Read my morning brief, view reminder history, and draft a reply via Gmail.",
    "toolCall": "get_morning_brief -> view_reminder_history -> draft_email",
    "response": "Compiled calendar/weather brief, listed past reminders, and saved a draft-confirm email.",
    "description": "WhatsApp, Telegram, Discord, Gmail IMAP/SMTP drafts, calendar brief, reminder history, RSS news, Defender scan, volume & brightness."
  }
];

export const ALL_375_TOOLS: AssistantToolItem[] = [
  {
    "id": 1,
    "name": "search_web",
    "module": "Tools/search_web.py",
    "categoryId": "comms-telemetry",
    "description": "Opens Microsoft Edge and searches the user's query directly in the browser.",
    "args": [
      "query"
    ]
  },
  {
    "id": 2,
    "name": "get_time_info",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Returns system current time in HH:MM AM/PM format.",
    "args": [
      "context"
    ]
  },
  {
    "id": 3,
    "name": "open_app",
    "module": "Tools/open_app.py",
    "categoryId": "windows-control",
    "description": "Launches applications via Start Menu search.",
    "args": [
      "app_name"
    ]
  },
  {
    "id": 4,
    "name": "turn_on_developer_mode",
    "module": "Tools/developer_mode.py",
    "categoryId": "vscode-git-dev",
    "description": "Turn on Developer Mode by directly opening Antigravity, ByTune, Google Chrome, VS Code, WhatsApp, ChatGPT, and Claude AI.",
    "args": []
  },
  {
    "id": 5,
    "name": "get_system_info_deep",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Provides deep hardware and OS diagnostics including CPU, RAM, disk, GPU, and battery.",
    "args": []
  },
  {
    "id": 6,
    "name": "get_weather",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Fetches current weather conditions for a specified city in Hindi/English.",
    "args": [
      "city"
    ]
  },
  {
    "id": 7,
    "name": "manage_window",
    "module": "Tools/manage_windows.py",
    "categoryId": "windows-control",
    "description": "Advanced window management using direct Windows API.",
    "args": [
      "action",
      "window_title"
    ]
  },
  {
    "id": 8,
    "name": "list_windows",
    "module": "Tools/manage_windows.py",
    "categoryId": "windows-control",
    "description": "List all currently open windows with their titles.",
    "args": [
      "search_term",
      "limit"
    ]
  },
  {
    "id": 9,
    "name": "play_media",
    "module": "Tools/youtube_videos.py",
    "categoryId": "media-creative",
    "description": "Plays media content from YouTube.",
    "args": [
      "media_name",
      "media_type"
    ]
  },
  {
    "id": 10,
    "name": "download_youtube",
    "module": "Tools/youtube_videos.py",
    "categoryId": "media-creative",
    "description": "Download a YouTube video/audio (or search query) to Downloads/YouTube.",
    "args": [
      "url_or_query",
      "quality",
      "output_format",
      "playlist",
      "subtitles"
    ]
  },
  {
    "id": 11,
    "name": "get_youtube_info",
    "module": "Tools/youtube_videos.py",
    "categoryId": "media-creative",
    "description": "Fetch YouTube video title, channel, duration, views, and available resolutions without downloading.",
    "args": [
      "url_or_query"
    ]
  },
  {
    "id": 12,
    "name": "press_key",
    "module": "Tools/press_key.py",
    "categoryId": "windows-control",
    "description": "Advanced keyboard controller.",
    "args": [
      "command"
    ]
  },
  {
    "id": 13,
    "name": "write_in_notepad",
    "module": "Tools/write_in_notepad.py",
    "categoryId": "windows-control",
    "description": "Creates formatted documents in Notepad.",
    "args": [
      "title",
      "content",
      "document_type"
    ]
  },
  {
    "id": 14,
    "name": "desktop_control",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Advanced desktop control - Show Desktop Only.",
    "args": [
      "action"
    ]
  },
  {
    "id": 15,
    "name": "press_element",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Press a numbered control (#N) of the active foreground window found by the Windows UI Automation scanner. In background mode it uses accessibility (Invoke/Select) without moving the mouse.",
    "args": [
      "index"
    ]
  },
  {
    "id": 16,
    "name": "type_element",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Focus a numbered control (#N) of the active foreground window and type text. In background mode it sets the edit value through Windows UI Automation without moving the mouse.",
    "args": [
      "index",
      "text"
    ]
  },
  {
    "id": 17,
    "name": "click_at",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Click at exact coordinates (physical screen pixels or 0-1000 normalized grid).",
    "args": [
      "x",
      "y",
      "button",
      "double_click",
      "count"
    ]
  },
  {
    "id": 18,
    "name": "move_cursor",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Move the mouse cursor to (x, y) in screen pixels or 0-1000 normalized grid.",
    "args": [
      "x",
      "y",
      "smooth",
      "coordinate_space"
    ]
  },
  {
    "id": 19,
    "name": "drag_mouse",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Drag from (x1, y1) to (x2, y2). Releases safely back to start if aborted.",
    "args": [
      "x1",
      "y1",
      "x2",
      "y2",
      "button"
    ]
  },
  {
    "id": 20,
    "name": "type_text",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Type full Unicode text into the focused control using paced Win32 SendInput",
    "args": [
      "text",
      "clear_first",
      "press_enter"
    ]
  },
  {
    "id": 21,
    "name": "inspect_active_window",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Scan the active window's UI Automation tree and return numbered controls",
    "args": [
      "max_elements"
    ]
  },
  {
    "id": 22,
    "name": "get_cursor_and_displays",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Return current DPI-aware cursor position, foreground window, and monitor rects.",
    "args": []
  },
  {
    "id": 23,
    "name": "scroll_content",
    "module": "Tools/scroll_content.py",
    "categoryId": "windows-control",
    "description": "Advanced scrolling functionality with optimized performance.",
    "args": [
      "direction",
      "amount"
    ]
  },
  {
    "id": 24,
    "name": "send_whatsapp_message",
    "module": "Tools/send_whatsapp_message.py",
    "categoryId": "comms-telemetry",
    "description": "Advanced WhatsApp message sender with multiple optimization modes.",
    "args": [
      "contact",
      "message",
      "mode"
    ]
  },
  {
    "id": 25,
    "name": "send_email",
    "module": "Tools/send_email.py",
    "categoryId": "comms-telemetry",
    "description": "Sends emails via authenticated Gmail SMTP using GMAIL_ID and APP_PASS from system env.",
    "args": [
      "to_email",
      "subject",
      "message",
      "cc_email"
    ]
  },
  {
    "id": 26,
    "name": "use_smart_clipboard",
    "module": "Tools/press_key.py",
    "categoryId": "windows-control",
    "description": "Manages the Windows clipboard history.",
    "args": [
      "prompt",
      "action",
      "item_index"
    ]
  },
  {
    "id": 27,
    "name": "list_folder",
    "module": "Tools/file_searching.py",
    "categoryId": "files-explorer",
    "description": "Lists files and subfolders inside any Windows directory with optional hidden item visibility.",
    "args": [
      "folder",
      "show_hidden"
    ]
  },
  {
    "id": 28,
    "name": "open_folder",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Open any folder in Windows File Explorer. Works 100% \u2014 never opens Notepad.",
    "args": [
      "path"
    ]
  },
  {
    "id": 29,
    "name": "find_and_open",
    "module": "Tools/file_searching.py",
    "categoryId": "files-explorer",
    "description": "Searches the Windows file system for a matching file or folder and opens it.",
    "args": [
      "name",
      "search_in",
      "find_type",
      "file_type"
    ]
  },
  {
    "id": 30,
    "name": "system_power_action",
    "module": "Tools/system_power_action.py",
    "categoryId": "windows-control",
    "description": "Advanced system power management across Windows/Linux/MacOS.",
    "args": [
      "action"
    ]
  },
  {
    "id": 31,
    "name": "get_top_news",
    "module": "Tools/news_provider.py",
    "categoryId": "comms-telemetry",
    "description": "Gets latest news from RSS feeds for different countries.",
    "args": [
      "country"
    ]
  },
  {
    "id": 32,
    "name": "execute_multi_task",
    "module": "Tools/multi_task.py",
    "categoryId": "windows-control",
    "description": "Executes multiple tools sequentially as per user request.",
    "args": [
      "tasks"
    ]
  },
  {
    "id": 33,
    "name": "generate_ai_image",
    "module": "Tools/generate_ai_image.py",
    "categoryId": "media-creative",
    "description": "Generates AI images rapidly from a text prompt using Pollinations.ai.",
    "args": [
      "prompt",
      "output_path",
      "quality",
      "width"
    ]
  },
  {
    "id": 34,
    "name": "generate_and_type_code",
    "module": "Tools/code_generator.py",
    "categoryId": "vscode-editor",
    "description": "Generates structured source code via Groq AI and writes or types it into your workspace.",
    "args": [
      "prompt",
      "filename",
      "language"
    ]
  },
  {
    "id": 35,
    "name": "run_file_in_vscode",
    "module": "Tools/code_generator.py",
    "categoryId": "vscode-git-dev",
    "description": "Runs the specified file in VS Code's integrated terminal.",
    "args": [
      "file_path"
    ]
  },
  {
    "id": 36,
    "name": "screen_short",
    "module": "Tools/screen_short.py",
    "categoryId": "vision-ocr",
    "description": "Takes a screenshot of the entire screen and saves it in the OneDrive Pictures/nova_screenshots folder.",
    "args": []
  },
  {
    "id": 37,
    "name": "type_user_message_auto",
    "module": "Tools/type_user_message_auto.py",
    "categoryId": "windows-control",
    "description": "Types content into active window after translating to English.",
    "args": [
      "message"
    ]
  },
  {
    "id": 38,
    "name": "scan_system_for_viruses",
    "module": "Tools/scan_system_for_viruses.py",
    "categoryId": "comms-telemetry",
    "description": "Performs quick virus scan using Windows Defender.",
    "args": []
  },
  {
    "id": 39,
    "name": "control_system_volume",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Adjusts system volume quickly via Windows audio endpoint (pycaw) with SendKeys fallback.",
    "args": [
      "prompt",
      "volume_level"
    ]
  },
  {
    "id": 40,
    "name": "get_current_volume",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Get current system volume level.",
    "args": []
  },
  {
    "id": 41,
    "name": "control_screen_brightness",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Advanced screen brightness control with gradual adjustment option.",
    "args": [
      "brightness_level",
      "prompt",
      "gradual_change"
    ]
  },
  {
    "id": 42,
    "name": "get_system_status",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Get current system status including time, brightness and volume.",
    "args": []
  },
  {
    "id": 43,
    "name": "fix_code_error",
    "module": "Tools/code_handler.py",
    "categoryId": "vscode-editor",
    "description": "Diagnoses and repairs syntax or runtime code errors using Nova AI Code Fixer Pro.",
    "args": []
  },
  {
    "id": 44,
    "name": "set_reminder",
    "module": "Tools/reminder.py",
    "categoryId": "comms-telemetry",
    "description": "Set a reminder for later.",
    "args": [
      "reminder_text",
      "time_duration",
      "reminder_type"
    ]
  },
  {
    "id": 45,
    "name": "view_reminders",
    "module": "Tools/reminder.py",
    "categoryId": "comms-telemetry",
    "description": "View all active reminders and their remaining time.",
    "args": []
  },
  {
    "id": 46,
    "name": "view_reminder_history",
    "module": "Tools/reminder.py",
    "categoryId": "comms-telemetry",
    "description": "Recall past, completed/triggered, cancelled, and scheduled reminder history from memory.",
    "args": [
      "limit",
      "status"
    ]
  },
  {
    "id": 47,
    "name": "cancel_reminder",
    "module": "Tools/reminder.py",
    "categoryId": "comms-telemetry",
    "description": "Cancel a specific reminder by its ID.",
    "args": [
      "reminder_id"
    ]
  },
  {
    "id": 48,
    "name": "schedule_task",
    "module": "Tools/schedule_task.py",
    "categoryId": "comms-telemetry",
    "description": "Schedule a task to be executed automatically at specific time.",
    "args": [
      "task_description",
      "schedule_time",
      "tool_name",
      "tool_parameters"
    ]
  },
  {
    "id": 49,
    "name": "view_scheduled_tasks",
    "module": "Tools/schedule_task.py",
    "categoryId": "comms-telemetry",
    "description": "View all scheduled tasks.",
    "args": []
  },
  {
    "id": 50,
    "name": "cancel_scheduled_task",
    "module": "Tools/schedule_task.py",
    "categoryId": "comms-telemetry",
    "description": "Cancel a specific scheduled task by ID.",
    "args": [
      "task_id"
    ]
  },
  {
    "id": 51,
    "name": "solve_pdf_questions",
    "module": "Tools/pdf_reader.py",
    "categoryId": "documents-pdf",
    "description": "Advanced PDF Question Solver with premium dark UI.",
    "args": [
      "user_query"
    ]
  },
  {
    "id": 52,
    "name": "send_media_to_whatsapp",
    "module": "Tools/send_media_whatsapp.py",
    "categoryId": "comms-telemetry",
    "description": "Sends selected media file to a WhatsApp contact with complete automation.",
    "args": [
      "contact_name"
    ]
  },
  {
    "id": 53,
    "name": "create_excel_file",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Creates a new Excel file, optionally with a custom sheet name and column headers.",
    "args": [
      "file_name",
      "sheet_name",
      "headers"
    ]
  },
  {
    "id": 54,
    "name": "open_excel_file",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Opens an existing Excel file.",
    "args": [
      "file_path"
    ]
  },
  {
    "id": 55,
    "name": "save_excel_changes",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Saves the active Excel file (Ctrl+S).",
    "args": []
  },
  {
    "id": 56,
    "name": "save_as_excel",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Save active Excel file with a new name (Save As).",
    "args": [
      "new_file_name"
    ]
  },
  {
    "id": 57,
    "name": "enter_data",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Types a single value into the current/active cell.",
    "args": [
      "data",
      "move_after"
    ]
  },
  {
    "id": 58,
    "name": "enter_row",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Enters multiple values across columns in the current Excel row left to right.",
    "args": [
      "values",
      "start_column"
    ]
  },
  {
    "id": 59,
    "name": "enter_column",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Enters multiple values down the current Excel column top to bottom.",
    "args": [
      "values",
      "start_cell"
    ]
  },
  {
    "id": 60,
    "name": "enter_table",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Populates a multi-row and multi-column table into Excel with optional headers.",
    "args": [
      "table_data",
      "start_cell",
      "include_headers"
    ]
  },
  {
    "id": 61,
    "name": "go_to_cell",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Moves cursor to a specific cell.",
    "args": [
      "cell_address"
    ]
  },
  {
    "id": 62,
    "name": "move_cell",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Moves the active cell cursor in a direction.",
    "args": [
      "direction",
      "steps"
    ]
  },
  {
    "id": 63,
    "name": "switch_sheet",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Switch to a different worksheet.",
    "args": [
      "sheet_name",
      "direction"
    ]
  },
  {
    "id": 64,
    "name": "select_range",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Selects a cell range.",
    "args": [
      "cell_range"
    ]
  },
  {
    "id": 65,
    "name": "select_entire",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Selects the entire row, column, or all cells.",
    "args": [
      "select_type"
    ]
  },
  {
    "id": 66,
    "name": "delete_cell_data",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Deletes data from cell(s).",
    "args": [
      "mode",
      "cell_or_range"
    ]
  },
  {
    "id": 67,
    "name": "clipboard_action",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Perform cut / copy / paste / paste_values on the selected cell(s).",
    "args": [
      "action"
    ]
  },
  {
    "id": 68,
    "name": "undo_redo",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Undo or redo recent actions.",
    "args": [
      "action",
      "steps"
    ]
  },
  {
    "id": 69,
    "name": "find_and_replace",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Find text in the spreadsheet and optionally replace it.",
    "args": [
      "find_text",
      "replace_text"
    ]
  },
  {
    "id": 70,
    "name": "format_cells",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Apply formatting to currently selected cell(s).",
    "args": [
      "bold",
      "italic",
      "underline",
      "font_size"
    ]
  },
  {
    "id": 71,
    "name": "auto_fit_columns",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Auto-fits all column widths to content (selects all then adjusts).",
    "args": []
  },
  {
    "id": 72,
    "name": "add_border",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Adds borders to selected cells.",
    "args": [
      "border_type"
    ]
  },
  {
    "id": 73,
    "name": "insert_formula",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Inserts a common Excel formula into a cell.",
    "args": [
      "formula_type",
      "data_range",
      "target_cell"
    ]
  },
  {
    "id": 74,
    "name": "calculate_and_write_sum",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Calculates the sum of a range using Python and writes the result.",
    "args": [
      "selected_range",
      "target_cell"
    ]
  },
  {
    "id": 75,
    "name": "sort_data",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Sorts the data in the active column or selected range.",
    "args": [
      "direction",
      "has_header"
    ]
  },
  {
    "id": 76,
    "name": "toggle_filter",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Toggles AutoFilter on/off for the active dataset (Ctrl+Shift+L).",
    "args": []
  },
  {
    "id": 77,
    "name": "insert_row_or_column",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Inserts row(s) or column(s) above/left of the current position.",
    "args": [
      "insert_type",
      "count"
    ]
  },
  {
    "id": 78,
    "name": "delete_row_or_column",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Deletes the current row or column.",
    "args": [
      "delete_type"
    ]
  },
  {
    "id": 79,
    "name": "freeze_panes",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Freeze rows/columns so they stay visible when scrolling.",
    "args": [
      "mode"
    ]
  },
  {
    "id": 80,
    "name": "word_to_pdf",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Word to PDF converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 81,
    "name": "image_to_pdf",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Image to PDF converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 82,
    "name": "excel_to_pdf",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Excel to PDF converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 83,
    "name": "ppt_to_pdf",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "PowerPoint to PDF converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 84,
    "name": "convert_image_format",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Image format converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 85,
    "name": "test_converters",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Test all converters.",
    "args": []
  },
  {
    "id": 86,
    "name": "merge_pdfs",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Merge multiple PDF files in the exact order given into one PDF.",
    "args": [
      "input_paths",
      "output_path"
    ]
  },
  {
    "id": 87,
    "name": "split_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Split a PDF by page ranges ('1-3,5'), 'every_page', or 'every_n' pages.",
    "args": [
      "input_path",
      "pages",
      "mode",
      "every_n",
      "output_dir"
    ]
  },
  {
    "id": 88,
    "name": "compress_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Compress a PDF file size (level: 'low', 'medium', 'high', or 'extreme').",
    "args": [
      "input_path",
      "level",
      "output_path"
    ]
  },
  {
    "id": 89,
    "name": "pdf_to_word",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Convert a PDF file into an editable Word (.docx) document.",
    "args": [
      "input_path",
      "output_path",
      "pages"
    ]
  },
  {
    "id": 90,
    "name": "pdf_to_powerpoint",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Convert a PDF into an editable PowerPoint (.pptx) slideshow.",
    "args": [
      "input_path",
      "output_path",
      "as_images",
      "pages"
    ]
  },
  {
    "id": 91,
    "name": "pdf_to_excel",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Extract tables and data from a PDF into an Excel (.xlsx) spreadsheet.",
    "args": [
      "input_path",
      "output_path",
      "pages"
    ]
  },
  {
    "id": 92,
    "name": "office_to_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Convert Word (.doc/.docx), Excel (.xls/.xlsx), or PowerPoint (.ppt/.pptx) file directly to PDF.",
    "args": [
      "input_path",
      "output_path"
    ]
  },
  {
    "id": 93,
    "name": "edit_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Edit a PDF: add text, images, rectangles, circles, lines, highlights, or freehand ink strokes.",
    "args": [
      "input_path",
      "operations_json",
      "output_path"
    ]
  },
  {
    "id": 94,
    "name": "pdf_to_jpg",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Convert PDF pages to JPG images (mode='pages') or extract all embedded images (mode='images').",
    "args": [
      "input_path",
      "mode",
      "dpi",
      "output_dir"
    ]
  },
  {
    "id": 95,
    "name": "images_to_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Convert one or multiple JPG/PNG/WebP images to PDF with orientation, page size, and margin options.",
    "args": [
      "image_paths",
      "output_path",
      "orientation",
      "page_size",
      "margin"
    ]
  },
  {
    "id": 96,
    "name": "sign_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Add a typed or image electronic signature onto a PDF page.",
    "args": [
      "input_path",
      "page",
      "signature_text",
      "signature_image",
      "x"
    ]
  },
  {
    "id": 97,
    "name": "watermark_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Stamp a text or image watermark onto a PDF with custom opacity, rotation, position, and typography.",
    "args": [
      "input_path",
      "text",
      "image_path",
      "opacity",
      "rotation"
    ]
  },
  {
    "id": 98,
    "name": "rotate_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Rotate one or multiple PDF files (all pages or specific ranges) by 90, 180, or 270 degrees.",
    "args": [
      "input_paths",
      "angle",
      "pages",
      "output_path"
    ]
  },
  {
    "id": 99,
    "name": "html_to_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Convert a webpage URL (http/https), local HTML file, or raw HTML markup to PDF.",
    "args": [
      "source",
      "output_path",
      "page_size",
      "landscape"
    ]
  },
  {
    "id": 100,
    "name": "unlock_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Remove password protection from an encrypted PDF (requires the valid password).",
    "args": [
      "input_path",
      "password",
      "output_path"
    ]
  },
  {
    "id": 101,
    "name": "protect_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Encrypt and password-protect a PDF using AES-256.",
    "args": [
      "input_path",
      "user_password",
      "owner_password",
      "permissions",
      "output_path"
    ]
  },
  {
    "id": 102,
    "name": "organize_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Reorder, delete, or insert pages in a PDF document.",
    "args": [
      "input_path",
      "order",
      "delete_pages",
      "insert_pdf",
      "insert_at"
    ]
  },
  {
    "id": 103,
    "name": "pdf_to_pdfa",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Convert a PDF to archival PDF/A format (1b, 2b, or 3b) with XMP metadata and OutputIntent.",
    "args": [
      "input_path",
      "level",
      "output_path"
    ]
  },
  {
    "id": 104,
    "name": "repair_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Repair a damaged or corrupt PDF and recover its pages.",
    "args": [
      "input_path",
      "output_path"
    ]
  },
  {
    "id": 105,
    "name": "add_page_numbers",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Add formatted page numbers (e.g. '{n}' or 'Page {n} of {total}') to a PDF.",
    "args": [
      "input_path",
      "position",
      "format_str",
      "start_number",
      "font_size"
    ]
  },
  {
    "id": 106,
    "name": "scan_to_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Scan documents from webcam, phone inbox (Continuity Bridge), or image files into a deskewed PDF.",
    "args": [
      "output_path",
      "source",
      "image_paths",
      "pages",
      "enhance"
    ]
  },
  {
    "id": 107,
    "name": "ocr_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Convert a scanned PDF into a searchable, selectable PDF (Tesseract or AI Vision OCR).",
    "args": [
      "input_path",
      "language",
      "mode",
      "output_path"
    ]
  },
  {
    "id": 108,
    "name": "compare_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Compare two PDF versions side-by-side with highlighted visual differences and text diff summary.",
    "args": [
      "pdf_a",
      "pdf_b",
      "output_path"
    ]
  },
  {
    "id": 109,
    "name": "redact_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Permanently redact sensitive text, patterns ('email,phone,ssn,card'), or regions from a PDF.",
    "args": [
      "input_path",
      "terms",
      "patterns",
      "rects_json",
      "fill_color"
    ]
  },
  {
    "id": 110,
    "name": "crop_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Crop margins or select a specific box area on one page, ranges, or the entire PDF.",
    "args": [
      "input_path",
      "margins",
      "box",
      "pages",
      "output_path"
    ]
  },
  {
    "id": 111,
    "name": "pdf_forms",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Detect, fill, or create interactive fillable PDF form fields (text, checkbox, radio, dropdown, list).",
    "args": [
      "action",
      "input_path",
      "fields_json",
      "flatten",
      "output_path"
    ]
  },
  {
    "id": 112,
    "name": "summarize_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Summarize a PDF using AI (style: 'concise', 'detailed', 'bullets', or 'executive').",
    "args": [
      "input_path",
      "style",
      "output_path"
    ]
  },
  {
    "id": 113,
    "name": "translate_pdf",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Translate a PDF into another language using AI while preserving positions, font sizes, and layout.",
    "args": [
      "input_path",
      "target_language",
      "pages",
      "output_path"
    ]
  },
  {
    "id": 114,
    "name": "pdf_to_markdown",
    "module": "Tools/pdf_suite.py",
    "categoryId": "documents-pdf",
    "description": "Convert a PDF into clean Markdown preserving headings, bold/italic, lists, tables, and hyperlinks.",
    "args": [
      "input_path",
      "output_path",
      "pages"
    ]
  },
  {
    "id": 115,
    "name": "video_to_audio",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Extract/convert audio from a video to MP3, WAV, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF, AC3, or ALAC.",
    "args": [
      "input_path",
      "output_format",
      "bitrate",
      "sample_rate",
      "channels"
    ]
  },
  {
    "id": 116,
    "name": "convert_video",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Convert a video to MP4, MKV, AVI, MOV, WebM, FLV, WMV, MPEG, 3GP, TS, M4V, OGV, GIF, WebP, or any audio format.",
    "args": [
      "input_path",
      "output_format",
      "quality",
      "codec",
      "resolution"
    ]
  },
  {
    "id": 117,
    "name": "convert_audio",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Convert an audio file between MP3, WAV, M4A, AAC, FLAC, OGG, OPUS, WMA, AIFF, AC3, AMR, and ALAC.",
    "args": [
      "input_path",
      "output_format",
      "bitrate",
      "sample_rate",
      "channels"
    ]
  },
  {
    "id": 118,
    "name": "video_to_gif",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Convert a video or clip range into an animated GIF (palette-optimized) or animated WebP.",
    "args": [
      "input_path",
      "output_format",
      "start",
      "duration",
      "fps"
    ]
  },
  {
    "id": 119,
    "name": "compress_video",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Compress a video file size (level: 'low', 'medium', 'high', 'extreme', or target_mb).",
    "args": [
      "input_path",
      "level",
      "target_mb",
      "codec",
      "output_path"
    ]
  },
  {
    "id": 120,
    "name": "trim_media",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Trim/cut any video or audio file between start and end (or start + duration seconds).",
    "args": [
      "input_path",
      "start",
      "end",
      "duration",
      "accurate"
    ]
  },
  {
    "id": 121,
    "name": "merge_media",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Merge/concatenate multiple video or audio files in order (auto re-encodes if formats differ).",
    "args": [
      "input_paths",
      "output_format",
      "output_path"
    ]
  },
  {
    "id": 122,
    "name": "edit_video_audio",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Mute a video ('mute'), replace its audio track ('replace'), or mix background audio ('mix').",
    "args": [
      "video_path",
      "action",
      "audio_path",
      "audio_volume",
      "output_path"
    ]
  },
  {
    "id": 123,
    "name": "extract_video_frames",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Extract frame screenshots from a video (by interval, exact timestamp, or N evenly spaced snapshots).",
    "args": [
      "input_path",
      "mode",
      "every_n_sec",
      "at_time",
      "count"
    ]
  },
  {
    "id": 124,
    "name": "images_to_video",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Create an MP4 slideshow video from images with optional background audio.",
    "args": [
      "image_paths",
      "audio_path",
      "seconds_per_image",
      "resolution",
      "fps"
    ]
  },
  {
    "id": 125,
    "name": "transform_video",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Resize, rotate (90/180/270), flip ('h'/'v'), or change playback speed (0.1x-10x) of a video.",
    "args": [
      "input_path",
      "resolution",
      "rotate",
      "flip",
      "speed"
    ]
  },
  {
    "id": 126,
    "name": "add_subtitles",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Add .srt/.vtt/.ass subtitles to a video as soft muxed track ('soft') or burned-in ('burn').",
    "args": [
      "video_path",
      "subtitle_path",
      "mode",
      "output_path"
    ]
  },
  {
    "id": 127,
    "name": "get_media_info",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Inspect duration, resolution, FPS, codecs, bitrate, sample rate, and file size of a video/audio file.",
    "args": [
      "input_path"
    ]
  },
  {
    "id": 128,
    "name": "batch_convert_media",
    "module": "Tools/media_suite.py",
    "categoryId": "media-creative",
    "description": "Batch-convert all media files in a folder (or list of paths) to MP3, MP4, WAV, MKV, WebM, GIF, etc.",
    "args": [
      "input_dir_or_paths",
      "output_format",
      "output_dir",
      "quality",
      "bitrate"
    ]
  },
  {
    "id": 129,
    "name": "create_here",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Create a file or folder in the currently active File Explorer window.",
    "args": [
      "item_name",
      "item_type",
      "open_after"
    ]
  },
  {
    "id": 130,
    "name": "analyze_screen",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Captures the active Windows screen via mss and analyzes it in real time with Gemini or Ollama Vision.",
    "args": [
      "query"
    ]
  },
  {
    "id": 131,
    "name": "read_screen_text",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Reads and extracts visible text from the current screen using vision/OCR.",
    "args": [
      "query"
    ]
  },
  {
    "id": 132,
    "name": "describe_screen",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Gives a detailed overview of what is currently open and happening on the screen.",
    "args": []
  },
  {
    "id": 133,
    "name": "check_for_errors",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Checks the current screen for error messages, tracebacks, warnings, or alerts and explains how to fix them.",
    "args": []
  },
  {
    "id": 134,
    "name": "list_available_models",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "List available screen vision engines (Gemini Vision + local Ollama models).",
    "args": []
  },
  {
    "id": 135,
    "name": "switch_vision_model",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Switch active screen vision provider or model at runtime.",
    "args": [
      "model_name"
    ]
  },
  {
    "id": 136,
    "name": "set_capture_region",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Set a specific screen region (x, y, width, height) for screen capture.",
    "args": [
      "x",
      "y",
      "width",
      "height"
    ]
  },
  {
    "id": 137,
    "name": "clear_capture_region",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Clear the capture region so the full primary screen is captured.",
    "args": []
  },
  {
    "id": 138,
    "name": "camera_analysis",
    "module": "Tools/camera_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Capture a photo from the webcam and analyze it using a local Ollama vision model.",
    "args": [
      "query"
    ]
  },
  {
    "id": 139,
    "name": "analyze_local_image",
    "module": "Tools/image_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Opens a file picker for a local image and analyzes it with local Ollama vision models.",
    "args": [
      "query"
    ]
  },
  {
    "id": 140,
    "name": "extract_text_from_image",
    "module": "Tools/image_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Selects an image file and extracts all readable text using vision OCR.",
    "args": []
  },
  {
    "id": 141,
    "name": "describe_image_for_accessibility",
    "module": "Tools/image_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Generates detailed accessibility descriptions of a selected image.",
    "args": []
  },
  {
    "id": 142,
    "name": "identify_objects_in_image",
    "module": "Tools/image_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Identifies objects, people, and scene details inside a selected local image.",
    "args": []
  },
  {
    "id": 143,
    "name": "search_song_lyrics",
    "module": "Tools/sing_song.py",
    "categoryId": "media-creative",
    "description": "Search lyrics for ANY song before singing it (LRCLIB -> lyrics.ovh -> web fallback).",
    "args": [
      "song_name",
      "artist"
    ]
  },
  {
    "id": 144,
    "name": "suggest_song_for_mood",
    "module": "Tools/sing_song.py",
    "categoryId": "media-creative",
    "description": "Suggest mood-matched songs for the user's situation so Nova asks to sing or play one.",
    "args": [
      "situation",
      "language"
    ]
  },
  {
    "id": 145,
    "name": "play_generated_song",
    "module": "Tools/audio_studio.py",
    "categoryId": "media-creative",
    "description": "Generate/load a song via SingingEngine (cache-first) and play it with optional live karaoke overlay.",
    "args": [
      "query",
      "karaoke",
      "pitch_shift"
    ]
  },
  {
    "id": 146,
    "name": "sing_custom_song",
    "module": "Tools/audio_studio.py",
    "categoryId": "media-creative",
    "description": "Generate original singing vocals + music from custom lyrics (ACE-Step -> Bark) and play it.",
    "args": [
      "lyrics",
      "style_prompt",
      "duration_s"
    ]
  },
  {
    "id": 147,
    "name": "queue_song",
    "module": "Tools/audio_studio.py",
    "categoryId": "media-creative",
    "description": "Add a song request to Nova's singing playback queue.",
    "args": [
      "query",
      "karaoke"
    ]
  },
  {
    "id": 148,
    "name": "control_song_playback",
    "module": "Tools/audio_studio.py",
    "categoryId": "media-creative",
    "description": "Control Nova's singing/karaoke playback: pause, resume, stop, next, duck, or restore.",
    "args": [
      "action"
    ]
  },
  {
    "id": 149,
    "name": "translate_text_or_audio",
    "module": "Tools/audio_studio.py",
    "categoryId": "media-creative",
    "description": "Translate text or an audio file across Hindi, Kannada, Tamil, Telugu, English, and global languages.",
    "args": [
      "text_or_audio_path",
      "target_lang"
    ]
  },
  {
    "id": 150,
    "name": "summarize_meeting",
    "module": "Tools/audio_studio.py",
    "categoryId": "media-creative",
    "description": "Transcribe (optional) and summarize a meeting/lecture recording, saving action items as reminders.",
    "args": [
      "audio_path_or_transcript",
      "save_actions"
    ]
  },
  {
    "id": 151,
    "name": "narrate_story_or_pdf",
    "module": "Tools/audio_studio.py",
    "categoryId": "media-creative",
    "description": "Narrate text or a PDF/TXT file offline, cache audio, and remember your bookmark chapter.",
    "args": [
      "text_or_path",
      "title",
      "chunk_index"
    ]
  },
  {
    "id": 152,
    "name": "toggle_soundscape",
    "module": "Tools/audio_studio.py",
    "categoryId": "media-creative",
    "description": "Start or stop offline focus soundscapes: rain, brown_noise, cafe, or lofi.",
    "args": [
      "kind",
      "action"
    ]
  },
  {
    "id": 153,
    "name": "check_in_status",
    "module": "Tools/companion_tools.py",
    "categoryId": "memory-learning",
    "description": "Check whether the user could use a gentle break, hydration, meal, care-note, or calming song check-in.",
    "args": [
      "session_minutes",
      "reset_timer"
    ]
  },
  {
    "id": 154,
    "name": "save_routine",
    "module": "Tools/companion_tools.py",
    "categoryId": "memory-learning",
    "description": "Save a named voice macro/routine.",
    "args": [
      "name",
      "steps_json"
    ]
  },
  {
    "id": 155,
    "name": "list_routines",
    "module": "Tools/companion_tools.py",
    "categoryId": "memory-learning",
    "description": "List all saved voice routines/macros.",
    "args": []
  },
  {
    "id": 156,
    "name": "delete_routine",
    "module": "Tools/companion_tools.py",
    "categoryId": "memory-learning",
    "description": "Delete a saved voice routine by name.",
    "args": [
      "name"
    ]
  },
  {
    "id": 157,
    "name": "run_routine",
    "module": "Tools/companion_tools.py",
    "categoryId": "memory-learning",
    "description": "Run a saved voice routine/macro sequentially.",
    "args": [
      "name"
    ]
  },
  {
    "id": 158,
    "name": "start_coach_session",
    "module": "Tools/companion_tools.py",
    "categoryId": "memory-learning",
    "description": "Start an interactive mock interview, pronunciation, or language coaching session.",
    "args": [
      "mode",
      "topic",
      "learner_name"
    ]
  },
  {
    "id": 159,
    "name": "record_coach_score",
    "module": "Tools/companion_tools.py",
    "categoryId": "memory-learning",
    "description": "Record a coaching score (1-10) and feedback note into student progress tracking.",
    "args": [
      "learner_name",
      "topic",
      "score",
      "note"
    ]
  },
  {
    "id": 160,
    "name": "search_clipboard_history",
    "module": "Tools/power_tools.py",
    "categoryId": "continuity-remote",
    "description": "Search recent redacted clipboard history stored locally on this PC.",
    "args": [
      "query",
      "limit"
    ]
  },
  {
    "id": 161,
    "name": "paste_clipboard_entry",
    "module": "Tools/power_tools.py",
    "categoryId": "continuity-remote",
    "description": "Restore a saved clipboard entry (by 1-based number or keyword) and paste it.",
    "args": [
      "index_or_query"
    ]
  },
  {
    "id": 162,
    "name": "start_error_watcher",
    "module": "Tools/power_tools.py",
    "categoryId": "continuity-remote",
    "description": "Start local watch-on-change error monitoring for VS Code and terminal windows.",
    "args": []
  },
  {
    "id": 163,
    "name": "stop_error_watcher",
    "module": "Tools/power_tools.py",
    "categoryId": "continuity-remote",
    "description": "Stop local IDE/terminal error monitoring.",
    "args": []
  },
  {
    "id": 164,
    "name": "get_last_detected_error",
    "module": "Tools/power_tools.py",
    "categoryId": "continuity-remote",
    "description": "Return the latest error detected by the local watch-on-change error assistant.",
    "args": []
  },
  {
    "id": 165,
    "name": "start_telegram_bridge",
    "module": "Tools/power_tools.py",
    "categoryId": "continuity-remote",
    "description": "Start the allowlisted Telegram phone-to-PC command bridge.",
    "args": []
  },
  {
    "id": 166,
    "name": "stop_telegram_bridge",
    "module": "Tools/power_tools.py",
    "categoryId": "continuity-remote",
    "description": "Stop the Telegram phone-to-PC command bridge.",
    "args": []
  },
  {
    "id": 167,
    "name": "telegram_bridge_status",
    "module": "Tools/power_tools.py",
    "categoryId": "continuity-remote",
    "description": "Check whether the Telegram phone-to-PC bridge is running and configured.",
    "args": []
  },
  {
    "id": 168,
    "name": "start_continuity_bridge",
    "module": "Tools/continuity_bridge.py",
    "categoryId": "continuity-remote",
    "description": "Start the local LAN cross-device continuity bridge and return URL + 6-digit pairing PIN.",
    "args": [
      "port",
      "use_tls"
    ]
  },
  {
    "id": 169,
    "name": "stop_continuity_bridge",
    "module": "Tools/continuity_bridge.py",
    "categoryId": "continuity-remote",
    "description": "Stop the local LAN cross-device continuity bridge.",
    "args": []
  },
  {
    "id": 170,
    "name": "continuity_bridge_status",
    "module": "Tools/continuity_bridge.py",
    "categoryId": "continuity-remote",
    "description": "Report status of the LAN continuity bridge, paired devices, and phone inbox count.",
    "args": []
  },
  {
    "id": 171,
    "name": "pair_continuity_device",
    "module": "Tools/continuity_bridge.py",
    "categoryId": "continuity-remote",
    "description": "Generate a fresh 6-digit pairing PIN; set rotate=True to revoke old tokens/devices.",
    "args": [
      "rotate"
    ]
  },
  {
    "id": 172,
    "name": "revoke_continuity_device",
    "module": "Tools/continuity_bridge.py",
    "categoryId": "continuity-remote",
    "description": "Revoke one paired phone/tablet token by ID or name, or revoke all devices.",
    "args": [
      "device_id_or_name",
      "revoke_all"
    ]
  },
  {
    "id": 173,
    "name": "send_to_phone",
    "module": "Tools/continuity_bridge.py",
    "categoryId": "continuity-remote",
    "description": "Queue a URL, text note, clipboard snippet, or local PC file for your paired phone.",
    "args": [
      "kind",
      "content",
      "file_path"
    ]
  },
  {
    "id": 174,
    "name": "get_phone_inbox",
    "module": "Tools/continuity_bridge.py",
    "categoryId": "continuity-remote",
    "description": "List recent URLs, notes, and files sent from your paired phone to this PC.",
    "args": [
      "limit"
    ]
  },
  {
    "id": 175,
    "name": "send_screenshot_to_phone",
    "module": "Tools/continuity_bridge.py",
    "categoryId": "continuity-remote",
    "description": "Capture a PC screenshot (Privacy Shield gated) and send it to the paired phone.",
    "args": []
  },
  {
    "id": 176,
    "name": "index_folder",
    "module": "Tools/local_rag_tool.py",
    "categoryId": "local-rag",
    "description": "Recursively index supported documents and code files in a local folder for hybrid RAG search.",
    "args": [
      "folder_path"
    ]
  },
  {
    "id": 177,
    "name": "search_my_files",
    "module": "Tools/local_rag_tool.py",
    "categoryId": "local-rag",
    "description": "Run hybrid semantic + BM25 search across locally indexed PDFs, docs, and source code.",
    "args": [
      "query",
      "top_k",
      "file_filter"
    ]
  },
  {
    "id": 178,
    "name": "summarize_local_document",
    "module": "Tools/local_rag_tool.py",
    "categoryId": "local-rag",
    "description": "Find a locally indexed document by name and return a structured summary of its key sections.",
    "args": [
      "file_name"
    ]
  },
  {
    "id": 179,
    "name": "prepare_roast",
    "module": "Tools/roast_friend.py",
    "categoryId": "memory-learning",
    "description": "Gather memories, aliases, opt-out state, and native humor rules before roasting.",
    "args": [
      "person_name",
      "situation",
      "language",
      "style",
      "is_interruption"
    ]
  },
  {
    "id": 180,
    "name": "manage_roast_friend",
    "module": "Tools/roast_friend.py",
    "categoryId": "memory-learning",
    "description": "Manage friend roast profiles: add_alias, save_moment, opt_out, opt_in, log_roast, status.",
    "args": [
      "action",
      "person_name",
      "value"
    ]
  },
  {
    "id": 181,
    "name": "open_spotify",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Open Spotify application.",
    "args": []
  },
  {
    "id": 182,
    "name": "spotify_next",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Next track in Spotify.",
    "args": []
  },
  {
    "id": 183,
    "name": "spotify_previous",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Previous track in Spotify.",
    "args": []
  },
  {
    "id": 184,
    "name": "spotify_play_song",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Search and play a specific song on Spotify.",
    "args": [
      "song_name"
    ]
  },
  {
    "id": 185,
    "name": "spotify_play_liked",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Play Liked Songs playlist.",
    "args": []
  },
  {
    "id": 186,
    "name": "spotify_pause",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Pause Spotify music.",
    "args": []
  },
  {
    "id": 187,
    "name": "spotify_search_play_quick",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Search song using Ctrl+K and play first result.",
    "args": [
      "song_name"
    ]
  },
  {
    "id": 188,
    "name": "open_bytune",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Open ByTune application.",
    "args": []
  },
  {
    "id": 189,
    "name": "bytune_play",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Play or resume ByTune music.",
    "args": []
  },
  {
    "id": 190,
    "name": "bytune_pause",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Pause ByTune music.",
    "args": []
  },
  {
    "id": 191,
    "name": "bytune_next",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Next track in ByTune.",
    "args": []
  },
  {
    "id": 192,
    "name": "bytune_previous",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Previous track in ByTune.",
    "args": []
  },
  {
    "id": 193,
    "name": "bytune_play_song",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Search and play a specific song on ByTune.",
    "args": [
      "song_name"
    ]
  },
  {
    "id": 194,
    "name": "bytune_play_liked",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Play Liked Songs playlist on ByTune.",
    "args": []
  },
  {
    "id": 195,
    "name": "bytune_search_play_quick",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Search song on ByTune using Ctrl+K and play first result.",
    "args": [
      "song_name"
    ]
  },
  {
    "id": 196,
    "name": "bytune_like_song",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Like or unlike (toggle heart) the currently playing song in ByTune.",
    "args": []
  },
  {
    "id": 197,
    "name": "bytune_lyrics",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Open or close the Lyrics view for the current song in ByTune (presses L or clicks Lyrics).",
    "args": []
  },
  {
    "id": 198,
    "name": "bytune_toggle_shuffle",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Toggle Shuffle mode in ByTune (S).",
    "args": []
  },
  {
    "id": 199,
    "name": "bytune_toggle_repeat",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Cycle Repeat mode (off / all / one) in ByTune (R).",
    "args": []
  },
  {
    "id": 200,
    "name": "bytune_open_queue",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Open or close the Queue panel in ByTune (Q).",
    "args": []
  },
  {
    "id": 201,
    "name": "bytune_mute",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Mute or unmute ByTune audio (M).",
    "args": []
  },
  {
    "id": 202,
    "name": "bytune_seek",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Seek forward (positive seconds) or backward (negative seconds) in ByTune (in 5s steps).",
    "args": [
      "seconds"
    ]
  },
  {
    "id": 203,
    "name": "open_vlc",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Open VLC media player.",
    "args": []
  },
  {
    "id": 204,
    "name": "vlc_play",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Play or resume VLC video/audio.",
    "args": []
  },
  {
    "id": 205,
    "name": "vlc_pause",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Pause VLC video/audio.",
    "args": []
  },
  {
    "id": 206,
    "name": "vlc_next",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Next track in VLC.",
    "args": []
  },
  {
    "id": 207,
    "name": "vlc_previous",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Previous track in VLC.",
    "args": []
  },
  {
    "id": 208,
    "name": "vlc_volume_up",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Increase VLC volume.",
    "args": []
  },
  {
    "id": 209,
    "name": "vlc_volume_down",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Decrease VLC volume.",
    "args": []
  },
  {
    "id": 210,
    "name": "vlc_fullscreen",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Toggle VLC fullscreen.",
    "args": []
  },
  {
    "id": 211,
    "name": "vlc_stop",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Stop VLC playback.",
    "args": []
  },
  {
    "id": 212,
    "name": "open_discord",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Open Discord application.",
    "args": []
  },
  {
    "id": 213,
    "name": "discord_mute",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Toggle mute in Discord (Ctrl+Shift+M).",
    "args": []
  },
  {
    "id": 214,
    "name": "discord_deafen",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Toggle deafen in Discord (Ctrl+Shift+D).",
    "args": []
  },
  {
    "id": 215,
    "name": "discord_push_to_talk",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Toggle push-to-talk in Discord.",
    "args": []
  },
  {
    "id": 216,
    "name": "discord_toggle_screen_share",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Toggle screen share in Discord.",
    "args": []
  },
  {
    "id": 217,
    "name": "open_loggy3",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Open Loggy3 application.",
    "args": []
  },
  {
    "id": 218,
    "name": "loggy3_start",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Start recording in Loggy3 using image recognition first, then keyboard shortcut.",
    "args": []
  },
  {
    "id": 219,
    "name": "loggy3_stop",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Stop recording in Loggy3 using image recognition first, then keyboard shortcut.",
    "args": []
  },
  {
    "id": 220,
    "name": "loggy3_open_sessions",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Open Sessions view in Loggy3.",
    "args": []
  },
  {
    "id": 221,
    "name": "loggy3_open_account",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Open Account settings in Loggy3.",
    "args": []
  },
  {
    "id": 222,
    "name": "open_telegram",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Open Telegram Desktop application.",
    "args": []
  },
  {
    "id": 223,
    "name": "telegram_search",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Search for chats, contacts, or messages in Telegram.",
    "args": [
      "query"
    ]
  },
  {
    "id": 224,
    "name": "telegram_send_message",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Send a message in the currently open Telegram chat.",
    "args": [
      "message"
    ]
  },
  {
    "id": 225,
    "name": "telegram_open_saved_messages",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Open Saved Messages (personal storage) in Telegram.",
    "args": []
  },
  {
    "id": 226,
    "name": "telegram_open_archived",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Open Archived Chats in Telegram.",
    "args": []
  },
  {
    "id": 227,
    "name": "telegram_navigate_next",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Navigate to next chat in Telegram (Ctrl+Tab or Alt+Down).",
    "args": []
  },
  {
    "id": 228,
    "name": "telegram_navigate_prev",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Navigate to previous chat in Telegram (Ctrl+Shift+Tab or Alt+Up).",
    "args": []
  },
  {
    "id": 229,
    "name": "telegram_reply_message",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Reply to the last message in Telegram (Ctrl+Up).",
    "args": []
  },
  {
    "id": 230,
    "name": "telegram_edit_last_message",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Edit your last sent message in Telegram (Up arrow).",
    "args": []
  },
  {
    "id": 231,
    "name": "telegram_attach_file",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Attach a file in Telegram (Ctrl+O).",
    "args": []
  },
  {
    "id": 232,
    "name": "telegram_mute_chat",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Mute/unmute current Telegram chat (Ctrl+L).",
    "args": []
  },
  {
    "id": 233,
    "name": "telegram_new_chat",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Start a new chat in Telegram (Ctrl+N).",
    "args": []
  },
  {
    "id": 234,
    "name": "set_wallpaper",
    "module": "Tools/set_wallpaper.py",
    "categoryId": "windows-control",
    "description": "Change desktop wallpaper if user confirms.",
    "args": [
      "confirm"
    ]
  },
  {
    "id": 235,
    "name": "set_user_preference",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Automatically stores a user behavioral or interface preference in persistent memory.",
    "args": [
      "preference_type",
      "value",
      "context"
    ]
  },
  {
    "id": 236,
    "name": "add_user_instruction",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Saves a persistent custom user instruction with category and priority.",
    "args": [
      "instruction",
      "category",
      "priority"
    ]
  },
  {
    "id": 237,
    "name": "update_instruction_usage",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Updates usage telemetry and timestamps when a stored instruction is applied.",
    "args": [
      "instruction_id"
    ]
  },
  {
    "id": 238,
    "name": "save_user_instructions",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Save user instructions to JSON file.",
    "args": [
      "instructions_data"
    ]
  },
  {
    "id": 239,
    "name": "save_user_preferences",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Save user preferences to JSON file.",
    "args": [
      "prefs_data"
    ]
  },
  {
    "id": 240,
    "name": "load_user_instructions",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Load all user instructions (behavioral changes) from JSON file.",
    "args": []
  },
  {
    "id": 241,
    "name": "load_user_preferences",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Load user preferences from JSON file.",
    "args": []
  },
  {
    "id": 242,
    "name": "generate_instructions_report",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Generate a detailed Word document report of all user instructions and preferences.",
    "args": []
  },
  {
    "id": 243,
    "name": "get_current_preferences",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Get current user preferences and active instructions.",
    "args": []
  },
  {
    "id": 244,
    "name": "clear_all_preferences",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Clear all user preferences and instructions.",
    "args": [
      "confirm"
    ]
  },
  {
    "id": 245,
    "name": "deactivate_instruction",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Deactivate a specific instruction.",
    "args": [
      "instruction_id",
      "reason"
    ]
  },
  {
    "id": 246,
    "name": "track_topic",
    "module": "Tools/student_progeess.py",
    "categoryId": "memory-learning",
    "description": "Starts tracking a student learning topic and subject in persistent progress storage.",
    "args": [
      "student_name",
      "topic_name",
      "subject"
    ]
  },
  {
    "id": 247,
    "name": "mark_topic_complete",
    "module": "Tools/student_progeess.py",
    "categoryId": "memory-learning",
    "description": "Marks a tracked student learning topic as completed.",
    "args": [
      "student_name",
      "topic_name"
    ]
  },
  {
    "id": 248,
    "name": "add_topic_note",
    "module": "Tools/student_progeess.py",
    "categoryId": "memory-learning",
    "description": "Attaches a study note to an active student learning topic.",
    "args": [
      "student_name",
      "topic_name",
      "note"
    ]
  },
  {
    "id": 249,
    "name": "get_student_progress_summary",
    "module": "Tools/student_progeess.py",
    "categoryId": "memory-learning",
    "description": "Get a quick summary of a specific student's learning progress.",
    "args": [
      "student_name"
    ]
  },
  {
    "id": 250,
    "name": "get_all_students",
    "module": "Tools/student_progeess.py",
    "categoryId": "memory-learning",
    "description": "Get list of all students with their progress summary.",
    "args": []
  },
  {
    "id": 251,
    "name": "generate_progress_report",
    "module": "Tools/student_progeess.py",
    "categoryId": "memory-learning",
    "description": "Generates a detailed Word document report of student's learning progress.",
    "args": [
      "student_name"
    ]
  },
  {
    "id": 252,
    "name": "vscode_open_folder_new_window",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Open a folder in a new VS Code window.",
    "args": [
      "folder_path"
    ]
  },
  {
    "id": 253,
    "name": "vscode_open_file_quick",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Open a file inside current VS Code workspace using quick open (Ctrl+P).",
    "args": [
      "file_name"
    ]
  },
  {
    "id": 254,
    "name": "vscode_explain_current_code",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Read and return all code from the currently active VS Code file.",
    "args": []
  },
  {
    "id": 255,
    "name": "vscode_get_current_file_path",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Get the full path of the currently open file in VS Code.",
    "args": []
  },
  {
    "id": 256,
    "name": "vscode_replace_code",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Replace the entire content of a file with new code.",
    "args": [
      "file_path",
      "new_code"
    ]
  },
  {
    "id": 257,
    "name": "vscode_append_code",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Append code to the end of a file.",
    "args": [
      "file_path",
      "code_to_add"
    ]
  },
  {
    "id": 258,
    "name": "vscode_search_project",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Search text across entire VS Code project (Ctrl+Shift+F).",
    "args": [
      "text"
    ]
  },
  {
    "id": 259,
    "name": "vscode_go_to_symbol",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Jump to a function/class/symbol in current VS Code file (Ctrl+Shift+O).",
    "args": [
      "symbol_name"
    ]
  },
  {
    "id": 260,
    "name": "vscode_format_code",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Formats the active VS Code file using Format Document.",
    "args": []
  },
  {
    "id": 261,
    "name": "vscode_install_python_packages",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Install Python packages in VS Code integrated terminal.",
    "args": [
      "packages"
    ]
  },
  {
    "id": 262,
    "name": "vscode_create_venv",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Create and activate a Python venv in VS Code terminal.",
    "args": [
      "env_name"
    ]
  },
  {
    "id": 263,
    "name": "vscode_comment_lines",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Comment lines start_line to end_line in given file.",
    "args": [
      "start_line",
      "end_line",
      "filename"
    ]
  },
  {
    "id": 264,
    "name": "vscode_uncomment_lines",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Remove comment prefix from lines start_line to end_line.",
    "args": [
      "start_line",
      "end_line",
      "filename"
    ]
  },
  {
    "id": 265,
    "name": "vscode_copy_lines",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Copy lines to clipboard from given file.",
    "args": [
      "start_line",
      "end_line",
      "filename"
    ]
  },
  {
    "id": 266,
    "name": "vscode_duplicate_lines",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Duplicate lines start_line to end_line in given file.",
    "args": [
      "start_line",
      "end_line",
      "filename"
    ]
  },
  {
    "id": 267,
    "name": "vscode_find_replace",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Find and replace all occurrences in a file.",
    "args": [
      "find_text",
      "replace_text",
      "filename"
    ]
  },
  {
    "id": 268,
    "name": "vscode_git_commit_push",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Stages changes, commits with a message, and pushes to remote in VS Code terminal.",
    "args": [
      "message"
    ]
  },
  {
    "id": 269,
    "name": "vscode_open_recent",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Open recent files/projects list in VS Code (Ctrl+R).",
    "args": []
  },
  {
    "id": 270,
    "name": "vscode_go_to_line",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Jump to a specific line number in VS Code (Ctrl+G).",
    "args": [
      "line_number"
    ]
  },
  {
    "id": 271,
    "name": "vscode_save_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Save the current file in VS Code (Ctrl+S).",
    "args": []
  },
  {
    "id": 272,
    "name": "vscode_save_all",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Save all open files in VS Code (Ctrl+K S).",
    "args": []
  },
  {
    "id": 273,
    "name": "vscode_close_tab",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Close current editor tab in VS Code (Ctrl+W).",
    "args": []
  },
  {
    "id": 274,
    "name": "vscode_split_editor",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Split the editor into two panels (Ctrl+\\).",
    "args": []
  },
  {
    "id": 275,
    "name": "vscode_toggle_sidebar",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Show/hide the VS Code sidebar (Ctrl+B).",
    "args": []
  },
  {
    "id": 276,
    "name": "vscode_toggle_terminal",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Show/hide the integrated terminal (Ctrl+`).",
    "args": []
  },
  {
    "id": 277,
    "name": "vscode_run_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run the current file using VS Code Run button (Ctrl+F5).",
    "args": []
  },
  {
    "id": 278,
    "name": "vscode_debug_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Start debugging current file (F5).",
    "args": []
  },
  {
    "id": 279,
    "name": "vscode_open_extensions",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open Extensions panel in VS Code (Ctrl+Shift+X).",
    "args": []
  },
  {
    "id": 280,
    "name": "vscode_install_extension",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Install a VS Code extension by ID.",
    "args": [
      "extension_id"
    ]
  },
  {
    "id": 281,
    "name": "vscode_list_extensions",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "List all installed VS Code extensions.",
    "args": []
  },
  {
    "id": 282,
    "name": "vscode_open_settings",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open VS Code Settings (Ctrl+,).",
    "args": []
  },
  {
    "id": 283,
    "name": "vscode_open_keybindings",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open VS Code Keyboard Shortcuts (Ctrl+K Ctrl+S).",
    "args": []
  },
  {
    "id": 284,
    "name": "vscode_zen_mode",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle Zen Mode in VS Code (Ctrl+K Z).",
    "args": []
  },
  {
    "id": 285,
    "name": "vscode_new_terminal",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Create a new integrated terminal in VS Code (Ctrl+Shift+`).",
    "args": []
  },
  {
    "id": 286,
    "name": "vscode_run_terminal_command",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run any shell command in VS Code integrated terminal.",
    "args": [
      "command"
    ]
  },
  {
    "id": 287,
    "name": "vscode_reveal_in_explorer",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Reveal current file in VS Code Explorer sidebar.",
    "args": []
  },
  {
    "id": 288,
    "name": "vscode_rename_symbol",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Rename the symbol under cursor in VS Code (F2).",
    "args": [
      "new_name"
    ]
  },
  {
    "id": 289,
    "name": "vscode_insert_line",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Insert blank line above (Ctrl+Shift+Enter) or below (Ctrl+Enter).",
    "args": [
      "direction"
    ]
  },
  {
    "id": 290,
    "name": "vscode_move_line",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Move current line up (Alt+Up) or down (Alt+Down).",
    "args": [
      "direction"
    ]
  },
  {
    "id": 291,
    "name": "vscode_select_all_occurrences",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Select all occurrences of current selection (Ctrl+Shift+L).",
    "args": []
  },
  {
    "id": 292,
    "name": "vscode_fold_code",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Fold (Ctrl+Shift+[) or unfold (Ctrl+Shift+]) code blocks.",
    "args": [
      "action"
    ]
  },
  {
    "id": 293,
    "name": "vscode_toggle_line_comment",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle line comment on selected lines (Ctrl+/).",
    "args": []
  },
  {
    "id": 294,
    "name": "vscode_toggle_block_comment",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle block comment (Ctrl+Shift+A).",
    "args": []
  },
  {
    "id": 295,
    "name": "vscode_undo",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Undo last action (Ctrl+Z).",
    "args": []
  },
  {
    "id": 296,
    "name": "vscode_redo",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Redo last undone action (Ctrl+Y).",
    "args": []
  },
  {
    "id": 297,
    "name": "vscode_git_status",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run git status in VS Code terminal.",
    "args": []
  },
  {
    "id": 298,
    "name": "vscode_git_pull",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run git pull in VS Code terminal.",
    "args": []
  },
  {
    "id": 299,
    "name": "vscode_git_log",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Show last 10 git commits in VS Code terminal.",
    "args": []
  },
  {
    "id": 300,
    "name": "vscode_new_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Create a new untitled file in VS Code (Ctrl+N).",
    "args": []
  },
  {
    "id": 301,
    "name": "vscode_open_file_by_path",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Open a specific file in VS Code by its full or relative path.",
    "args": [
      "file_path"
    ]
  },
  {
    "id": 302,
    "name": "vscode_read_lines",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Read and return specific lines from a file.",
    "args": [
      "start_line",
      "end_line",
      "filename"
    ]
  },
  {
    "id": 303,
    "name": "vscode_insert_code_at_line",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Insert code at a specific line number. Existing content shifts down.",
    "args": [
      "filename",
      "line_number",
      "code"
    ]
  },
  {
    "id": 304,
    "name": "vscode_file_stats",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Get line count, word count, functions, classes, imports for a file.",
    "args": [
      "filename"
    ]
  },
  {
    "id": 305,
    "name": "vscode_search_in_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Search for text in a file and return matching lines with numbers.",
    "args": [
      "filename",
      "search_text"
    ]
  },
  {
    "id": 306,
    "name": "vscode_list_symbols",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "List all functions and classes defined in a file.",
    "args": [
      "filename"
    ]
  },
  {
    "id": 307,
    "name": "vscode_rename_variable",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Rename a variable/function across entire file (word-boundary safe).",
    "args": [
      "filename",
      "old_name",
      "new_name"
    ]
  },
  {
    "id": 308,
    "name": "vscode_add_import",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Add an import to the top of a file (checks for duplicates).",
    "args": [
      "filename",
      "import_statement"
    ]
  },
  {
    "id": 309,
    "name": "vscode_diff_files",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Show diff between two files in VS Code diff editor.",
    "args": [
      "file1",
      "file2"
    ]
  },
  {
    "id": 310,
    "name": "vscode_run_python_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run a Python file in VS Code terminal with python.",
    "args": [
      "filename"
    ]
  },
  {
    "id": 311,
    "name": "vscode_create_file_with_content",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Create a new file with given content and open it in VS Code.",
    "args": [
      "filename",
      "content",
      "location"
    ]
  },
  {
    "id": 312,
    "name": "vscode_zoom",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Zoom VS Code in (Ctrl+=), out (Ctrl+-), or reset (Ctrl+0).",
    "args": [
      "direction"
    ]
  },
  {
    "id": 313,
    "name": "vscode_toggle_word_wrap",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle word wrap in VS Code editor (Alt+Z).",
    "args": []
  },
  {
    "id": 314,
    "name": "vscode_run_tests",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run tests in VS Code terminal (pytest / npm test / etc.).",
    "args": [
      "test_command"
    ]
  },
  {
    "id": 315,
    "name": "vscode_show_problems",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open Problems panel (Ctrl+Shift+M).",
    "args": []
  },
  {
    "id": 316,
    "name": "vscode_show_output",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open Output panel (Ctrl+Shift+U).",
    "args": []
  },
  {
    "id": 317,
    "name": "vscode_add_cursor_above",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Add cursor above current line (Ctrl+Alt+Up).",
    "args": []
  },
  {
    "id": 318,
    "name": "vscode_add_cursor_below",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Add cursor below current line (Ctrl+Alt+Down).",
    "args": []
  },
  {
    "id": 319,
    "name": "vscode_git_new_branch",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Create and switch to a new git branch.",
    "args": [
      "branch_name"
    ]
  },
  {
    "id": 320,
    "name": "vscode_git_switch_branch",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Switch to an existing git branch.",
    "args": [
      "branch_name"
    ]
  },
  {
    "id": 321,
    "name": "vscode_git_branches",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "List all git branches.",
    "args": []
  },
  {
    "id": 322,
    "name": "vscode_insert_snippet",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Insert a code snippet via command palette.",
    "args": [
      "language",
      "snippet_type"
    ]
  },
  {
    "id": 323,
    "name": "vscode_open_live_server",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Start Live Server for current HTML file (requires Live Server extension).",
    "args": []
  },
  {
    "id": 324,
    "name": "vscode_peek_definition",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Peek definition of symbol under cursor (Alt+F12).",
    "args": []
  },
  {
    "id": 325,
    "name": "vscode_go_to_definition",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Go to definition of symbol under cursor (F12).",
    "args": []
  },
  {
    "id": 326,
    "name": "vscode_trigger_intellisense",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Trigger IntelliSense/autocomplete (Ctrl+Space).",
    "args": []
  },
  {
    "id": 327,
    "name": "vscode_toggle_minimap",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle the minimap via command palette.",
    "args": []
  },
  {
    "id": 328,
    "name": "vscode_change_language",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Change language mode of current file.",
    "args": [
      "language"
    ]
  },
  {
    "id": 329,
    "name": "create_website",
    "module": "Tools/website_maker.py",
    "categoryId": "vscode-git-dev",
    "description": "Creates a complete, fully-designed website project using Groq AI.",
    "args": [
      "project_name",
      "description",
      "pages",
      "style"
    ]
  },
  {
    "id": 330,
    "name": "web_scraper",
    "module": "Tools/webScrping.py",
    "categoryId": "vscode-git-dev",
    "description": "Opens Web Scraper Pro GUI for scraping + AI analysis.",
    "args": [
      "query"
    ]
  },
  {
    "id": 331,
    "name": "click_on_screen_text",
    "module": "Tools/click_on_text.py",
    "categoryId": "vision-ocr",
    "description": "Finds visible text on screen via OCR and clicks its exact coordinates.",
    "args": [
      "command",
      "min_confidence",
      "region_x",
      "region_y"
    ]
  },
  {
    "id": 332,
    "name": "find_all_text_on_screen",
    "module": "Tools/click_on_text.py",
    "categoryId": "vision-ocr",
    "description": "Scan the screen and return every readable text item.",
    "args": [
      "min_confidence",
      "region_x",
      "region_y",
      "region_width"
    ]
  },
  {
    "id": 333,
    "name": "verify_ocr_setup",
    "module": "Tools/click_on_text.py",
    "categoryId": "vision-ocr",
    "description": "Check all OCR dependencies and run a live smoke test.",
    "args": []
  },
  {
    "id": 334,
    "name": "create_batch",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Create multiple files or folders at once from a comma-separated list.",
    "args": [
      "items",
      "base_path",
      "item_type"
    ]
  },
  {
    "id": 335,
    "name": "delete_item",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Delete a file or folder. Requires confirm=True as a safety gate.",
    "args": [
      "item_name",
      "base_path",
      "confirm"
    ]
  },
  {
    "id": 336,
    "name": "move_item",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Move (or copy) a file or folder to a destination directory.",
    "args": [
      "item_name",
      "destination",
      "source_path",
      "copy_mode"
    ]
  },
  {
    "id": 337,
    "name": "search_files",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Recursively search for files/folders by name pattern.",
    "args": [
      "query",
      "search_path",
      "extensions",
      "max_results"
    ]
  },
  {
    "id": 338,
    "name": "open_common_folder",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Quickly open common Windows folders in File Explorer by name.",
    "args": [
      "location"
    ]
  },
  {
    "id": 339,
    "name": "open_path_in_explorer",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Open any folder path in a new File Explorer window.",
    "args": [
      "path"
    ]
  },
  {
    "id": 340,
    "name": "rename_item",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Rename a file or folder. Searches active Explorer window if base_path omitted.",
    "args": [
      "old_name",
      "new_name",
      "base_path"
    ]
  },
  {
    "id": 341,
    "name": "remember_fact",
    "module": "Tools/memory_bank.py",
    "categoryId": "memory-learning",
    "description": "Save a personal fact or preference the user explicitly asked Nova to remember.",
    "args": [
      "fact"
    ]
  },
  {
    "id": 342,
    "name": "forget_fact",
    "module": "Tools/memory_bank.py",
    "categoryId": "memory-learning",
    "description": "Delete remembered facts matching the given keyword or phrase.",
    "args": [
      "keyword"
    ]
  },
  {
    "id": 343,
    "name": "recall_facts",
    "module": "Tools/memory_bank.py",
    "categoryId": "memory-learning",
    "description": "List the facts Nova has saved in long-term memory.",
    "args": [
      "limit"
    ]
  },
  {
    "id": 344,
    "name": "get_calendar_events",
    "module": "Tools/calendar_brief.py",
    "categoryId": "comms-telemetry",
    "description": "Fetch Google Calendar events (supports recurring events) for 'today', 'kal', or YYYY-MM-DD.",
    "args": [
      "day",
      "days"
    ]
  },
  {
    "id": 345,
    "name": "add_calendar_event",
    "module": "Tools/calendar_brief.py",
    "categoryId": "comms-telemetry",
    "description": "Open Google Calendar pre-filled with a new event so the user can review and save.",
    "args": [
      "title",
      "start",
      "minutes"
    ]
  },
  {
    "id": 346,
    "name": "get_morning_brief",
    "module": "Tools/calendar_brief.py",
    "categoryId": "comms-telemetry",
    "description": "Get a complete morning briefing: weather, calendar, reminders, unread email, and top news.",
    "args": [
      "city"
    ]
  },
  {
    "id": 347,
    "name": "search_places",
    "module": "Tools/google_maps_tool.py",
    "categoryId": "maps-shopping",
    "description": "Search places with Google Places API (New), summarize top reviews, and show them in the HUD Maps drawer.",
    "args": [
      "query",
      "location_bias",
      "open_now",
      "max_results"
    ]
  },
  {
    "id": 348,
    "name": "preview_place_3d",
    "module": "Tools/google_maps_tool.py",
    "categoryId": "maps-shopping",
    "description": "Open an interactive photorealistic 3D destination fly-over and Street View card in the HUD Maps drawer.",
    "args": [
      "place_query"
    ]
  },
  {
    "id": 349,
    "name": "get_route_briefing",
    "module": "Tools/google_maps_tool.py",
    "categoryId": "maps-shopping",
    "description": "Compute a live-traffic route, compare toll/vehicle trade-offs, push the HUD map + QR code, and return a spoken briefing.",
    "args": [
      "destination",
      "origin",
      "travel_mode",
      "compare_options"
    ]
  },
  {
    "id": 350,
    "name": "find_along_route",
    "module": "Tools/google_maps_tool.py",
    "categoryId": "maps-shopping",
    "description": "Find places along the route between origin and destination that add at most max_detour_minutes.",
    "args": [
      "query",
      "destination",
      "origin",
      "max_detour_minutes"
    ]
  },
  {
    "id": 351,
    "name": "send_route_via_whatsapp",
    "module": "Tools/google_maps_tool.py",
    "categoryId": "maps-shopping",
    "description": "Send the active or most recent Google Maps route/place link to a contact via WhatsApp.",
    "args": [
      "contact_name",
      "note"
    ]
  },
  {
    "id": 352,
    "name": "check_email",
    "module": "Tools/send_email.py",
    "categoryId": "comms-telemetry",
    "description": "Read latest unread Gmail messages (read-only, nothing marked as read).",
    "args": [
      "limit"
    ]
  },
  {
    "id": 353,
    "name": "draft_email",
    "module": "Tools/send_email.py",
    "categoryId": "comms-telemetry",
    "description": "Prepare an email draft without sending it. User must say yes/confirm first.",
    "args": [
      "to_email",
      "subject",
      "message"
    ]
  },
  {
    "id": 354,
    "name": "get_app_usage",
    "module": "Tools/pc_maintenance.py",
    "categoryId": "security-maint",
    "description": "Show how much time was spent in each Windows app ('today', 'aaj', 'yesterday', 'kal', or YYYY-MM-DD).",
    "args": [
      "day"
    ]
  },
  {
    "id": 355,
    "name": "close_app",
    "module": "Tools/pc_maintenance.py",
    "categoryId": "security-maint",
    "description": "Safely close a running user app (asks confirmation first; protected Windows apps blocked).",
    "args": [
      "app_name"
    ]
  },
  {
    "id": 356,
    "name": "clean_temp_files",
    "module": "Tools/pc_maintenance.py",
    "categoryId": "security-maint",
    "description": "Clean Windows temp files older than 24 hours (shows size and asks confirmation first).",
    "args": []
  },
  {
    "id": 357,
    "name": "list_startup_apps",
    "module": "Tools/pc_maintenance.py",
    "categoryId": "security-maint",
    "description": "List apps configured to start automatically with Windows (current user Run key).",
    "args": []
  },
  {
    "id": 358,
    "name": "set_startup_app",
    "module": "Tools/pc_maintenance.py",
    "categoryId": "security-maint",
    "description": "Disable (remove) a Windows user startup app entry after confirmation.",
    "args": [
      "name",
      "enabled"
    ]
  },
  {
    "id": 359,
    "name": "lock_pc",
    "module": "Tools/pc_maintenance.py",
    "categoryId": "security-maint",
    "description": "Lock the Windows PC screen immediately.",
    "args": []
  },
  {
    "id": 360,
    "name": "system_health_check",
    "module": "Tools/pc_maintenance.py",
    "categoryId": "security-maint",
    "description": "Check PC health (CPU, RAM, disk), .env API key readiness, DB, and locked voice.",
    "args": []
  },
  {
    "id": 361,
    "name": "run_pilot_task",
    "module": "Tools/pilot_runner.py",
    "categoryId": "windows-control",
    "description": "Run a multi-step Windows desktop task step-by-step via voice.",
    "args": [
      "task"
    ]
  },
  {
    "id": 362,
    "name": "recon_scope",
    "module": "Tools/security_recon.py",
    "categoryId": "security-maint",
    "description": "Manage authorized recon scope (action: 'set', 'show', 'list').",
    "args": [
      "action",
      "program",
      "in_scope",
      "out_of_scope"
    ]
  },
  {
    "id": 363,
    "name": "recon_scan",
    "module": "Tools/security_recon.py",
    "categoryId": "security-maint",
    "description": "Run light authorized recon (DNS + security headers) on ONE in-scope host.",
    "args": [
      "target",
      "deep"
    ]
  },
  {
    "id": 364,
    "name": "recon_report",
    "module": "Tools/security_recon.py",
    "categoryId": "security-maint",
    "description": "Write a local Markdown report for the active recon session (not submitted).",
    "args": []
  },
  {
    "id": 365,
    "name": "nova_browser_open",
    "module": "Tools/browser_control.py",
    "categoryId": "security-maint",
    "description": "Open a URL in Nova's own separate Edge window.",
    "args": [
      "url"
    ]
  },
  {
    "id": 366,
    "name": "nova_browser_read",
    "module": "Tools/browser_control.py",
    "categoryId": "security-maint",
    "description": "Read visible title, URL, and text summary from Nova's browser page.",
    "args": []
  },
  {
    "id": 367,
    "name": "nova_browser_click",
    "module": "Tools/browser_control.py",
    "categoryId": "security-maint",
    "description": "Click a button or link by visible text (asks confirmation for risky clicks).",
    "args": [
      "text"
    ]
  },
  {
    "id": 368,
    "name": "nova_browser_type",
    "module": "Tools/browser_control.py",
    "categoryId": "security-maint",
    "description": "Type into a browser field by placeholder/label (refuses password fields).",
    "args": [
      "field",
      "value",
      "press_enter"
    ]
  },
  {
    "id": 369,
    "name": "voice_id_status",
    "module": "Tools/voice_id.py",
    "categoryId": "security-maint",
    "description": "Check whether owner Voice ID verification is enrolled and active.",
    "args": []
  },
  {
    "id": 370,
    "name": "forget_my_voice",
    "module": "Tools/voice_id.py",
    "categoryId": "security-maint",
    "description": "Remove the saved Voice ID print so Nova listens to any voice again.",
    "args": []
  },
  {
    "id": 371,
    "name": "search_products",
    "module": "Tools/ecommerce_tool.py",
    "categoryId": "maps-shopping",
    "description": "Search Flipkart, Amazon.in, and AJIO in parallel for products and prices in INR.",
    "args": [
      "query",
      "stores",
      "max_price",
      "sort_by"
    ]
  },
  {
    "id": 372,
    "name": "add_to_cart",
    "module": "Tools/ecommerce_tool.py",
    "categoryId": "maps-shopping",
    "description": "Add a product to the shopping cart (NEVER clicks Buy Now or places an order).",
    "args": [
      "product_url",
      "store",
      "size",
      "color"
    ]
  },
  {
    "id": 373,
    "name": "track_product_price",
    "module": "Tools/ecommerce_tool.py",
    "categoryId": "maps-shopping",
    "description": "Track a product in nova.db and alert when price drops to target or restocks.",
    "args": [
      "product_url",
      "store",
      "target_price",
      "title",
      "current_price"
    ]
  },
  {
    "id": 374,
    "name": "shop_from_screen",
    "module": "Tools/ecommerce_tool.py",
    "categoryId": "maps-shopping",
    "description": "Capture the active screen with Nova Vision, identify the product, and compare prices.",
    "args": [
      "stores"
    ]
  },
  {
    "id": 375,
    "name": "check_order_status",
    "module": "Tools/ecommerce_tool.py",
    "categoryId": "maps-shopping",
    "description": "Check recent Flipkart, Amazon.in, and AJIO shipping, delivery, and refund emails.",
    "args": [
      "store"
    ]
  }
];
