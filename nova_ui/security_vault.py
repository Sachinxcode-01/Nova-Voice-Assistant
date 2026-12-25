#!/usr/bin/env python3
"""
Windows DPAPI Encrypted Secret Vault & NTFS ACL Hardening for Nova Assistant.

- Encrypts API keys and credentials using Windows Data Protection API (DPAPI),
  cryptographically bound to the active Windows user account (SID).
- Restricts %LOCALAPPDATA%\\NovaAssistant directory permissions to the current
  user only (no inheritance from shared or elevated profiles).
- Writes structured security audit events to %LOCALAPPDATA%\\NovaAssistant\\logs\\security.log.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess
import time
from pathlib import Path
from typing import Dict

_DPAPI_ENTROPY = b"NovaAssistant::DPAPI::v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1

SECRET_KEYS = frozenset(
    {
        "GOOGLE_API_KEY",
        "GROQ_API_KEY",
        "TAVILY_API_KEY",
        "OPENROUTER_API_KEY",
        "DEEPSEEK_API_KEY",
        "ZAI_API_KEY",
        "MINIMAX_API_KEY",
        "ATLASCLOUD_API_KEY",
        "LIVEKIT_URL",
        "LIVEKIT_API_KEY",
        "LIVEKIT_API_SECRET",
        "LIVEKIT_TOKEN_AUTH",
        "NOVA_OWNER_KEY",
        "YOUTUBE_API_KEY",
        "CRICKETDATA_API_KEY",
        "GMAIL_ID",
        "APP_PASS",
        "GMAIL_ADDRESS",
        "GMAIL_APP_PASSWORD",
        "GOOGLE_CALENDAR_ICS",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "MISTRAL_API_KEY",
        "NVIDIA_API_KEY",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_OWNER_ID",
        "WHATSAPP_OWNER_NUMBER",
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
    }
)

_ACL_HARDENED: set[str] = set()


def get_default_data_dir() -> str:
    return os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "NovaVoiceAssistant")


def is_secret_key(key: str) -> bool:
    k = (key or "").strip().upper()
    if k in SECRET_KEYS:
        return True
    return any(tok in k for tok in ("API_KEY", "SECRET", "PASSWORD", "APP_PASS", "OWNER_KEY", "_ICS"))


def harden_directory_acl(directory: str) -> None:
    """Lock directory permissions down to the current Windows user only."""
    if os.name != "nt" or not directory:
        return
    norm = os.path.normpath(directory)
    if norm in _ACL_HARDENED:
        return
    try:
        os.makedirs(norm, exist_ok=True)
        user = os.environ.get("USERNAME", "").strip()
        domain = os.environ.get("USERDOMAIN", "").strip()
        principal = f"{domain}\\{user}" if (domain and user) else user
        if not principal:
            return
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(
            ["icacls", norm, "/inheritance:r", "/grant:r", f"{principal}:(OI)(CI)F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=3,
            creationflags=creationflags,
        )
        if res.returncode == 0:
            _ACL_HARDENED.add(norm)
    except Exception:
        pass


def dpapi_available() -> bool:
    if os.name != "nt":
        return False
    try:
        import win32crypt  # noqa: F401
        return True
    except Exception:
        return False


def _dpapi_protect(raw: bytes) -> bytes:
    import win32crypt

    return win32crypt.CryptProtectData(
        raw,
        "NovaAssistantVault",
        _DPAPI_ENTROPY,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
    )


def _dpapi_unprotect(blob: bytes) -> bytes:
    import win32crypt

    _desc, plain = win32crypt.CryptUnprotectData(
        blob,
        _DPAPI_ENTROPY,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
    )
    return plain


def _vault_path(data_dir: str | None = None) -> str:
    base = data_dir or get_default_data_dir()
    return os.path.join(base, "vault.dpapi")


def _load_vault_strict(data_dir: str | None = None) -> tuple[Dict[str, str], bool]:
    """Return (secrets, ok). ok=False only when an existing non-empty vault failed to decrypt."""
    path = _vault_path(data_dir)
    if not os.path.isfile(path) or not dpapi_available():
        return {}, True
    try:
        raw_b64 = Path(path).read_text(encoding="utf-8").strip()
        if not raw_b64:
            return {}, True
        blob = base64.b64decode(raw_b64)
        plain = _dpapi_unprotect(blob)
        data = json.loads(plain.decode("utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items() if k and v}, True
        return {}, False
    except Exception:
        return {}, False


def load_vault_secrets(data_dir: str | None = None) -> Dict[str, str]:
    """Decrypt and return all secrets stored in vault.dpapi."""
    data, _ok = _load_vault_strict(data_dir)
    return data


def save_vault_secrets(updates: Dict[str, str], data_dir: str | None = None) -> bool:
    """Merge secret key/value pairs into the DPAPI-encrypted vault."""
    if not updates or not dpapi_available():
        return False
    base = data_dir or get_default_data_dir()
    harden_directory_acl(base)

    existing, ok = _load_vault_strict(base)
    if not ok:
        # Never overwrite an unreadable existing vault and destroy saved keys.
        return False
    for k, v in updates.items():
        ks = str(k).strip()
        vs = str(v).strip()
        if ks and vs:
            existing[ks] = vs

    payload = json.dumps(existing, ensure_ascii=False).encode("utf-8")
    blob = _dpapi_protect(payload)
    encoded = base64.b64encode(blob).decode("ascii")

    path = _vault_path(base)
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fh:
        fh.write(encoded)
    os.replace(tmp_path, path)
    return True


def migrate_plaintext_env_secrets(env_path: str, data_dir: str | None = None) -> int:
    """
    Move any secret keys out of a plaintext .env file into the DPAPI vault.
    Returns count of migrated keys. Non-secret settings remain in .env.
    """
    if not env_path or not os.path.isfile(env_path) or not dpapi_available():
        return 0
    try:
        lines = Path(env_path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return 0

    to_migrate: Dict[str, str] = {}
    kept_lines: list[str] = []

    for line in lines:
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, _, v = s.partition("=")
            key = k.strip()
            val = v.strip().strip('"').strip("'")
            if is_secret_key(key) and val:
                to_migrate[key] = val
                continue
        kept_lines.append(line)

    if not to_migrate:
        return 0

    if not save_vault_secrets(to_migrate, data_dir=data_dir):
        return 0

    try:
        header = "# Non-secret preferences only; API keys are stored encrypted in vault.dpapi\n"
        body = "\n".join(kept_lines).strip()
        content = header + (body + "\n" if body else "")
        Path(env_path).write_text(content, encoding="utf-8")
    except OSError:
        pass
    return len(to_migrate)


_MODEL_ENV_KEYS = (
    "GOOGLE_API_KEY",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "TAVILY_API_KEY",
    "OPENROUTER_API_KEY",
    "DEEPSEEK_API_KEY",
    "ZAI_API_KEY",
    "MINIMAX_API_KEY",
    "ATLASCLOUD_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "MISTRAL_API_KEY",
    "NVIDIA_API_KEY",
    "YOUTUBE_API_KEY",
    "CRICKETDATA_API_KEY",
    "GOOGLE_MAPS_API_KEY",
    "LIVEKIT_URL",
    "LIVEKIT_API_KEY",
    "LIVEKIT_API_SECRET",
    "LIVEKIT_TOKEN_ENDPOINT",
    "LIVEKIT_TOKEN_AUTH",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_OWNER_ID",
    "WHATSAPP_OWNER_NUMBER",
    "WHATSAPP_ACCESS_TOKEN",
    "WHATSAPP_PHONE_NUMBER_ID",
    "WHATSAPP_VERIFY_TOKEN",
    "WHATSAPP_APP_SECRET",
    "GMAIL_ID",
    "APP_PASS",
    "GMAIL_ADDRESS",
    "GMAIL_APP_PASSWORD",
    "GOOGLE_CALENDAR_ICS",
    "NOVA_HOME_CITY",
    "OPENROUTER_VISION_MODEL",
    "GEMINI_VISION_MODEL",
    "OLLAMA_HOST",
    "OLLAMA_VISION_MODEL",
    "SCREEN_VISION_PROVIDER",
    "NOVA_GEMINI_MODEL",
    "NOVA_VOICE",
    "NOVA_NAME",
    "NOVA_CREATOR",
    "NOVA_OWNER",
    "NOVA_CALL_USER",
    "NOVA_REPLIES",
    "NOVA_WAKE_WORD",
    "NOVA_BARGE_IN",
    "NOVA_PAUSE_MS",
    "NOVA_OWNER_LOCK",
    "NOVA_OWNER_KEY",
    "USER_NAME",
    "LAN",
)


def read_windows_registry_env(keys: tuple[str, ...] = _MODEL_ENV_KEYS) -> Dict[str, str]:
    """Read User & System environment variables directly from Windows Registry."""
    if os.name != "nt":
        return {}
    out: Dict[str, str] = {}
    try:
        import winreg

        hives = (
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
            (winreg.HKEY_CURRENT_USER, r"Environment"),
        )
        wanted = set(keys)
        for root_hive, subkey in hives:
            try:
                with winreg.OpenKey(root_hive, subkey, 0, winreg.KEY_READ) as k:
                    idx = 0
                    while True:
                        try:
                            name, val, _vtype = winreg.EnumValue(k, idx)
                            idx += 1
                            if name in wanted and isinstance(val, str) and val.strip():
                                out[name] = os.path.expandvars(val.strip())
                        except OSError:
                            break
            except OSError:
                pass
    except Exception:
        pass
    return out


def refresh_windows_env(keys: tuple[str, ...] = _MODEL_ENV_KEYS) -> Dict[str, str]:
    """Sync Windows System/User registry environment variables into os.environ."""
    reg_vals = read_windows_registry_env(keys)
    for k, v in reg_vals.items():
        if v:
            os.environ[k] = v
    return reg_vals


def get_or_create_device_id(data_dir: str | None = None) -> str:
    """Return a stable per-machine ID so shared LiveKit projects never collide rooms."""
    import uuid

    base = data_dir or get_default_data_dir()
    harden_directory_acl(base)
    id_file = os.path.join(base, "device_id")
    try:
        if os.path.isfile(id_file):
            val = Path(id_file).read_text(encoding="utf-8").strip()
            if val and len(val) >= 6:
                return val
    except OSError:
        pass
    new_id = uuid.uuid4().hex[:10]
    try:
        os.makedirs(base, exist_ok=True)
        Path(id_file).write_text(new_id, encoding="utf-8")
    except OSError:
        pass
    return new_id


def audit_security_event(event: str, detail: str = "", data_dir: str | None = None) -> None:
    """Append a structured security event to %LOCALAPPDATA%\\NovaAssistant\\logs\\security.log."""
    try:
        base = data_dir or get_default_data_dir()
        log_dir = os.path.join(base, "logs")
        harden_directory_acl(base)
        os.makedirs(log_dir, exist_ok=True)
        log_path = os.path.join(log_dir, "security.log")
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        safe_detail = (detail or "").replace("\r", " ").replace("\n", " ")[:400]
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(f"[{ts}] {event} | {safe_detail}\n")
    except Exception:
        pass
