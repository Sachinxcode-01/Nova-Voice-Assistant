"""Nova global safety gate.

* Double ``Esc`` inside 1.0 s sets ``ABORT_EVENT``, releases held modifier
  keys, runs abort callbacks (the agent stops LiveKit playback) and
  publishes the state to the bridge/UI.
* 4 modes: ``dry-run``, ``background`` (default), ``drive`` and ``guide``.
  In ``drive`` mode a real mouse move or key press aborts the running task
  and gives control back to the user.
* High-risk tools call ``require_confirmation()`` (voice "yes"/"no" or
  the UI Allow/Deny buttons) before they act.

Shared state is written to ``%LOCALAPPDATA%/NovaVoiceAssistant/safety_state.json``
and posted to the local bridge (``/agent/event``) so ``nova_ui`` and
``app_gui.py`` can show the active mode, target window and indicators.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import re
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

MODES = ("dry-run", "background", "drive", "guide")
REMOTE_APPROVAL_REQUIRED_ACTIONS = frozenset(
    {
        "shutdown",
        "restart",
        "lock_pc",
        "delete_file",
        "run_terminal",
        "send_file",
    }
)


def classify_remote_risk(action: str) -> str:
    """Return 'APPROVAL_REQUIRED' for high-risk remote PC actions, else 'ALLOWED'."""
    key = (action or "").strip().lower().replace("-", "_").replace(" ", "_")
    return "APPROVAL_REQUIRED" if key in REMOTE_APPROVAL_REQUIRED_ACTIONS else "ALLOWED"
MODE_LABELS = {
    "dry-run": "Dry-Run",
    "background": "Background",
    "drive": "Drive",
    "guide": "Guide",
}
KILL_WINDOW_S = 1.0
TAKEOVER_MOVE_PX = 8
BRIDGE_URL = os.getenv("NOVA_BRIDGE_URL", "http://127.0.0.1:8787").rstrip("/")
MODIFIER_KEYS = (
    "ctrl",
    "ctrlleft",
    "ctrlright",
    "alt",
    "altleft",
    "altright",
    "shift",
    "shiftleft",
    "shiftright",
    "win",
    "winleft",
    "winright",
)

_YES_RE = re.compile(
    r"^(?!.*(?:\b(?:don'?t|do\s+not|wait|stop|cancel|nahi+n?|mat|no)\b|नहीं|मत|ಬೇಡ|ನಿಲ್ಲಿಸಿ))"
    r"(?:\s*(?:yes|yeah|yep|yup|allow(?:\s+it)?|confirm(?:ed)?|approved?|go\s+ahead|"
    r"do\s+it|send(?:\s+it)?|ok(?:ay)?|sure|haan?|han|ha|bhej\s+do|kar\s+do|karo|theek\s+hai|"
    r"हाँ|हां|भेज\s+दो|कर\s+दो|ठीक\s+है|ಹೌದು|ಕಳುಹಿಸಿ|ಮಾಡಿ|ಸರಿ)\b|"
    r".*(?:हाँ|हां|भेज\s+दो|फटाफट\s+भेज\s+दो|bhej\s+do|send\s+it|ಹೌದು|ಕಳುಹಿಸಿ)\s*[।.!?]*\s*$)",
    re.I,
)
_NO_RE = re.compile(
    r"^\s*(?:no|nope|deny|decline|cancel|stop|don'?t|do\s+not|nahi+n?|mat\s+(?:karo|bhejo)|ruko|"
    r"नहीं|मत\s*(?:करो|भेजो)|रद्द|रुको|ಬೇಡ|ಇಲ್ಲ|ನಿಲ್ಲಿಸಿ)\b",
    re.I,
)

# Explicit hard-stop guardrails for e-commerce checkout & payment actions.
# These are NEVER allowed to run automatically (even if NOVA_SAFETY_AUTO_APPROVE=1).
BLOCKED_CHECKOUT_CLICK_RE = re.compile(
    r"(?:"
    r"\bbuy\s*now\b|"
    r"\bproceed\s+to\s+buy\b|"
    r"\bproceed\s+to\s+check\s*out\b|"
    r"\bplace\s+(?:your\s+)?order\b|"
    r"\bpay\s*now\b|"
    r"\bcomplete\s+(?:your\s+)?payment\b|"
    r"\bmake\s+payment\b|"
    r"\bconfirm\s+(?:your\s+)?(?:order|purchase|payment)\b|"
    r"\bsubmit\s+order\b|"
    r"\b(?:1|one)[\s-]*click\s+buy\b|"
    r"\bbuy\s+with\s+(?:1|one)[\s-]*click\b|"
    r"\bcheckout\s+(?:now|confirm|and\s+pay)\b|"
    r"\border\s+now\b|"
    r"\bcontinue\s+to\s+payment\b"
    r")",
    re.I,
)
BLOCKED_PAYMENT_INPUT_RE = re.compile(
    r"(?:"
    r"\bupi\b|\bvpa\b|"
    r"\bcard\s*(?:number|no\.?|num|holder|pin)\b|"
    r"\b(?:credit|debit)\s*card\b|"
    r"\bcvv\b|\bcvc\b|\bsecurity\s+code\b|"
    r"\bexpir(?:y|ation)(?:\s+date)?\b|\bexp\s*date\b|"
    r"\bnet\s*banking\b|\bwallet\s*pin\b|\bmpin\b|"
    r"\brazorpay\b|\bphonepe\b|\bpaytm\b|\bgpay\b|\bgoogle\s*pay\b|\bbhim\b|"
    r"\bpay(?:ment)?\s*(?:method|option|password|otp|pin)\b|"
    r"\benter\s+otp\b"
    r")",
    re.I,
)
ALLOWED_CART_RE = re.compile(
    r"\b(?:add\s+to\s+(?:cart|bag)|move\s+to\s+(?:cart|bag)|go\s+to\s+(?:cart|bag))\b",
    re.I,
)
CHECKOUT_URL_RE = re.compile(
    r"(?:/checkout|/payment|/pay/|/buy/|/order/confirm|razorpay\.com|payu\.in|phonepe\.com)",
    re.I,
)


def _state_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_STATE_HOME") or str(Path.home())
    directory = Path(base) / "NovaVoiceAssistant"
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        directory = Path(os.environ.get("TEMP", str(Path.home()))) / "NovaVoiceAssistant"
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    return directory / "safety_state.json"


STATE_PATH = _state_path()


class SafetyGate:
    """Thread-safe shared safety state for the whole Nova process."""

    def __init__(self) -> None:
        mode = os.getenv("NOVA_AGENT_MODE", "background").strip().lower()
        self.mode: str = mode if mode in MODES else "background"
        self.abort_event = threading.Event()
        self.target: str = ""
        self.pending_confirm: Optional[dict[str, Any]] = None
        self._confirm_event = threading.Event()
        self._confirm_approved = False
        self._confirm_lock = threading.Lock()
        self._remote_pending: dict[str, dict[str, Any]] = {}
        self._remote_lock = threading.Lock()
        self._last_esc = 0.0
        self._internal_depth = 0
        self._internal_lock = threading.Lock()
        self._last_pointer: Optional[tuple[int, int]] = None
        self._listeners: list[Any] = []
        self._abort_callbacks: list[Callable[[], None]] = []
        self._callback_lock = threading.Lock()
        self._started = False
        self._poll_thread: Optional[threading.Thread] = None
        self._poller: Any = None
        self._publish_lock = threading.Lock()

    # ------------------------------------------------------------------
    # Listeners
    # ------------------------------------------------------------------
    def start_listener(self) -> None:
        """Start the global pynput keyboard and mouse listeners (daemon)."""
        if self._started:
            return
        self._started = True
        try:
            from pynput import keyboard, mouse  # type: ignore[reportMissingModuleSource]
        except Exception:
            # pynput not installed: use the Win32 polling fallback.
            self._start_polling_fallback()
            return
        try:
            kb = keyboard.Listener(
                on_press=self._on_key_press, on_release=self._on_key_release
            )
            kb.daemon = True
            kb.start()
            ms = mouse.Listener(on_move=self._on_mouse_move)
            ms.daemon = True
            ms.start()
            self._listeners = [kb, ms]
            print(
                f"[safety] listener ready | mode={self.mode} | double-Esc stops everything",
                flush=True,
            )
        except Exception as exc:
            print(f"[safety] listener failed ({exc}); using Win32 polling fallback", flush=True)
            self._start_polling_fallback()

    def _start_polling_fallback(self) -> None:
        """Use the shared Win32InputPoller instead of duplicating Win32 logic."""
        if os.name != "nt":
            print("[safety] pynput unavailable; kill-switch disabled", flush=True)
            return

        from win32_polling import Win32InputPoller

        poller = Win32InputPoller(
            kill_window_s=KILL_WINDOW_S,
            takeover_move_px=TAKEOVER_MOVE_PX,
            on_double_esc=lambda: self.trigger_abort("double Esc"),
            on_takeover=lambda reason: self.trigger_abort(
                "human takeover: " + reason
            ),
            takeover_enabled=lambda: self.mode == "drive"
            and not self.abort_event.is_set(),
            is_internal=self._is_internal,
        )
        self._poller = poller
        self._poll_thread = threading.Thread(
            target=poller.start, name="nova-win32-poll", daemon=True
        )
        self._poll_thread.start()
        print(
            "[safety] pynput missing; shared Win32 polling fallback active | double-Esc stops everything",
            flush=True,
        )

    def stop_listener(self) -> None:
        self._started = False
        if self._poller is not None:
            try:
                self._poller.stop()
            except Exception:
                pass
            self._poller = None
        for listener in self._listeners:
            try:
                listener.stop()
            except Exception:
                pass
        self._listeners = []

    def _on_key_press(self, key) -> None:
        from pynput.keyboard import Key  # type: ignore[reportMissingModuleSource]

        if key == Key.esc:
            now = time.monotonic()
            if now - self._last_esc <= KILL_WINDOW_S:
                self._last_esc = 0.0
                self.trigger_abort("double Esc")
            else:
                self._last_esc = now
            return
        self._last_esc = 0.0
        if self._is_internal():
            return
        if self.mode == "drive" and not self.abort_event.is_set():
            self.trigger_abort("human takeover: key pressed in drive mode")

    def _on_key_release(self, _key) -> None:
        return None

    def _on_mouse_move(self, x: int, y: int) -> None:
        last = self._last_pointer
        self._last_pointer = (x, y)
        if self._is_internal():
            return
        if last is None or self.mode != "drive" or self.abort_event.is_set():
            return
        if abs(x - last[0]) + abs(y - last[1]) >= TAKEOVER_MOVE_PX:
            self.trigger_abort("human takeover: mouse moved in drive mode")

    def _is_internal(self) -> bool:
        with self._internal_lock:
            return self._internal_depth > 0

    @contextlib.contextmanager
    def internal_action(self) -> Iterator[None]:
        """Mark Nova's own input events so takeover detection ignores them."""
        with self._internal_lock:
            self._internal_depth += 1
        try:
            yield
        finally:
            with self._internal_lock:
                self._internal_depth = max(0, self._internal_depth - 1)

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------
    @property
    def is_aborted(self) -> bool:
        return self.abort_event.is_set()

    def add_abort_callback(self, callback: Callable[[], None]) -> None:
        with self._callback_lock:
            if callback not in self._abort_callbacks:
                self._abort_callbacks.append(callback)

    def arm_task(self) -> None:
        """Clear an old abort before a new user command starts."""
        self.abort_event.clear()
        with self._confirm_lock:
            self.pending_confirm = None
            self._confirm_event.clear()
            self._confirm_approved = False
        self.publish_state()

    def reset_abort(self) -> None:
        if self.abort_event.is_set():
            self.abort_event.clear()
            self.publish_state()

    def set_mode(self, mode: str) -> str:
        clean = (mode or "").strip().lower()
        if clean not in MODES:
            return self.mode
        if clean != self.mode:
            self.mode = clean
            print(f"🎛️ [MODE] {MODE_LABELS.get(clean, clean)}", flush=True)
            self.publish_state()
        return self.mode

    def get_mode(self) -> str:
        return self.mode

    def set_target(self, title: str) -> None:
        clean = " ".join((title or "").split())[:120]
        if clean != self.target:
            self.target = clean
            self.publish_state()

    def state_dict(self) -> dict[str, Any]:
        with self._confirm_lock:
            pending = dict(self.pending_confirm) if self.pending_confirm else None
        return {
            "mode": self.mode,
            "mode_label": MODE_LABELS.get(self.mode, self.mode),
            "aborted": self.abort_event.is_set(),
            "target": self.target,
            "pending": pending,
            "ts": time.time(),
        }

    def publish_state(self) -> None:
        """Write state atomically to disk and post it to the bridge (best effort)."""
        state = self.state_dict()
        try:
            with self._publish_lock:
                tmp_path = STATE_PATH.with_suffix(
                    f".{threading.get_ident()}.tmp"
                )
                tmp_path.write_text(json.dumps(state), encoding="utf-8")
                os.replace(tmp_path, STATE_PATH)
        except OSError:
            pass
        threading.Thread(
            target=self._post_bridge,
            args=({"type": "safety_state", "state": state},),
            daemon=True,
        ).start()

    def _post_bridge(self, payload: dict[str, Any], timeout: float = 0.6) -> Optional[dict]:
        try:
            data = json.dumps(payload).encode("utf-8")
            headers = {"Content-Type": "application/json"}
            ipc_tok = os.getenv("NOVA_IPC_TOKEN", "")
            if ipc_tok:
                headers["X-Nova-IPC-Token"] = ipc_tok
            req = urllib.request.Request(
                f"{BRIDGE_URL}/agent/event",
                data=data,
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
            try:
                return json.loads(raw)
            except ValueError:
                return {}
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Abort
    # ------------------------------------------------------------------
    def trigger_abort(self, reason: str = "abort") -> None:
        self.abort_event.set()
        self.release_modifiers()
        with self._confirm_lock:
            self.pending_confirm = None
            self._confirm_event.set()
            self._confirm_approved = False
        print(f"\n⛔ [ABORT] {reason}: all actions stopped.", flush=True)
        with self._callback_lock:
            callbacks = list(self._abort_callbacks)
        for callback in callbacks:
            try:
                callback()
            except Exception:
                pass
        self.publish_state()

    def release_modifiers(self) -> None:
        """Release held mouse buttons (dragging back first) and modifier keys."""
        try:
            from win32_input import win32_input

            win32_input.release_all()
            return
        except Exception:
            pass
        try:
            import pyautogui
        except Exception:
            return
        for key in MODIFIER_KEYS:
            try:
                pyautogui.keyUp(key)
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Confirmation gate
    # ------------------------------------------------------------------
    def handle_voice_reply(self, transcript: str) -> bool:
        """Use a spoken yes/no to answer the pending confirmation."""
        with self._confirm_lock:
            if not self.pending_confirm:
                return False
            text = (transcript or "").strip()
            if _YES_RE.match(text):
                self._confirm_approved = True
                self._confirm_event.set()
            elif _NO_RE.match(text):
                self._confirm_approved = False
                self._confirm_event.set()
            else:
                return False
        return True

    async def require_confirmation(
        self,
        tool_name: str,
        summary: str,
        timeout: Optional[float] = None,
    ) -> bool:
        """Ask the user (voice or UI) before a high-risk tool runs."""
        mode = self.mode
        if mode == "dry-run":
            print(f"🧪 [DRY-RUN] {tool_name} blocked: {summary}", flush=True)
            return False
        if mode == "guide":
            print(f"🧭 [GUIDE] {tool_name} blocked: {summary}", flush=True)
            return False
        if os.getenv("NOVA_SAFETY_AUTO_APPROVE", "").strip().lower() in (
            "1",
            "true",
            "yes",
        ):
            return True
        try:
            wait_s = float(
                timeout
                if timeout is not None
                else os.getenv("NOVA_CONFIRM_TIMEOUT", "25") or "25"
            )
        except ValueError:
            wait_s = 25.0

        cid = uuid.uuid4().hex[:12]
        with self._confirm_lock:
            existing = self.pending_confirm
            if (
                existing
                and existing.get("tool") == tool_name
                and existing.get("summary") == summary[:300]
            ):
                print(
                    f"ℹ️ [CONFIRM] Ignoring duplicate {tool_name} confirmation (already waiting).",
                    flush=True,
                )
                return False
            self._confirm_event.clear()
            self._confirm_approved = False
            self.pending_confirm = {
                "id": cid,
                "tool": tool_name,
                "summary": summary[:300],
            }
        print(
            f"⚠️ [CONFIRM] {tool_name}: {summary}\n"
            "   Say yes/no, or press Allow / Deny in Nova UI (25s).",
            flush=True,
        )
        self.publish_state()
        threading.Thread(
            target=self._post_bridge,
            args=(
                {
                    "type": "confirm_request",
                    "id": cid,
                    "tool": tool_name,
                    "summary": summary[:300],
                    "mode": mode,
                },
            ),
            daemon=True,
        ).start()

        approved = False
        deadline = time.monotonic() + max(1.0, wait_s)
        while time.monotonic() < deadline:
            if await asyncio.to_thread(self._confirm_event.wait, 0.2):
                with self._confirm_lock:
                    approved = bool(self._confirm_approved)
                break
            if self.abort_event.is_set():
                approved = False
                break
            decision = await asyncio.to_thread(self._poll_decision, cid)
            if decision is not None:
                approved = bool(decision)
                break
        with self._confirm_lock:
            if self.pending_confirm and self.pending_confirm.get("id") == cid:
                self.pending_confirm = None
                self._confirm_event.clear()
        print(
            f"[safety] {tool_name} {'approved' if approved else 'declined or timed out'}: {summary[:120]}",
            flush=True,
        )
        self.publish_state()
        return approved

    def _poll_decision(self, cid: str) -> Optional[bool]:
        try:
            headers = {}
            ipc_tok = os.getenv("NOVA_IPC_TOKEN", "")
            if ipc_tok:
                headers["X-Nova-IPC-Token"] = ipc_tok
            req = urllib.request.Request(
                f"{BRIDGE_URL}/safety/decision?id={cid}",
                headers=headers,
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=0.6) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            if isinstance(data, dict) and "approved" in data:
                return bool(data["approved"])
        except Exception:
            pass
        return None

    # ------------------------------------------------------------------
    # Remote approval gate (Telegram inline buttons / WhatsApp 4-digit OTP)
    # ------------------------------------------------------------------
    def create_remote_approval(
        self,
        action: str,
        summary: str,
        channel: str = "telegram",
        *,
        owner_key: str = "",
        timeout_s: float = 60.0,
    ) -> dict[str, Any]:
        """Register a pending high-risk remote approval with a 4-digit OTP."""
        import secrets

        cid = uuid.uuid4().hex[:10]
        otp = f"{secrets.randbelow(10000):04d}"
        entry = {
            "id": cid,
            "action": (action or "").strip().lower(),
            "summary": (summary or "")[:300],
            "channel": (channel or "telegram").strip().lower(),
            "owner_key": str(owner_key or ""),
            "otp": otp,
            "created_at": time.monotonic(),
            "expires_at": time.monotonic() + max(10.0, float(timeout_s)),
            "event": threading.Event(),
            "approved": None,
        }
        with self._remote_lock:
            self._remote_pending[cid] = entry
        threading.Thread(
            target=self._post_bridge,
            args=(
                {
                    "type": "remote_alert",
                    "level": "warning",
                    "id": cid,
                    "channel": entry["channel"],
                    "action": entry["action"],
                    "summary": entry["summary"],
                    "title": f"Remote Approval Required ({entry['channel'].title()})",
                    "message": f"{entry['action']}: {entry['summary']}",
                    "ts": int(time.time() * 1000),
                },
            ),
            daemon=True,
        ).start()
        return {"id": cid, "otp": otp, "action": entry["action"], "summary": entry["summary"]}

    def resolve_remote_approval(
        self,
        cid: str = "",
        *,
        approved: Optional[bool] = None,
        code: str = "",
        channel: str = "",
        owner_key: str = "",
    ) -> Optional[dict[str, Any]]:
        """Resolve a pending remote approval by ID (button/HUD) or 4-digit OTP."""
        import hmac

        now = time.monotonic()
        with self._remote_lock:
            # Prune expired entries
            for key in [k for k, v in self._remote_pending.items() if now > v["expires_at"]]:
                exp = self._remote_pending.pop(key)
                exp["approved"] = False
                exp["event"].set()

            target: Optional[dict[str, Any]] = None
            if cid and cid in self._remote_pending:
                cand = self._remote_pending[cid]
                if (not channel or cand["channel"] == channel.lower()) and (
                    not owner_key or cand["owner_key"] == owner_key
                ):
                    target = cand
            elif code:
                clean_code = code.strip()
                matching_candidates = [
                    cand
                    for cand in reversed(list(self._remote_pending.values()))
                    if (not channel or cand["channel"] == channel.lower())
                    and (not owner_key or cand["owner_key"] == owner_key)
                ]
                for cand in matching_candidates:
                    if hmac.compare_digest(cand["otp"], clean_code):
                        target = cand
                        approved = True
                        break
                if target is None:
                    # Rate-limit wrong 4-digit OTP guesses (lock out after 5 failures).
                    for cand in matching_candidates:
                        attempts = int(cand.get("otp_attempts", 0)) + 1
                        cand["otp_attempts"] = attempts
                        if attempts >= 5:
                            self._remote_pending.pop(cand["id"], None)
                            cand["approved"] = False
                            cand["event"].set()
            elif approved is False and channel:
                # Allow "deny"/"cancel" text reply on WhatsApp for latest pending request
                for cand in reversed(list(self._remote_pending.values())):
                    if cand["channel"] == channel.lower() and (
                        not owner_key or cand["owner_key"] == owner_key
                    ):
                        target = cand
                        break

            if target is None:
                return None
            self._remote_pending.pop(target["id"], None)
            target["approved"] = bool(approved)
            target["event"].set()
            return {
                "id": target["id"],
                "action": target["action"],
                "summary": target["summary"],
                "approved": bool(approved),
                "channel": target["channel"],
            }

    async def wait_remote_approval(self, cid: str, timeout_s: float = 60.0) -> bool:
        """Await resolution of a remote approval without blocking the event loop."""
        with self._remote_lock:
            entry = self._remote_pending.get(cid)
        if not entry:
            return False
        deadline = time.monotonic() + max(1.0, float(timeout_s))
        while time.monotonic() < deadline:
            if entry["event"].is_set():
                return bool(entry["approved"])
            if self.abort_event.is_set():
                self.resolve_remote_approval(cid, approved=False)
                return False
            decision = await asyncio.to_thread(self._poll_decision, cid)
            if decision is not None:
                self.resolve_remote_approval(cid, approved=bool(decision))
                return bool(decision)
            await asyncio.sleep(0.2)
        with self._remote_lock:
            self._remote_pending.pop(cid, None)
        return False


# Global shared instance and module-level helpers.
safety_gate = SafetyGate()
ABORT_EVENT = safety_gate.abort_event


def get_mode() -> str:
    return safety_gate.get_mode()


def set_mode(mode: str) -> str:
    return safety_gate.set_mode(mode)


def is_aborted() -> bool:
    return safety_gate.is_aborted


def arm_task() -> None:
    safety_gate.arm_task()


def emit_pointer_cue(
    x: float,
    y: float,
    kind: str = "click",
    label: str = "",
    duration: Optional[float] = None,
) -> None:
    """Post a non-blocking click-through pointer cue event to the Nova overlay."""
    payload: dict[str, Any] = {
        "type": "pointer_cue",
        "x": int(round(x)),
        "y": int(round(y)),
        "kind": str(kind or "click")[:16],
        "label": str(label or "")[:28],
    }
    if duration is not None:
        payload["duration"] = float(duration)
    threading.Thread(
        target=safety_gate._post_bridge,
        args=(payload, 0.35),
        daemon=True,
    ).start()


def handle_voice_reply(transcript: str) -> bool:
    return safety_gate.handle_voice_reply(transcript)


async def require_confirmation(
    tool_name: str, summary: str, timeout: Optional[float] = None
) -> bool:
    return await safety_gate.require_confirmation(tool_name, summary, timeout)


def is_checkout_blocked(
    label: str = "",
    *,
    field_type: str = "",
    url: str = "",
    selector: str = "",
    is_input: bool = False,
) -> tuple[bool, str]:
    """Return (blocked, reason) for prohibited checkout, Buy Now, or payment actions.

    Add to Cart / Add to Bag actions are explicitly permitted; Buy Now,
    Proceed to Buy, Place Order, UPI/card inputs, and payment confirmations
    are unconditionally blocked.
    """
    combined = " ".join(part for part in (label, field_type, selector) if part).strip()
    low_combined = combined.lower()

    if BLOCKED_PAYMENT_INPUT_RE.search(low_combined):
        return (
            True,
            "Blocked by checkout safety guardrail: automated entry or clicks on "
            "UPI, card, CVV, OTP, or payment fields are prohibited.",
        )

    if is_input and CHECKOUT_URL_RE.search(url or ""):
        return (
            True,
            "Blocked by checkout safety guardrail: automated input on checkout "
            "or payment pages is prohibited.",
        )

    if BLOCKED_CHECKOUT_CLICK_RE.search(low_combined):
        return (
            True,
            f"Blocked by checkout safety guardrail: '{label or combined}' is a "
            "checkout/order action. Please review the cart and complete payment manually.",
        )

    if url and CHECKOUT_URL_RE.search(url) and not ALLOWED_CART_RE.search(low_combined):
        if re.search(r"\b(?:pay|place|confirm|proceed|complete|submit|order|buy)\b", low_combined):
            return (
                True,
                "Blocked by checkout safety guardrail: automated confirmation on a "
                "checkout or payment page is prohibited.",
            )

    return (False, "")


def check_checkout_action(
    label: str = "",
    *,
    field_type: str = "",
    url: str = "",
    selector: str = "",
    is_input: bool = False,
) -> Optional[str]:
    """Return a refusal message if blocked by checkout safety, else None."""
    blocked, reason = is_checkout_blocked(
        label, field_type=field_type, url=url, selector=selector, is_input=is_input
    )
    if blocked:
        print(f"🛑 [CHECKOUT-GUARD] {reason}", flush=True)
        return reason
    return None


def assert_checkout_safe(
    label: str = "",
    *,
    field_type: str = "",
    url: str = "",
    selector: str = "",
    is_input: bool = False,
) -> None:
    """Raise PermissionError when an action violates checkout safety guardrails."""
    reason = check_checkout_action(
        label, field_type=field_type, url=url, selector=selector, is_input=is_input
    )
    if reason:
        raise PermissionError(reason)


async def guard_action(tool_name: str, summary: str) -> Optional[str]:
    """Return None when the action may run, or a short message when blocked."""
    checkout_block = check_checkout_action(summary)
    if checkout_block:
        return f"🛑 {tool_name}: {checkout_block}"
    if await require_confirmation(tool_name, summary):
        return None
    mode = get_mode()
    if mode in ("dry-run", "guide"):
        return f"⚠️ {tool_name} blocked in {mode} mode: {summary}"
    return (
        f"⚠️ {tool_name} needs your confirmation. Say \"yes\" or press Allow in Nova UI "
        f"to continue. Cancelled for now: {summary}"
    )


if __name__ == "__main__":
    # Self-test: no listeners, no bridge needed.
    gate = SafetyGate()
    gate.mode = "background"
    assert gate.get_mode() == "background"
    assert gate.set_mode("drive") == "drive"
    assert gate.abort_event is not None
    assert gate.handle_voice_reply("yes") is False
    assert gate.state_dict()["mode_label"] == "Drive"
    gate.mode = "background"
    assert "mode" in gate.state_dict()
    assert is_checkout_blocked("Buy Now")[0] is True
    assert is_checkout_blocked("Proceed to Buy")[0] is True
    assert is_checkout_blocked("Place Order")[0] is True
    assert is_checkout_blocked("UPI ID", is_input=True)[0] is True
    assert is_checkout_blocked("Card Number", is_input=True)[0] is True
    assert is_checkout_blocked("Add to Cart")[0] is False
    assert is_checkout_blocked("Add to Bag")[0] is False
    assert classify_remote_risk("shutdown") == "APPROVAL_REQUIRED"
    assert classify_remote_risk("send_file") == "APPROVAL_REQUIRED"
    assert classify_remote_risk("screenshot") == "ALLOWED"
    req = gate.create_remote_approval("lock_pc", "Lock workstation", channel="whatsapp", owner_key="9199")
    res = gate.resolve_remote_approval(code=req["otp"], channel="whatsapp", owner_key="9199")
    assert res is not None and res["approved"] is True
    print("safety_gate self-test OK:", gate.state_dict()["mode_label"])
