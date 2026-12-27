"""Persistent, dependency-aware parallel autonomous task engine for Nova.

Extends `execute_multi_task` (kept 100% backwards-compatible) with:
- SQLite persistence (`task_plans` & `autonomous_tasks` in `nova.db`)
- Topological dependency resolution with cycle detection
- Parallel execution of independent ready steps (`asyncio.gather`)
- Automatic retries with exponential backoff & failure recovery
- Background execution, progress tracking (`task_status`), and cancellation
- Compensating rollback actions in reverse completion order
- Explicit `safety_gate` approval for destructive/sensitive tool steps
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
import uuid
from typing import Any

from livekit.agents import function_tool

from Tools.nova_store import _LOCK, connect, log_action, redact

_SENSITIVE_TOOL_RE = re.compile(
    r"(?:^|_)(?:delete|remove|drop|wipe|shutdown|restart|reboot|lock_pc|"
    r"forget|send_email|send_whatsapp|send_media|instagram_message|run_terminal|"
    r"clean_temp|format|kill|revoke|close_app)(?:$|_)",
    re.IGNORECASE,
)

_BG_TASKS: dict[str, asyncio.Task[str]] = {}
_CANCEL_REQUESTED: set[str] = set()
_MAX_STEPS = 20
_MAX_RETRIES_CAP = 3


def _ensure_tables() -> None:
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS task_plans (
                plan_id TEXT PRIMARY KEY,
                goal TEXT NOT NULL,
                status TEXT NOT NULL,
                rollback_on_failure INTEGER DEFAULT 0,
                created_ts REAL NOT NULL,
                updated_ts REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS autonomous_tasks (
                plan_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                params_json TEXT NOT NULL,
                depends_json TEXT NOT NULL,
                max_retries INTEGER DEFAULT 0,
                attempts INTEGER DEFAULT 0,
                status TEXT NOT NULL,
                result TEXT DEFAULT '',
                rollback_tool TEXT DEFAULT '',
                rollback_params_json TEXT DEFAULT '{}',
                completed_order INTEGER DEFAULT 0,
                updated_ts REAL NOT NULL,
                PRIMARY KEY (plan_id, task_id)
            );
            """
        )


def _resolve_tool(tool_name: str):
    """Resolve a registered tool callable from the active agent instance."""
    try:
        import tools as _tools_reg

        inst = getattr(_tools_reg, "assistant_instance", None)
        if inst is not None:
            for t in getattr(inst, "_tools", []) or []:
                fn = getattr(t, "__wrapped__", t)
                name = getattr(t, "name", None) or getattr(fn, "__name__", None)
                if name == tool_name:
                    return t
    except Exception:
        pass
    return globals().get(tool_name)


def _list_registered_tool_names(limit: int = 80) -> list[str]:
    names: list[str] = []
    try:
        import tools as _tools_reg

        inst = getattr(_tools_reg, "assistant_instance", None)
        for t in (getattr(inst, "_tools", []) or [])[:limit]:
            fn = getattr(t, "__wrapped__", t)
            name = getattr(t, "name", None) or getattr(fn, "__name__", None)
            if name:
                names.append(str(name))
    except Exception:
        pass
    return names


def _is_sensitive_tool(tool_name: str) -> bool:
    return bool(_SENSITIVE_TOOL_RE.search((tool_name or "").strip()))


def _normalize_steps(raw_steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate task DAG steps, dependencies, and reject cycles."""
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ValueError("Task plan must contain at least one step.")
    if len(raw_steps) > _MAX_STEPS:
        raise ValueError(f"Task plan exceeds maximum of {_MAX_STEPS} steps.")

    steps: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_steps, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"Step {idx} must be an object.")
        tool_name = str(item.get("tool_name") or "").strip()
        if not tool_name:
            raise ValueError(f"Step {idx} is missing 'tool_name'.")
        tid = str(item.get("id") or f"t{idx}").strip()
        if tid in seen_ids:
            raise ValueError(f"Duplicate task id '{tid}'.")
        seen_ids.add(tid)
        params = item.get("params") or {}
        if not isinstance(params, dict):
            raise ValueError(f"Step '{tid}' params must be a dict.")
        deps = item.get("depends_on") or []
        if isinstance(deps, str):
            deps = [deps]
        if not isinstance(deps, list):
            raise ValueError(f"Step '{tid}' depends_on must be a list.")
        max_retries = max(0, min(int(item.get("retries", 0) or 0), _MAX_RETRIES_CAP))
        rb_tool = str(item.get("rollback_tool") or "").strip()
        rb_params = item.get("rollback_params") or {}
        if not isinstance(rb_params, dict):
            rb_params = {}
        steps.append(
            {
                "id": tid,
                "tool_name": tool_name,
                "params": params,
                "depends_on": [str(d).strip() for d in deps if str(d).strip()],
                "max_retries": max_retries,
                "rollback_tool": rb_tool,
                "rollback_params": rb_params,
            }
        )

    # Validate dependency references and check for cycles using Kahn's algorithm.
    indegree: dict[str, int] = {s["id"]: 0 for s in steps}
    adj: dict[str, list[str]] = {s["id"]: [] for s in steps}
    for s in steps:
        for dep in s["depends_on"]:
            if dep not in seen_ids:
                raise ValueError(f"Task '{s['id']}' depends on unknown task '{dep}'.")
            if dep == s["id"]:
                raise ValueError(f"Task '{s['id']}' cannot depend on itself.")
            adj[dep].append(s["id"])
            indegree[s["id"]] += 1

    queue = [tid for tid, deg in indegree.items() if deg == 0]
    visited = 0
    while queue:
        cur = queue.pop(0)
        visited += 1
        for nxt in adj[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)
    if visited != len(steps):
        raise ValueError("Task plan contains a dependency cycle.")
    return steps


def recover_interrupted_plans() -> int:
    """Mark plans/tasks left in 'running' after a crash or restart as failed-recoverable."""
    _ensure_tables()
    now = time.time()
    with _LOCK, contextlib.closing(connect()) as con, con:
        cur_p = con.execute(
            "UPDATE task_plans SET status = 'failed', updated_ts = ? WHERE status = 'running'",
            (now,),
        )
        con.execute(
            "UPDATE autonomous_tasks SET status = 'failed', "
            "result = 'Interrupted by restart — safe to retry.', updated_ts = ? "
            "WHERE status = 'running'",
            (now,),
        )
        return int(cur_p.rowcount or 0)


def _persist_plan(
    plan_id: str,
    goal: str,
    steps: list[dict[str, Any]],
    rollback_on_failure: bool,
) -> None:
    _ensure_tables()
    now = time.time()
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            "INSERT INTO task_plans (plan_id, goal, status, rollback_on_failure, created_ts, updated_ts) "
            "VALUES (?, ?, 'pending', ?, ?, ?)",
            (plan_id, redact(goal)[:400], 1 if rollback_on_failure else 0, now, now),
        )
        con.executemany(
            "INSERT INTO autonomous_tasks "
            "(plan_id, task_id, tool_name, params_json, depends_json, max_retries, attempts, "
            "status, result, rollback_tool, rollback_params_json, completed_order, updated_ts) "
            "VALUES (?, ?, ?, ?, ?, ?, 0, 'pending', '', ?, ?, 0, ?)",
            [
                (
                    plan_id,
                    s["id"],
                    s["tool_name"],
                    redact(json.dumps(s["params"], ensure_ascii=False, default=str)),
                    json.dumps(s["depends_on"]),
                    s["max_retries"],
                    s["rollback_tool"],
                    redact(json.dumps(s["rollback_params"], ensure_ascii=False, default=str)),
                    now,
                )
                for s in steps
            ],
        )


def _update_plan_status(plan_id: str, status: str) -> None:
    _ensure_tables()
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            "UPDATE task_plans SET status = ?, updated_ts = ? WHERE plan_id = ?",
            (status, time.time(), plan_id),
        )


def _update_task_row(
    plan_id: str,
    task_id: str,
    *,
    status: str,
    attempts: int | None = None,
    result: str | None = None,
    completed_order: int | None = None,
) -> None:
    _ensure_tables()
    sets = ["status = ?", "updated_ts = ?"]
    vals: list[Any] = [status, time.time()]
    if attempts is not None:
        sets.append("attempts = ?")
        vals.append(int(attempts))
    if result is not None:
        sets.append("result = ?")
        vals.append(redact(str(result))[:500])
    if completed_order is not None:
        sets.append("completed_order = ?")
        vals.append(int(completed_order))
    vals.extend([plan_id, task_id])
    with _LOCK, contextlib.closing(connect()) as con, con:
        con.execute(
            f"UPDATE autonomous_tasks SET {', '.join(sets)} WHERE plan_id = ? AND task_id = ?",
            vals,
        )


async def _run_rollback(plan_id: str, completed_steps: list[dict[str, Any]]) -> list[str]:
    """Run compensating rollback tools in reverse completion order."""
    from safety_gate import is_aborted

    notes: list[str] = []
    for step in reversed(completed_steps):
        rb_tool = step.get("rollback_tool") or ""
        if not rb_tool:
            continue
        if is_aborted():
            notes.append(f"Rollback halted (abort active) before {step['id']}.")
            break
        fn = _resolve_tool(rb_tool)
        if not fn:
            notes.append(f"Rollback tool '{rb_tool}' for {step['id']} not found.")
            continue
        try:
            out = await fn(**(step.get("rollback_params") or {}))
            _update_task_row(plan_id, step["id"], status="rolled_back", result=f"rollback: {out}")
            notes.append(f"Rolled back {step['id']} via {rb_tool}.")
        except Exception as exc:
            notes.append(f"Rollback failed for {step['id']} ({rb_tool}): {exc}")
    return notes


async def _execute_single_step(
    plan_id: str,
    step: dict[str, Any],
) -> tuple[bool, str, int]:
    from safety_gate import guard_action, is_aborted

    tid = step["id"]
    tool_name = step["tool_name"]
    params = step["params"]

    if plan_id in _CANCEL_REQUESTED or is_aborted():
        _update_task_row(plan_id, tid, status="cancelled", result="Cancelled before start.")
        return False, "cancelled", 0

    fn = _resolve_tool(tool_name)
    if not fn:
        msg = f"Tool '{tool_name}' not found."
        _update_task_row(plan_id, tid, status="failed", attempts=1, result=msg)
        return False, msg, 1

    if _is_sensitive_tool(tool_name):
        blocked = await guard_action(
            tool_name,
            f"Run sensitive autonomous step '{tid}' ({tool_name})?",
        )
        if blocked:
            _update_task_row(plan_id, tid, status="cancelled", attempts=1, result=blocked)
            return False, f"cancelled:{blocked}", 1

    max_attempts = 1 + int(step.get("max_retries", 0))
    last_err = ""
    for attempt in range(1, max_attempts + 1):
        if plan_id in _CANCEL_REQUESTED or is_aborted():
            _update_task_row(plan_id, tid, status="cancelled", attempts=attempt, result="Cancelled.")
            return False, "cancelled", attempt
        _update_task_row(plan_id, tid, status="running", attempts=attempt)
        try:
            out = await fn(**params)
            text = str(out)
            _update_task_row(plan_id, tid, status="completed", attempts=attempt, result=text)
            return True, text, attempt
        except Exception as exc:
            last_err = str(exc)
            if attempt < max_attempts:
                await asyncio.sleep(0.15 * (2 ** (attempt - 1)))
    _update_task_row(plan_id, tid, status="failed", attempts=max_attempts, result=last_err)
    return False, last_err, max_attempts


async def _execute_plan_dag(
    plan_id: str,
    goal: str,
    steps: list[dict[str, Any]],
    *,
    rollback_on_failure: bool = False,
) -> str:
    """Execute a validated task DAG in parallel ready waves with recovery & rollback."""
    _update_plan_status(plan_id, "running")
    pending: dict[str, dict[str, Any]] = {s["id"]: s for s in steps}
    done_ids: set[str] = set()
    completed_steps: list[dict[str, Any]] = []
    failed_any = False
    cancelled = False
    lines: list[str] = []
    order = 0

    try:
        while pending:
            if plan_id in _CANCEL_REQUESTED:
                cancelled = True
                break
            ready = [
                s for s in pending.values() if all(dep in done_ids for dep in s["depends_on"])
            ]
            if not ready:
                # Downstream tasks blocked by a failed/cancelled dependency.
                for tid in list(pending):
                    _update_task_row(plan_id, tid, status="cancelled", result="Blocked by failed dependency.")
                    lines.append(f"Skipped {tid}: dependency failed.")
                break
            for s in ready:
                pending.pop(s["id"], None)

            outcomes = await asyncio.gather(
                *(_execute_single_step(plan_id, s) for s in ready),
                return_exceptions=False,
            )
            for step, (ok, msg, attempts) in zip(ready, outcomes):
                if ok:
                    order += 1
                    done_ids.add(step["id"])
                    completed_steps.append(step)
                    _update_task_row(plan_id, step["id"], status="completed", completed_order=order)
                    lines.append(f"✅ {step['id']} ({step['tool_name']}, attempt {attempts}): {msg[:180]}")
                elif msg == "cancelled" or msg.startswith("cancelled:"):
                    cancelled = True
                    reason = msg.split(":", 1)[1].strip() if ":" in msg else "cancelled"
                    lines.append(f"⏹ {step['id']} ({step['tool_name']}): cancelled ({reason})")
                else:
                    failed_any = True
                    lines.append(f"❌ {step['id']} ({step['tool_name']}, attempt {attempts}): {msg[:180]}")

            if failed_any or cancelled:
                for tid in list(pending):
                    _update_task_row(plan_id, tid, status="cancelled", result="Plan stopped.")
                break

        rollback_notes: list[str] = []
        if (failed_any or cancelled) and rollback_on_failure and completed_steps:
            rollback_notes = await _run_rollback(plan_id, completed_steps)

        final_status = (
            "cancelled" if cancelled else ("failed" if failed_any else "completed")
        )
        _update_plan_status(plan_id, final_status)
        log_action(
            "tasks",
            "plan_and_run_goal",
            {"plan_id": plan_id, "steps": len(steps), "rollback": rollback_on_failure},
            final_status,
        )
        header = f"Goal plan {plan_id} ({final_status}): {goal[:100]}"
        body = "\n".join(lines + rollback_notes)
        return f"{header}\n{body}".strip()
    finally:
        _BG_TASKS.pop(plan_id, None)
        _CANCEL_REQUESTED.discard(plan_id)


def _decompose_goal_with_llm(goal: str) -> list[dict[str, Any]]:
    """Ask cloud_router to break a goal into a JSON list of safe tool steps."""
    from Tools.cloud_router import chat_with_failover

    tool_names = _list_registered_tool_names(limit=90)
    prompt = (
        "Decompose the user goal into a minimal JSON array of task steps. "
        "Return ONLY valid JSON — no prose or markdown fences. "
        'Each item: {"id":"t1","tool_name":"...","params":{},"depends_on":[],"retries":1}. '
        f"Available tools: {', '.join(tool_names) if tool_names else 'none'}. "
        f"Goal: {goal}"
    )
    reply, _ = chat_with_failover(
        [{"role": "user", "content": prompt}],
        max_tokens=500,
        temperature=0.1,
        cache_ttl_s=60.0,
    )
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", reply.strip(), flags=re.IGNORECASE)
    data = json.loads(cleaned)
    if not isinstance(data, list):
        raise ValueError("Planner did not return a JSON list of steps.")
    return data


@function_tool()
async def execute_multi_task(tasks: list[dict]) -> str:
    """
    Executes multiple tools concurrently (or respecting optional depends_on).

    Args:
        tasks: A list of dictionaries, each containing:
            - 'tool_name': Name of the tool (string)
            - 'params': Dictionary of parameters for that tool

    Returns:
        A message indicating completion of all tasks.
    """
    from safety_gate import is_aborted

    if not tasks:
        return "🔹 Multi-Task Execution Complete:\n(no tasks provided)"
    if is_aborted():
        return "Stopped (abort active)."

    async def _run_one(idx: int, task: dict[str, Any]) -> str:
        tool_name = task.get("tool_name")
        params = task.get("params", {}) or {}
        if not tool_name:
            return f"⚠️ Task {idx}: 'tool_name' missing."
        tool_func = _resolve_tool(str(tool_name))
        if not tool_func:
            return f"⚠️ Task {idx}: Tool '{tool_name}' not found."
        try:
            result = await tool_func(**params)
            return f"✅ Task {idx} ({tool_name}) executed: {result}"
        except Exception as e:
            return f"❌ Task {idx} ({tool_name}) failed: {e}"

    results = await asyncio.gather(
        *(_run_one(idx, task) for idx, task in enumerate(tasks, start=1))
    )
    return "🔹 Multi-Task Execution Complete:\n" + "\n".join(results)


@function_tool()
async def plan_and_run_goal(
    goal: str,
    steps_json: str = "",
    run_in_background: bool = False,
    rollback_on_failure: bool = False,
) -> str:
    """Persist and run a goal-based parallel task plan with dependencies, retries, and rollback.

    Args:
        goal: Short description of the goal to accomplish.
        steps_json: Optional JSON list of steps with id, tool_name, params, depends_on, retries,
            and optional rollback_tool / rollback_params. Leave blank to auto-plan via cloud_router.
        run_in_background: Return immediately with the plan_id while executing asynchronously.
        rollback_on_failure: Execute compensating rollback_tool steps if any step fails.
    """
    clean_goal = (goal or "").strip()
    if not clean_goal:
        return "Please describe the goal to plan and execute."
    try:
        raw_steps = (
            json.loads(steps_json)
            if (steps_json or "").strip()
            else await asyncio.to_thread(_decompose_goal_with_llm, clean_goal)
        )
        steps = _normalize_steps(raw_steps)
    except Exception as exc:
        return f"Could not build task plan: {exc}"

    plan_id = f"plan_{uuid.uuid4().hex[:8]}"
    _persist_plan(plan_id, clean_goal, steps, rollback_on_failure=rollback_on_failure)

    coro = _execute_plan_dag(
        plan_id, clean_goal, steps, rollback_on_failure=rollback_on_failure
    )
    if run_in_background:
        _BG_TASKS[plan_id] = asyncio.create_task(coro)
        return (
            f"Started goal plan '{plan_id}' in background ({len(steps)} step(s)). "
            f"Check progress with task_status('{plan_id}') or stop with cancel_task_plan('{plan_id}')."
        )
    return await coro


@function_tool()
async def task_status(plan_id: str = "") -> str:
    """Show progress, dependencies, retries, and results for persistent autonomous task plans."""
    _ensure_tables()
    pid = (plan_id or "").strip()
    with _LOCK, contextlib.closing(connect()) as con:
        if pid:
            plan = con.execute(
                "SELECT plan_id, goal, status, rollback_on_failure FROM task_plans WHERE plan_id = ?",
                (pid,),
            ).fetchone()
            if not plan:
                return f"Task plan '{pid}' not found."
            rows = con.execute(
                "SELECT task_id, tool_name, status, attempts, max_retries, depends_json, result "
                "FROM autonomous_tasks WHERE plan_id = ? ORDER BY rowid ASC",
                (pid,),
            ).fetchall()
            lines = [f"Plan {plan[0]} [{plan[2]}]: {plan[1]}"]
            for tid, tool_name, st, att, mr, deps, res in rows:
                dep_txt = f" deps={deps}" if deps and deps != "[]" else ""
                lines.append(f"- {tid} ({tool_name}): {st} (attempts {att}/{mr + 1}){dep_txt} {str(res)[:100]}".rstrip())
            return "\n".join(lines)

        plans = con.execute(
            "SELECT plan_id, goal, status FROM task_plans ORDER BY updated_ts DESC LIMIT 10"
        ).fetchall()
        if not plans:
            return "No autonomous task plans recorded yet."
        return "Recent task plans:\n" + "\n".join(
            f"- {p[0]} [{p[2]}]: {str(p[1])[:80]}" for p in plans
        )


@function_tool()
async def cancel_task_plan(plan_id: str, rollback: bool = False) -> str:
    """Cancel a running or pending autonomous task plan and optionally roll back completed steps."""
    pid = (plan_id or "").strip()
    if not pid:
        return "Please provide a plan_id to cancel."
    _ensure_tables()
    _CANCEL_REQUESTED.add(pid)
    bg = _BG_TASKS.get(pid)
    if bg is not None and not bg.done():
        bg.cancel()
    with _LOCK, contextlib.closing(connect()) as con:
        row = con.execute("SELECT status FROM task_plans WHERE plan_id = ?", (pid,)).fetchone()
        if not row:
            _CANCEL_REQUESTED.discard(pid)
            return f"Task plan '{pid}' not found."
        comp_rows = con.execute(
            "SELECT task_id, rollback_tool, rollback_params_json "
            "FROM autonomous_tasks WHERE plan_id = ? AND status = 'completed' "
            "ORDER BY completed_order ASC",
            (pid,),
        ).fetchall()
    _update_plan_status(pid, "cancelled")
    rb_notes: list[str] = []
    if rollback and comp_rows:
        steps = [
            {
                "id": str(r[0]),
                "rollback_tool": str(r[1] or ""),
                "rollback_params": json.loads(r[2] or "{}"),
            }
            for r in comp_rows
        ]
        rb_notes = await _run_rollback(pid, steps)
    _CANCEL_REQUESTED.discard(pid)
    log_action("tasks", "cancel_task_plan", {"plan_id": pid, "rollback": rollback}, "cancelled")
    suffix = ("\n" + "\n".join(rb_notes)) if rb_notes else ""
    return f"Cancelled task plan '{pid}'.{suffix}"
