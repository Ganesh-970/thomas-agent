"""Local image generation, editing, multi-image upload, inpainting mask, and gallery routes."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel


class GenerateBody(BaseModel):
    prompt: str
    width: int = 1024
    height: int = 1024
    steps: int | None = None
    sampler: str | None = None
    seed: int | None = None
    batch_count: int = 1
    quality: str = "draft"
    model: str | None = None


class EditBody(BaseModel):
    prompt: str
    images: list[str]
    model: str | None = None
    guidance_scale: float | None = None
    steps: int | None = None
    seed: int | None = None
    quality: str = "draft"
    output_path: str | None = None


class InpaintBody(BaseModel):
    prompt: str
    image: str
    mask: str
    model: str | None = None
    guidance_scale: float | None = None
    steps: int | None = None
    seed: int | None = None
    quality: str = "draft"


def build_router(state: Any) -> APIRouter:
    r = APIRouter(prefix="/api/media", tags=["media"])

    @r.get("/gallery")
    async def gallery(limit: int = 60) -> dict[str, Any]:
        return {"items": state.media.gallery(limit=limit), "media_dir": str(state.cfg.media_path)}

    @r.get("/models")
    async def media_models() -> dict[str, Any]:
        return {
            "models": state.media.list_models(),
            "last_swap_report": state.media.gpu_swap.last_swap_report,
        }

    @r.post("/upload")
    async def upload_image(file: UploadFile = File(...)) -> dict[str, Any]:
        ext = Path(file.filename or "upload.png").suffix.lower() or ".png"
        if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise HTTPException(status_code=400, detail="Unsupported image format. Use PNG, JPG, or WebP.")
        up_dir = state.cfg.media_path / "uploads"
        up_dir.mkdir(parents=True, exist_ok=True)
        out = up_dir / f"up_{int(time.time() * 1000)}_{Path(file.filename or 'img').stem}{ext}"
        data = await file.read()
        out.write_bytes(data)
        return {"path": str(out), "filename": out.name, "size_bytes": len(data)}

    @r.post("/generate")
    async def generate(body: GenerateBody) -> dict[str, Any]:
        async def _job() -> None:
            try:
                async def _status(p: dict[str, Any]) -> None:
                    await state.hub.broadcast({"kind": "gpu_swap_status", "data": p})

                res = await state.media.generate(
                    prompt=body.prompt,
                    width=body.width,
                    height=body.height,
                    steps=body.steps,
                    sampler=body.sampler,
                    seed=body.seed,
                    batch_count=body.batch_count,
                    quality=body.quality,
                    model=body.model,
                    active_llm_alias=state.runtime.active_model,
                    on_status=_status,
                )
                await state.hub.broadcast({"kind": "image_done", "data": res})
            except Exception as exc:
                await state.hub.broadcast({"kind": "error", "data": {"error": str(exc), "source": "media"}})

        asyncio.create_task(_job())
        return {"started": True}

    @r.post("/edit")
    async def edit(body: EditBody) -> dict[str, Any]:
        async def _job() -> None:
            try:
                async def _status(p: dict[str, Any]) -> None:
                    await state.hub.broadcast({"kind": "gpu_swap_status", "data": p})

                res = await state.media.edit(
                    prompt=body.prompt,
                    images=body.images,
                    model=body.model,
                    guidance_scale=body.guidance_scale,
                    steps=body.steps,
                    seed=body.seed,
                    quality=body.quality,
                    output_path=body.output_path,
                    active_llm_alias=state.runtime.active_model,
                    on_status=_status,
                )
                await state.hub.broadcast({"kind": "image_done", "data": res})
            except Exception as exc:
                await state.hub.broadcast({"kind": "error", "data": {"error": str(exc), "source": "media"}})

        asyncio.create_task(_job())
        return {"started": True}

    @r.post("/inpaint")
    async def inpaint(body: InpaintBody) -> dict[str, Any]:
        async def _job() -> None:
            try:
                async def _status(p: dict[str, Any]) -> None:
                    await state.hub.broadcast({"kind": "gpu_swap_status", "data": p})

                res = await state.media.inpaint(
                    prompt=body.prompt,
                    image=body.image,
                    mask=body.mask,
                    model=body.model,
                    guidance_scale=body.guidance_scale,
                    steps=body.steps,
                    seed=body.seed,
                    quality=body.quality,
                    active_llm_alias=state.runtime.active_model,
                    on_status=_status,
                )
                await state.hub.broadcast({"kind": "image_done", "data": res})
            except Exception as exc:
                await state.hub.broadcast({"kind": "error", "data": {"error": str(exc), "source": "media"}})

        asyncio.create_task(_job())
        return {"started": True}

    return r
