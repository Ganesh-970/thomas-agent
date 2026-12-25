"""Isolated child subagents (research / docs / coder) sharing the local 127.0.0.1:8090 endpoint."""

from __future__ import annotations

import time
from typing import Any

from localagent.runtime.events import AgentEvent
from localagent.runtime.modes import AgentMode
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

_ROLE_MODES = {
    "research": AgentMode.PLAN,
    "docs": AgentMode.PLAN,
    "coder": AgentMode.NORMAL,
}

_ROLE_PREFIX = {
    "research": "You are a focused read-only research subagent. Inspect files and return a concise factual summary.",
    "docs": "You are a focused technical documentation subagent. Produce clear structured Markdown documentation.",
    "coder": "You are a focused coding subagent. Complete the delegated task directly and summarize what changed.",
}


async def run_subagent_task(
    parent_ctx: ToolContext,
    *,
    role: str,
    task: str,
    depth: int = 0,
    max_depth: int = 1,
) -> dict[str, Any]:
    """Run an isolated child AgentRuntime loop and return a compact summary."""
    if depth >= max_depth:
        raise RuntimeError(f"Subagent recursion limit reached (max_depth={max_depth}).")

    from localagent.runtime.loop import AgentRuntime

    role_key = role.lower().strip()
    if role_key not in _ROLE_MODES:
        role_key = "research"

    t0 = time.perf_counter()
    child = AgentRuntime(
        cfg=parent_ctx.cfg,
        cwd=parent_ctx.cwd,
        mode=_ROLE_MODES[role_key],
        active_model=parent_ctx.cfg.models.default_fast,
        auto_approve=(role_key != "coder") or parent_ctx.permissions.auto_approve,
        media_orchestrator=parent_ctx.media_orchestrator,
    )
    child.permissions.set_handler(parent_ctx.permissions._handler)
    await child.initialize(resume_latest=False)

    async def _forward(evt: AgentEvent) -> None:
        if evt.kind in {"tool_start", "tool_result", "error"}:
            await parent_ctx.notify(
                evt.kind,
                {**evt.data, "subagent_role": role_key},
            )

    try:
        prompt = f"{_ROLE_PREFIX[role_key]}\n\nTask: {task}"
        res = await child.run_turn(prompt, _forward)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        return {
            "role": role_key,
            "ok": bool(res.get("ok")),
            "summary": str(res.get("text", "")),
            "tool_calls": res.get("tool_calls", 0),
            "elapsed_ms": elapsed_ms,
        }
    finally:
        await child.shutdown()


async def tool_run_subagent(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    role = str(args.get("role", "research"))
    task = str(args["task"])
    return await run_subagent_task(ctx, role=role, task=task)


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="run_subagent",
            description="Delegate a task to an isolated child subagent (research, docs, or coder).",
            parameters={
                "type": "object",
                "properties": {
                    "role": {"type": "string", "enum": ["research", "docs", "coder"], "default": "research"},
                    "task": {"type": "string"},
                },
                "required": ["task"],
            },
            handler=tool_run_subagent,
            read_only=False,
            parallel_safe=False,
        )
    )
