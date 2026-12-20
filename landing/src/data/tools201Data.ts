// Auto-verified registry of all 242 Python function tools registered in Extracted/agent.py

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
  | 'radio';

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
    "label": "Git, Terminal & Web",
    "shortLabel": "Git & DevOps",
    "icon": "git",
    "accent": "#2f9bff",
    "command": "Run pytest in the integrated terminal, check git status, and commit the voice patch.",
    "toolCall": "vscode_run_tests -> vscode_git_status -> vscode_git_commit_push",
    "response": "Executed test suite (all passing), verified clean index, and pushed commit to origin.",
    "description": "Integrated terminal execution, virtual environments, Git branching/pushing, extensions, and AI web scaffolding."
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
    "response": "Identified line 84 error via Gemini Vision and clicked the target OCR coordinate.",
    "description": "DPI-aware mss screen capture, webcam analysis, Tesseract OCR text clicking, and local Ollama vision fallback."
  },
  {
    "id": "windows-control",
    "label": "Windows & Input",
    "shortLabel": "Windows UI",
    "icon": "monitor",
    "accent": "#b388ff",
    "command": "Focus VS Code on the left half, open Terminal, and paste the latest clipboard entry.",
    "toolCall": "manage_window -> open_app -> use_smart_clipboard",
    "response": "Positioned VS Code via Win32 API, launched Terminal, and pasted clipboard slot 1.",
    "description": "Native Win32 window positioning, mouse and keyboard automation, clipboard history, Notepad drafting, and power states."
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
    "label": "PDF & Converters",
    "shortLabel": "Documents",
    "icon": "file",
    "accent": "#ff4d5e",
    "command": "Convert the quarterly Word brief to PDF and solve section four questions from the spec.",
    "toolCall": "word_to_pdf -> solve_pdf_questions",
    "response": "Exported clean PDF document and rendered structured answers in the PDF reader.",
    "description": "Instant Word, Excel, PowerPoint, and image-to-PDF conversion plus AI-powered PDF question solving."
  },
  {
    "id": "media-creative",
    "label": "Media & Creative AI",
    "shortLabel": "Media & Art",
    "icon": "music",
    "accent": "#3dffa8",
    "command": "Play Focus Synthwave on Spotify and generate a dark isometric desktop concept art.",
    "toolCall": "spotify_search_play_quick -> generate_ai_image",
    "response": "Queued Spotify playback via quick search and saved generated artwork to disk.",
    "description": "Hands-free Spotify, ByTune, and VLC transport, YouTube playback, Loggy3 screen recording, AI image generation, and wallpapers."
  },
  {
    "id": "memory-learning",
    "label": "Memory & Study",
    "shortLabel": "Memory & Study",
    "icon": "brain",
    "accent": "#ffc247",
    "command": "Remember I prefer concise replies and generate Aarav's Python progress report.",
    "toolCall": "add_user_instruction -> get_student_progress_summary -> generate_progress_report",
    "response": "Saved persistent preference rule and exported Word progress report.",
    "description": "Persistent behavioral instructions, preference serialization, and structured student topic tracking with Word reports."
  },
  {
    "id": "comms-telemetry",
    "label": "Comms, Tasks & System",
    "shortLabel": "Comms & System",
    "icon": "radio",
    "accent": "#2f9bff",
    "command": "Set a 20-minute build reminder, check system volume, and send the update on WhatsApp.",
    "toolCall": "set_reminder -> get_system_status -> send_whatsapp_message",
    "response": "Armed 20-minute timer, verified audio/battery telemetry, and dispatched WhatsApp message.",
    "description": "WhatsApp, Telegram, Discord, Gmail SMTP, web search, RSS news, Defender scan, hardware telemetry, volume, brightness, and schedulers."
  }
];

export const ALL_242_TOOLS: AssistantToolItem[] = [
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
    "name": "get_system_info_deep",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Provides deep hardware and OS diagnostics including CPU, RAM, disk, GPU, and battery.",
    "args": []
  },
  {
    "id": 5,
    "name": "get_weather",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Fetches current weather conditions for a specified city in Hindi/English.",
    "args": [
      "city"
    ]
  },
  {
    "id": 6,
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
    "id": 7,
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
    "id": 8,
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
    "id": 9,
    "name": "press_key",
    "module": "Tools/press_key.py",
    "categoryId": "windows-control",
    "description": "Advanced keyboard controller.",
    "args": [
      "command"
    ]
  },
  {
    "id": 10,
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
    "id": 11,
    "name": "desktop_control",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Advanced desktop control - Show Desktop Only.",
    "args": [
      "action"
    ]
  },
  {
    "id": 12,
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
    "id": 13,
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
    "id": 14,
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
    "id": 15,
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
    "id": 16,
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
    "id": 17,
    "name": "open_folder",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Open any folder in Windows File Explorer. Works 100% \u2014 never opens Notepad.",
    "args": [
      "path"
    ]
  },
  {
    "id": 18,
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
    "id": 19,
    "name": "system_power_action",
    "module": "Tools/system_power_action.py",
    "categoryId": "windows-control",
    "description": "Advanced system power management across Windows/Linux/MacOS.",
    "args": [
      "action"
    ]
  },
  {
    "id": 20,
    "name": "get_top_news",
    "module": "Tools/news_provider.py",
    "categoryId": "comms-telemetry",
    "description": "Gets latest news from RSS feeds for different countries.",
    "args": [
      "country"
    ]
  },
  {
    "id": 21,
    "name": "execute_multi_task",
    "module": "Tools/multi_task.py",
    "categoryId": "windows-control",
    "description": "Executes multiple tools sequentially as per user request.",
    "args": [
      "tasks"
    ]
  },
  {
    "id": 22,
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
    "id": 23,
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
    "id": 24,
    "name": "run_file_in_vscode",
    "module": "Tools/code_generator.py",
    "categoryId": "vscode-git-dev",
    "description": "Runs the specified file in VS Code's integrated terminal.",
    "args": [
      "file_path"
    ]
  },
  {
    "id": 25,
    "name": "screen_short",
    "module": "Tools/screen_short.py",
    "categoryId": "vision-ocr",
    "description": "Takes a screenshot of the entire screen and saves it in the OneDrive Pictures/nova_screenshots folder.",
    "args": []
  },
  {
    "id": 26,
    "name": "type_user_message_auto",
    "module": "Tools/type_user_message_auto.py",
    "categoryId": "windows-control",
    "description": "Types content into active window after translating to English.",
    "args": [
      "message"
    ]
  },
  {
    "id": 27,
    "name": "scan_system_for_viruses",
    "module": "Tools/scan_system_for_viruses.py",
    "categoryId": "comms-telemetry",
    "description": "Performs quick virus scan using Windows Defender.",
    "args": []
  },
  {
    "id": 28,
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
    "id": 29,
    "name": "get_current_volume",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Get current system volume level.",
    "args": []
  },
  {
    "id": 30,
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
    "id": 31,
    "name": "get_system_status",
    "module": "Tools/time_volume_bright.py",
    "categoryId": "comms-telemetry",
    "description": "Get current system status including time, brightness and volume.",
    "args": []
  },
  {
    "id": 32,
    "name": "fix_code_error",
    "module": "Tools/code_handler.py",
    "categoryId": "vscode-editor",
    "description": "Diagnoses and repairs syntax or runtime code errors using Nova AI Code Fixer Pro.",
    "args": []
  },
  {
    "id": 33,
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
    "id": 34,
    "name": "view_reminders",
    "module": "Tools/reminder.py",
    "categoryId": "comms-telemetry",
    "description": "View all active reminders and their remaining time.",
    "args": []
  },
  {
    "id": 35,
    "name": "cancel_reminder",
    "module": "Tools/reminder.py",
    "categoryId": "comms-telemetry",
    "description": "Cancel a specific reminder by its ID.",
    "args": [
      "reminder_id"
    ]
  },
  {
    "id": 36,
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
    "id": 37,
    "name": "view_scheduled_tasks",
    "module": "Tools/schedule_task.py",
    "categoryId": "comms-telemetry",
    "description": "View all scheduled tasks.",
    "args": []
  },
  {
    "id": 38,
    "name": "cancel_scheduled_task",
    "module": "Tools/schedule_task.py",
    "categoryId": "comms-telemetry",
    "description": "Cancel a specific scheduled task by ID.",
    "args": [
      "task_id"
    ]
  },
  {
    "id": 39,
    "name": "solve_pdf_questions",
    "module": "Tools/pdf_reader.py",
    "categoryId": "documents-pdf",
    "description": "Advanced PDF Question Solver with premium dark UI.",
    "args": [
      "user_query"
    ]
  },
  {
    "id": 40,
    "name": "send_media_to_whatsapp",
    "module": "Tools/send_media_whatsapp.py",
    "categoryId": "comms-telemetry",
    "description": "Sends selected media file to a WhatsApp contact with complete automation.",
    "args": [
      "contact_name"
    ]
  },
  {
    "id": 41,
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
    "id": 42,
    "name": "open_excel_file",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Opens an existing Excel file.",
    "args": [
      "file_path"
    ]
  },
  {
    "id": 43,
    "name": "save_excel_changes",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Saves the active Excel file (Ctrl+S).",
    "args": []
  },
  {
    "id": 44,
    "name": "save_as_excel",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Save active Excel file with a new name (Save As).",
    "args": [
      "new_file_name"
    ]
  },
  {
    "id": 45,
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
    "id": 46,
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
    "id": 47,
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
    "id": 48,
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
    "id": 49,
    "name": "go_to_cell",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Moves cursor to a specific cell.",
    "args": [
      "cell_address"
    ]
  },
  {
    "id": 50,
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
    "id": 51,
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
    "id": 52,
    "name": "select_range",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Selects a cell range.",
    "args": [
      "cell_range"
    ]
  },
  {
    "id": 53,
    "name": "select_entire",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Selects the entire row, column, or all cells.",
    "args": [
      "select_type"
    ]
  },
  {
    "id": 54,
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
    "id": 55,
    "name": "clipboard_action",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Perform cut / copy / paste / paste_values on the selected cell(s).",
    "args": [
      "action"
    ]
  },
  {
    "id": 56,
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
    "id": 57,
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
    "id": 58,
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
    "id": 59,
    "name": "auto_fit_columns",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Auto-fits all column widths to content (selects all then adjusts).",
    "args": []
  },
  {
    "id": 60,
    "name": "add_border",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Adds borders to selected cells.",
    "args": [
      "border_type"
    ]
  },
  {
    "id": 61,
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
    "id": 62,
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
    "id": 63,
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
    "id": 64,
    "name": "toggle_filter",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Toggles AutoFilter on/off for the active dataset (Ctrl+Shift+L).",
    "args": []
  },
  {
    "id": 65,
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
    "id": 66,
    "name": "delete_row_or_column",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Deletes the current row or column.",
    "args": [
      "delete_type"
    ]
  },
  {
    "id": 67,
    "name": "freeze_panes",
    "module": "Tools/excel_data_entery.py",
    "categoryId": "excel-automation",
    "description": "Freeze rows/columns so they stay visible when scrolling.",
    "args": [
      "mode"
    ]
  },
  {
    "id": 68,
    "name": "word_to_pdf",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Word to PDF converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 69,
    "name": "image_to_pdf",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Image to PDF converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 70,
    "name": "excel_to_pdf",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Excel to PDF converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 71,
    "name": "ppt_to_pdf",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "PowerPoint to PDF converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 72,
    "name": "convert_image_format",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Image format converter - opens file explorer immediately.",
    "args": []
  },
  {
    "id": 73,
    "name": "test_converters",
    "module": "Tools/word_to_pdf.py",
    "categoryId": "documents-pdf",
    "description": "Test all converters.",
    "args": []
  },
  {
    "id": 74,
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
    "id": 75,
    "name": "analyze_screen",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Captures the active Windows screen via mss and analyzes it in real time with Gemini or Ollama Vision.",
    "args": [
      "query"
    ]
  },
  {
    "id": 76,
    "name": "read_screen_text",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Reads and extracts visible text from the current screen using vision/OCR.",
    "args": [
      "query"
    ]
  },
  {
    "id": 77,
    "name": "describe_screen",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Gives a detailed overview of what is currently open and happening on the screen.",
    "args": []
  },
  {
    "id": 78,
    "name": "check_for_errors",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Checks the current screen for error messages, tracebacks, warnings, or alerts and explains how to fix them.",
    "args": []
  },
  {
    "id": 79,
    "name": "list_available_models",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "List available screen vision engines (Gemini Vision + local Ollama models).",
    "args": []
  },
  {
    "id": 80,
    "name": "switch_vision_model",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Switch active screen vision provider or model at runtime.",
    "args": [
      "model_name"
    ]
  },
  {
    "id": 81,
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
    "id": 82,
    "name": "clear_capture_region",
    "module": "Tools/screen_analyzer.py",
    "categoryId": "vision-ocr",
    "description": "Clear the capture region so the full primary screen is captured.",
    "args": []
  },
  {
    "id": 83,
    "name": "camera_analysis",
    "module": "Tools/camera_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Capture a photo from the webcam and analyze it using a local Ollama vision model.",
    "args": [
      "query"
    ]
  },
  {
    "id": 84,
    "name": "analyze_local_image",
    "module": "Tools/image_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Opens a file picker for a local image and analyzes it with local Ollama vision models.",
    "args": [
      "query"
    ]
  },
  {
    "id": 85,
    "name": "extract_text_from_image",
    "module": "Tools/image_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Selects an image file and extracts all readable text using vision OCR.",
    "args": []
  },
  {
    "id": 86,
    "name": "describe_image_for_accessibility",
    "module": "Tools/image_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Generates detailed accessibility descriptions of a selected image.",
    "args": []
  },
  {
    "id": 87,
    "name": "identify_objects_in_image",
    "module": "Tools/image_analysis.py",
    "categoryId": "vision-ocr",
    "description": "Identifies objects, people, and scene details inside a selected local image.",
    "args": []
  },
  {
    "id": 88,
    "name": "open_spotify",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Open Spotify application.",
    "args": []
  },
  {
    "id": 89,
    "name": "spotify_next",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Next track in Spotify.",
    "args": []
  },
  {
    "id": 90,
    "name": "spotify_previous",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Previous track in Spotify.",
    "args": []
  },
  {
    "id": 91,
    "name": "spotify_play_song",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Search and play a specific song on Spotify.",
    "args": [
      "song_name"
    ]
  },
  {
    "id": 92,
    "name": "spotify_play_liked",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Play Liked Songs playlist.",
    "args": []
  },
  {
    "id": 93,
    "name": "spotify_pause",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Pause Spotify music.",
    "args": []
  },
  {
    "id": 94,
    "name": "spotify_search_play_quick",
    "module": "Tools/spotify.py",
    "categoryId": "media-creative",
    "description": "Search song using Ctrl+K and play first result.",
    "args": [
      "song_name"
    ]
  },
  {
    "id": 95,
    "name": "set_wallpaper",
    "module": "Tools/set_wallpaper.py",
    "categoryId": "windows-control",
    "description": "Change desktop wallpaper if user confirms.",
    "args": [
      "confirm"
    ]
  },
  {
    "id": 96,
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
    "id": 97,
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
    "id": 98,
    "name": "update_instruction_usage",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Updates usage telemetry and timestamps when a stored instruction is applied.",
    "args": [
      "instruction_id"
    ]
  },
  {
    "id": 99,
    "name": "save_user_instructions",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Save user instructions to JSON file.",
    "args": [
      "instructions_data"
    ]
  },
  {
    "id": 100,
    "name": "save_user_preferences",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Save user preferences to JSON file.",
    "args": [
      "prefs_data"
    ]
  },
  {
    "id": 101,
    "name": "load_user_instructions",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Load all user instructions (behavioral changes) from JSON file.",
    "args": []
  },
  {
    "id": 102,
    "name": "load_user_preferences",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Load user preferences from JSON file.",
    "args": []
  },
  {
    "id": 103,
    "name": "generate_instructions_report",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Generate a detailed Word document report of all user instructions and preferences.",
    "args": []
  },
  {
    "id": 104,
    "name": "get_current_preferences",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Get current user preferences and active instructions.",
    "args": []
  },
  {
    "id": 105,
    "name": "clear_all_preferences",
    "module": "Tools/user_choice.py",
    "categoryId": "memory-learning",
    "description": "Clear all user preferences and instructions.",
    "args": [
      "confirm"
    ]
  },
  {
    "id": 106,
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
    "id": 107,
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
    "id": 108,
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
    "id": 109,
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
    "id": 110,
    "name": "get_student_progress_summary",
    "module": "Tools/student_progeess.py",
    "categoryId": "memory-learning",
    "description": "Get a quick summary of a specific student's learning progress.",
    "args": [
      "student_name"
    ]
  },
  {
    "id": 111,
    "name": "get_all_students",
    "module": "Tools/student_progeess.py",
    "categoryId": "memory-learning",
    "description": "Get list of all students with their progress summary.",
    "args": []
  },
  {
    "id": 112,
    "name": "generate_progress_report",
    "module": "Tools/student_progeess.py",
    "categoryId": "memory-learning",
    "description": "Generates a detailed Word document report of student's learning progress.",
    "args": [
      "student_name"
    ]
  },
  {
    "id": 113,
    "name": "vscode_open_folder_new_window",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Open a folder in a new VS Code window.",
    "args": [
      "folder_path"
    ]
  },
  {
    "id": 114,
    "name": "vscode_open_file_quick",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Open a file inside current VS Code workspace using quick open (Ctrl+P).",
    "args": [
      "file_name"
    ]
  },
  {
    "id": 115,
    "name": "vscode_explain_current_code",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Read and return all code from the currently active VS Code file.",
    "args": []
  },
  {
    "id": 116,
    "name": "vscode_get_current_file_path",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Get the full path of the currently open file in VS Code.",
    "args": []
  },
  {
    "id": 117,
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
    "id": 118,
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
    "id": 119,
    "name": "vscode_search_project",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Search text across entire VS Code project (Ctrl+Shift+F).",
    "args": [
      "text"
    ]
  },
  {
    "id": 120,
    "name": "vscode_go_to_symbol",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Jump to a function/class/symbol in current VS Code file (Ctrl+Shift+O).",
    "args": [
      "symbol_name"
    ]
  },
  {
    "id": 121,
    "name": "vscode_format_code",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Formats the active VS Code file using Format Document.",
    "args": []
  },
  {
    "id": 122,
    "name": "vscode_install_python_packages",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Install Python packages in VS Code integrated terminal.",
    "args": [
      "packages"
    ]
  },
  {
    "id": 123,
    "name": "vscode_create_venv",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Create and activate a Python venv in VS Code terminal.",
    "args": [
      "env_name"
    ]
  },
  {
    "id": 124,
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
    "id": 125,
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
    "id": 126,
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
    "id": 127,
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
    "id": 128,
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
    "id": 129,
    "name": "vscode_git_commit_push",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Stages changes, commits with a message, and pushes to remote in VS Code terminal.",
    "args": [
      "message"
    ]
  },
  {
    "id": 130,
    "name": "vscode_open_recent",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Open recent files/projects list in VS Code (Ctrl+R).",
    "args": []
  },
  {
    "id": 131,
    "name": "vscode_go_to_line",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Jump to a specific line number in VS Code (Ctrl+G).",
    "args": [
      "line_number"
    ]
  },
  {
    "id": 132,
    "name": "vscode_save_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Save the current file in VS Code (Ctrl+S).",
    "args": []
  },
  {
    "id": 133,
    "name": "vscode_save_all",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Save all open files in VS Code (Ctrl+K S).",
    "args": []
  },
  {
    "id": 134,
    "name": "vscode_close_tab",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Close current editor tab in VS Code (Ctrl+W).",
    "args": []
  },
  {
    "id": 135,
    "name": "vscode_split_editor",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Split the editor into two panels (Ctrl+\\).",
    "args": []
  },
  {
    "id": 136,
    "name": "vscode_toggle_sidebar",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Show/hide the VS Code sidebar (Ctrl+B).",
    "args": []
  },
  {
    "id": 137,
    "name": "vscode_toggle_terminal",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Show/hide the integrated terminal (Ctrl+`).",
    "args": []
  },
  {
    "id": 138,
    "name": "vscode_run_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run the current file using VS Code Run button (Ctrl+F5).",
    "args": []
  },
  {
    "id": 139,
    "name": "vscode_debug_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Start debugging current file (F5).",
    "args": []
  },
  {
    "id": 140,
    "name": "vscode_open_extensions",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open Extensions panel in VS Code (Ctrl+Shift+X).",
    "args": []
  },
  {
    "id": 141,
    "name": "vscode_install_extension",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Install a VS Code extension by ID.",
    "args": [
      "extension_id"
    ]
  },
  {
    "id": 142,
    "name": "vscode_list_extensions",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "List all installed VS Code extensions.",
    "args": []
  },
  {
    "id": 143,
    "name": "vscode_open_settings",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open VS Code Settings (Ctrl+,).",
    "args": []
  },
  {
    "id": 144,
    "name": "vscode_open_keybindings",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open VS Code Keyboard Shortcuts (Ctrl+K Ctrl+S).",
    "args": []
  },
  {
    "id": 145,
    "name": "vscode_zen_mode",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle Zen Mode in VS Code (Ctrl+K Z).",
    "args": []
  },
  {
    "id": 146,
    "name": "vscode_new_terminal",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Create a new integrated terminal in VS Code (Ctrl+Shift+`).",
    "args": []
  },
  {
    "id": 147,
    "name": "vscode_run_terminal_command",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run any shell command in VS Code integrated terminal.",
    "args": [
      "command"
    ]
  },
  {
    "id": 148,
    "name": "vscode_reveal_in_explorer",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Reveal current file in VS Code Explorer sidebar.",
    "args": []
  },
  {
    "id": 149,
    "name": "vscode_rename_symbol",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Rename the symbol under cursor in VS Code (F2).",
    "args": [
      "new_name"
    ]
  },
  {
    "id": 150,
    "name": "vscode_insert_line",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Insert blank line above (Ctrl+Shift+Enter) or below (Ctrl+Enter).",
    "args": [
      "direction"
    ]
  },
  {
    "id": 151,
    "name": "vscode_move_line",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Move current line up (Alt+Up) or down (Alt+Down).",
    "args": [
      "direction"
    ]
  },
  {
    "id": 152,
    "name": "vscode_select_all_occurrences",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Select all occurrences of current selection (Ctrl+Shift+L).",
    "args": []
  },
  {
    "id": 153,
    "name": "vscode_fold_code",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Fold (Ctrl+Shift+[) or unfold (Ctrl+Shift+]) code blocks.",
    "args": [
      "action"
    ]
  },
  {
    "id": 154,
    "name": "vscode_toggle_line_comment",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle line comment on selected lines (Ctrl+/).",
    "args": []
  },
  {
    "id": 155,
    "name": "vscode_toggle_block_comment",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle block comment (Ctrl+Shift+A).",
    "args": []
  },
  {
    "id": 156,
    "name": "vscode_undo",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Undo last action (Ctrl+Z).",
    "args": []
  },
  {
    "id": 157,
    "name": "vscode_redo",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Redo last undone action (Ctrl+Y).",
    "args": []
  },
  {
    "id": 158,
    "name": "vscode_git_status",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run git status in VS Code terminal.",
    "args": []
  },
  {
    "id": 159,
    "name": "vscode_git_pull",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run git pull in VS Code terminal.",
    "args": []
  },
  {
    "id": 160,
    "name": "vscode_git_log",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Show last 10 git commits in VS Code terminal.",
    "args": []
  },
  {
    "id": 161,
    "name": "vscode_new_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Create a new untitled file in VS Code (Ctrl+N).",
    "args": []
  },
  {
    "id": 162,
    "name": "vscode_open_file_by_path",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Open a specific file in VS Code by its full or relative path.",
    "args": [
      "file_path"
    ]
  },
  {
    "id": 163,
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
    "id": 164,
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
    "id": 165,
    "name": "vscode_file_stats",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Get line count, word count, functions, classes, imports for a file.",
    "args": [
      "filename"
    ]
  },
  {
    "id": 166,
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
    "id": 167,
    "name": "vscode_list_symbols",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "List all functions and classes defined in a file.",
    "args": [
      "filename"
    ]
  },
  {
    "id": 168,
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
    "id": 169,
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
    "id": 170,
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
    "id": 171,
    "name": "vscode_run_python_file",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run a Python file in VS Code terminal with python.",
    "args": [
      "filename"
    ]
  },
  {
    "id": 172,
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
    "id": 173,
    "name": "vscode_zoom",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Zoom VS Code in (Ctrl+=), out (Ctrl+-), or reset (Ctrl+0).",
    "args": [
      "direction"
    ]
  },
  {
    "id": 174,
    "name": "vscode_toggle_word_wrap",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle word wrap in VS Code editor (Alt+Z).",
    "args": []
  },
  {
    "id": 175,
    "name": "vscode_run_tests",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Run tests in VS Code terminal (pytest / npm test / etc.).",
    "args": [
      "test_command"
    ]
  },
  {
    "id": 176,
    "name": "vscode_show_problems",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open Problems panel (Ctrl+Shift+M).",
    "args": []
  },
  {
    "id": 177,
    "name": "vscode_show_output",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Open Output panel (Ctrl+Shift+U).",
    "args": []
  },
  {
    "id": 178,
    "name": "vscode_add_cursor_above",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Add cursor above current line (Ctrl+Alt+Up).",
    "args": []
  },
  {
    "id": 179,
    "name": "vscode_add_cursor_below",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Add cursor below current line (Ctrl+Alt+Down).",
    "args": []
  },
  {
    "id": 180,
    "name": "vscode_git_new_branch",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Create and switch to a new git branch.",
    "args": [
      "branch_name"
    ]
  },
  {
    "id": 181,
    "name": "vscode_git_switch_branch",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Switch to an existing git branch.",
    "args": [
      "branch_name"
    ]
  },
  {
    "id": 182,
    "name": "vscode_git_branches",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "List all git branches.",
    "args": []
  },
  {
    "id": 183,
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
    "id": 184,
    "name": "vscode_open_live_server",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-git-dev",
    "description": "Start Live Server for current HTML file (requires Live Server extension).",
    "args": []
  },
  {
    "id": 185,
    "name": "vscode_peek_definition",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Peek definition of symbol under cursor (Alt+F12).",
    "args": []
  },
  {
    "id": 186,
    "name": "vscode_go_to_definition",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Go to definition of symbol under cursor (F12).",
    "args": []
  },
  {
    "id": 187,
    "name": "vscode_trigger_intellisense",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Trigger IntelliSense/autocomplete (Ctrl+Space).",
    "args": []
  },
  {
    "id": 188,
    "name": "vscode_toggle_minimap",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Toggle the minimap via command palette.",
    "args": []
  },
  {
    "id": 189,
    "name": "vscode_change_language",
    "module": "Tools/vs_code_contoller.py",
    "categoryId": "vscode-editor",
    "description": "Change language mode of current file.",
    "args": [
      "language"
    ]
  },
  {
    "id": 190,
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
    "id": 191,
    "name": "web_scraper",
    "module": "Tools/webScrping.py",
    "categoryId": "vscode-git-dev",
    "description": "Opens Web Scraper Pro GUI for scraping + AI analysis.",
    "args": [
      "query"
    ]
  },
  {
    "id": 192,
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
    "id": 193,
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
    "id": 194,
    "name": "verify_ocr_setup",
    "module": "Tools/click_on_text.py",
    "categoryId": "vision-ocr",
    "description": "Check all OCR dependencies and run a live smoke test.",
    "args": []
  },
  {
    "id": 195,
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
    "id": 196,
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
    "id": 197,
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
    "id": 198,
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
    "id": 199,
    "name": "open_common_folder",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Quickly open common Windows folders in File Explorer by name.",
    "args": [
      "location"
    ]
  },
  {
    "id": 200,
    "name": "open_path_in_explorer",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Open any folder path in a new File Explorer window.",
    "args": [
      "path"
    ]
  },
  {
    "id": 201,
    "name": "rename_item",
    "module": "Tools/create_folder.py",
    "categoryId": "files-explorer",
    "description": "Rename a file or folder. Searches active Explorer window if base_path omitted.",
    "args": [
      "old_name",
      "new_name",
      "base_path"
    ]
  }
,
  {
    "id": 202,
    "name": "press_element",
    "module": "Tools/desktop_control.py",
    "categoryId": "windows-control",
    "description": "Press a numbered control (#N) of the active foreground window found by the Windows UI Automation scanner. In background mode it uses accessibility (Invoke/Select) without moving the mouse.",
    "args": [
      "index"
    ]
  },
  {
    "id": 203,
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
    "id": 204,
    "name": "open_bytune",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Open ByTune application.",
    "args": []
  },
  {
    "id": 205,
    "name": "bytune_play",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Play or resume ByTune music.",
    "args": []
  },
  {
    "id": 206,
    "name": "bytune_pause",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Pause ByTune music.",
    "args": []
  },
  {
    "id": 207,
    "name": "bytune_next",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Next track in ByTune.",
    "args": []
  },
  {
    "id": 208,
    "name": "bytune_previous",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Previous track in ByTune.",
    "args": []
  },
  {
    "id": 209,
    "name": "bytune_play_song",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Search and play a specific song on ByTune.",
    "args": [
      "song_name"
    ]
  },
  {
    "id": 210,
    "name": "bytune_play_liked",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Play Liked Songs playlist on ByTune.",
    "args": []
  },
  {
    "id": 211,
    "name": "bytune_search_play_quick",
    "module": "Tools/bytune.py",
    "categoryId": "media-creative",
    "description": "Search song on ByTune using Ctrl+K and play first result.",
    "args": [
      "song_name"
    ]
  },
  {
    "id": 212,
    "name": "open_vlc",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Open VLC media player.",
    "args": []
  },
  {
    "id": 213,
    "name": "vlc_play",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Play or resume VLC video/audio.",
    "args": []
  },
  {
    "id": 214,
    "name": "vlc_pause",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Pause VLC video/audio.",
    "args": []
  },
  {
    "id": 215,
    "name": "vlc_next",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Next track in VLC.",
    "args": []
  },
  {
    "id": 216,
    "name": "vlc_previous",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Previous track in VLC.",
    "args": []
  },
  {
    "id": 217,
    "name": "vlc_volume_up",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Increase VLC volume.",
    "args": []
  },
  {
    "id": 218,
    "name": "vlc_volume_down",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Decrease VLC volume.",
    "args": []
  },
  {
    "id": 219,
    "name": "vlc_fullscreen",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Toggle VLC fullscreen.",
    "args": []
  },
  {
    "id": 220,
    "name": "vlc_stop",
    "module": "Tools/vlc.py",
    "categoryId": "media-creative",
    "description": "Stop VLC playback.",
    "args": []
  },
  {
    "id": 221,
    "name": "open_discord",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Open Discord application.",
    "args": []
  },
  {
    "id": 222,
    "name": "discord_mute",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Toggle mute in Discord (Ctrl+Shift+M).",
    "args": []
  },
  {
    "id": 223,
    "name": "discord_deafen",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Toggle deafen in Discord (Ctrl+Shift+D).",
    "args": []
  },
  {
    "id": 224,
    "name": "discord_push_to_talk",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Toggle push-to-talk in Discord.",
    "args": []
  },
  {
    "id": 225,
    "name": "discord_toggle_screen_share",
    "module": "Tools/discord.py",
    "categoryId": "comms-telemetry",
    "description": "Toggle screen share in Discord.",
    "args": []
  },
  {
    "id": 226,
    "name": "open_loggy3",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Open Loggy3 application.",
    "args": []
  },
  {
    "id": 227,
    "name": "loggy3_start",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Start recording in Loggy3 using image recognition first, then keyboard shortcut.",
    "args": []
  },
  {
    "id": 228,
    "name": "loggy3_stop",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Stop recording in Loggy3 using image recognition first, then keyboard shortcut.",
    "args": []
  },
  {
    "id": 229,
    "name": "loggy3_open_sessions",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Open Sessions view in Loggy3.",
    "args": []
  },
  {
    "id": 230,
    "name": "loggy3_open_account",
    "module": "Tools/loggy3.py",
    "categoryId": "media-creative",
    "description": "Open Account settings in Loggy3.",
    "args": []
  },
  {
    "id": 231,
    "name": "open_telegram",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Open Telegram Desktop application.",
    "args": []
  },
  {
    "id": 232,
    "name": "telegram_search",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Search for chats, contacts, or messages in Telegram.",
    "args": [
      "query"
    ]
  },
  {
    "id": 233,
    "name": "telegram_send_message",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Send a message in the currently open Telegram chat.",
    "args": [
      "message"
    ]
  },
  {
    "id": 234,
    "name": "telegram_open_saved_messages",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Open Saved Messages (personal storage) in Telegram.",
    "args": []
  },
  {
    "id": 235,
    "name": "telegram_open_archived",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Open Archived Chats in Telegram.",
    "args": []
  },
  {
    "id": 236,
    "name": "telegram_navigate_next",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Navigate to next chat in Telegram (Ctrl+Tab or Alt+Down).",
    "args": []
  },
  {
    "id": 237,
    "name": "telegram_navigate_prev",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Navigate to previous chat in Telegram (Ctrl+Shift+Tab or Alt+Up).",
    "args": []
  },
  {
    "id": 238,
    "name": "telegram_reply_message",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Reply to the last message in Telegram (Ctrl+Up).",
    "args": []
  },
  {
    "id": 239,
    "name": "telegram_edit_last_message",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Edit your last sent message in Telegram (Up arrow).",
    "args": []
  },
  {
    "id": 240,
    "name": "telegram_attach_file",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Attach a file in Telegram (Ctrl+O).",
    "args": []
  },
  {
    "id": 241,
    "name": "telegram_mute_chat",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Mute/unmute current Telegram chat (Ctrl+L).",
    "args": []
  },
  {
    "id": 242,
    "name": "telegram_new_chat",
    "module": "Tools/telegram.py",
    "categoryId": "comms-telemetry",
    "description": "Start a new chat in Telegram (Ctrl+N).",
    "args": []
  }
];
