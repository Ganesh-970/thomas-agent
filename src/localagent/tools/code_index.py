"""Advanced codebase indexing: Python AST symbol index & import dependency graph."""

from __future__ import annotations

import ast
import asyncio
import os
from pathlib import Path
from typing import Any

from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

_SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "models", "data", "media"}


def build_codebase_index(root: Path, max_files: int = 300) -> dict[str, Any]:
    symbols: list[dict[str, Any]] = []
    deps: dict[str, list[str]] = {}
    scanned = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in _SKIP]
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            fp = Path(dirpath) / fn
            rel = os.path.relpath(fp, root).replace("\\", "/")
            scanned += 1
            if scanned > max_files:
                return {"root": str(root), "files_indexed": scanned - 1, "symbols": symbols, "dependencies": deps, "truncated": True}
            try:
                tree = ast.parse(fp.read_text(encoding="utf-8", errors="ignore"), filename=rel)
            except SyntaxError:
                continue
            imports: list[str] = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imports.extend(a.name for a in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imports.append(node.module)
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append({"file": rel, "line": node.lineno, "kind": "function", "name": node.name})
                elif isinstance(node, ast.ClassDef):
                    symbols.append({"file": rel, "line": node.lineno, "kind": "class", "name": node.name})
            deps[rel] = sorted(set(imports))

    return {"root": str(root), "files_indexed": scanned, "symbols": symbols, "dependencies": deps, "truncated": False}


async def tool_codebase_index(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rp = resolve_path(str(args.get("path", ".")), ctx.cwd, ctx.allowed_extra_roots)
    idx = await asyncio.to_thread(build_codebase_index, rp.real_path, int(args.get("max_files", 300)))
    query = str(args.get("query", "")).strip().lower()
    if query:
        idx["symbols"] = [s for s in idx["symbols"] if query in s["name"].lower() or query in s["file"].lower()]
    return idx


def register_all(reg: ToolRegistry) -> None:
    reg.register(ToolSpec(name="codebase_index", description="Build AST symbol index and import dependency graph for the workspace.", parameters={"type": "object", "properties": {"path": {"type": "string", "default": "."}, "query": {"type": "string"}, "max_files": {"type": "integer", "default": 300}}}, handler=tool_codebase_index, read_only=True, parallel_safe=True))
