# -*- mode: python ; coding: utf-8 -*-
# =============================================================================
#  nova.spec  —  PyInstaller build spec for NovaVoiceAssistant.exe  (one-folder)
# -----------------------------------------------------------------------------
#  Build (on Windows, from the project root):
#       py -m venv .venv && .venv\Scripts\activate
#       pip install -r requirements.txt pyinstaller
#       pyinstaller nova_ui\nova.spec --noconfirm
#  Output:  dist\NovaVoiceAssistant\NovaVoiceAssistant.exe
#
#  IMPORTANT NOTES
#  * PyInstaller cannot cross-compile. Build this ON the OS you ship to (Windows).
#  * agent.py / prompts.py / Tools/ are shipped UNMODIFIED as data files and run
#    via runpy at launch — this spec never edits them. Their import graph is
#    pulled in through hiddenimports below so the frozen app has every dependency.
#  * pytesseract needs the external Tesseract-OCR *binary* (installed separately);
#    it is NOT bundled here. OCR tools degrade gracefully if it is absent.
# =============================================================================

import os
import shutil
import subprocess
from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

# --- optional Authenticode code signing (Windows) ----------------------------
# Set ONE of:
#   NOVA_SIGN_PFX (+ optional NOVA_SIGN_PASS)  -> path to EV/OV .pfx certificate
#   NOVA_SIGN_THUMBPRINT                       -> SHA-1 thumbprint in Windows Cert Store
# Optional:
#   NOVA_SIGN_TIMESTAMP   (default: http://timestamp.digicert.com)
#   NOVA_CODESIGN_IDENTITY (macOS / PyInstaller codesign_identity param)
CODESIGN_IDENTITY = os.environ.get("NOVA_CODESIGN_IDENTITY", "").strip() or None
SIGN_PFX = os.environ.get("NOVA_SIGN_PFX", "").strip()
SIGN_PASS = os.environ.get("NOVA_SIGN_PASS", "").strip()
SIGN_THUMBPRINT = os.environ.get("NOVA_SIGN_THUMBPRINT", "").strip()
SIGN_TIMESTAMP = os.environ.get("NOVA_SIGN_TIMESTAMP", "http://timestamp.digicert.com").strip()


def _sign_windows_exe(exe_path):
    """Sign a built Windows executable with signtool.exe when a cert is configured."""
    if os.name != "nt" or (not SIGN_PFX and not SIGN_THUMBPRINT):
        return
    if not os.path.isfile(exe_path):
        print("nova.spec: skip signing (not found):", exe_path)
        return
    signtool = shutil.which("signtool")
    if not signtool:
        print("nova.spec: WARN signing env var set, but signtool.exe not found on PATH — leaving unsigned")
        return
    cmd = [signtool, "sign", "/fd", "SHA256", "/tr", SIGN_TIMESTAMP, "/td", "SHA256"]
    if SIGN_PFX:
        cmd += ["/f", SIGN_PFX]
        if SIGN_PASS:
            cmd += ["/p", SIGN_PASS]
    else:
        cmd += ["/sha1", SIGN_THUMBPRINT]
    cmd.append(exe_path)
    res = subprocess.run(cmd, check=False)
    if res.returncode == 0:
        print("nova.spec: signed", exe_path)
    else:
        print("nova.spec: WARN signtool failed with code", res.returncode, "for", exe_path)

# --- console vs silent -------------------------------------------------------
# Default is True so your FIRST build shows a console and you can see any
# startup errors. For the silent, zero-window PRODUCTION build, don't edit this
# file — just build with the env var set:
#       set NOVA_CONSOLE=0   &&   pyinstaller nova_ui\nova.spec --noconfirm
#   (or)  build.bat --silent
# Any of {0,false,no,off} turns the console off.
CONSOLE = os.environ.get("NOVA_CONSOLE", "0").strip().lower() not in ("0", "false", "no", "off")
BUNDLE_NAME = os.environ.get("NOVA_BUNDLE_NAME", "NovaVoiceAssistant").strip() or "NovaVoiceAssistant"
print("nova.spec: bundle =", BUNDLE_NAME, "| console window =", CONSOLE, "(set NOVA_CONSOLE=1 only for debugging)")

# --- paths (SPECPATH is the folder that contains this .spec, i.e. nova_ui) ----
NOVA_UI = SPECPATH
ROOT    = os.path.dirname(NOVA_UI)

# --- app icon: prefer nova_ui\nova.ico, fall back to the project's assets -----
def _find_icon():
    for p in (
        os.path.join(NOVA_UI, "nova.ico"),
        os.path.join(ROOT, "assets", "icon_nova.ico"),
        os.path.join(ROOT, "assets", "icon2.ico"),
    ):
        if os.path.exists(p):
            print("nova.spec: using icon", p)
            return p
    print("nova.spec: no .ico found — building with default PyInstaller icon")
    return None

# --- collect heavy / native third-party packages defensively -----------------
datas, binaries, hiddenimports = [], [], []

def pull(pkg):
    """collect_all a package (skipping test suites/dev bloat) without failing if absent."""
    global datas, binaries, hiddenimports
    try:
        datas += collect_data_files(
            pkg,
            excludes=[
                "**/tests/**",
                "**/test/**",
                "**/__pycache__/**",
                "**/*.pyi",
                "**/*.c",
                "**/*.h",
                "**/*.lib",
                "**/*.md",
            ],
        )
        binaries += collect_dynamic_libs(pkg)
        hiddenimports += collect_submodules(
            pkg,
            filter=lambda name: ".tests" not in name and not name.endswith(".test"),
        )
        print("nova.spec: collected", pkg)
    except Exception as exc:
        print("nova.spec: skip", pkg, "->", exc)

for pkg in [
    # --- LiveKit voice stack + Google realtime model + GenAI ---
    "livekit", "livekit.agents", "livekit.plugins.google",
    "google.genai", "google.auth", "google.api_core",
    # --- media / vision / docs used across Tools/ ---
    "cv2", "numpy", "PIL", "pandas", "reportlab", "pdfplumber", "pdfminer",
    "docx", "feedparser", "mss", "openpyxl",
    # --- Windows automation / audio / system ---
    "comtypes", "pycaw", "screen_brightness_control", "psutil", "sounddevice",
    "pyautogui", "pygetwindow", "pyperclip", "pytesseract", "pywinauto", "winrt",
    # --- model / net clients ---
    "ollama", "aiohttp", "requests", "httpx", "certifi", "dotenv",
    # --- calendar / Voice ID / optional browser automation ---
    "icalendar", "recurring_ical_events", "onnxruntime", "playwright",
    # --- local RAG (LanceDB + FastEmbed + PyMuPDF + watchdog) & optional Telegram ---
    "lancedb", "fastembed", "fitz", "pymupdf", "watchdog", "pyarrow", "telegram",
    # --- live cricket fallback ---
    "espncricinfo",
]:
    pull(pkg)

# Every module the backend imports at runtime (agent.py is run via runpy, so its
# imports must be forced in here). collect_submodules grabs all of Tools/*.
hiddenimports += ["agent", "prompts", "tools", "instant_router", "safety_gate", "singing_engine", "win32_input", "win32_polling", "token_server", "win32_overlay", "security_vault", "diagnostics_log", "wake_engine"]
hiddenimports += collect_submodules("Tools")
hiddenimports += [
    # Explicit (also collected by collect_submodules above for build completeness).
    "Tools.screen_peeler",
    "Tools.wormhole_tunnel",
    "Tools.smart_dropzone",
]
hiddenimports += [
    # pywin32 bits commonly missed by static analysis
    "win32api", "win32con", "win32gui", "win32process", "win32clipboard",
    "win32com", "pythoncom", "pywintypes",
    # misc
    "encodings.idna",
]

# Ship the backend sources + UI as data so the launcher can run/serve them
# WITHOUT importing (and thus without modifying) them.
def data(src, dst="."):
    if os.path.exists(src):
        datas.append((src, dst))
    else:
        print("nova.spec: WARNING missing data path:", src)

data(os.path.join(NOVA_UI, "dist"), "dist")
data(os.path.join(NOVA_UI, "index.html"))
data(os.path.join(NOVA_UI, "vendor"), "vendor")
data(os.path.join(NOVA_UI, "token_server.py"))
data(os.path.join(NOVA_UI, "diagnostics_log.py"))
data(os.path.join(NOVA_UI, "wake_engine.py"))
data(os.path.join(NOVA_UI, "win32_overlay.py"))
data(os.path.join(NOVA_UI, "security_vault.py"))
data(os.path.join(ROOT,    "agent.py"))
data(os.path.join(ROOT,    "prompts.py"))
data(os.path.join(ROOT,    "tools.py"))
data(os.path.join(ROOT,    "instant_router.py"))
data(os.path.join(ROOT,    "safety_gate.py"))
data(os.path.join(ROOT,    "singing_engine.py"))
data(os.path.join(ROOT,    "win32_input.py"))
data(os.path.join(ROOT,    "win32_polling.py"))
_tools_dir = os.path.join(ROOT, "Tools")
for _dirpath, _dirnames, _filenames in os.walk(_tools_dir):
    _dirnames[:] = [d for d in _dirnames if d != "__pycache__"]
    for _fn in _filenames:
        if _fn.endswith((".pyc", ".pyo", ".log")):
            continue
        _src = os.path.join(_dirpath, _fn)
        _rel = os.path.relpath(_dirpath, ROOT)
        datas.append((_src, _rel))
data(os.path.join(ROOT,    "assets"), "assets")   # icons + any bundled art
# Public builds do NOT bundle livekit.env (use LIVEKIT_TOKEN_ENDPOINT so
# LIVEKIT_API_SECRET never ships inside the installer). For a private personal
# build only, set NOVA_BUNDLE_LIVEKIT_ENV=1 before running PyInstaller.
if os.environ.get("NOVA_BUNDLE_LIVEKIT_ENV", "0").strip().lower() in ("1", "true", "yes"):
    print("nova.spec: WARN bundling livekit.env (private/personal build only)")
    data(os.path.join(NOVA_UI, "livekit.env"))
else:
    print("nova.spec: livekit.env NOT bundled (configure LIVEKIT_TOKEN_ENDPOINT or user LiveKit keys)")

# Guard against bundling personal secrets, profiles, memories, logs, or unused dev/GPU bloat.
_FORBIDDEN_DATA_NAMES = frozenset({".env", "voice.json", "memory.json", "vault.dpapi", "user_preferences.json"})
_BLOAT_EXTS = (".pyi", ".lib", ".c", ".h", ".md", ".map", ".pdb")
_OPTIONAL_ML_DIRS = frozenset({
    "torch", "torchaudio", "torchvision", "transformers",
    "huggingface_hub", "safetensors", "numba", "llvmlite",
    "librosa", "sklearn", "rotary_embedding_torch",
    "hf_xet", "tokenizers", "botocore", "boto3", "s3transfer",
})
_OPTIONAL_GPU_DLLS = frozenset({
    "onnxruntime_providers_cuda.dll",
    "onnxruntime_providers_tensorrt.dll",
})
def _keep_bundle_entry(src, dst):
    norm = src.replace("/", "\\").lower()
    dst_norm = dst.replace("/", "\\").lower()
    base = os.path.basename(norm)
    if base in _FORBIDDEN_DATA_NAMES or base.endswith(".log") or base in _OPTIONAL_GPU_DLLS:
        return False
    parts = norm.split("\\")
    dst_parts = dst_norm.split("\\")
    if "voiceprint" in parts or "__pycache__" in parts:
        return False
    # Keep singing_engine's optional GPU/ML stack out of the core desktop bundle (CPU onnxruntime stays).
    if any(p in _OPTIONAL_ML_DIRS or p.startswith(("torch-", "torchaudio-", "torchvision-")) for p in dst_parts):
        return False
    if base.endswith(_BLOAT_EXTS):
        return False
    # Unused OpenCV Haar cascades (~9.3 MB) and Playwright trace viewer UI (~3.8 MB)
    if "\\cv2\\data\\haarcascade" in norm or "\\playwright\\driver\\package\\lib\\vite\\" in norm:
        return False
    return True

datas = [(src, dst) for (src, dst) in datas if _keep_bundle_entry(src, dst)]

block_cipher = None

a = Analysis(
    [os.path.join(NOVA_UI, "nova_launcher.py")],
    pathex=[ROOT, NOVA_UI],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "PyQt5", "PyQt6", "PySide2", "PySide6",
        "matplotlib", "scipy", "IPython", "jupyter", "notebook",
        "torch", "torchaudio", "torchvision", "transformers",
        "huggingface_hub", "safetensors", "numba", "llvmlite",
        "librosa", "sklearn", "rotary_embedding_torch",
        "hf_xet", "tokenizers", "botocore", "boto3", "s3transfer",
        "tensorflow", "pytest", "ruff", "sphinx",
        # Keep doctest: pyrect (imported by pygetwindow / Tools.manage_windows) imports it at top level.
        "pydoc", "lib2to3", "test", "unittest.test",
        "pandas.tests", "numpy.tests", "numpy.f2py.tests", "google.genai.tests",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Re-filter a.datas and a.binaries after Analysis so hook-added bloat and
# optional GPU/ML wheels (e.g. torch CUDA DLLs, onnxruntime CUDA provider) are dropped.
# Analysis TOC tuples are (dest_name, src_path, typecode).
a.datas = [entry for entry in a.datas if _keep_bundle_entry(entry[1], entry[0])]
a.binaries = [entry for entry in a.binaries if _keep_bundle_entry(entry[1], entry[0])]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=BUNDLE_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=CONSOLE,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=CODESIGN_IDENTITY,
    entitlements_file=None,
    icon=_find_icon(),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=BUNDLE_NAME,
)

# Sign the assembled EXE when NOVA_SIGN_PFX or NOVA_SIGN_THUMBPRINT is set.
_sign_windows_exe(os.path.join(DISTPATH, BUNDLE_NAME, f"{BUNDLE_NAME}.exe"))
