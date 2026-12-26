"""Media extension tools bridging the agent registry to Layer C."""

from __future__ import annotations

from typing import Any

from localagent.media.edit_pipeline import MediaOrchestrator
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _get_orchestrator(ctx: ToolContext) -> MediaOrchestrator:
    if ctx.media_orchestrator is not None:
        return ctx.media_orchestrator
    orch = MediaOrchestrator(ctx.cfg)
    ctx.media_orchestrator = orch
    return orch


async def tool_generate_image(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    orch = _get_orchestrator(ctx)

    async def _status(payload: dict[str, Any]) -> None:
        await ctx.notify("gpu_swap_status", payload)

    res = await orch.generate(
        prompt=str(args["prompt"]),
        width=args.get("width"),
        height=args.get("height"),
        steps=args.get("steps"),
        sampler=args.get("sampler"),
        seed=args.get("seed"),
        batch_count=int(args.get("batch_count", 1)),
        quality=str(args.get("quality", "draft")),
        model=args.get("model"),
        active_llm_alias=ctx.cfg.models.default_fast,
        on_status=_status,
    )
    await ctx.notify("image_done", res)
    return res


async def tool_edit_image(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    orch = _get_orchestrator(ctx)

    async def _status(payload: dict[str, Any]) -> None:
        await ctx.notify("gpu_swap_status", payload)

    res = await orch.edit(
        prompt=str(args["prompt"]),
        images=[str(p) for p in args["images"]],
        model=args.get("model"),
        guidance_scale=args.get("guidance_scale"),
        steps=args.get("steps"),
        seed=args.get("seed"),
        quality=str(args.get("quality", "draft")),
        output_path=args.get("output_path"),
        active_llm_alias=ctx.cfg.models.default_fast,
        on_status=_status,
    )
    await ctx.notify("image_done", res)
    return res


async def tool_inpaint_image(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    orch = _get_orchestrator(ctx)

    async def _status(payload: dict[str, Any]) -> None:
        await ctx.notify("gpu_swap_status", payload)

    res = await orch.inpaint(
        prompt=str(args["prompt"]),
        image=str(args["image"]),
        mask=str(args["mask"]),
        guidance_scale=args.get("guidance_scale"),
        steps=args.get("steps"),
        seed=args.get("seed"),
        quality=str(args.get("quality", "draft")),
        active_llm_alias=ctx.cfg.models.default_fast,
        on_status=_status,
    )
    await ctx.notify("image_done", res)
    return res


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="generate_image",
            description="Generate local images from text prompt via FLUX.2 Klein / FLUX.1 dev.",
            parameters={
                "type": "object",
                "properties": {
                    "prompt": {"type": "string"},
                    "width": {"type": "integer", "default": 1024},
                    "height": {"type": "integer", "default": 1024},
                    "steps": {"type": "integer"},
                    "sampler": {"type": "string"},
                    "seed": {"type": "integer"},
                    "batch_count": {"type": "integer", "default": 1},
                    "quality": {"type": "string", "enum": ["draft", "hq"], "default": "draft"},
                    "model": {"type": "string"},
                },
                "required": ["prompt"],
            },
            handler=tool_generate_image,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="edit_image",
            description="Instruction-based edit or multi-image composition. Omit `model` to auto-use the installed local edit model (instruct-pix2pix on 4GB GPUs).",
            parameters={
                "type": "object",
                "properties": {
                    "prompt": {"type": "string"},
                    "images": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 4},
                    "model": {"type": "string", "description": "Optional. Leave blank to automatically use the installed local edit model."},
                    "guidance_scale": {"type": "number", "description": "Optional. ~7.5 for instruct-pix2pix, ~1.5 for omnigen2."},
                    "steps": {"type": "integer"},
                    "seed": {"type": "integer"},
                    "output_path": {"type": "string", "description": "Optional destination file or folder path (e.g. Downloads/edited_1.png)."},
                },
                "required": ["prompt", "images"],
            },
            handler=tool_edit_image,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="inpaint_image",
            description="Mask-based local inpainting/outpainting.",
            parameters={
                "type": "object",
                "properties": {
                    "prompt": {"type": "string"},
                    "image": {"type": "string"},
                    "mask": {"type": "string"},
                    "guidance_scale": {"type": "number", "default": 3.5},
                    "steps": {"type": "integer"},
                    "seed": {"type": "integer"},
                },
                "required": ["prompt", "image", "mask"],
            },
            handler=tool_inpaint_image,
            read_only=False,
            parallel_safe=False,
        )
    )
