"""Local Diffusers pipeline runner supporting InstructPix2Pix (4GB VRAM), FLUX.1 Kontext, OmniGen2, and Inpaint."""

from __future__ import annotations

import asyncio
import gc
import random
import time
from pathlib import Path
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.hardware import HardwareInfo
from localagent.media.storage import file_sha256_short, make_output_path, write_sidecar


def _select_device_and_dtype(hw: HardwareInfo) -> tuple[str, Any]:
    import torch  # type: ignore[import-not-found]

    if hw.backend == "cuda" and torch.cuda.is_available():
        dtype = torch.float16 if hw.vram_total_gb < 10.0 else (
            torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        )
        return "cuda", dtype
    if hw.backend == "metal" and hasattr(torch, "mps") and torch.backends.mps.is_available():
        return "mps", torch.float16
    if hw.backend == "rocm" and torch.cuda.is_available():
        return "cuda", torch.float16
    return "cpu", torch.float32


def _fit_image_for_vram(img: Any, hw: HardwareInfo) -> Any:
    """Resize huge phone photos safely to fit GPU VRAM while preserving aspect ratio (mult of 8)."""
    from PIL import Image

    max_side = 512 if (hw.backend != "cpu" and hw.vram_total_gb <= 4.5) else (
        768 if (hw.backend != "cpu" and hw.vram_total_gb <= 8.0) else 1024
    )
    w, h = img.size
    longest = max(w, h)
    if longest > max_side:
        scale = max_side / longest
        w = max(64, round(w * scale / 8) * 8)
        h = max(64, round(h * scale / 8) * 8)
        return img.resize((w, h), Image.Resampling.LANCZOS)
    nw = max(64, (w // 8) * 8)
    nh = max(64, (h // 8) * 8)
    if (nw, nh) != (w, h):
        return img.resize((nw, nh), Image.Resampling.LANCZOS)
    return img


class DiffusersRunner:
    """Keeps loaded diffusion pipeline warm in memory for fast repeated local photo editing."""

    def __init__(self, cfg: LocalAgentConfig) -> None:
        self.cfg = cfg
        self._pipe: Any = None
        self._loaded_key: str | None = None

    def available(self) -> bool:
        try:
            import diffusers  # noqa: F401
            import torch  # noqa: F401

            return True
        except ImportError:
            return False

    def unload(self) -> None:
        self._pipe = None
        self._loaded_key = None
        gc.collect()

    def _ensure_pipeline(
        self,
        *,
        task: str,
        model_id: str,
        model_path: str,
        hw: HardwareInfo,
        mem_opts: dict[str, bool],
    ) -> Any:
        import diffusers  # type: ignore[import-not-found]
        import torch  # type: ignore[import-not-found]

        key = f"{task}:{model_id}:{model_path}"
        if self._pipe is not None and self._loaded_key == key:
            return self._pipe

        self.unload()
        device, dtype = _select_device_and_dtype(hw)

        if model_id == "instruct-pix2pix" or "instruct-pix2pix" in model_path.lower():
            mp = Path(model_path)
            has_fp16 = (mp / "unet" / "diffusion_pytorch_model.fp16.safetensors").exists()
            load_kwargs: dict[str, Any] = {
                "dtype": dtype,
                "safety_checker": None,
                "feature_extractor": None,
                "requires_safety_checker": False,
                "local_files_only": True,
            }
            if has_fp16 and dtype == torch.float16:
                load_kwargs["variant"] = "fp16"
            pipe = diffusers.StableDiffusionInstructPix2PixPipeline.from_pretrained(model_path, **load_kwargs)
            pipe.scheduler = diffusers.EulerAncestralDiscreteScheduler.from_config(pipe.scheduler.config)
        elif task == "edit" and hasattr(diffusers, "FluxKontextPipeline"):
            pipe = diffusers.FluxKontextPipeline.from_pretrained(
                model_path, dtype=dtype, local_files_only=True
            )
        elif task == "compose" and hasattr(diffusers, "OmniGenPipeline"):
            pipe = diffusers.OmniGenPipeline.from_pretrained(
                model_path, dtype=dtype, local_files_only=True
            )
        elif task == "inpaint" and hasattr(diffusers, "FluxFillPipeline"):
            pipe = diffusers.FluxFillPipeline.from_pretrained(
                model_path, dtype=dtype, local_files_only=True
            )
        elif task == "inpaint":
            pipe = diffusers.AutoPipelineForInpainting.from_pretrained(
                model_path, dtype=dtype, local_files_only=True
            )
        else:
            pipe = diffusers.AutoPipelineForText2Image.from_pretrained(
                model_path, dtype=dtype, local_files_only=True
            )

        if mem_opts.get("vae_tiling") and hasattr(pipe, "enable_vae_tiling"):
            pipe.enable_vae_tiling()
        if mem_opts.get("attention_slicing") and hasattr(pipe, "enable_attention_slicing"):
            pipe.enable_attention_slicing()

        if device == "cuda" and hw.vram_total_gb < 12.0 and hasattr(pipe, "enable_model_cpu_offload"):
            pipe.enable_model_cpu_offload()
        else:
            pipe.to(device)

        self._pipe = pipe
        self._loaded_key = key
        return pipe

    async def generate_t2i(
        self,
        *,
        model_id: str,
        model_path: Path,
        prompt: str,
        width: int,
        height: int,
        steps: int,
        sampler: str,
        seed: int | None,
        batch_count: int,
        hw: HardwareInfo,
        mem_opts: dict[str, bool],
    ) -> dict[str, Any]:
        eff_seed = seed if seed is not None else random.randint(1, 2**31 - 1)

        def _run() -> dict[str, Any]:
            import torch  # type: ignore[import-not-found]

            t0 = time.perf_counter()
            pipe = self._ensure_pipeline(
                task="t2i", model_id=model_id, model_path=str(model_path), hw=hw, mem_opts=mem_opts
            )
            gen = torch.Generator(device="cpu").manual_seed(eff_seed)
            out = pipe(
                prompt=prompt,
                width=width,
                height=height,
                num_inference_steps=steps,
                num_images_per_prompt=max(1, batch_count),
                generator=gen,
            )
            elapsed_s = round(time.perf_counter() - t0, 2)
            paths: list[str] = []
            for idx, img in enumerate(out.images):
                p = make_output_path(self.cfg.media_path, prefix="gen", ext="png", index=idx)
                img.save(p)
                write_sidecar(
                    p,
                    {
                        "task": "t2i",
                        "backend": "diffusers",
                        "model": model_id,
                        "prompt": prompt,
                        "width": img.width,
                        "height": img.height,
                        "steps": steps,
                        "sampler": sampler,
                        "seed": eff_seed,
                        "batch_count": batch_count,
                        "elapsed_s": elapsed_s,
                    },
                )
                paths.append(str(p))
            return {
                "paths": paths,
                "seed": eff_seed,
                "width": width,
                "height": height,
                "elapsed_s": elapsed_s,
                "model": model_id,
                "backend": "diffusers",
            }

        return await asyncio.to_thread(_run)

    async def edit_images(
        self,
        *,
        task: str,  # edit | compose
        model_id: str,
        model_path: Path,
        prompt: str,
        image_paths: list[Path],
        guidance_scale: float,
        steps: int,
        seed: int | None,
        hw: HardwareInfo,
        mem_opts: dict[str, bool],
        image_guidance_scale: float = 1.5,
    ) -> dict[str, Any]:
        eff_seed = seed if seed is not None else random.randint(1, 2**31 - 1)

        def _run() -> dict[str, Any]:
            import torch  # type: ignore[import-not-found]
            from PIL import Image, ImageOps

            t0 = time.perf_counter()
            pipe = self._ensure_pipeline(
                task=task, model_id=model_id, model_path=str(model_path), hw=hw, mem_opts=mem_opts
            )
            pil_images = [
                _fit_image_for_vram(ImageOps.exif_transpose(Image.open(p)).convert("RGB"), hw)
                for p in image_paths
            ]
            gen = torch.Generator(device="cpu").manual_seed(eff_seed)

            if task == "compose" and len(pil_images) > 1:
                out = pipe(
                    prompt=prompt,
                    input_images=pil_images,
                    guidance_scale=guidance_scale,
                    num_inference_steps=steps,
                    generator=gen,
                )
            elif model_id == "instruct-pix2pix" or "instruct-pix2pix" in str(model_path).lower():
                out = pipe(
                    prompt=prompt,
                    image=pil_images[0],
                    num_inference_steps=steps,
                    guidance_scale=guidance_scale,
                    image_guidance_scale=image_guidance_scale,
                    generator=gen,
                )
            else:
                out = pipe(
                    prompt=prompt,
                    image=pil_images[0],
                    guidance_scale=guidance_scale,
                    num_inference_steps=steps,
                    generator=gen,
                )

            elapsed_s = round(time.perf_counter() - t0, 2)
            img = out.images[0]
            p = make_output_path(self.cfg.media_path, prefix="edit", ext="png")
            img.save(p)
            write_sidecar(
                p,
                {
                    "task": task,
                    "backend": "diffusers",
                    "model": model_id,
                    "prompt": prompt,
                    "inputs": [str(x) for x in image_paths],
                    "input_hashes": [file_sha256_short(x) for x in image_paths],
                    "width": img.width,
                    "height": img.height,
                    "steps": steps,
                    "guidance_scale": guidance_scale,
                    "image_guidance_scale": image_guidance_scale,
                    "seed": eff_seed,
                    "elapsed_s": elapsed_s,
                },
            )
            return {
                "paths": [str(p)],
                "inputs": [str(x) for x in image_paths],
                "seed": eff_seed,
                "width": img.width,
                "height": img.height,
                "elapsed_s": elapsed_s,
                "model": model_id,
                "backend": "diffusers",
            }

        return await asyncio.to_thread(_run)

    async def inpaint(
        self,
        *,
        model_id: str,
        model_path: Path,
        prompt: str,
        image_path: Path,
        mask_path: Path,
        guidance_scale: float,
        steps: int,
        seed: int | None,
        hw: HardwareInfo,
        mem_opts: dict[str, bool],
    ) -> dict[str, Any]:
        eff_seed = seed if seed is not None else random.randint(1, 2**31 - 1)

        def _run() -> dict[str, Any]:
            import torch  # type: ignore[import-not-found]
            from PIL import Image, ImageOps

            t0 = time.perf_counter()
            pipe = self._ensure_pipeline(
                task="inpaint", model_id=model_id, model_path=str(model_path), hw=hw, mem_opts=mem_opts
            )
            img = _fit_image_for_vram(ImageOps.exif_transpose(Image.open(image_path)).convert("RGB"), hw)
            mask = Image.open(mask_path).convert("L").resize(img.size)
            gen = torch.Generator(device="cpu").manual_seed(eff_seed)
            out = pipe(
                prompt=prompt,
                image=img,
                mask_image=mask,
                guidance_scale=guidance_scale,
                num_inference_steps=steps,
                generator=gen,
            )
            elapsed_s = round(time.perf_counter() - t0, 2)
            res = out.images[0]
            p = make_output_path(self.cfg.media_path, prefix="inpaint", ext="png")
            res.save(p)
            write_sidecar(
                p,
                {
                    "task": "inpaint",
                    "backend": "diffusers",
                    "model": model_id,
                    "prompt": prompt,
                    "input": str(image_path),
                    "mask": str(mask_path),
                    "width": res.width,
                    "height": res.height,
                    "steps": steps,
                    "guidance_scale": guidance_scale,
                    "seed": eff_seed,
                    "elapsed_s": elapsed_s,
                },
            )
            return {
                "paths": [str(p)],
                "seed": eff_seed,
                "width": res.width,
                "height": res.height,
                "elapsed_s": elapsed_s,
                "model": model_id,
                "backend": "diffusers",
            }

        return await asyncio.to_thread(_run)
