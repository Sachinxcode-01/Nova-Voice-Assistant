"""Centralized cognitive multi-agent orchestrator for Nova.

Reuses existing infrastructure (zero duplicate engines):
- `Tools.tool_packs`: dynamic tool discovery across registered packs
- `Tools.multi_task`: persistent DAG storage, parallel ready waves, retries,
  rollback, cancellation, and restart recovery
- `Tools.cloud_router`: complexity-aware model routing & pooled HTTP failover
- `Tools.memory_bank`: temporary-memory privacy guard
- `safety_gate`: centralized authorization & emergency double-Esc abort
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any

from livekit.agents import function_tool

from Tools.multi_task import (
    _execute_plan_dag,
    _normalize_steps,
    _persist_plan,
    _resolve_tool,
    recover_interrupted_plans,
)
from Tools.nova_store import log_action, redact
from Tools.tool_packs import _PACK_INDEX, _REGISTRY, classify_tool


@dataclass(frozen=True)
class AgentProfile:
    name: str
    role: str
    keywords: tuple[str, ...]
    packs: tuple[str, ...]
    complexity: str = "balanced"  # fast | balanced | deep
    max_steps: int = 8


SPECIALIST_AGENTS: dict[str, AgentProfile] = {
    "coding": AgentProfile(
        name="coding",
        role="Repository analysis, code review, debugging, Git, IDE & test execution",
        keywords=("code", "bug", "error", "debug", "git", "branch", "commit", "push", "test", "pytest", "ruff", "repo", "diff", "vscode", "antigravity", "compile", "syntax", "refactor"),
        packs=("vscode", "antigravity", "core"),
        complexity="deep",
    ),
    "research": AgentProfile(
        name="research",
        role="Web search, document/video summarization, local RAG & past chat recall",
        keywords=("search", "research", "news", "summarize", "summary", "pdf", "video", "youtube", "explain", "compare", "rag", "docs", "paper", "article", "recall"),
        packs=("core", "pdf"),
        complexity="balanced",
    ),
    "vision": AgentProfile(
        name="vision",
        role="Screen & camera intelligence, OCR, photo-to-sketch & face verification",
        keywords=("screen", "camera", "photo", "image", "sketch", "face", "ocr", "screenshot", "look", "see", "visual", "shop_from_camera"),
        packs=("core",),
        complexity="balanced",
    ),
    "productivity": AgentProfile(
        name="productivity",
        role="Calendar, reminders, email, study plans, quizzes, spreadsheets & analytics",
        keywords=("calendar", "reminder", "email", "gmail", "schedule", "plan", "study", "flashcard", "quiz", "exam", "excel", "sheet", "pdf", "note", "productivity", "brief"),
        packs=("pdf", "excel", "study", "core"),
        complexity="balanced",
    ),
    "security": AgentProfile(
        name="security",
        role="Authorized recon, antivirus scan, startup hygiene, Voice/Face ID & privacy",
        keywords=("security", "recon", "scan", "virus", "startup", "privacy", "permission", "audit", "vulnerability", "voice id", "face id"),
        packs=("security", "core"),
        complexity="deep",
    ),
    "device": AgentProfile(
        name="device",
        role="Windows diagnostics, apps, settings, files, continuity bridge & Home Assistant",
        keywords=("windows", "battery", "ram", "cpu", "network", "dns", "wifi", "bluetooth", "volume", "brightness", "app", "window", "hung", "frozen", "crash", "update", "winget", "folder", "organize", "phone", "home assistant", "light", "switch"),
        packs=("continuity", "security", "core"),
        complexity="fast",
    ),
    "assistant": AgentProfile(
        name="assistant",
        role="Memory, routines, maps, media, cricket, companion care & contextual banter",
        keywords=("remember", "forget", "memory", "routine", "workflow", "song", "music", "spotify", "bytune", "map", "route", "weather", "cricket", "roast", "joke", "wallpaper"),
        packs=("media", "shopping_maps", "messaging", "core"),
        complexity="fast",
    ),
}

_WORKSPACES: dict[str, dict[str, Any]] = {}
_MAX_GLOBAL_STEPS = 16


def route_goal_to_agents(goal: str) -> list[AgentProfile]:
    """Select ordered specialist agent profile(s) matching a natural-language goal."""
    low = (goal or "").lower()
    scored: list[tuple[int, AgentProfile]] = []
    for profile in SPECIALIST_AGENTS.values():
        hits = sum(1 for kw in profile.keywords if kw in low)
        if hits > 0:
            scored.append((hits, profile))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [p for _h, p in scored[:3]] if scored else [SPECIALIST_AGENTS["assistant"]]


def discover_tools_for_goal(goal: str, *, max_tools: int = 15) -> list[str]:
    """Dynamically rank registered tools matching the goal intent without an API call."""
    tokens = {
        tok
        for tok in re.findall(r"[a-z0-9_]{3,}", (goal or "").lower())
        if tok not in {"the", "and", "for", "with", "from", "into", "this", "that", "please", "nova"}
    }
    if not _REGISTRY:
        return []
    agents = route_goal_to_agents(goal)
    preferred_packs = {p for a in agents for p in a.packs}

    scored: list[tuple[int, str]] = []
    for name in _REGISTRY:
        n_low = name.lower()
        score = 0
        if classify_tool(name) in preferred_packs:
            score += 1
        for tok in tokens:
            if tok in n_low:
                score += 4
        if score > 1:
            scored.append((score, name))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [name for _s, name in scored[: max(1, min(int(max_tools or 15), 30))]]


def _set_workspace_context(agent_name: str, key: str, value: Any) -> None:
    """Store bounded, redacted shared context unless temporary-memory mode is active."""
    try:
        from Tools.memory_bank import is_temporary_memory_mode

        if is_temporary_memory_mode():
            return
    except ImportError:
        pass
    ws = _WORKSPACES.setdefault(agent_name, {})
    ws[key] = redact(str(value))[:400]
    ws["_updated_at"] = time.time()


def get_workspace_context(agent_name: str) -> dict[str, Any]:
    """Return isolated workspace context copy for one specialist agent."""
    return dict(_WORKSPACES.get(agent_name, {}))


def clear_workspaces() -> None:
    _WORKSPACES.clear()


def _decompose_with_agents(goal: str, agents: list[AgentProfile], candidate_tools: list[str]) -> list[dict[str, Any]]:
    from Tools.cloud_router import chat_with_failover

    primary = agents[0]
    agent_roles = "; ".join(f"{a.name}: {a.role}" for a in agents)
    prompt = (
        "Plan the minimal safe JSON array of tool calls to accomplish the user goal. "
        "Return ONLY a JSON array, no prose or fences. "
        'Each item: {"id":"t1","tool_name":"...","params":{},"depends_on":[],"retries":1}. '
        f"Max {min(primary.max_steps, _MAX_GLOBAL_STEPS)} steps. "
        f"Assigned specialist agents: {agent_roles}. "
        f"Candidate tools: {', '.join(candidate_tools) if candidate_tools else 'none'}. "
        f"Goal: {goal}"
    )
    reply, _ = chat_with_failover(
        [{"role": "user", "content": prompt}],
        max_tokens=500,
        temperature=0.1,
        cache_ttl_s=60.0,
        complexity=primary.complexity,
    )
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", reply.strip(), flags=re.IGNORECASE)
    data = json.loads(cleaned)
    if not isinstance(data, list):
        raise ValueError("Orchestrator planner did not return a JSON list.")
    return data[:_MAX_GLOBAL_STEPS]


async def _run_with_fallback(
    plan_id: str,
    goal: str,
    steps: list[dict[str, Any]],
    *,
    rollback_on_failure: bool,
    fallback_tool: str = "",
    fallback_params: dict[str, Any] | None = None,
) -> str:
    from safety_gate import is_aborted

    out = await _execute_plan_dag(plan_id, goal, steps, rollback_on_failure=rollback_on_failure)
    if "(failed)" in out and fallback_tool and not is_aborted():
        fn = _resolve_tool(fallback_tool)
        if fn is not None:
            try:
                alt = await fn(**(fallback_params or {}))
                out += f"\nFallback ({fallback_tool}): {redact(str(alt))[:300]}"
            except Exception as exc:
                out += f"\nFallback ({fallback_tool}) failed: {exc}"
    return out


@function_tool()
async def list_specialist_agents() -> str:
    """List Nova's specialized AI agents, routing roles, complexity tiers, and tool pack coverage."""
    lines = ["Specialist Agents:"]
    for profile in SPECIALIST_AGENTS.values():
        tool_cnt = sum(len(_PACK_INDEX.get(p, ())) for p in profile.packs)
        lines.append(
            f"- {profile.name} [{profile.complexity}]: {profile.role} "
            f"(packs={','.join(profile.packs)}, ~{tool_cnt} tools)"
        )
    return "\n".join(lines)


@function_tool()
async def orchestrate_goal(
    goal: str,
    steps_json: str = "",
    run_in_background: bool = False,
    rollback_on_failure: bool = False,
    fallback_tool: str = "",
) -> str:
    """Route a goal to specialist agent(s), discover tools, and run a persistent verified DAG plan.

    Reuses `Tools.multi_task` for parallel wave execution, retries, cancellation,
    rollback, and restart recovery while isolating per-agent workspace context.
    """
    from safety_gate import is_aborted

    clean_goal = (goal or "").strip()
    if not clean_goal:
        return "Describe the goal you want me to orchestrate."
    if is_aborted():
        return "Stopped (emergency abort active)."

    recover_interrupted_plans()
    agents = route_goal_to_agents(clean_goal)
    agent_names = [a.name for a in agents]
    candidates = discover_tools_for_goal(clean_goal, max_tools=15)

    try:
        raw_steps = (
            json.loads(steps_json)
            if (steps_json or "").strip()
            else await asyncio.to_thread(_decompose_with_agents, clean_goal, agents, candidates)
        )
        steps = _normalize_steps(raw_steps[:_MAX_GLOBAL_STEPS])
    except Exception as exc:
        log_action("orchestrator", "orchestrate_goal", {"agents": agent_names}, f"plan_error:{type(exc).__name__}")
        return f"Could not orchestrate goal ({', '.join(agent_names)}): {exc}"

    plan_id = f"orch_{uuid.uuid4().hex[:8]}"
    _persist_plan(plan_id, clean_goal, steps, rollback_on_failure=rollback_on_failure)
    _set_workspace_context(agents[0].name, "last_plan", plan_id)
    _set_workspace_context(agents[0].name, "last_goal", clean_goal)

    coro = _run_with_fallback(
        plan_id,
        clean_goal,
        steps,
        rollback_on_failure=rollback_on_failure,
        fallback_tool=(fallback_tool or "").strip(),
    )
    log_action(
        "orchestrator",
        "orchestrate_goal",
        {"plan_id": plan_id, "agents": agent_names, "steps": len(steps), "bg": run_in_background},
        "launched",
    )
    if run_in_background:
        from Tools.multi_task import _BG_TASKS

        _BG_TASKS[plan_id] = asyncio.create_task(coro)
        return (
            f"Orchestrated '{plan_id}' in background via agent(s): {', '.join(agent_names)} "
            f"({len(steps)} step(s)). Check with task_status('{plan_id}') or cancel with cancel_task_plan('{plan_id}')."
        )
    result = await coro
    return f"Agents: {', '.join(agent_names)}\n{result}"
