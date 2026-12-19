import json
import os
import sys
from pathlib import Path

from PyQt5.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PyQt5.QtGui import QIcon, QPixmap
from PyQt5.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)


APP_NAME = "MJ Heart Assistant"
BASE_DIR = Path(__file__).resolve().parent
MODE_LABELS = {
    "dry-run": "Dry-Run",
    "background": "Background",
    "drive": "Drive",
    "guide": "Guide",
}


def _resource_path(*parts: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", BASE_DIR))
    return base.joinpath(*parts)


def _safety_state_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "NovaVoiceAssistant" / "safety_state.json"


def _load_dotenv_file() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def run_agent_worker() -> None:
    import multiprocessing

    multiprocessing.freeze_support()
    _load_dotenv_file()

    sys.argv = [sys.argv[0], "start"]
    from livekit import agents
    from agent import entrypoint

    agents.cli.run_app(
        agents.WorkerOptions(
            entrypoint_fnc=entrypoint,
            load_threshold=float("inf"),
            num_idle_processes=1,
            port=0,
        )
    )


class AssistantWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.process: QProcess | None = None
        self.setWindowTitle(APP_NAME)
        self.resize(880, 600)

        icon_path = _resource_path("assets", "icon_nova.ico")
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))

        root = QWidget(self)
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(14)

        header = QHBoxLayout()
        title_stack = QVBoxLayout()
        self.title = QLabel(APP_NAME)
        self.title.setObjectName("title")
        self.subtitle = QLabel("LiveKit voice worker launcher")
        self.subtitle.setObjectName("subtitle")
        title_stack.addWidget(self.title)
        title_stack.addWidget(self.subtitle)

        # Compact safety status pill: mode, target window, abort/confirm state.
        self.safety_pill = QLabel("Mode: Background  •  Target: —")
        self.safety_pill.setObjectName("safetyPill")
        self.safety_pill.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        title_stack.addWidget(self.safety_pill)

        logo = QLabel()
        logo.setFixedSize(72, 72)
        pixmap = QPixmap(str(_resource_path("assets", "icon_nova.ico")))
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaled(72, 72, Qt.KeepAspectRatio, Qt.SmoothTransformation))

        header.addLayout(title_stack, 1)
        header.addWidget(logo)
        layout.addLayout(header)

        controls = QHBoxLayout()
        self.status = QLabel("Stopped")
        self.status.setObjectName("statusStopped")
        self.start_button = QPushButton("Start Assistant")
        self.stop_button = QPushButton("Stop")
        self.stop_button.setEnabled(False)
        self.clear_button = QPushButton("Clear Log")
        controls.addWidget(self.status, 1)
        controls.addWidget(self.start_button)
        controls.addWidget(self.stop_button)
        controls.addWidget(self.clear_button)
        layout.addLayout(controls)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setPlaceholderText("Assistant logs will appear here.")
        layout.addWidget(self.log, 1)

        self.start_button.clicked.connect(self.start_assistant)
        self.stop_button.clicked.connect(self.stop_assistant)
        self.clear_button.clicked.connect(self.log.clear)

        self.setStyleSheet(
            """
            QMainWindow { background: #f7f8fb; }
            QLabel#title { color: #1f2937; font-size: 28px; font-weight: 700; }
            QLabel#subtitle { color: #5b6472; font-size: 14px; }
            QLabel#safetyPill {
                color: #334155;
                background: #eef2f7;
                border: 1px solid #cbd5e1;
                border-radius: 11px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 600;
                margin-top: 4px;
            }
            QLabel#safetyPillAborted {
                color: #7f1d1d;
                background: #fee2e2;
                border: 1px solid #fca5a5;
                border-radius: 11px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 700;
                margin-top: 4px;
            }
            QLabel#safetyPillConfirm {
                color: #78350f;
                background: #fef3c7;
                border: 1px solid #fcd34d;
                border-radius: 11px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 700;
                margin-top: 4px;
            }
            QLabel#statusStopped {
                color: #8a1f1f;
                background: #ffe8e8;
                border: 1px solid #f3b8b8;
                padding: 8px 12px;
                border-radius: 6px;
                font-weight: 600;
            }
            QLabel#statusRunning {
                color: #14532d;
                background: #dcfce7;
                border: 1px solid #86efac;
                padding: 8px 12px;
                border-radius: 6px;
                font-weight: 600;
            }
            QPushButton {
                background: #2563eb;
                color: white;
                border: 0;
                border-radius: 6px;
                padding: 9px 14px;
                font-weight: 600;
            }
            QPushButton:disabled { background: #9aa4b2; }
            QPushButton:hover:!disabled { background: #1d4ed8; }
            QPlainTextEdit {
                background: #111827;
                color: #e5e7eb;
                border: 1px solid #273244;
                border-radius: 6px;
                padding: 10px;
                font-family: Consolas, monospace;
                font-size: 12px;
            }
            """
        )

        self._safety_timer = QTimer(self)
        self._safety_timer.timeout.connect(self._refresh_safety_pill)
        self._safety_timer.start(800)
        self._refresh_safety_pill()

    def _refresh_safety_pill(self) -> None:
        state = None
        try:
            state = json.loads(_safety_state_path().read_text(encoding="utf-8"))
        except Exception:
            state = None
        if not isinstance(state, dict):
            self.safety_pill.setObjectName("safetyPill")
            self.safety_pill.setText("Mode: Background  •  Target: —")
        else:
            mode = str(state.get("mode") or "background")
            mode_label = state.get("mode_label") or MODE_LABELS.get(mode, mode)
            target = str(state.get("target") or "").strip() or "—"
            short_target = target[:36] + "…" if len(target) > 36 else target
            text = f"Mode: {mode_label}  •  Target: {short_target}"
            pill_style = "safetyPill"
            pending = state.get("pending")
            if state.get("aborted"):
                text += "  •  ⛔ ABORTED"
                pill_style = "safetyPillAborted"
            elif isinstance(pending, dict) and pending.get("tool"):
                summary = str(pending.get("summary") or pending.get("tool"))
                if len(summary) > 34:
                    summary = summary[:32] + "…"
                text += f"  •  ⚠ Confirm: {summary}"
                pill_style = "safetyPillConfirm"
            if pill_style != self.safety_pill.objectName():
                self.safety_pill.setObjectName(pill_style)
                self.safety_pill.style().unpolish(self.safety_pill)
                self.safety_pill.style().polish(self.safety_pill)
            self.safety_pill.setText(text)
            self.safety_pill.setToolTip(target)

    def start_assistant(self) -> None:
        if self.process and self.process.state() != QProcess.NotRunning:
            return

        self.process = QProcess(self)
        self.process.setWorkingDirectory(str(BASE_DIR))
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._process_finished)
        self.process.errorOccurred.connect(self._process_error)

        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUNBUFFERED", "1")
        self.process.setProcessEnvironment(env)

        program = sys.executable
        args = ["--agent-worker"] if getattr(sys, "frozen", False) else [str(BASE_DIR / "app_gui.py"), "--agent-worker"]

        self._append_log(f"Starting {APP_NAME}...")
        self.process.start(program, args)

        if not self.process.waitForStarted(5000):
            self._append_log("Failed to start assistant process.")
            return

        self._set_running(True)

    def stop_assistant(self) -> None:
        if not self.process or self.process.state() == QProcess.NotRunning:
            self._set_running(False)
            return

        self._append_log("Stopping assistant...")
        self.process.terminate()
        QTimer.singleShot(3500, self._kill_if_needed)

    def _kill_if_needed(self) -> None:
        if self.process and self.process.state() != QProcess.NotRunning:
            self._append_log("Assistant did not stop in time; forcing shutdown.")
            self.process.kill()

    def _read_output(self) -> None:
        if not self.process:
            return
        data = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        if data:
            self._append_log(data.rstrip())

    def _process_finished(self, exit_code: int, exit_status: QProcess.ExitStatus) -> None:
        status = "crashed" if exit_status == QProcess.CrashExit else "stopped"
        self._append_log(f"Assistant {status}. Exit code: {exit_code}")
        self._set_running(False)

    def _process_error(self, error: QProcess.ProcessError) -> None:
        self._append_log(f"Process error: {error}")
        self._set_running(False)

    def _set_running(self, running: bool) -> None:
        self.start_button.setEnabled(not running)
        self.stop_button.setEnabled(running)
        self.status.setText("Running" if running else "Stopped")
        self.status.setObjectName("statusRunning" if running else "statusStopped")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _append_log(self, text: str) -> None:
        self.log.appendPlainText(text)
        self.log.verticalScrollBar().setValue(self.log.verticalScrollBar().maximum())

    def closeEvent(self, event) -> None:
        if self.process and self.process.state() != QProcess.NotRunning:
            answer = QMessageBox.question(
                self,
                APP_NAME,
                "The assistant is still running. Stop it and close?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.Yes,
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            self.process.terminate()
            self.process.waitForFinished(2500)
            if self.process.state() != QProcess.NotRunning:
                self.process.kill()
        event.accept()


def main() -> int:
    app = QApplication(sys.argv)
    window = AssistantWindow()
    window.show()
    return app.exec_()


if __name__ == "__main__":
    if "--agent-worker" in sys.argv:
        run_agent_worker()
    else:
        sys.exit(main())
