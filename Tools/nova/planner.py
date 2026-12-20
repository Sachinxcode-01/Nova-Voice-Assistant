"""Streaming planner and fast decider.

The planner streams Gemini (or an OpenAI-compatible provider such as
OpenRouter) and yields each newline-terminated atomic command while the
model is still writing. A small decider handles fast yes/no checks.
"""

from __future__ import annotations

import base64
import json
import urllib.request
from typing import Iterator, Optional

try:
    from .config import Config
except ImportError:  # run as a plain script
    from config import Config

PLANNER_PROMPT = """You are Nova, an ultra-fast Windows desktop voice and screen assistant.
Output ONLY atomic commands, one per line. Never output markdown, code fences, or explanations.
Prefer #N accessibility element IDs from the Active Window Elements list; use X Y pixel coordinates (scaled to 1280px width) only when no #N element matches.

AVAILABLE COMMANDS:
press #N                  -> Invoke or click accessibility element #N
type #N "text"            -> Focus element #N and enter text
focus #N                  -> Set keyboard focus to element #N
click X Y [left|right]    -> Click pixel coordinates (1280px coordinate space)
double X Y                -> Double-click pixel coordinates
drag X1 Y1 X2 Y2          -> Drag from (X1,Y1) to (X2,Y2)
scroll X Y DX DY          -> Scroll at (X,Y) by DY (negative = down, positive = up)
type "text"               -> Type text at current cursor focus (Unicode safe)
press key[+key]           -> Press hotkey (e.g., ctrl+t, alt+tab, enter, win+d)
hold key|mouse [button]   -> Hold a key or mouse button down
release key|mouse|all     -> Release a held key, mouse button, or everything
open "App or URL"         -> Launch a Windows app or open an https:// URL
wait MS                   -> Pause execution for MS milliseconds
say "short reply"         -> Speak a concise 1-sentence answer to the user
done "summary"            -> Mark task complete

RULES:
1. Emit one command per line so execution starts while you are still generating.
2. Never attempt to read or type into password fields without user confirmation.
3. Keep spoken `say` replies under 15 words."""

MAX_OUTPUT_TOKENS = 1024


def build_user_prompt(
    task: str,
    *,
    active_app: str = "",
    elements_text: str = "",
    app_notes_text: str = "",
) -> str:
    parts = []
    if active_app:
        parts.append(f"Active App: {active_app}")
    if elements_text:
        parts.append(elements_text)
    else:
        parts.append("Active Window Elements: none available; use pixel coordinates.")
    if app_notes_text:
        parts.append(app_notes_text)
    parts.append(f"User request: {task}")
    return "\n\n".join(parts)


class Planner:
    """Streams atomic command lines from Gemini or OpenRouter."""

    def __init__(self, cfg: Config):
        self.cfg = cfg

    def has_key(self) -> bool:
        return bool(self.cfg.gemini_api_key or self.cfg.openrouter_api_key)

    def stream_commands(
        self,
        task: str,
        *,
        active_app: str = "",
        elements_text: str = "",
        app_notes_text: str = "",
        frame_jpeg: Optional[bytes] = None,
        abort_event=None,
    ) -> Iterator[str]:
        user_prompt = build_user_prompt(
            task,
            active_app=active_app,
            elements_text=elements_text,
            app_notes_text=app_notes_text,
        )
        if self.cfg.gemini_api_key:
            yield from self._stream_gemini(user_prompt, frame_jpeg, abort_event)
        elif self.cfg.openrouter_api_key:
            yield from self._stream_openrouter(user_prompt, frame_jpeg, abort_event)
        else:
            raise RuntimeError(
                "No API key found. Set GEMINI_API_KEY or OPENROUTER_API_KEY in nova/.env"
            )

    # ------------------------------------------------------------------
    @staticmethod
    def _split_lines(chunks: Iterator[str], abort_event=None) -> Iterator[str]:
        buffer = ""
        for chunk in chunks:
            if abort_event is not None and abort_event.is_set():
                return
            if not chunk:
                continue
            buffer += chunk
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                line = line.strip()
                if line:
                    yield line
        tail = buffer.strip()
        if tail:
            yield tail

    def _stream_gemini(
        self, user_prompt: str, frame_jpeg: Optional[bytes], abort_event=None
    ) -> Iterator[str]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.cfg.gemini_api_key)
        contents: list = [user_prompt]
        if frame_jpeg:
            contents.append(
                types.Part.from_bytes(data=frame_jpeg, mime_type="image/jpeg")
            )
        config = types.GenerateContentConfig(
            system_instruction=PLANNER_PROMPT,
            temperature=0.2,
            max_output_tokens=MAX_OUTPUT_TOKENS,
        )
        stream = client.models.generate_content_stream(
            model=self.cfg.model,
            contents=contents,
            config=config,
        )

        def chunks() -> Iterator[str]:
            for chunk in stream:
                text = getattr(chunk, "text", None)
                if text:
                    yield text

        yield from self._split_lines(chunks(), abort_event)

    def _stream_openrouter(
        self, user_prompt: str, frame_jpeg: Optional[bytes], abort_event=None
    ) -> Iterator[str]:
        content: list = [{"type": "text", "text": user_prompt}]
        if frame_jpeg:
            b64 = base64.b64encode(frame_jpeg).decode("ascii")
            content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
                }
            )
        payload = {
            "model": self.cfg.model,
            "stream": True,
            "temperature": 0.2,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "messages": [
                {"role": "system", "content": PLANNER_PROMPT},
                {"role": "user", "content": content},
            ],
        }
        url = self.cfg.openrouter_base_url.rstrip("/") + "/chat/completions"
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.cfg.openrouter_api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        def chunks() -> Iterator[str]:
            with urllib.request.urlopen(request, timeout=90) as response:
                for raw in response:
                    if abort_event is not None and abort_event.is_set():
                        return
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        obj = json.loads(data)
                        delta = obj["choices"][0].get("delta", {})
                        text = delta.get("content") or ""
                    except (ValueError, KeyError, IndexError, TypeError):
                        continue
                    if text:
                        yield text

        yield from self._split_lines(chunks(), abort_event)


class FastDecider:
    """Fast bounded yes/no checks for quick judgments."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._client = None

    @staticmethod
    def is_addressed_to_nova(text: str) -> bool:
        """Local fallback: is this short utterance a command for Nova?"""
        low = " ".join((text or "").lower().split())
        if not low:
            return False
        if low in {"thank you", "thanks", "okay", "ok", "hmm", "mm", "yes", "no"}:
            return False
        return True

    def answer_yes_no(self, question: str, frame_jpeg: Optional[bytes] = None) -> Optional[bool]:
        """Ask a bounded question. Returns True/False, or None when unsure."""
        if not self.cfg.gemini_api_key:
            return None
        try:
            from google import genai
            from google.genai import types

            if self._client is None:
                self._client = genai.Client(api_key=self.cfg.gemini_api_key)
            contents: list = [
                question.strip() + "\nAnswer with one word: yes or no."
            ]
            if frame_jpeg:
                contents.append(
                    types.Part.from_bytes(data=frame_jpeg, mime_type="image/jpeg")
                )
            response = self._client.models.generate_content(
                model=self.cfg.decider_model,
                contents=contents,
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    max_output_tokens=4,
                ),
            )
            answer = (getattr(response, "text", "") or "").strip().lower()
            if answer.startswith("yes"):
                return True
            if answer.startswith("no"):
                return False
            return None
        except Exception:
            return None
