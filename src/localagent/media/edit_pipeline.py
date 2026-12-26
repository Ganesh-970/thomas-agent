"""High-level Layer C orchestrator combining Safe GPU Swap, sd.cpp, Diffusers, and Edit/Compose/Inpaint."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.hardware import HardwareInfo, probe_hardware
from localagent.media.diffusers_runner import DiffusersRunner
from localagent.media.gpu_swap import SafeGPUSwap
from localagent.media.registry import MediaModelRegistry
from localagent.media.sdcpp_runner import SDCPPRunner
from localagent.media.storage import copy_to_output_dest, list_gallery, validate_input_image
from localagent.server.swap_client import SwapClient

StatusCb = Callable[[dict[str, Any]], Awaitable[None]]


class MediaOrchestrator:
    """Single entry point for all local image generation, instruction editing, composition, and inpainting."""

    def __init__(self, cfg: LocalAgentConfig, swap_client: SwapClient | None = None) -> None:
        self.cfg = cfg
        self.registry = MediaModelRegistry(cfg)
        self.gpu_swap = SafeGPUSwap(cfg, swap_client=swap_client)
        self.sdcpp = SDCPPRunner(cfg)
        self.diffusers = DiffusersRunner(cfg)

    def gallery(self, limit: int = 60) -> list[dict[str, Any]]:
        return list_gallery(self.cfg.media_path, limit=limit)

    def list_models(self) -> list[dict[str, Any]]:
        return self.registry.list_installed()

    def readiness(self, task: str = "t2i") -> dict[str, Any]:
        """Inspect whether a local image backend AND model weights are actually ready right now."""
        sdcpp_ok = self.sdcpp.available()
        diffusers_ok = self.diffusers.available()
        if task == "edit":
            default_id = self.cfg.media.default_edit_model
        elif task == "compose":
            default_id = self.cfg.media.default_compose_model
        elif task == "inpaint":
            default_id = self.cfg.media.default_inpaint_model
        else:
            default_id = self.cfg.media.default_t2i_model

        installed = self.registry.list_installed()
        matching = [
            m
            for m in installed
            if m["installed"] and (m["task"] == task or (task == "t2i" and m["task"] == "t2i"))
        ]
        default_path = self.registry.find_local_weights(default_id)
        backend_ready = sdcpp_ok if task == "t2i" else False
        backend_ready = backend_ready or diffusers_ok
        ready = backend_ready and (default_path is not None or len(matching) > 0)

        missing: list[str] = []
        if task == "t2i" and not (sdcpp_ok or diffusers_ok):
            missing.append("image backend (`sd-cli` from stable-diffusion.cpp OR Python extras `.[media]`)")
        elif task != "t2i" and not diffusers_ok:
            missing.append("image edit backend (Python extras `.[media,edit]`)")
        if default_path is None and not matching:
            missing.append(f"local model weights for `{default_id}` in {self.cfg.models_path}")

        hw = probe_hardware()
        return {
            "ready": ready,
            "task": task,
            "default_model": default_id,
            "sdcpp_available": sdcpp_ok,
            "diffusers_available": diffusers_ok,
            "installed_models": [m["id"] for m in installed if m["installed"]],
            "missing": missing,
            "media_dir": str(self.cfg.media_path),
            "models_dir": str(self.cfg.models_path),
            "vram_total_gb": round(hw.vram_total_gb, 1),
            "backend": hw.backend,
        }

    def format_ready_message(self, task: str = "edit") -> str:
        info = self.readiness(task)
        if task == "edit":
            return (
                f"Yes! Local photo editing is READY offline.\n"
                f"  - Active edit model: `{info['default_model']}` (installed in `{info['models_dir']}`)\n"
                f"  - GPU: {info['backend'].upper()} ({info['vram_total_gb']} GB VRAM)\n"
                f"  - Saved images folder: {info['media_dir']} ({len(self.gallery())} saved)\n\n"
                "How to edit a photo from your files:\n"
                '  /edit <instruction> --img "C:\\full\\path\\to\\photo.jpg"\n'
                'Example:\n'
                '  /edit make the sky a dramatic sunset --img "C:\\Users\\you\\Pictures\\photo.jpg"'
            )
        return (
            f"Local image generation is {'READY' if info['ready'] else 'not installed (you opted for photo editing only)'}.\n"
            f"  - Saved images folder: {info['media_dir']}"
        )

    def format_unavailable_message(self, task: str = "t2i") -> str:
        """Build a crystal-clear, honest message explaining why no image was generated/edited."""
        info = self.readiness(task)
        label = "image editing" if task in {"edit", "compose", "inpaint"} else "image generation"
        lines = [
            f"Local {label} is NOT installed yet — NO image was created or modified.",
            "",
            "Missing:",
        ]
        for m in info["missing"]:
            lines.append(f"  - {m}")
        lines.extend(
            [
                "",
                f"Checked models folder: {info['models_dir']}",
                f"Checked media output folder: {info['media_dir']} (currently {len(self.gallery())} saved images)",
                f"Detected GPU: {info['backend'].upper()} ({info['vram_total_gb']} GB VRAM)",
                "",
                "To enable local image tasks:",
            ]
        )
        if task == "t2i":
            lines.append("  1. Install backend: `uv pip install -e .[media]` (or place `sd-cli.exe` in `localagent/bin/`).")
            lines.append(f"  2. Download weights for `{info['default_model']}` into `models/{info['default_model']}/`.")
            lines.append("  3. Run `/image <prompt>` (or `/edit <prompt> --img <path>`).")
        else:
            lines.append("  1. Install backend: `uv pip install -e .[media,edit]`.")
            lines.append(
                f"  2. Download weights for `{info['default_model']}` (or `omnigen2`) into `models/`."
            )
            lines.append("  3. Run `/edit <prompt> --img <full_image_path>`.")
        if info["vram_total_gb"] and info["vram_total_gb"] <= 6.0:
            lines.append(
                "  Note: On 4-6 GB VRAM, prefer `FLUX.2 Klein 4B` (quantized) via `sd-cli` with VAE tiling; "
                "12B+ edit models (`FLUX.1 Kontext`, `OmniGen2`) require aggressive CPU offload or more VRAM."
            )
        return "\n".join(lines)

    async def generate(
        self,
        *,
        prompt: str,
        width: int | None = None,
        height: int | None = None,
        steps: int | None = None,
        sampler: str | None = None,
        seed: int | None = None,
        batch_count: int = 1,
        quality: str = "draft",
        model: str | None = None,
        active_llm_alias: str | None = None,
        on_status: StatusCb | None = None,
    ) -> dict[str, Any]:
        model_id = model or self.cfg.media.default_t2i_model
        model_path = self.registry.find_local_weights(model_id)
        if model_path is None:
            raise FileNotFoundError(
                f"Local weights for '{model_id}' not found in {self.cfg.models_path}. "
                "Download the model in Model Manager or via `localagent pull`."
            )
        preset = self.registry.resolve_preset(model_id, quality=quality)
        w = int(width or self.cfg.media.default_width)
        h = int(height or self.cfg.media.default_height)
        n_steps = int(steps or preset["steps"])
        samp = str(sampler or preset["sampler"])

        use_sdcpp = (
            self.cfg.media.backend == "sdcpp"
            or (self.cfg.media.backend == "auto" and self.sdcpp.available() and model_path.suffix.lower() == ".gguf")
        )

        async def _job(hw: HardwareInfo, mem_opts: dict[str, bool]) -> dict[str, Any]:
            if use_sdcpp:
                return await self.sdcpp.generate_batch(
                    model_path=model_path,
                    model_id=model_id,
                    prompt=prompt,
                    width=w,
                    height=h,
                    steps=n_steps,
                    sampler=samp,
                    seed=seed,
                    batch_count=batch_count,
                    vae_tiling=mem_opts["vae_tiling"],
                )
            if not self.diffusers.available():
                raise RuntimeError(
                    "Neither stable-diffusion.cpp (`sd-cli`) nor PyTorch/Diffusers is installed. "
                    "Install media extras with: uv pip install -e '.[media]'"
                )
            return await self.diffusers.generate_t2i(
                model_id=model_id,
                model_path=model_path,
                prompt=prompt,
                width=w,
                height=h,
                steps=n_steps,
                sampler=samp,
                seed=seed,
                batch_count=batch_count,
                hw=hw,
                mem_opts=mem_opts,
            )

        res, swap_report = await self.gpu_swap.run_with_gpu(
            required_vram_gb=preset["vram_gb"],
            active_llm_alias=active_llm_alias,
            job_coro=_job,
            on_status=on_status,
        )
        res["swap_performed"] = swap_report["evicted_llm"]
        res["swap_report"] = swap_report
        return res

    async def edit(
        self,
        *,
        prompt: str,
        images: list[str],
        model: str | None = None,
        guidance_scale: float | None = None,
        steps: int | None = None,
        seed: int | None = None,
        quality: str = "draft",
        output_path: str | None = None,
        active_llm_alias: str | None = None,
        on_status: StatusCb | None = None,
    ) -> dict[str, Any]:
        if not images:
            raise ValueError("Provide 1 to 4 input image paths.")
        if len(images) > 4:
            raise ValueError("At most 4 reference images are supported for OmniGen2-style composition.")
        validated = [validate_input_image(p) for p in images]

        task = "compose" if len(validated) > 1 else "edit"
        default_model = (
            self.cfg.media.default_compose_model if task == "compose" else self.cfg.media.default_edit_model
        )
        model_id = (model or default_model).strip()
        model_path = self.registry.find_local_weights(model_id)
        fallback_note = ""
        if model_path is None:
            # Auto-fallback to configured default or any installed edit/compose model (prevents LLM hallucinated model names)
            candidates = [default_model, "instruct-pix2pix"] + [
                m["id"]
                for m in self.registry.list_installed()
                if m.get("installed") and m.get("task") in {"edit", "compose"}
            ]
            for cand in candidates:
                cp = self.registry.find_local_weights(cand)
                if cp is not None:
                    fallback_note = f"Requested '{model_id}' not installed; used installed local model '{cand}' instead."
                    model_id = cand
                    model_path = cp
                    break
        if model_path is None:
            installed_ids = [m["id"] for m in self.registry.list_installed() if m.get("installed")]
            raise FileNotFoundError(
                f"Local weights for '{model_id}' not found in {self.cfg.models_path}. "
                f"Installed media models: {', '.join(installed_ids) or 'none'}."
            )
        if not self.diffusers.available():
            raise RuntimeError("Install edit extras with: uv pip install -e '.[media,edit]'")

        preset = self.registry.resolve_preset(model_id, quality=quality)
        if model_id == "instruct-pix2pix":
            # InstructPix2Pix produces near-zero edits with low guidance (e.g. 1.5); default cleanly to 7.5
            raw_g = float(guidance_scale) if guidance_scale is not None else 7.5
            eff_guidance = 7.5 if raw_g < 3.0 else raw_g
            img_guidance = 1.5
            n_steps = int(min(max(steps or preset["steps"] or 16, 8), 30))
        else:
            eff_guidance = float(
                guidance_scale
                if guidance_scale is not None
                else (self.cfg.media.omnigen2_guidance if model_id == "omnigen2" else preset["guidance_scale"])
            )
            spec = self.registry.get_spec(model_id) or {}
            img_guidance = float(spec.get("image_guidance_scale", 1.5))
            n_steps = int(steps or preset["steps"])

        async def _job(hw: HardwareInfo, mem_opts: dict[str, bool]) -> dict[str, Any]:
            return await self.diffusers.edit_images(
                task=task,
                model_id=model_id,
                model_path=model_path,
                prompt=prompt,
                image_paths=validated,
                guidance_scale=eff_guidance,
                image_guidance_scale=img_guidance,
                steps=n_steps,
                seed=seed,
                hw=hw,
                mem_opts=mem_opts,
            )

        res, swap_report = await self.gpu_swap.run_with_gpu(
            required_vram_gb=preset["vram_gb"],
            active_llm_alias=active_llm_alias,
            job_coro=_job,
            on_status=on_status,
        )
        res["swap_performed"] = swap_report["evicted_llm"]
        res["swap_report"] = swap_report
        if fallback_note:
            res["note"] = fallback_note
        # Optionally copy verified output to a user-specified file or folder (e.g. Downloads)
        if output_path and res.get("paths"):
            from pathlib import Path

            saved_extra: list[str] = []
            for p_str in res["paths"]:
                src_p = Path(p_str)
                dest_p = copy_to_output_dest(src_p, output_path)
                saved_extra.append(str(dest_p))
            res["saved_to"] = saved_extra
        return res

    async def inpaint(
        self,
        *,
        prompt: str,
        image: str,
        mask: str,
        model: str | None = None,
        guidance_scale: float | None = None,
        steps: int | None = None,
        seed: int | None = None,
        quality: str = "draft",
        active_llm_alias: str | None = None,
        on_status: StatusCb | None = None,
    ) -> dict[str, Any]:
        img_p = validate_input_image(image)
        mask_p = validate_input_image(mask)
        model_id = model or self.cfg.media.default_inpaint_model
        model_path = self.registry.find_local_weights(model_id)
        if model_path is None:
            raise FileNotFoundError(
                f"Local weights for '{model_id}' not found in {self.cfg.models_path}."
            )
        if not self.diffusers.available():
            raise RuntimeError("Install edit extras with: uv pip install -e '.[media,edit]'")

        preset = self.registry.resolve_preset(model_id, quality=quality)
        n_steps = int(steps or preset["steps"])
        eff_guidance = float(guidance_scale if guidance_scale is not None else preset["guidance_scale"])

        async def _job(hw: HardwareInfo, mem_opts: dict[str, bool]) -> dict[str, Any]:
            return await self.diffusers.inpaint(
                model_id=model_id,
                model_path=model_path,
                prompt=prompt,
                image_path=img_p,
                mask_path=mask_p,
                guidance_scale=eff_guidance,
                steps=n_steps,
                seed=seed,
                hw=hw,
                mem_opts=mem_opts,
            )

        res, swap_report = await self.gpu_swap.run_with_gpu(
            required_vram_gb=preset["vram_gb"],
            active_llm_alias=active_llm_alias,
            job_coro=_job,
            on_status=on_status,
        )
        res["swap_performed"] = swap_report["evicted_llm"]
        res["swap_report"] = swap_report
        return res
