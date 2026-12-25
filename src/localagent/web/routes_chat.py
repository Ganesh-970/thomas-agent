"""Chat, session, mode, cancellation, and approval routes."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter(prefix="/api/chat", tags=["chat"])


class SendMessageBody(BaseModel):
    text: str
    model: str | None = None
    attached_images: list[str] = []


class ApprovalBody(BaseModel):
    request_id: str
    approved: bool
    typed_confirmation: str | None = None
    reason: str = ""


class ModeBody(BaseModel):
    mode: str | None = None
    auto_approve: bool | None = None
    active_model: str | None = None
    app_name: str | None = None


def build_router(state: Any) -> APIRouter:
    r = APIRouter(prefix="/api/chat", tags=["chat"])

    @r.get("/state")
    async def get_state() -> dict[str, Any]:
        return {
            "app_name": state.cfg.app.name,
            "session_id": state.runtime.session_id,
            "cwd": str(state.runtime.cwd),
            "mode": state.runtime.mode.value,
            "auto_approve": state.runtime.permissions.auto_approve,
            "active_model": state.runtime.active_model,
            "history": state.runtime.history,
            "last_metrics": state.runtime.last_metrics,
        }

    @r.post("/mode")
    async def update_mode(body: ModeBody) -> dict[str, Any]:
        if body.mode in {"normal", "plan"}:
            state.runtime.set_mode(body.mode)
        if body.auto_approve is not None:
            state.runtime.permissions.auto_approve = body.auto_approve
        if body.active_model:
            state.runtime.active_model = body.active_model
        if body.app_name:
            state.cfg.app.name = body.app_name.strip()
            state.cfg.save()
        return await get_state()

    @r.post("/send")
    async def send_message(body: SendMessageBody) -> dict[str, Any]:
        if not body.text.strip():
            raise HTTPException(status_code=400, detail="Empty prompt")
        if state.active_task and not state.active_task.done():
            state.runtime.cancel()

        async def _run() -> None:
            await state.runtime.run_turn(
                body.text,
                state.emit_event,
                override_model=body.model,
                attached_images=body.attached_images or None,
            )

        state.active_task = asyncio.create_task(_run())
        return {"started": True}

    @r.post("/cancel")
    async def cancel_turn() -> dict[str, Any]:
        state.runtime.cancel()
        return {"cancelled": True}

    @r.post("/clear")
    async def clear_session() -> dict[str, Any]:
        sid = await state.runtime.reset_session()
        return {"session_id": sid}

    @r.post("/approval")
    async def resolve_approval(body: ApprovalBody) -> dict[str, Any]:
        ok = state.resolve_approval(
            body.request_id,
            approved=body.approved,
            typed_confirmation=body.typed_confirmation,
            reason=body.reason,
        )
        if not ok:
            raise HTTPException(status_code=404, detail="Pending approval request not found")
        return {"ok": True}

    @r.get("/sessions")
    async def list_sessions() -> dict[str, Any]:
        return {"sessions": await state.runtime.store.list_sessions()}

    return r
