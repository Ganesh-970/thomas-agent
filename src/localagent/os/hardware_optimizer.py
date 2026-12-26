"""Phase 4: Smart Hardware & Model Optimizer — extends existing hardware.py with disk, GPU util, tuning & recommendations."""

from __future__ import annotations

import platform
import shutil
import subprocess
from typing import Any

import psutil

from localagent.hardware import HardwareInfo, probe_hardware


def _probe_disk_gb(path: str = ".") -> tuple[float, float]:
    try:
        du = shutil.disk_usage(path)
        return round(du.total / (1024**3), 1), round(du.free / (1024**3), 1)
    except OSError:
        return 0.0, 0.0


def _probe_gpu_util() -> float | None:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return None
    try:
        out = subprocess.check_output(
            [smi, "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
            stderr=subprocess.DEVNULL,
            timeout=2,
            text=True,
        ).strip()
        if out:
            return float(out.splitlines()[0].strip())
    except Exception:
        return None
    return None


def recommend_models_for_hardware(hw: HardwareInfo) -> dict[str, Any]:
    """Recommend local open-weight models & llama.cpp tuning params (never claims guaranteed speed)."""
    eff = hw.effective_gpu_memory_gb
    is_cpu = hw.backend == "cpu" or eff < 2.0

    if is_cpu:
        tier = "cpu_low"
        models = {
            "coding": {"name": "Qwen2.5-Coder-1.5B-Instruct Q4_K_M", "size_gb": 1.1, "quant": "Q4_K_M", "repo": "Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF"},
            "reasoning": {"name": "DeepSeek-R1-Distill-Qwen-1.5B Q4_K_M", "size_gb": 1.1, "quant": "Q4_K_M", "repo": "bartowski/DeepSeek-R1-Distill-Qwen-1.5B-GGUF"},
            "general": {"name": "Qwen2.5-3B-Instruct Q4_K_M", "size_gb": 2.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen2.5-3B-Instruct-GGUF"},
            "documents": {"name": "Qwen2.5-3B-Instruct Q4_K_M", "size_gb": 2.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen2.5-3B-Instruct-GGUF"},
            "embeddings": {"name": "Qwen3-Embedding-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "Qwen/Qwen3-Embedding-0.6B-GGUF"},
            "reranking": {"name": "Qwen3-Reranker-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "mradermacher/Qwen3-Reranker-0.6B-GGUF"},
        }
        tuning = {"ctx_size": 8192, "gpu_layers": 0, "threads": max(2, hw.cpu_count - 1), "batch_size": 256, "kv_cache_k": "q8_0", "kv_cache_v": "q8_0", "quantization": "Q4_K_M", "fallback": "cpu"}
    elif eff < 6.5:
        tier = "vram_4gb"
        models = {
            "coding": {"name": "Qwen2.5-Coder-3B-Instruct Q4_K_M", "size_gb": 2.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF"},
            "reasoning": {"name": "DeepSeek-R1-Distill-Qwen-1.5B Q4_K_M", "size_gb": 1.1, "quant": "Q4_K_M", "repo": "bartowski/DeepSeek-R1-Distill-Qwen-1.5B-GGUF"},
            "general": {"name": "Qwen2.5-Coder-3B-Instruct Q4_K_M", "size_gb": 2.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen2.5-Coder-3B-Instruct-GGUF"},
            "documents": {"name": "Qwen2.5-3B-Instruct Q4_K_M", "size_gb": 2.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen2.5-3B-Instruct-GGUF"},
            "embeddings": {"name": "Qwen3-Embedding-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "Qwen/Qwen3-Embedding-0.6B-GGUF"},
            "reranking": {"name": "Qwen3-Reranker-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "mradermacher/Qwen3-Reranker-0.6B-GGUF"},
        }
        tuning = {"ctx_size": 16384, "gpu_layers": 99, "threads": max(2, hw.cpu_count // 2), "batch_size": 512, "kv_cache_k": "q8_0", "kv_cache_v": "q8_0", "quantization": "Q4_K_M", "fallback": "partial_cpu_if_oom"}
    elif eff < 12.0:
        tier = "vram_8gb"
        models = {
            "coding": {"name": "Qwen2.5-Coder-7B-Instruct Q4_K_M", "size_gb": 4.7, "quant": "Q4_K_M", "repo": "Qwen/Qwen2.5-Coder-7B-Instruct-GGUF"},
            "reasoning": {"name": "DeepSeek-R1-Distill-Qwen-7B Q4_K_M", "size_gb": 4.7, "quant": "Q4_K_M", "repo": "bartowski/DeepSeek-R1-Distill-Qwen-7B-GGUF"},
            "general": {"name": "Qwen3-8B Q4_K_M", "size_gb": 5.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen3-8B-GGUF"},
            "documents": {"name": "Qwen3-8B Q4_K_M", "size_gb": 5.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen3-8B-GGUF"},
            "embeddings": {"name": "Qwen3-Embedding-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "Qwen/Qwen3-Embedding-0.6B-GGUF"},
            "reranking": {"name": "Qwen3-Reranker-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "mradermacher/Qwen3-Reranker-0.6B-GGUF"},
        }
        tuning = {"ctx_size": 16384, "gpu_layers": 99, "threads": max(2, hw.cpu_count // 2), "batch_size": 512, "kv_cache_k": "q8_0", "kv_cache_v": "q8_0", "quantization": "Q4_K_M", "fallback": "partial_cpu_if_oom"}
    elif eff < 20.0:
        tier = "vram_16gb"
        models = {
            "coding": {"name": "Qwen2.5-Coder-14B-Instruct Q4_K_M", "size_gb": 9.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen2.5-Coder-14B-Instruct-GGUF"},
            "reasoning": {"name": "DeepSeek-R1-Distill-Qwen-14B Q4_K_M", "size_gb": 9.0, "quant": "Q4_K_M", "repo": "bartowski/DeepSeek-R1-Distill-Qwen-14B-GGUF"},
            "general": {"name": "Qwen3-14B Q4_K_M", "size_gb": 9.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen3-14B-GGUF"},
            "documents": {"name": "Qwen3-14B Q4_K_M", "size_gb": 9.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen3-14B-GGUF"},
            "embeddings": {"name": "Qwen3-Embedding-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "Qwen/Qwen3-Embedding-0.6B-GGUF"},
            "reranking": {"name": "Qwen3-Reranker-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "mradermacher/Qwen3-Reranker-0.6B-GGUF"},
        }
        tuning = {"ctx_size": 32768, "gpu_layers": 99, "threads": max(4, hw.cpu_count // 2), "batch_size": 1024, "kv_cache_k": "q8_0", "kv_cache_v": "q8_0", "quantization": "Q4_K_M", "fallback": "partial_cpu_if_oom"}
    else:
        tier = "vram_24gb_plus"
        models = {
            "coding": {"name": "Qwen3-Coder-30B-A3B-Instruct Q4_K_M", "size_gb": 19.0, "quant": "Q4_K_M", "repo": "unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF"},
            "reasoning": {"name": "DeepSeek-R1-Distill-Qwen-32B Q4_K_M", "size_gb": 20.0, "quant": "Q4_K_M", "repo": "bartowski/DeepSeek-R1-Distill-Qwen-32B-GGUF"},
            "general": {"name": "Qwen3-32B Q4_K_M", "size_gb": 20.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen3-32B-GGUF"},
            "documents": {"name": "Qwen3-32B Q4_K_M", "size_gb": 20.0, "quant": "Q4_K_M", "repo": "Qwen/Qwen3-32B-GGUF"},
            "embeddings": {"name": "Qwen3-Embedding-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "Qwen/Qwen3-Embedding-0.6B-GGUF"},
            "reranking": {"name": "Qwen3-Reranker-0.6B Q8_0", "size_gb": 0.6, "quant": "Q8_0", "repo": "mradermacher/Qwen3-Reranker-0.6B-GGUF"},
        }
        tuning = {"ctx_size": 32768, "gpu_layers": 99, "threads": max(4, hw.cpu_count // 2), "batch_size": 1024, "kv_cache_k": "f16", "kv_cache_v": "f16", "quantization": "Q4_K_M", "fallback": "cpu_if_oom"}

    warnings: list[str] = []
    if hw.ram_available_gb < 3.0:
        warnings.append(f"Low available RAM ({hw.ram_available_gb:.1f} GB free). Close heavy apps or use a smaller Q4_K_M model.")
    if not is_cpu and hw.vram_free_gb < 1.5:
        warnings.append(f"Low free VRAM ({hw.vram_free_gb:.1f} GB). Unload unused models or switch to partial CPU offload.")
    if is_cpu:
        warnings.append("Running CPU-only mode: choose 1.5B–3B Q4_K_M models for responsive generation.")

    return {
        "tier": tier,
        "recommended_models": models,
        "tuning": tuning,
        "warnings": warnings,
        "note": "Recommendations are heuristic estimates based on detected memory; actual speed varies by CPU, RAM bandwidth, and quantization.",
    }


def compute_model_compatibility(hw: HardwareInfo, catalog_models: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score each catalog model as FIT / TIGHT / TOO_LARGE against real detected GPU/RAM memory."""
    eff = hw.effective_gpu_memory_gb
    is_cpu = hw.backend == "cpu"
    out: list[dict[str, Any]] = []
    for m in catalog_models:
        est_gb = float(m.get("vram_gb") or m.get("size_gb") or 2.5)
        if is_cpu:
            if hw.ram_available_gb >= est_gb * 1.6:
                status = "FIT_CPU"
            elif hw.ram_total_gb >= est_gb * 1.4:
                status = "TIGHT_CPU"
            else:
                status = "TOO_LARGE"
        else:
            if eff >= est_gb + 1.5:
                status = "FIT"
            elif eff + 0.5 >= est_gb:
                status = "TIGHT"
            else:
                status = "TOO_LARGE"
        out.append({
            "id": m.get("id") or m.get("alias") or m.get("name", "unknown"),
            "name": m.get("name") or m.get("repo", ""),
            "estimated_gb": round(est_gb, 1),
            "compatibility": status,
            "recommended_ngl": hw.recommended_gpu_layers(est_gb),
        })
    return out


def get_full_hardware_report(disk_path: str = ".", hw: HardwareInfo | None = None) -> dict[str, Any]:
    info = hw or probe_hardware()
    disk_total, disk_free = _probe_disk_gb(disk_path)
    gpu_util = _probe_gpu_util()
    rec = recommend_models_for_hardware(info)
    if disk_free < 10.0:
        rec["warnings"].append(f"Low disk space ({disk_free:.1f} GB free). Larger GGUFs need 5–25 GB.")
    return {
        "hardware": {
            **info.to_dict(),
            "cpu_model": platform.processor() or info.arch,
            "cpu_percent": psutil.cpu_percent(interval=None),
            "disk_total_gb": disk_total,
            "disk_free_gb": disk_free,
            "gpu_utilization_pct": gpu_util,
        },
        **rec,
    }
