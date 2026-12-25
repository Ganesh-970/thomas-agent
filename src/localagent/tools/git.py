"""Section 9.5 — Local git inspection and approval-gated git mutation tools."""

from __future__ import annotations

import asyncio
from typing import Any

from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


async def _git(ctx: ToolContext, *args: str, timeout: int = 30) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        "git",
        "--no-pager",
        *args,
        cwd=str(ctx.cwd),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError:
        proc.kill()
        raise TimeoutError(f"git {' '.join(args)} timed out after {timeout}s")
    return proc.returncode or 0, out.decode("utf-8", errors="replace"), err.decode("utf-8", errors="replace")


async def tool_git_status(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rc, out, err = await _git(ctx, "status", "--porcelain=v1", "-b")
    if rc != 0:
        raise RuntimeError(err.strip() or out.strip())
    branch = ""
    staged: list[str] = []
    unstaged: list[str] = []
    untracked: list[str] = []
    for line in out.splitlines():
        if line.startswith("## "):
            branch = line[3:].split("...")[0].strip()
            continue
        if len(line) < 3:
            continue
        x, y, path = line[0], line[1], line[3:]
        if x == "?" and y == "?":
            untracked.append(path)
        else:
            if x != " ":
                staged.append(path)
            if y != " ":
                unstaged.append(path)
    return {
        "branch": branch,
        "staged": staged,
        "unstaged": unstaged,
        "untracked": untracked,
        "clean": not (staged or unstaged or untracked),
        "porcelain": out,
    }


async def tool_git_diff(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    staged = bool(args.get("staged", False))
    file_arg = args.get("file")
    cmd = ["diff"]
    if staged:
        cmd.append("--cached")
    if file_arg:
        cmd.extend(["--", str(file_arg)])
    rc, out, err = await _git(ctx, *cmd)
    if rc != 0:
        raise RuntimeError(err.strip() or out.strip())
    return {"file": file_arg, "staged": staged, "diff": out}


async def tool_git_log(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    limit = max(1, min(100, int(args.get("limit", 20))))
    rc, out, err = await _git(
        ctx, "log", f"-n{limit}", "--pretty=format:%H%x1f%an%x1f%aI%x1f%s"
    )
    if rc != 0:
        raise RuntimeError(err.strip() or out.strip())
    commits: list[dict[str, str]] = []
    for line in out.splitlines():
        parts = line.split("\x1f", 3)
        if len(parts) == 4:
            commits.append(
                {"hash": parts[0][:10], "author": parts[1], "date": parts[2], "subject": parts[3]}
            )
    return {"commits": commits, "total": len(commits)}


async def tool_git_branch_list(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rc, out, err = await _git(ctx, "branch", "-a", "--format=%(HEAD)|%(refname:short)")
    if rc != 0:
        raise RuntimeError(err.strip() or out.strip())
    current = ""
    local: list[str] = []
    remote: list[str] = []
    for line in out.splitlines():
        if "|" not in line:
            continue
        head, name = line.split("|", 1)
        if name.startswith("origin/"):
            remote.append(name)
        else:
            local.append(name)
            if head == "*":
                current = name
    return {"current": current, "local": local, "remote": remote}


async def tool_git_checkout(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    branch = str(args["branch"])
    decision = await ctx.permissions.request_approval(
        tool_name="git_checkout",
        summary=f"Switch git branch to '{branch}'",
        preview=f"git checkout {branch}",
        preview_kind="command",
        arguments={"branch": branch},
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}
    rc, out, err = await _git(ctx, "checkout", branch)
    if rc != 0:
        raise RuntimeError(err.strip() or out.strip())
    ctx.cache.clear()
    return {"branch": branch, "output": (out + err).strip(), "approved": True}


async def tool_git_create_branch(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    name = str(args["name"])
    decision = await ctx.permissions.request_approval(
        tool_name="git_create_branch",
        summary=f"Create and switch to git branch '{name}'",
        preview=f"git checkout -b {name}",
        preview_kind="command",
        arguments={"name": name},
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}
    rc, out, err = await _git(ctx, "checkout", "-b", name)
    if rc != 0:
        raise RuntimeError(err.strip() or out.strip())
    return {"branch": name, "output": (out + err).strip(), "approved": True}


async def tool_git_add(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    paths = [str(p) for p in args.get("paths", [])]
    if not paths:
        raise ValueError("paths must not be empty.")
    decision = await ctx.permissions.request_approval(
        tool_name="git_add",
        summary=f"Stage {len(paths)} path(s): {', '.join(paths)}",
        preview=f"git add {' '.join(paths)}",
        preview_kind="command",
        arguments={"paths": paths},
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}
    rc, out, err = await _git(ctx, "add", "--", *paths)
    if rc != 0:
        raise RuntimeError(err.strip() or out.strip())
    return {"staged": paths, "output": (out + err).strip(), "approved": True}


async def tool_git_commit(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    message = str(args["message"])
    _, diff_stat, _ = await _git(ctx, "diff", "--cached", "--stat")
    decision = await ctx.permissions.request_approval(
        tool_name="git_commit",
        summary=f"Commit staged changes: {message[:80]}",
        preview=f"git commit -m {message!r}\n\n{diff_stat}",
        preview_kind="command",
        arguments={"message": message},
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}
    rc, out, err = await _git(ctx, "commit", "-m", message)
    if rc != 0:
        raise RuntimeError(err.strip() or out.strip())
    _, head, _ = await _git(ctx, "rev-parse", "--short", "HEAD")
    return {"commit_hash": head.strip(), "message": message, "output": out.strip(), "approved": True}


async def tool_git_stash(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    msg = args.get("message")
    cmd = ["stash", "push"]
    if msg:
        cmd.extend(["-m", str(msg)])
    decision = await ctx.permissions.request_approval(
        tool_name="git_stash",
        summary="Stash working tree changes",
        preview=f"git {' '.join(cmd)}",
        preview_kind="command",
        arguments={"message": msg},
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}
    rc, out, err = await _git(ctx, *cmd)
    if rc != 0:
        raise RuntimeError(err.strip() or out.strip())
    ctx.cache.clear()
    return {"stashed": True, "output": (out + err).strip(), "approved": True}


async def tool_git_stash_pop(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    ref = args.get("ref")
    cmd = ["stash", "pop"]
    if ref:
        cmd.append(str(ref))
    decision = await ctx.permissions.request_approval(
        tool_name="git_stash_pop",
        summary="Pop stashed changes into working tree",
        preview=f"git {' '.join(cmd)}",
        preview_kind="command",
        arguments={"ref": ref},
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}
    rc, out, err = await _git(ctx, *cmd)
    ctx.cache.clear()
    return {
        "applied": rc == 0,
        "conflicts": "CONFLICT" in (out + err),
        "output": (out + err).strip(),
        "approved": True,
    }


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="git_status",
            description="Return structured porcelain git status.",
            parameters={"type": "object", "properties": {}},
            handler=tool_git_status,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="git_diff",
            description="Show git diff for working tree or staged changes.",
            parameters={
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "staged": {"type": "boolean", "default": False},
                },
            },
            handler=tool_git_diff,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="git_log",
            description="List recent git commits.",
            parameters={
                "type": "object",
                "properties": {"limit": {"type": "integer", "default": 20}},
            },
            handler=tool_git_log,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="git_branch_list",
            description="List local and remote git branches.",
            parameters={"type": "object", "properties": {}},
            handler=tool_git_branch_list,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="git_checkout",
            description="Switch git branch (with approval).",
            parameters={
                "type": "object",
                "properties": {"branch": {"type": "string"}},
                "required": ["branch"],
            },
            handler=tool_git_checkout,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="git_create_branch",
            description="Create and checkout a new git branch (with approval).",
            parameters={
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
            handler=tool_git_create_branch,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="git_add",
            description="Stage file paths in git (with approval).",
            parameters={
                "type": "object",
                "properties": {"paths": {"type": "array", "items": {"type": "string"}}},
                "required": ["paths"],
            },
            handler=tool_git_add,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="git_commit",
            description="Commit staged git changes (with approval).",
            parameters={
                "type": "object",
                "properties": {"message": {"type": "string"}},
                "required": ["message"],
            },
            handler=tool_git_commit,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="git_stash",
            description="Stash working tree changes (with approval).",
            parameters={
                "type": "object",
                "properties": {"message": {"type": "string"}},
            },
            handler=tool_git_stash,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="git_stash_pop",
            description="Pop stashed git changes (with approval).",
            parameters={
                "type": "object",
                "properties": {"ref": {"type": "string"}},
            },
            handler=tool_git_stash_pop,
            read_only=False,
            parallel_safe=False,
        )
    )
