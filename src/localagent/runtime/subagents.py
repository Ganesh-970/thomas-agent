"""Upgraded specialized child agents (research, docs, coder, reviewer, tester, architect) + parallel fan-out."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from localagent.runtime.events import AgentEvent
from localagent.runtime.modes import AgentMode
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

AGENT_ROLES: dict[str, dict[str, Any]] = {
    "research": {"mode": AgentMode.PLAN, "profile": "deep", "prompt": "You are a read-only research agent. Search and read files to return concise, cited findings."},
    "docs": {"mode": AgentMode.PLAN, "profile": "docs", "prompt": "You are a technical documentation agent. Produce clear structured Markdown grounded in actual files."},
    "reviewer": {"mode": AgentMode.PLAN, "profile": "deep", "prompt": "You are a senior code reviewer. Check for bugs, edge cases, security issues, and regressions with file:line citations."},
    "tester": {"mode": AgentMode.NORMAL, "profile": "default", "prompt": "You are a QA/testing agent. Run tests, inspect failures, and write concise regression tests."},
    "architect": {"mode": AgentMode.PLAN, "profile": "deep", "prompt": "You are a software architect. Propose minimal modular plans with clear trade-offs."},
    "coder": {"mode": AgentMode.NORMAL, "profile": "default", "prompt": "You are a focused coding agent. Make clean targeted edits with edit_file and verify with tests."},
}


async def run_subagent_task(
    parent_ctx: ToolContext,
    *,
    role: str,
    task: str,
    depth: int | None = None,
    max_depth: int = 1,
) -> dict[str, Any]:
    cur_depth = getattr(parent_ctx, "subagent_depth", 0) if depth is None else depth
    if cur_depth >= max_depth:
        raise RuntimeError(f"Subagent recursion limit reached (max_depth={max_depth}).")

    from localagent.runtime.loop import AgentRuntime
    from localagent.runtime.observability import get_observer

    role_key = role.lower().strip()
    if role_key not in AGENT_ROLES:
        role_key = "research"
    spec = AGENT_ROLES[role_key]

    t0 = time.perf_counter()
    model_alias = (
        parent_ctx.cfg.models.default_architect
        if role_key in {"architect", "reviewer"}
        else parent_ctx.cfg.models.default_fast
    )
    child = AgentRuntime(
        cfg=parent_ctx.cfg,
        cwd=parent_ctx.cwd,
        mode=spec["mode"],
        active_model=model_alias,
        auto_approve=(spec["mode"] == AgentMode.PLAN) or parent_ctx.permissions.auto_approve,
        media_orchestrator=parent_ctx.media_orchestrator,
    )
    child.profile_override = spec["profile"]
    child._subagent_depth = cur_depth + 1  # type: ignore[attr-defined]
    child.permissions.set_handler(parent_ctx.permissions._handler)
    await child.initialize(resume_latest=False)

    async def _forward(evt: AgentEvent) -> None:
        if evt.kind in {"tool_start", "tool_result", "error"}:
            await parent_ctx.notify(evt.kind, {**evt.data, "subagent_role": role_key})

    try:
        res = await child.run_turn(f"{spec['prompt']}\n\nTask: {task}", _forward)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        get_observer().record_run(
            agent=f"subagent:{role_key}",
            model=model_alias,
            task=task[:120],
            tokens=int(res.get("completion_tokens", 0)),
            elapsed_ms=elapsed_ms,
            ok=bool(res.get("ok")),
            error=res.get("error"),
        )
        return {
            "role": role_key,
            "model": model_alias,
            "ok": bool(res.get("ok")),
            "summary": str(res.get("text", "")),
            "tool_calls": res.get("tool_calls", 0),
            "elapsed_ms": elapsed_ms,
        }
    finally:
        await child.shutdown()


async def tool_run_subagent(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return await run_subagent_task(ctx, role=str(args.get("role", "research")), task=str(args["task"]))


async def tool_run_subagents_parallel(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    tasks = list(args.get("tasks", []))
    if not tasks:
        raise ValueError("Provide a non-empty list of [{role, task}].")
    results = await asyncio.gather(
        *[run_subagent_task(ctx, role=str(t.get("role", "research")), task=str(t["task"])) for t in tasks[:5] if isinstance(t, dict) and t.get("task")],
        return_exceptions=True,
    )
    out = [{"ok": False, "error": str(r)} if isinstance(r, Exception) else r for r in results]
    return {"count": len(out), "results": out}


def register_all(reg: ToolRegistry) -> None:
    roles = list(AGENT_ROLES.keys())
    reg.register(ToolSpec(name="run_subagent", description="Delegate task to an isolated specialist agent.", parameters={"type": "object", "properties": {"role": {"type": "string", "enum": roles, "default": "research"}, "task": {"type": "string"}}, "required": ["task"]}, handler=tool_run_subagent, read_only=False, parallel_safe=False))
    reg.register(ToolSpec(name="run_subagents_parallel", description="Run up to 5 independent specialist subagents concurrently.", parameters={"type": "object", "properties": {"tasks": {"type": "array", "items": {"type": "object", "properties": {"role": {"type": "string", "enum": roles}, "task": {"type": "string"}}, "required": ["task"]}}}, "required": ["tasks"]}, handler=tool_run_subagents_parallel, read_only=False, parallel_safe=False))
