"""Model manager, hot-swap, hardware telemetry, `/bench`, and explicit HF GGUF pull routes."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel


class SwapBody(BaseModel):
    alias: str


class PullBody(BaseModel):
    repo_id: str
    filename: str | None = None
    alias: str | None = None


def build_router(state: Any) -> APIRouter:
    r = APIRouter(prefix="/api/models", tags=["models"])

    @r.get("")
    async def list_all() -> dict[str, Any]:
        from localagent.hardware import probe_hardware
        from localagent.server.backend import detect_binaries, list_local_ggufs
        from localagent.server.config_gen import load_catalog

        hw = await asyncio.to_thread(probe_hardware)
        live = await state.server_mgr.swap.list_models()
        running = await state.server_mgr.swap.list_running()
        catalog = load_catalog(state.cfg)
        return {
            "notice": catalog.get("notice", ""),
            "hardware": hw.to_dict(),
            "binaries": detect_binaries(state.cfg),
            "server_online": await state.server_mgr.swap.health(),
            "server_status": state.server_mgr.status_message,
            "active_alias": state.runtime.active_model,
            "live_models": live,
            "running": running,
            "local_ggufs": list_local_ggufs(state.cfg),
            "catalog": catalog.get("llm_models", []),
        }

    @r.post("/swap")
    async def swap_model(body: SwapBody) -> dict[str, Any]:
        res = await state.server_mgr.swap.hot_swap(body.alias)
        if res["ok"]:
            state.runtime.active_model = body.alias
        return res

    @r.post("/unload")
    async def unload() -> dict[str, Any]:
        ok, ms = await state.server_mgr.swap.unload_all()
        return {"ok": ok, "elapsed_ms": round(ms, 1)}

    @r.post("/pull")
    async def pull(body: PullBody) -> dict[str, Any]:
        from localagent.server.hf_pull import pull_model

        async def _job() -> None:
            try:
                out = await asyncio.to_thread(
                    pull_model,
                    state.cfg,
                    body.repo_id,
                    body.filename,
                    body.alias,
                )
                await state.hub.broadcast(
                    {"kind": "status", "data": {"message": f"Model downloaded: {out}"}}
                )
            except Exception as exc:
                await state.hub.broadcast(
                    {"kind": "error", "data": {"error": f"HF pull failed: {exc}"}}
                )

        asyncio.create_task(_job())
        return {"started": True, "repo_id": body.repo_id}

    @r.post("/bench")
    async def run_bench() -> dict[str, Any]:
        from localagent.bench import run_benchmarks

        return await run_benchmarks(state.cfg, cwd=state.runtime.cwd)

    return r
