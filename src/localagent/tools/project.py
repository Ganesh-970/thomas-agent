"""Section 9.4 — Project awareness tools (cwd, scan, grep_project, parallel read_multiple)."""

from __future__ import annotations

import asyncio
import json
import subprocess
import time
from typing import Any

from localagent.tools.fs_read import tool_read_file, tool_search_code
from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec
from localagent.tools.shell import detect_build_command, detect_test_command


async def tool_get_cwd(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "cwd": str(ctx.cwd),
        "allowed_roots": [str(r) for r in ctx.allowed_extra_roots],
    }


async def tool_set_cwd(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_dir():
        raise NotADirectoryError(f"Directory does not exist: {raw_path}")

    old_cwd = str(ctx.cwd)
    ctx.cwd = target
    ctx.cache.clear()
    return {
        "old_cwd": old_cwd,
        "new_cwd": str(target),
        "is_git_repo": (target / ".git").exists(),
    }


async def tool_project_scan(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args.get("path", "."))
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    root = rp.real_path
    if not root.is_dir():
        raise NotADirectoryError(f"Directory not found: {raw_path}")

    cache_key = f"project_scan:{root}"
    cached = ctx.cache.get_generic(cache_key)
    if cached is not None:
        return cached

    def _scan() -> dict[str, Any]:
        languages: list[str] = []
        pkg_managers: list[str] = []
        entry_points: list[str] = []

        if (root / "pyproject.toml").exists() or (root / "requirements.txt").exists():
            languages.append("python")
            if (root / "uv.lock").exists():
                pkg_managers.append("uv")
            elif (root / "poetry.lock").exists():
                pkg_managers.append("poetry")
            else:
                pkg_managers.append("pip")
        if (root / "package.json").exists():
            languages.append("typescript/javascript")
            if (root / "pnpm-lock.yaml").exists():
                pkg_managers.append("pnpm")
            elif (root / "yarn.lock").exists():
                pkg_managers.append("yarn")
            else:
                pkg_managers.append("npm")
            try:
                pkg = json.loads((root / "package.json").read_text(encoding="utf-8"))
                if pkg.get("main"):
                    entry_points.append(str(pkg["main"]))
            except Exception:
                pass
        if (root / "Cargo.toml").exists():
            languages.append("rust")
            pkg_managers.append("cargo")
            if (root / "src" / "main.rs").exists():
                entry_points.append("src/main.rs")
        if (root / "go.mod").exists():
            languages.append("go")
            pkg_managers.append("go")
            if (root / "main.go").exists():
                entry_points.append("main.go")

        for cand in ("main.py", "app.py", "src/main.py", "index.ts", "src/index.ts", "src/App.tsx"):
            if (root / cand).exists() and cand not in entry_points:
                entry_points.append(cand)

        is_git = (root / ".git").exists()
        branch = ""
        dirty = False
        if is_git:
            try:
                branch = subprocess.check_output(
                    ["git", "--no-pager", "rev-parse", "--abbrev-ref", "HEAD"],
                    cwd=str(root),
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=2,
                ).strip()
                porcelain = subprocess.check_output(
                    ["git", "--no-pager", "status", "--porcelain"],
                    cwd=str(root),
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=2,
                ).strip()
                dirty = bool(porcelain)
            except Exception:
                pass

        return {
            "root": str(root),
            "languages": languages,
            "package_managers": pkg_managers,
            "build_system": detect_build_command(root),
            "test_framework": detect_test_command(root),
            "entry_points": entry_points,
            "git": {"is_repo": is_git, "branch": branch, "dirty": dirty},
        }

    result = await asyncio.to_thread(_scan)
    ctx.cache.set_generic(cache_key, result, size_bytes=len(str(result)))
    return result


async def tool_read_multiple(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    paths = list(args.get("paths", []))
    start_line = args.get("start_line")
    end_line = args.get("end_line")
    t0 = time.perf_counter()
    hits_before = ctx.cache.hits

    async def _one(p: str) -> tuple[str, dict[str, Any]]:
        try:
            res = await tool_read_file(
                ctx, {"path": p, "start_line": start_line, "end_line": end_line}
            )
            return p, {
                "content": res.get("raw_content", ""),
                "total_lines": res.get("total_lines", 0),
                "is_symlink": res.get("is_symlink", False),
            }
        except Exception as exc:
            return p, {"error": f"{type(exc).__name__}: {exc}"}

    pairs = await asyncio.gather(*[_one(str(p)) for p in paths])
    return {
        "files": dict(pairs),
        "cache_hits": ctx.cache.hits - hits_before,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="get_cwd",
            description="Return active project root directory.",
            parameters={"type": "object", "properties": {}},
            handler=tool_get_cwd,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="set_cwd",
            description="Change active project root directory.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=tool_set_cwd,
            read_only=True,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="project_scan",
            description="Detect language, package manager, build system, test framework, and git state.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string", "default": "."}},
            },
            handler=tool_project_scan,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="grep_project",
            description="Alias for project-wide search_code.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "path": {"type": "string", "default": "."},
                    "regex": {"type": "boolean", "default": False},
                    "case_sensitive": {"type": "boolean", "default": False},
                    "max_results": {"type": "integer", "default": 100},
                },
                "required": ["query"],
            },
            handler=tool_search_code,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="read_multiple",
            description="Batch read multiple files concurrently in one call.",
            parameters={
                "type": "object",
                "properties": {
                    "paths": {"type": "array", "items": {"type": "string"}},
                    "start_line": {"type": "integer"},
                    "end_line": {"type": "integer"},
                },
                "required": ["paths"],
            },
            handler=tool_read_multiple,
            read_only=True,
            parallel_safe=True,
        )
    )
