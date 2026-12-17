from livekit.agents import function_tool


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


@function_tool()
async def execute_multi_task(tasks: list[dict]) -> str:
    """
    Executes multiple tools sequentially as per user request.

    Args:
        tasks: A list of dictionaries, each containing:
            - 'tool_name': Name of the tool (string)
            - 'params': Dictionary of parameters for that tool

        Example:
        tasks = [
            {"tool_name": "get_weather", "params": {"city": "Surat"}},
            {"tool_name": "play_media", "params": {"media_name": "song"}},
            {"tool_name": "control_system_volume", "params": {"prompt": "set volume", "volume_level": 50}}
        ]

    Returns:
        A message indicating completion of all tasks.
    """
    results = []

    for idx, task in enumerate(tasks, start=1):
        tool_name = task.get("tool_name")
        params = task.get("params", {}) or {}

        if not tool_name:
            results.append(f"⚠️ Task {idx}: 'tool_name' missing.")
            continue

        tool_func = _resolve_tool(tool_name)
        if not tool_func:
            results.append(f"⚠️ Task {idx}: Tool '{tool_name}' not found.")
            continue

        try:
            result = await tool_func(**params)
            results.append(f"✅ Task {idx} ({tool_name}) executed: {result}")
        except Exception as e:
            results.append(f"❌ Task {idx} ({tool_name}) failed: {str(e)}")

    return "🔹 Multi-Task Execution Complete:\n" + "\n".join(results)
