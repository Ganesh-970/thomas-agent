"""Safe GPU Swap orchestrator — prevents OOM when alternating between LLMs and diffusion models."""

from __future__ import annotations

import asyncio
import gc
from collections.abc import Awaitable, Callable
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.hardware import HardwareInfo, probe_hardware
from localagent.server.swap_client import SwapClient

StatusCallback = Callable[[dict[str, Any]], Awaitable[None]]


def clear_torch_cache() -> None:
    """Release unused GPU allocator cache across CUDA / MPS / CPU without crashing if torch missing."""
    gc.collect()
    try:
        import torch  # type: ignore[import-not-found]

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.ipc_collect()
        elif hasattr(torch, "mps") and torch.backends.mps.is_available():
            torch.mps.empty_cache()
    except Exception:
        pass


class SafeGPUSwap:
    """Probes live VRAM / unified RAM / swap and evicts LLM before loading diffusion weights.

    Reloads the previous LLM alias asynchronously AFTER the media batch finishes so
    the user sees their generated/edited image immediately without waiting for reload.
    """

    def __init__(self, cfg: LocalAgentConfig, swap_client: SwapClient | None = None) -> None:
        self.cfg = cfg
        self.swap = swap_client or SwapClient(cfg)
        self._lock = asyncio.Lock()
        self.last_swap_report: dict[str, Any] = {}

    def needs_eviction(self, hw: HardwareInfo, required_vram_gb: float) -> tuple[bool, str]:
        if hw.backend == "cpu":
            return False, "cpu backend (no GPU VRAM contention)"
        if hw.unified_memory:
            free_gb = hw.ram_available_gb
            projected_used_frac = (hw.ram_total_gb - max(0.0, free_gb - required_vram_gb)) / max(hw.ram_total_gb, 0.1)
            if projected_used_frac >= self.cfg.media.gpu_swap_threshold or hw.swap_used_gb > 1.0:
                return True, f"unified RAM pressure (free={free_gb:.1f}GB, req={required_vram_gb:.1f}GB, swap={hw.swap_used_gb:.1f}GB)"
            return False, f"unified RAM headroom OK (free={free_gb:.1f}GB)"
        if hw.vram_free_gb < required_vram_gb + 1.0:
            return True, f"VRAM free={hw.vram_free_gb:.1f}GB < needed {required_vram_gb + 1.0:.1f}GB"
        if hw.memory_used_fraction >= self.cfg.media.gpu_swap_threshold:
            return True, f"VRAM used={hw.memory_used_fraction * 100:.0f}% >= threshold"
        return False, f"VRAM headroom OK (free={hw.vram_free_gb:.1f}GB)"

    def memory_optimizations_for(self, hw: HardwareInfo) -> dict[str, bool]:
        """Enable VAE tiling and attention slicing ONLY when VRAM/RAM requires it."""
        eff = hw.effective_gpu_memory_gb
        return {
            "vae_tiling": hw.backend != "cpu" and eff < self.cfg.media.vae_tiling_vram_gb,
            "attention_slicing": hw.backend != "cpu" and eff < self.cfg.media.attention_slicing_vram_gb,
        }

    async def run_with_gpu(
        self,
        *,
        required_vram_gb: float,
        active_llm_alias: str | None,
        job_coro: Callable[[HardwareInfo, dict[str, bool]], Awaitable[Any]],
        on_status: StatusCallback | None = None,
        reload_in_background: bool = True,
    ) -> tuple[Any, dict[str, Any]]:
        """Serialize GPU access: probe -> optional LLM evict -> run job -> clear cache -> reload LLM."""
        async with self._lock:
            hw_before = probe_hardware()
            evict_needed, reason = self.needs_eviction(hw_before, required_vram_gb)
            mem_opts = self.memory_optimizations_for(hw_before)
            evicted = False
            evict_ms = 0.0

            if evict_needed:
                if on_status:
                    await on_status(
                        {"phase": "evicting_llm", "reason": reason, "alias": active_llm_alias}
                    )
                evicted, evict_ms = await self.swap.unload_all()
                clear_torch_cache()

            if on_status:
                await on_status(
                    {
                        "phase": "running_media",
                        "evicted_llm": evicted,
                        "mem_opts": mem_opts,
                    }
                )

            try:
                result = await job_coro(hw_before, mem_opts)
            finally:
                clear_torch_cache()

            report = {
                "evicted_llm": evicted,
                "evict_reason": reason,
                "evict_ms": round(evict_ms, 1),
                "mem_opts": mem_opts,
                "reloading_alias": active_llm_alias if evicted else None,
            }
            self.last_swap_report = report

            if evicted and active_llm_alias:
                async def _reload() -> None:
                    if on_status:
                        await on_status({"phase": "reloading_llm", "alias": active_llm_alias})
                    await self.swap.preload(active_llm_alias)
                    if on_status:
                        await on_status({"phase": "llm_ready", "alias": active_llm_alias})

                if reload_in_background:
                    asyncio.create_task(_reload())
                else:
                    await _reload()

            return result, report
