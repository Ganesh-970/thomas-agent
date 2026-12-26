"""FastAPI application assembly serving REST, WebSocket streaming, media/, and built WebUI."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from localagent.config import LocalAgentConfig
from localagent.media.edit_pipeline import MediaOrchestrator
from localagent.runtime.events import AgentEvent
from localagent.runtime.loop import AgentRuntime
from localagent.runtime.permissions import ApprovalDecision, ApprovalRequest
from localagent.server.manager import ModelServerManager
from localagent.web import routes_chat, routes_extensions, routes_files, routes_media, routes_models, routes_os
from localagent.web.ws import EventHub


class AppState:
    def __init__(self, cfg: LocalAgentConfig, initial_cwd: Path) -> None:
        self.cfg = cfg
        self.hub = EventHub()
        self.server_mgr = ModelServerManager(cfg)
        self.media = MediaOrchestrator(cfg, swap_client=self.server_mgr.swap)
        self.runtime = AgentRuntime(
            cfg=cfg,
            cwd=initial_cwd,
            mode=cfg.app.default_mode,
            active_model=cfg.models.default_fast,
            auto_approve=cfg.app.auto_approve,
            media_orchestrator=self.media,
        )
        self.runtime.permissions.set_handler(self._approval_handler)
        self._pending_approvals: dict[str, asyncio.Future[ApprovalDecision]] = {}
        self.active_task: asyncio.Task[Any] | None = None

    async def emit_event(self, event: AgentEvent) -> None:
        await self.hub.broadcast(event.to_dict())

    async def _approval_handler(self, req: ApprovalRequest) -> ApprovalDecision:
        fut: asyncio.Future[ApprovalDecision] = asyncio.get_running_loop().create_future()
        self._pending_approvals[req.id] = fut
        await self.hub.broadcast(
            {
                "kind": "approval_request",
                "data": {
                    "id": req.id,
                    "tool_name": req.tool_name,
                    "summary": req.summary,
                    "preview": req.preview,
                    "preview_kind": req.preview_kind,
                    "destructive": req.destructive,
                    "confirm_phrase": req.confirm_phrase,
                    "symlink_notice": req.symlink_notice,
                    "outside_root": req.outside_root,
                },
            }
        )
        try:
            return await fut
        finally:
            self._pending_approvals.pop(req.id, None)

    def resolve_approval(
        self,
        request_id: str,
        *,
        approved: bool,
        typed_confirmation: str | None = None,
        reason: str = "",
    ) -> bool:
        fut = self._pending_approvals.get(request_id)
        if fut is None or fut.done():
            return False
        fut.set_result(
            ApprovalDecision(
                approved=approved,
                typed_confirmation=typed_confirmation,
                reason=reason or ("approved" if approved else "denied"),
            )
        )
        return True


def create_app(cfg: LocalAgentConfig, initial_cwd: Path | None = None) -> FastAPI:
    state = AppState(cfg, initial_cwd or Path.cwd())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await state.runtime.initialize(resume_latest=False)
        from localagent.tools.mcp_client import get_mcp_manager

        get_mcp_manager().sync_from_config(cfg.mcp_servers)
        if cfg.server.auto_start:
            asyncio.create_task(state.server_mgr.start(preload=True))
        yield
        await state.runtime.shutdown()
        await state.server_mgr.stop()

    app = FastAPI(title=cfg.app.name, lifespan=lifespan)
    app.state.localagent = state

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            f"http://127.0.0.1:{cfg.server.web_port}",
            f"http://localhost:{cfg.server.web_port}",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(routes_chat.build_router(state))
    app.include_router(routes_extensions.build_router(state))
    app.include_router(routes_files.build_router(state))
    app.include_router(routes_media.build_router(state))
    app.include_router(routes_models.build_router(state))
    app.include_router(routes_os.build_router(state))

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket) -> None:
        await state.hub.connect(ws)
        try:
            while True:
                await ws.receive_text()
        except WebSocketDisconnect:
            await state.hub.disconnect(ws)

    # Serve local generated/edited media files
    cfg.media_path.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=str(cfg.media_path)), name="media")

    # Serve built React frontend if available
    dist_dir = cfg.project_root / "webui" / "dist"
    if dist_dir.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_dir), html=True), name="webui")

    return app
