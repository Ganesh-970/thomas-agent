"""Workspace file tree, file preview, diff, git status, and cwd switcher routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel


class CwdBody(BaseModel):
    path: str


def build_router(state: Any) -> APIRouter:
    r = APIRouter(prefix="/api/files", tags=["files"])

    @r.get("/tree")
    async def get_tree(depth: int = 3) -> dict[str, Any]:
        ctx = state.runtime._make_tool_ctx(state.emit_event)
        res = await state.runtime.registry.execute_one(ctx, "tree", {"path": ".", "max_depth": depth})
        listing = await state.runtime.registry.execute_one(ctx, "list_dir", {"path": ".", "depth": min(depth, 3)})
        return {"tree": res, "listing": listing, "cwd": str(state.runtime.cwd)}

    @r.get("/read")
    async def read_file(path: str, start_line: int | None = None, end_line: int | None = None) -> dict[str, Any]:
        ctx = state.runtime._make_tool_ctx(state.emit_event)
        args: dict[str, Any] = {"path": path}
        if start_line is not None:
            args["start_line"] = start_line
        if end_line is not None:
            args["end_line"] = end_line
        return await state.runtime.registry.execute_one(ctx, "read_file", args)

    @r.post("/cwd")
    async def change_cwd(body: CwdBody) -> dict[str, Any]:
        target = Path(body.path).expanduser().resolve()
        if not target.is_dir():
            raise HTTPException(status_code=400, detail=f"Not a directory: {body.path}")
        state.runtime.set_cwd(target)
        if state.runtime.session_id:
            await state.runtime.store.update_session(state.runtime.session_id, cwd=target)
        return {"cwd": str(target)}

    @r.get("/git")
    async def git_overview() -> dict[str, Any]:
        ctx = state.runtime._make_tool_ctx(state.emit_event)
        status = await state.runtime.registry.execute_one(ctx, "git_status", {})
        diff = await state.runtime.registry.execute_one(ctx, "git_diff", {})
        log = await state.runtime.registry.execute_one(ctx, "git_log", {"limit": 15})
        return {"status": status, "diff": diff, "log": log}

    return r
