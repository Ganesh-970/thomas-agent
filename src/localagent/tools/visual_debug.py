"""Visual debugging: inspect local UI screenshots (dimensions, brightness, contrast, dominant palette)."""

from __future__ import annotations

import asyncio
from typing import Any

from localagent.media.storage import validate_input_image
from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


async def tool_inspect_screenshot(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rp = resolve_path(str(args["path"]), ctx.cwd, ctx.allowed_extra_roots)
    target = validate_input_image(rp.real_path)

    def _analyze() -> dict[str, Any]:
        import numpy as np
        from PIL import Image

        im = Image.open(target).convert("RGB")
        arr = np.asarray(im, dtype=np.float32)
        mean_rgb = arr.mean(axis=(0, 1)).round(1).tolist()
        gray = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
        brightness = float(gray.mean())
        contrast = float(gray.std())
        return {
            "path": str(target),
            "width": im.width,
            "height": im.height,
            "aspect_ratio": round(im.width / max(im.height, 1), 3),
            "mean_rgb": mean_rgb,
            "brightness_0_255": round(brightness, 1),
            "contrast_std": round(contrast, 1),
            "likely_blank": contrast < 3.0,
            "dark_theme": brightness < 90.0,
            "bytes": target.stat().st_size,
        }

    return await asyncio.to_thread(_analyze)


def register_all(reg: ToolRegistry) -> None:
    reg.register(ToolSpec(name="inspect_screenshot", description="Inspect a local UI screenshot (dimensions, brightness, contrast, blank check).", parameters={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}, handler=tool_inspect_screenshot, read_only=True, parallel_safe=True))
