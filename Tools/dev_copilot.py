"""Safe autonomous developer copilot for repository analysis, review, Git, and tests.

Guardrails:
- Never uses `shell=True` and strictly validates branch names & paths.
- Never auto-stages `.env` or secret-like files; blocks commits with conflict
  markers or detected secrets.
- Requires explicit `safety_gate.guard_action` approval for branch creation/switching,
  commits, and pushes; never force-pushes.
"""

from __future__ import annotations

import asyncio
import os
import py_compile
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

from livekit.agents import function_tool

from Tools.nova_store import log_action, looks_secret, redact

_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]{1,80}$")
_CONFLICT_RE = re.compile(r"^(?:<{7}|={7}|>{7})", re.MULTILINE)
_SECRET_FILE_RE = re.compile(
    r"(?:^|/)(?:\.env(?:\.[^/]+)?|id_rsa|id_ed25519|.*\.pem|.*\.key|.*\.jks|key\.properties)$",
    re.IGNORECASE,
)
_BARE_EXCEPT_RE = re.compile(r"^\+\s*except\s*:", re.MULTILINE)


def _resolve_repo(repo_path: str) -> Path:
    root = Path(repo_path or ".").expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Repository path not found: {root}")
    return root


def _run_cmd(args: list[str], cwd: Path, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
        check=False,
    )


def _validate_branch_name(name: str) -> str:
    clean = (name or "").strip()
    if (
        not clean
        or not _BRANCH_RE.match(clean)
        or ".." in clean
        or clean.startswith("-")
        or clean.endswith(("/", ".lock"))
    ):
        raise ValueError(f"Invalid branch name: '{name}'.")
    return clean


@function_tool()
async def repo_overview(repo_path: str = ".") -> str:
    """Summarize git branch, dirty/untracked files, language breakdown, and recent commits."""
    try:
        root = _resolve_repo(repo_path)
    except Exception as exc:
        return str(exc)

    def _scan() -> str:
        branch_p = _run_cmd(["git", "branch", "--show-current"], root, timeout=10)
        branch = branch_p.stdout.strip() or "(detached HEAD)"
        status_p = _run_cmd(["git", "status", "--short"], root, timeout=10)
        dirty_lines = [ln for ln in status_p.stdout.splitlines() if ln.strip()]
        log_p = _run_cmd(["git", "log", "-5", "--oneline"], root, timeout=10)
        commits = [redact(ln) for ln in log_p.stdout.splitlines() if ln.strip()]

        ext_counts: Counter[str] = Counter()
        skip = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build"}
        for cur, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in skip]
            for fn in files:
                ext = Path(fn).suffix.lower() or "(no ext)"
                ext_counts[ext] += 1
        top_exts = ", ".join(f"{ext}:{cnt}" for ext, cnt in ext_counts.most_common(6))

        risk_files = [
            ln[3:].strip()
            for ln in dirty_lines
            if _SECRET_FILE_RE.search(ln[3:].strip().replace("\\", "/"))
        ]
        lines = [
            f"Repo Overview ({root.name}):",
            f"- Branch: {branch}",
            f"- Dirty/untracked entries: {len(dirty_lines)}",
            f"- Top file types: {top_exts or 'none'}",
        ]
        if risk_files:
            lines.append(f"- Secret-file warning: {', '.join(risk_files[:5])}")
        if commits:
            lines.append("Recent commits:")
            lines.extend(f"  {c}" for c in commits)
        return "\n".join(lines)

    try:
        out = await asyncio.to_thread(_scan)
        log_action("dev", "repo_overview", {"repo": root.name}, "ok")
        return out
    except Exception as exc:
        return f"Could not inspect repository: {exc}"


@function_tool()
async def git_review_diff(repo_path: str = ".", staged: bool = False, max_chars: int = 4000) -> str:
    """Inspect git diff with secret redaction, conflict-marker detection, and quick quality hints."""
    try:
        root = _resolve_repo(repo_path)
    except Exception as exc:
        return str(exc)

    def _review() -> str:
        cmd = ["git", "diff", "--cached"] if staged else ["git", "diff"]
        proc = _run_cmd(cmd, root, timeout=15)
        diff_txt = proc.stdout or ""
        if not diff_txt.strip():
            return f"No {'staged' if staged else 'unstaged'} changes found."

        findings: list[str] = []
        added_lines = [ln[1:] for ln in diff_txt.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
        if _CONFLICT_RE.search("\n".join(added_lines)):
            findings.append("CRITICAL: merge conflict markers detected (<<<<<<< / ======= / >>>>>>>).")
        if any(looks_secret(ln) for ln in added_lines):
            findings.append("CRITICAL: potential secret/token/password detected in added lines.")
        if _BARE_EXCEPT_RE.search(diff_txt):
            findings.append("Warning: bare `except:` added — prefer specific exception types.")

        name_cmd = ["git", "diff", "--cached", "--name-only"] if staged else ["git", "diff", "--name-only"]
        changed_files = [ln.strip() for ln in _run_cmd(name_cmd, root, timeout=10).stdout.splitlines() if ln.strip()]
        for rel in changed_files:
            if rel.endswith(".py") and (root / rel).is_file():
                try:
                    py_compile.compile(str(root / rel), doraise=True)
                except py_compile.PyCompileError as err:
                    findings.append(f"Syntax error in {rel}: {err.msg}")

        cap = max(400, min(int(max_chars or 4000), 12000))
        header = "Review Findings:\n" + "\n".join(f"- {f}" for f in findings) if findings else "Review Findings: no obvious issues found."
        return f"{header}\n\nDiff preview ({len(changed_files)} file(s)):\n{redact(diff_txt)[:cap]}"

    try:
        out = await asyncio.to_thread(_review)
        log_action("dev", "git_review_diff", {"staged": staged}, "ok")
        return out
    except Exception as exc:
        return f"Could not review git diff: {exc}"


@function_tool()
async def check_dependencies_and_quality(repo_path: str = ".") -> str:
    """Run read-only quality checks (ruff, pip check, optional pip-audit/npm audit) on a project."""
    try:
        root = _resolve_repo(repo_path)
    except Exception as exc:
        return str(exc)

    def _run_checks() -> str:
        results: list[str] = []
        ruff = shutil.which("ruff")
        if ruff:
            r = _run_cmd([ruff, "check", "--quiet", "."], root, timeout=30)
            summary = "OK (clean)" if r.returncode == 0 else f"issues found:\n{(r.stdout or r.stderr)[:1200]}"
            results.append(f"- ruff: {summary}")
        else:
            results.append("- ruff: not installed")

        py_exe = str(root / ".venv" / "Scripts" / "python.exe")
        if not Path(py_exe).is_file():
            py_exe = sys.executable
        if (root / "requirements.txt").is_file() or (root / "pyproject.toml").is_file():
            pc = _run_cmd([py_exe, "-m", "pip", "check"], root, timeout=30)
            results.append(
                "- pip check: OK"
                if pc.returncode == 0
                else f"- pip check: {(pc.stdout or pc.stderr).strip()[:500]}"
            )

        pip_audit = shutil.which("pip-audit")
        if pip_audit and (root / "requirements.txt").is_file():
            pa = _run_cmd([pip_audit, "-r", "requirements.txt"], root, timeout=60)
            results.append(
                "- pip-audit: no known vulnerabilities"
                if pa.returncode == 0
                else f"- pip-audit: {(pa.stdout or pa.stderr).strip()[:600]}"
            )

        npm = shutil.which("npm")
        if npm and (root / "package.json").is_file():
            na = _run_cmd([npm, "audit", "--audit-level=high"], root, timeout=45)
            results.append(
                "- npm audit: no high/critical vulnerabilities"
                if na.returncode == 0
                else f"- npm audit: {(na.stdout or na.stderr).strip()[:600]}"
            )
        return "Quality & Dependency Report:\n" + "\n".join(results)

    try:
        out = await asyncio.to_thread(_run_checks)
        log_action("dev", "check_dependencies_and_quality", {"repo": root.name}, "ok")
        return out
    except Exception as exc:
        return f"Quality check failed: {exc}"


@function_tool()
async def git_create_or_switch_branch(
    branch_name: str,
    create: bool = False,
    repo_path: str = ".",
) -> str:
    """Create or switch a git branch after explicit user approval."""
    from safety_gate import guard_action

    try:
        root = _resolve_repo(repo_path)
        branch = _validate_branch_name(branch_name)
    except Exception as exc:
        return str(exc)

    action_label = f"Create and switch to branch '{branch}'" if create else f"Switch to branch '{branch}'"
    blocked = await guard_action("git_create_or_switch_branch", f"{action_label} in {root.name}?")
    if blocked:
        return blocked

    cmd = ["git", "checkout", "-b", branch] if create else ["git", "checkout", branch]
    proc = await asyncio.to_thread(_run_cmd, cmd, root, 20)
    log_action("dev", "git_branch", {"branch": branch, "create": create}, f"rc={proc.returncode}")
    if proc.returncode != 0:
        return f"Git branch operation failed: {(proc.stderr or proc.stdout).strip()[:400]}"
    return f"Switched to branch '{branch}'."


@function_tool()
async def git_safe_commit(message: str, files: str = "", repo_path: str = ".") -> str:
    """Stage selected safe files (blocks .env/secrets/conflicts) and commit after explicit approval."""
    from safety_gate import guard_action

    clean_msg = " ".join((message or "").split()).strip()[:200]
    if not clean_msg:
        return "Please provide a commit message."
    try:
        root = _resolve_repo(repo_path)
    except Exception as exc:
        return str(exc)

    targets = [p.strip() for p in re.split(r"[,;]+", files or "") if p.strip()]
    blocked_files = [t for t in targets if _SECRET_FILE_RE.search(t.replace("\\", "/"))]
    if blocked_files:
        return f"Blocked committing sensitive file(s): {', '.join(blocked_files)}"

    if targets:
        stage_proc = await asyncio.to_thread(_run_cmd, ["git", "add", "--", *targets], root, 20)
        if stage_proc.returncode != 0:
            return f"Failed to stage files: {(stage_proc.stderr or stage_proc.stdout).strip()[:400]}"

    staged_names = [
        ln.strip()
        for ln in (await asyncio.to_thread(_run_cmd, ["git", "diff", "--cached", "--name-only"], root, 15)).stdout.splitlines()
        if ln.strip()
    ]
    if not staged_names:
        return "Nothing is staged to commit. Specify safe file paths in `files`."

    staged_secrets = [f for f in staged_names if _SECRET_FILE_RE.search(f.replace("\\", "/"))]
    if staged_secrets:
        return f"Blocked: sensitive file(s) staged: {', '.join(staged_secrets)}"

    diff_txt = (await asyncio.to_thread(_run_cmd, ["git", "diff", "--cached"], root, 15)).stdout or ""
    added = [ln[1:] for ln in diff_txt.splitlines() if ln.startswith("+") and not ln.startswith("+++")]
    if _CONFLICT_RE.search("\n".join(added)):
        return "Blocked: merge conflict markers found in staged diff."
    if any(looks_secret(ln) for ln in added):
        return "Blocked: potential secret/token/password detected in staged diff."

    preview = ", ".join(staged_names[:8]) + (f" (+{len(staged_names) - 8} more)" if len(staged_names) > 8 else "")
    blocked = await guard_action(
        "git_safe_commit",
        f"Commit {len(staged_names)} file(s) [{preview}] with message: '{clean_msg}'?",
    )
    if blocked:
        return blocked

    proc = await asyncio.to_thread(_run_cmd, ["git", "commit", "-m", clean_msg], root, 30)
    log_action("dev", "git_safe_commit", {"files": len(staged_names)}, f"rc={proc.returncode}")
    if proc.returncode != 0:
        return f"Commit failed: {(proc.stderr or proc.stdout).strip()[:400]}"
    return redact((proc.stdout or "Committed successfully.").strip()[:600])


@function_tool()
async def git_safe_push(remote: str = "origin", branch: str = "", repo_path: str = ".") -> str:
    """Push current or specified branch to remote (never force-pushes; requires explicit approval)."""
    from safety_gate import guard_action

    try:
        root = _resolve_repo(repo_path)
        rem = _validate_branch_name(remote)
        if not branch.strip():
            bp = await asyncio.to_thread(_run_cmd, ["git", "branch", "--show-current"], root, 10)
            target_branch = _validate_branch_name(bp.stdout.strip())
        else:
            target_branch = _validate_branch_name(branch)
    except Exception as exc:
        return str(exc)

    blocked = await guard_action(
        "git_safe_push",
        f"Push '{target_branch}' to '{rem}' in {root.name} (no force)?",
    )
    if blocked:
        return blocked

    proc = await asyncio.to_thread(_run_cmd, ["git", "push", rem, target_branch], root, 60)
    log_action("dev", "git_safe_push", {"remote": rem, "branch": target_branch}, f"rc={proc.returncode}")
    if proc.returncode != 0:
        return f"Push failed: {redact((proc.stderr or proc.stdout).strip())[:500]}"
    return f"Pushed '{target_branch}' to '{rem}' successfully."


@function_tool()
async def run_project_tests(test_target: str = "", repo_path: str = ".") -> str:
    """Run project tests safely (pytest or npm test) with timeout and concise failure output."""
    try:
        root = _resolve_repo(repo_path)
    except Exception as exc:
        return str(exc)

    target = (test_target or "").strip()
    if target.startswith("-") or ".." in target:
        return f"Invalid test target: '{target}'."

    def _exec() -> subprocess.CompletedProcess[str]:
        venv_py = root / ".venv" / "Scripts" / "python.exe"
        py_exe = str(venv_py) if venv_py.is_file() else sys.executable
        if (root / "pytest.ini").is_file() or (root / "tests").is_dir() or target.endswith(".py"):
            cmd = [py_exe, "-m", "pytest", "-q", "--tb=short"]
            if target:
                cmd.append(target)
            return _run_cmd(cmd, root, timeout=120)
        npm = shutil.which("npm")
        if npm and (root / "package.json").is_file():
            return _run_cmd([npm, "test", "--", "--watchAll=false"], root, timeout=120)
        raise FileNotFoundError("No supported test runner (pytest or npm) found in this repo.")

    try:
        proc = await asyncio.to_thread(_exec)
    except subprocess.TimeoutExpired:
        return "Test run timed out after 120 seconds."
    except Exception as exc:
        return str(exc)

    log_action("dev", "run_project_tests", {"target": target}, f"rc={proc.returncode}")
    out = redact((proc.stdout or proc.stderr or "").strip())
    status = "PASSED" if proc.returncode == 0 else "FAILED"
    return f"Tests {status} (exit {proc.returncode}):\n{out[-1800:]}"
