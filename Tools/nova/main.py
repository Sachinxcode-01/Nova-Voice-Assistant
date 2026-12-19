"""Nova main loop: Voice -> Instant Router -> UI Scanner -> Streaming Planner."""

from __future__ import annotations

import argparse
import os
import queue
import sys
import time
from typing import Optional

try:
    from .app_notes import format_notes
    from .config import Config, load_config
    from .instant_router import InstantRouter
    from .planner import FastDecider, Planner
    from .safety import SafetyGate
    from .screen_stream import ScreenStream
    from .voice_io import TTSEngine, VoiceController
    from .windows_ui import (
        ExecResult,
        WindowsExecutor,
        foreground_app_name,
        scan_active_window,
    )
except ImportError:  # run as a plain script: python nova/main.py
    from app_notes import format_notes
    from config import Config, load_config
    from instant_router import InstantRouter
    from planner import FastDecider, Planner
    from safety import SafetyGate
    from screen_stream import ScreenStream
    from voice_io import TTSEngine, VoiceController
    from windows_ui import (
        ExecResult,
        WindowsExecutor,
        foreground_app_name,
        scan_active_window,
    )


def _enable_utf8_console() -> None:
    if os.name == "nt":
        try:
            import ctypes

            ctypes.windll.kernel32.SetConsoleOutputCP(65001)
            ctypes.windll.kernel32.SetConsoleCP(65001)
        except Exception:
            pass
    for stream in (sys.stdout, sys.stderr):
        try:
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="nova",
        description="Nova: fast, human-like Windows voice and screen assistant",
    )
    parser.add_argument(
        "--mode",
        choices=("dry-run", "background", "drive", "guide"),
        default=None,
        help="Operating mode (default: background)",
    )
    parser.add_argument("--text", help="Run one typed request and exit")
    parser.add_argument("--voice", action="store_true", help="Enable Ctrl+Space push-to-talk")
    parser.add_argument("--model", help="Planner model name")
    parser.add_argument("--yes", action="store_true", help="Skip confirmation prompts")
    parser.add_argument("--no-screen", action="store_true", help="Disable screen capture")
    return parser.parse_args(argv)


class NovaApp:
    """Wires safety, router, screen, voice, planner and executor together."""

    def __init__(self, args: argparse.Namespace):
        self.args = args
        self.cfg: Config = load_config(
            mode=args.mode,
            model=args.model,
            confirm=not args.yes,
            voice=bool(args.voice),
        )
        self.queue: "queue.Queue[str]" = queue.Queue()
        self.gate = SafetyGate(mode=self.cfg.mode, confirm=self.cfg.confirm)
        self.executor = WindowsExecutor(
            mode_getter=lambda: self.cfg.mode,
            screen_width=self.cfg.screen_width,
            safety=self.gate,
        )
        self.router = InstantRouter(
            screen_width=self.cfg.screen_width,
            repeat_window_s=self.cfg.repeat_window_s,
        )
        self.planner = Planner(self.cfg)
        self.decider = FastDecider(self.cfg)
        self.tts = TTSEngine()
        self.screen: Optional[ScreenStream] = None
        if not args.no_screen:
            self.screen = ScreenStream(
                monitor=self.cfg.capture_monitor,
                width=self.cfg.screen_width,
                threshold=self.cfg.change_threshold,
            )
        self.voice: Optional[VoiceController] = None
        self._elements: dict = {}

    # ------------------------------------------------------------------
    def speak(self, text: str) -> None:
        clean = " ".join((text or "").split())
        if not clean:
            return
        print(f"Nova: {clean}", flush=True)
        if self.cfg.mode != "dry-run":
            try:
                self.tts.speak(clean)
            except Exception:
                pass

    def _run_line(self, line: str) -> ExecResult:
        clean = (line or "").strip()
        if not clean:
            return ExecResult(False, "skipped", "empty line")
        if clean.lower().startswith("say "):
            result = self.executor.execute_line(clean, self._elements)
            if result.ok and result.kind == "say":
                self.speak(result.text)
            return result
        if self.cfg.mode != "dry-run":
            decision = self.gate.check_command(clean)
            if decision.action == "refuse":
                print(f"  [safety] skipped: {clean} ({decision.reason})", flush=True)
                return ExecResult(False, "skipped", decision.reason)
            if decision.action == "confirm":
                if not self.gate.ask_confirm(clean):
                    print("  [safety] user declined", flush=True)
                    return ExecResult(False, "skipped", "user declined")
        result = self.executor.execute_line(clean, self._elements)
        if result.kind == "say":
            self.speak(result.text)
        elif result.kind == "done":
            self.speak(result.text or "Done")
        elif result.kind == "dry-run":
            pass
        elif result.ok:
            print(f"  ok: {clean}", flush=True)
        else:
            print(f"  ! {clean} -> {result.text}", flush=True)
        return result

    # ------------------------------------------------------------------
    def process_task(self, task: str) -> None:
        task = (task or "").strip()
        if not task or not self.decider.is_addressed_to_nova(task):
            return
        self.gate.begin_task()
        try:
            lines = self.router.parse(task)
            if lines is not None:
                print(f"[instant] {task} -> {lines}", flush=True)
                for line in lines:
                    if self.gate.aborted:
                        break
                    self._run_line(line)
                return

            if not self.planner.has_key():
                print(
                    "No API key found. Set GEMINI_API_KEY or OPENROUTER_API_KEY in nova/.env",
                    flush=True,
                )
                return

            elements, elements_text = scan_active_window()
            self._elements = elements
            active_app = foreground_app_name()
            notes_text = format_notes(active_app, self.cfg.notes_path)
            frame = None
            if self.screen is not None:
                frame = self.screen.get_frame()
            print(f"[planner] {task}  (app={active_app or 'unknown'})", flush=True)
            try:
                for line in self.planner.stream_commands(
                    task,
                    active_app=active_app,
                    elements_text=elements_text,
                    app_notes_text=notes_text,
                    frame_jpeg=frame,
                    abort_event=self.gate.abort_event,
                ):
                    if self.gate.aborted:
                        print("[abort] stopped", flush=True)
                        break
                    result = self._run_line(line)
                    if result.kind == "done":
                        break
            except Exception as exc:
                print(f"[planner] error: {exc}", flush=True)
        finally:
            self.gate.end_task()

    # ------------------------------------------------------------------
    def run(self) -> int:
        self.gate.start()
        if self.screen is not None:
            self.screen.start()
        try:
            if self.cfg.voice:
                try:
                    self.voice = VoiceController(
                        self.queue,
                        model_size=self.cfg.whisper_model,
                        language=self.cfg.language,
                        tts=self.tts,
                    )
                    self.voice.start()
                except Exception as exc:
                    print(f"[voice] disabled: {exc}", flush=True)
                    self.voice = None
                if self.voice is None:
                    return 1
                print(
                    f"Nova ready in {self.cfg.mode} mode. Hold Ctrl+Space to talk. "
                    "Esc twice stops everything.",
                    flush=True,
                )
                while True:
                    try:
                        task = self.queue.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    self.process_task(task)
            elif self.args.text:
                self.process_task(self.args.text)
                return 0
            else:
                print(
                    f"Nova ready in {self.cfg.mode} mode. Type a request, or run with "
                    "--voice for Ctrl+Space push-to-talk. Esc twice stops everything.",
                    flush=True,
                )
                while True:
                    try:
                        task = input("nova> ")
                    except (EOFError, KeyboardInterrupt):
                        print()
                        break
                    self.process_task(task)
                return 0
        finally:
            if self.voice is not None:
                try:
                    self.voice.stop()
                except Exception:
                    pass
            if self.screen is not None:
                self.screen.stop()
            self.gate.stop()
            self.tts.shutdown()


def main(argv: Optional[list[str]] = None) -> int:
    _enable_utf8_console()
    args = parse_args(argv)
    app = NovaApp(args)
    try:
        return app.run()
    except KeyboardInterrupt:
        print("\nNova stopped.", flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
