"""GitHub workflow integration via the official `gh` CLI (issues, PRs, CI status)."""

from __future__ import annotations

import asyncio
import json
import shutil
from typing import Any

from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


async def _gh(ctx: ToolContext, *args: str) -> Any:
    gh_bin = shutil.which("gh") or shutil.which("gh.cmd")
    if not gh_bin:
        raise RuntimeError("GitHub CLI (`gh`) not found on PATH.")
    proc = await asyncio.create_subprocess_exec(
        gh_bin, *args, cwd=str(ctx.cwd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    out, err = await asyncio.wait_for(proc.communicate(), timeout=20.0)
    if proc.returncode != 0:
        raise RuntimeError(err.decode("utf-8", errors="replace").strip() or out.decode("utf-8", errors="replace").strip())
    text = out.decode("utf-8", errors="replace").strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


async def tool_gh_issues(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    limit = max(1, min(50, int(args.get("limit", 15))))
    data = await _gh(ctx, "issue", "list", "--limit", str(limit), "--json", "number,title,state,author,url")
    return {"issues": data}


async def tool_gh_prs(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    limit = max(1, min(50, int(args.get("limit", 15))))
    data = await _gh(ctx, "pr", "list", "--limit", str(limit), "--json", "number,title,state,author,headRefName,url")
    return {"pull_requests": data}


async def tool_gh_ci_status(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    limit = max(1, min(20, int(args.get("limit", 10))))
    data = await _gh(ctx, "run", "list", "--limit", str(limit), "--json", "databaseId,displayTitle,status,conclusion,branch,url")
    return {"runs": data}


def register_all(reg: ToolRegistry) -> None:
    reg.register(ToolSpec(name="gh_issues", description="List GitHub issues via `gh` CLI.", parameters={"type": "object", "properties": {"limit": {"type": "integer", "default": 15}}}, handler=tool_gh_issues, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="gh_prs", description="List GitHub pull requests via `gh` CLI.", parameters={"type": "object", "properties": {"limit": {"type": "integer", "default": 15}}}, handler=tool_gh_prs, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="gh_ci_status", description="Inspect recent GitHub Actions CI runs via `gh` CLI.", parameters={"type": "object", "properties": {"limit": {"type": "integer", "default": 10}}}, handler=tool_gh_ci_status, read_only=True, parallel_safe=True))
