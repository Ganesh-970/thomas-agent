"""stable-diffusion.cpp subprocess runner for fast local batched FLUX GGUF generation."""

from __future__ import annotations

import asyncio
import random
import time
from pathlib import Path
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.media.storage import make_output_path, write_sidecar
from localagent.server.backend import find_binary


class SDCPPRunner:
    """Runs `sd-cli` / `sd` locally in batched mode (no Python loop over batch_count)."""

    def __init__(self, cfg: LocalAgentConfig) -> None:
        self.cfg = cfg

    @property
    def binary(self) -> str | None:
        return find_binary("sd-cli", self.cfg) or find_binary("sd", self.cfg)

    def available(self) -> bool:
        return self.binary is not None

    async def generate_batch(
        self,
        *,
        model_path: Path,
        model_id: str,
        prompt: str,
        width: int = 1024,
        height: int = 1024,
        steps: int = 4,
        sampler: str = "euler",
        seed: int | None = None,
        batch_count: int = 1,
        vae_tiling: bool = False,
    ) -> dict[str, Any]:
        binary = self.binary
        if not binary:
            raise RuntimeError("stable-diffusion.cpp binary (`sd-cli` or `sd`) not found.")

        eff_seed = seed if seed is not None else random.randint(1, 2**31 - 1)
        out_path = make_output_path(self.cfg.media_path, prefix="gen", ext="png")
        cmd = [
            binary,
            "-m", str(model_path),
            "-p", prompt,
            "-W", str(width),
            "-H", str(height),
            "--steps", str(steps),
            "--sampling-method", sampler,
            "--seed", str(eff_seed),
            "-b", str(max(1, batch_count)),
            "-o", str(out_path),
        ]
        if vae_tiling:
            cmd.append("--vae-tiling")

        t0 = time.perf_counter()
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()
        elapsed_s = round(time.perf_counter() - t0, 2)
        if proc.returncode != 0:
            raise RuntimeError(
                f"sd-cli exited {proc.returncode}: {stderr.decode('utf-8', errors='replace')[-600:]}"
            )

        # sd-cli writes multiple files when batch_count > 1 (out_0.png, out_1.png, ...)
        outputs: list[Path] = []
        if out_path.exists():
            outputs.append(out_path)
        for idx in range(batch_count):
            cand = out_path.with_name(f"{out_path.stem}_{idx}{out_path.suffix}")
            if cand.exists() and cand not in outputs:
                outputs.append(cand)

        if not outputs:
            raise RuntimeError(
                f"sd-cli succeeded but produced no output image. stdout={stdout.decode('utf-8', errors='replace')[-300:]}"
            )

        for p in outputs:
            write_sidecar(
                p,
                {
                    "task": "t2i",
                    "backend": "sdcpp",
                    "model": model_id,
                    "prompt": prompt,
                    "width": width,
                    "height": height,
                    "steps": steps,
                    "sampler": sampler,
                    "seed": eff_seed,
                    "batch_count": batch_count,
                    "elapsed_s": elapsed_s,
                },
            )

        return {
            "paths": [str(p) for p in outputs],
            "seed": eff_seed,
            "width": width,
            "height": height,
            "elapsed_s": elapsed_s,
            "model": model_id,
            "backend": "sdcpp",
        }
