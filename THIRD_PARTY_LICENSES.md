# Third-Party Licenses & Notices

Nova Voice Assistant is licensed under the [MIT License](LICENSE). This project uses and bundles third-party open-source packages and tools, each governed by its own license.

---

## Python Dependencies (`requirements.txt`)

| Package | Version | License |
| --- | --- | --- |
| `aiohttp` | 3.13.5 | Apache-2.0 AND MIT |
| `feedparser` | 6.0.12 | BSD-2-Clause |
| `google-genai` | 2.5.0 | Apache-2.0 |
| `livekit` | 1.1.8 | Apache-2.0 |
| `livekit-agents` | 1.5.11 | Apache-2.0 |
| `livekit-plugins-google` | 1.5.11 | Apache-2.0 |
| `mistralai` | 2.4.5 | Apache-2.0 |
| `mss` | 10.2.0 | MIT |
| `ollama` | 0.6.2 | MIT |
| `opencv-python` | 4.13.0.92 | Apache-2.0 |
| `openpyxl` | 3.1.5 | MIT |
| `pandas` | 2.3.3 | BSD-3-Clause |
| `pdfplumber` | 0.11.9 | MIT |
| `Pillow` | 12.2.0 | MIT-CMU |
| `psutil` | 7.2.2 | BSD-3-Clause |
| `pyautogui` | 0.9.54 | BSD |
| `pycaw` | 20251023 | MIT |
| `PyGetWindow` | 0.0.9 | BSD |
| `pyinstaller` | 6.20.0 | GPL-2.0-or-later WITH Bootloader-exception (permits distributing non-GPL / MIT frozen binaries) |
| `pyperclip` | 1.11.0 | BSD |
| `pytesseract` | 0.3.13 | Apache-2.0 |
| `python-docx` | 1.2.0 | MIT |
| `python-dotenv` | 1.2.2 | BSD-3-Clause |
| `pywin32` | 311 | PSF-2.0 |
| `pywinauto` | 0.6.9 | BSD-3-Clause |
| `reportlab` | 4.5.1 | BSD |
| `requests` | 2.34.2 | Apache-2.0 |
| `screen-brightness-control` | 0.27.1 | MIT |
| `winrt-runtime` & `winrt-Windows.*` | 3.2.1 | MIT |

---

## Frontend & UI Dependencies (`nova_ui/package.json` & `nova_ui/vendor/`)

| Package | Version | License |
| --- | --- | --- |
| `@mediapipe/tasks-vision` | 0.10.35 | Apache-2.0 |
| `@tailwindcss/vite` | 4.3.5 | MIT |
| `@tauri-apps/api` | 2.13.0 | Apache-2.0 OR MIT |
| `@tauri-apps/cli` | 2.13.1 | Apache-2.0 OR MIT |
| `@types/three` | 0.175.0 | MIT |
| `livekit-client` (also vendored in `nova_ui/vendor/livekit-client.umd.min.js`) | 2.26.3 | Apache-2.0 |
| `lucide-solid` | 0.487.0 | ISC |
| `solid-js` | 1.9.21 | MIT |
| `tailwindcss` | 4.3.5 | MIT |
| `three` (also vendored in `nova_ui/vendor/three.min.js`) | 0.175.0 | MIT |
| `typescript` | 5.9.3 | Apache-2.0 |
| `vite` | 6.4.6 | MIT |
| `vite-plugin-solid` | 2.11.17 | MIT |

---

## External Tools & Cloud Services

- **Tesseract OCR** (optional external Windows binary for `Tools/click_on_text.py` and OCR fallback): Apache-2.0 (<https://github.com/UB-Mannheim/tesseract/wiki>).
- **Inno Setup 6** (build-time Windows installer compiler for `nova_ui/installer.iss`): Inno Setup License (<https://jrsoftware.org/files/is/license.txt>).
- **Google Gemini API, LiveKit Cloud, Groq, Mistral, and Ollama**: Subject to each provider's respective Terms of Service and model licenses. Users supply their own API keys.
