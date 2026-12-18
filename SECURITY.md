# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `5.0.x` | Yes |
| `< 5.0` | No |

---

## Reporting a Vulnerability

Please **do not** report security vulnerabilities through public GitHub issues.

If you discover a security vulnerability in Nova Voice Assistant (including issues involving the DPAPI vault, NTFS permissions, loopback bridge, token server, or desktop automation tools):

- **GitHub Private Vulnerability Reporting:** Use the **Security → Advisories → Report a vulnerability** flow on [`Sachinxcode-01/Nova-Voice-Assistant`](https://github.com/Sachinxcode-01/Nova-Voice-Assistant/security/advisories/new) if enabled.
- **Direct Email:** Send a report to `kalinganavarsachin@gmail.com` with steps to reproduce, affected files/versions, and potential impact.

You can expect an acknowledgment within a reasonable timeframe and coordinated disclosure before details are published.

---

## Security Architecture & Secrets Handling

Nova Voice Assistant is designed around local-first Windows security controls (see [`nova_ui/SECURITY_NOTICE.txt`](nova_ui/SECURITY_NOTICE.txt)):

1. **Windows DPAPI Secret Vault (`nova_ui/security_vault.py`):**
   API keys (`GOOGLE_API_KEY`, `GROQ_API_KEY`, etc.) are encrypted at rest via Windows `CryptProtectData` bound to the active user SID in `%LOCALAPPDATA%\NovaVoiceAssistant\vault.dpapi`.
2. **User-Only NTFS ACLs:**
   `%LOCALAPPDATA%\NovaVoiceAssistant` is hardened via `icacls` so other local Windows accounts cannot read user secrets, voiceprints, or logs.
3. **Loopback-Only Bridge (`nova_ui/token_server.py`):**
   The HTTP + WebSocket bridge binds strictly to `127.0.0.1` with `Host` and `Origin` allowlist checks, `Cache-Control: no-store` on sensitive endpoints, and optional Owner Lock (`X-Nova-Owner-Key`).
4. **Never Commit Secrets:**
   `.env`, `nova_ui/livekit.env`, `vault.dpapi`, `voice.json`, `voiceprint_profile.json`, and `memory.json` are excluded in [`.gitignore`](.gitignore). Never commit personal API keys or LiveKit secrets—only `.env.example` and `nova_ui/livekit.env.example` belong in version control.
   For prebuilt Windows releases, verify the SHA-256 checksum published with each release in [README.md](README.md).
