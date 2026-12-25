"""Binary discovery and optimal llama.cpp flag construction."""

from __future__ import annotations

import os
import shlex
import shutil
from pathlib import Path
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.hardware import HardwareInfo, probe_hardware


def _candidate_bin_dirs(cfg: LocalAgentConfig) -> list[Path]:
    dirs = [
        cfg.project_root / "bin",
        Path.home() / ".localagent" / "bin",
        Path.home() / ".local" / "bin",
    ]
    if os.name == "nt":
        dirs.append(Path(os.environ.get("LOCALAPPDATA", "")) / "LocalAgent" / "bin")
    return [d for d in dirs if str(d) and d.exists()]


def find_binary(name: str, cfg: LocalAgentConfig) -> str | None:
    """Locate a binary on PATH or in standard LocalAgent bin directories."""
    hit = shutil.which(name)
    if hit:
        return hit
    exts = [".exe", ".cmd", ""] if os.name == "nt" else [""]
    for d in _candidate_bin_dirs(cfg):
        for ext in exts:
            cand = d / f"{name}{ext}"
            if cand.is_file():
                return str(cand)
    return None


def detect_binaries(cfg: LocalAgentConfig) -> dict[str, str | None]:
    """Detect all optional native binaries used across Layers A, B, and C."""
    return {
        "llama-server": find_binary("llama-server", cfg),
        "llama-swap": find_binary("llama-swap", cfg),
        "sd-cli": find_binary("sd-cli", cfg) or find_binary("sd", cfg),
        "rg": find_binary("rg", cfg),
        "git": find_binary("git", cfg),
    }


def _quote_cmd_arg(arg: str) -> str:
    if os.name == "nt":
        if " " in arg or "\t" in arg:
            return f'"{arg}"'
        return arg
    return shlex.quote(arg)


def build_llama_server_cmd(
    cfg: LocalAgentConfig,
    model_path: Path,
    *,
    llama_server_bin: str | None = None,
    hw: HardwareInfo | None = None,
    fast_variant: bool = False,
    embedding: bool = False,
    rerank: bool = False,
    estimated_vram_gb: float = 6.0,
    port_expr: str = "${PORT}",
) -> str:
    """Build an optimized llama-server command line tuned for minimum latency."""
    hw = hw or probe_hardware()
    binary = llama_server_bin or find_binary("llama-server", cfg) or "llama-server"
    srv = cfg.server

    eff_ctx = srv.ctx_size
    if not (embedding or rerank) and hw.effective_gpu_memory_gb >= 12.0:
        eff_ctx = max(eff_ctx, 32768)

    args: list[str] = [
        binary,
        "-m", str(model_path),
        "--host", srv.host,
        "--port", port_expr,
        "-c", str(2048 if (embedding or rerank) else eff_ctx),
        "--threads", str(max(2, hw.cpu_count // 2)),
        "--jinja",
    ]

    # GPU offload
    ngl = hw.recommended_gpu_layers(estimated_vram_gb, default_ngl=srv.gpu_layers)
    args.extend(["-ngl", str(ngl)])

    # Flash attention & quantized KV cache
    if srv.flash_attn and hw.backend in {"cuda", "metal", "rocm", "vulkan"}:
        args.extend(["-fa", "on"])
    if not (embedding or rerank):
        if srv.cache_type_k:
            args.extend(["-ctk", srv.cache_type_k])
        if srv.cache_type_v:
            args.extend(["-ctv", srv.cache_type_v])
        if srv.cache_reuse > 0:
            args.extend(["--cache-reuse", str(srv.cache_reuse)])
        # Parallel slots = 1 maximizes single-user TTFT and KV reuse
        args.extend(["-np", "1"])

    # Disable thinking for :fast variants
    if fast_variant and not (embedding or rerank):
        args.extend(["--reasoning-budget", "0"])

    # Speculative decoding (draft model preferred, else n-gram lookup)
    if not (embedding or rerank):
        if srv.draft_model_path and Path(srv.draft_model_path).is_file():
            args.extend(["-md", srv.draft_model_path, "--draft-max", "8"])
        elif srv.speculative_ngram:
            cache_file = cfg.data_path / "ngram_lookup.bin"
            args.extend(["--lookup-cache-static", str(cache_file)])

    if embedding:
        args.extend(["--embedding", "--pooling", "last"])
    if rerank:
        args.extend(["--reranking"])

    return " ".join(_quote_cmd_arg(a) for a in args)


def list_local_ggufs(cfg: LocalAgentConfig) -> list[dict[str, Any]]:
    """Scan local models directory for downloaded GGUF files."""
    results: list[dict[str, Any]] = []
    root = cfg.models_path
    if not root.exists():
        return results
    for path in sorted(root.rglob("*.gguf")):
        try:
            st = path.stat()
            results.append(
                {
                    "name": path.name,
                    "path": str(path),
                    "size_gb": round(st.st_size / (1024**3), 2),
                    "parent": path.parent.name,
                }
            )
        except OSError:
            continue
    return results
