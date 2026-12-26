"""Registry-based tool execution engine with compact JSON schemas and parallel dispatch."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.runtime.cache import SessionCache
from localagent.runtime.events import AgentEvent
from localagent.runtime.modes import AgentMode, is_tool_allowed_in_mode
from localagent.runtime.permissions import PermissionManager

EventEmit = Callable[[AgentEvent], Awaitable[None]]


@dataclass
class ToolContext:
    cfg: LocalAgentConfig
    cwd: Path
    mode: AgentMode
    cache: SessionCache
    permissions: PermissionManager
    emit: EventEmit | None = None
    allowed_extra_roots: list[Path] = field(default_factory=list)
    media_orchestrator: Any | None = None
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)

    async def notify(self, kind: str, data: dict[str, Any]) -> None:
        if self.emit is not None:
            await self.emit(AgentEvent(kind=kind, data=data))  # type: ignore[arg-type]


ToolHandler = Callable[[ToolContext, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: ToolHandler
    read_only: bool = True
    parallel_safe: bool = True


class ToolRegistry:
    """Single-source-of-truth registry for all LocalAgent tools."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def all_tools(self) -> list[ToolSpec]:
        return list(self._tools.values())

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def openai_schemas(
        self,
        mode: AgentMode = AgentMode.NORMAL,
        compact: bool = True,
        allow_names: set[str] | frozenset[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Serialize active tools into compact OpenAI function-calling schemas."""
        out: list[dict[str, Any]] = []
        for spec in self._tools.values():
            if not is_tool_allowed_in_mode(spec.name, mode):
                continue
            if allow_names is not None and spec.name not in allow_names:
                continue
            desc = spec.description.split(".")[0].strip() if compact else spec.description
            out.append(
                {
                    "type": "function",
                    "function": {
                        "name": spec.name,
                        "description": desc,
                        "parameters": spec.parameters,
                    },
                }
            )
        return out

    async def execute_one(
        self,
        ctx: ToolContext,
        name: str,
        arguments: dict[str, Any],
        call_id: str = "",
    ) -> dict[str, Any]:
        """Dispatch a single tool call with mode check, timing, and explicit error surfacing."""
        t0 = time.perf_counter()
        spec = self._tools.get(name)
        if spec is None:
            return {
                "ok": False,
                "tool": name,
                "call_id": call_id,
                "error": f"Unknown tool: '{name}'",
                "dispatch_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        if not is_tool_allowed_in_mode(name, ctx.mode):
            return {
                "ok": False,
                "tool": name,
                "call_id": call_id,
                "error": f"Tool '{name}' is blocked in Plan Mode (read-only). Switch with /normal.",
                "dispatch_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        await ctx.notify("tool_start", {"call_id": call_id, "tool": name, "arguments": arguments})

        try:
            result = await spec.handler(ctx, arguments)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            # Respect soft failures & approval denials reported by tool handlers
            outer_ok = True
            outer_error: str | None = None
            if isinstance(result, dict):
                if result.get("ok") is False and result.get("error"):
                    outer_ok = False
                    outer_error = str(result.get("error"))
                elif result.get("approved") is False:
                    outer_ok = False
                    outer_error = f"Denied: {result.get('reason') or 'not approved'}"
            payload: dict[str, Any] = {
                "ok": outer_ok,
                "tool": name,
                "call_id": call_id,
                "result": result,
                "dispatch_ms": round(elapsed_ms, 2),
            }
            if outer_error is not None:
                payload["error"] = outer_error
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            payload = {
                "ok": False,
                "tool": name,
                "call_id": call_id,
                "error": f"{type(exc).__name__}: {exc}",
                "dispatch_ms": round(elapsed_ms, 2),
            }

        await ctx.notify("tool_result", payload)
        return payload

    async def execute_batch(
        self,
        ctx: ToolContext,
        calls: list[tuple[str, str, dict[str, Any]]],
    ) -> list[dict[str, Any]]:
        """Execute independent parallel-safe calls concurrently; preserve original order."""
        if not calls:
            return []
        if len(calls) == 1:
            cid, name, args = calls[0]
            return [await self.execute_one(ctx, name, args, cid)]

        all_parallel = all(
            (spec := self._tools.get(name)) is not None and spec.parallel_safe
            for _, name, _ in calls
        )
        if all_parallel:
            tasks = [self.execute_one(ctx, name, args, cid) for cid, name, args in calls]
            return list(await asyncio.gather(*tasks))

        # Mixed batch: run read-only items concurrently, mutating items sequentially in order
        results: list[dict[str, Any] | None] = [None] * len(calls)
        seq_indices: list[int] = []
        par_indices: list[int] = []
        for idx, (_, name, _) in enumerate(calls):
            spec = self._tools.get(name)
            if spec and spec.parallel_safe:
                par_indices.append(idx)
            else:
                seq_indices.append(idx)

        if par_indices:
            par_results = await asyncio.gather(
                *[
                    self.execute_one(ctx, calls[i][1], calls[i][2], calls[i][0])
                    for i in par_indices
                ]
            )
            for i, res in zip(par_indices, par_results):
                results[i] = res

        for i in seq_indices:
            cid, name, args = calls[i]
            results[i] = await self.execute_one(ctx, name, args, cid)

        return [r for r in results if r is not None]


def serialize_tool_result(payload: dict[str, Any], max_chars: int = 24000) -> str:
    """Serialize tool output cleanly for LLM observation without losing errors."""
    text = json.dumps(payload, ensure_ascii=False)
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + f"\n... [truncated {len(text) - max_chars} chars]"


def build_default_registry(include_media: bool = True) -> ToolRegistry:
    """Create the complete tool registry (Section 9 + office + skills + MCP + LSP + subagents + browser + db + index + docker + security + gh + vision + media)."""
    from localagent.runtime import subagents
    from localagent.tools import (
        agent_utils,
        browser,
        code_index,
        db_tools,
        docker_sandbox,
        fs_read,
        fs_write,
        git,
        github_workflow,
        lsp,
        mcp_client,
        office_docs,
        project,
        security_audit,
        shell,
        skills,
        visual_debug,
    )

    reg = ToolRegistry()
    for mod in (
        fs_read, fs_write, shell, project, git, office_docs, skills, agent_utils,
        mcp_client, lsp, subagents, browser, db_tools, code_index, docker_sandbox,
        security_audit, github_workflow, visual_debug,
    ):
        mod.register_all(reg)
    if include_media:
        from localagent.tools import media_tools

        media_tools.register_all(reg)
    return reg
