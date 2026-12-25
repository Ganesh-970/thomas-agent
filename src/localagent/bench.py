"""Performance benchmark suite (`/bench`) measuring real latencies against plan budgets."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.hardware import probe_hardware
from localagent.runtime.cache import SessionCache
from localagent.runtime.llm_client import LocalLLMClient
from localagent.runtime.modes import AgentMode
from localagent.runtime.permissions import PermissionManager
from localagent.server.swap_client import SwapClient
from localagent.tools.registry import ToolContext, build_default_registry


async def run_benchmarks(cfg: LocalAgentConfig, cwd: Path | None = None) -> dict[str, Any]:
    """Measure real tool dispatch, file read/write, shell spawn, git op, TTFT/tok/s, and hot-swap."""
    hw = probe_hardware()
    results: list[dict[str, Any]] = []
    recs: list[str] = []

    def _add(metric: str, value: float | None, unit: str, budget: str, passed: bool | None, note: str = "") -> None:
        results.append(
            {
                "metric": metric,
                "value": round(value, 2) if isinstance(value, (int, float)) else None,
                "unit": unit,
                "budget": budget,
                "passed": passed,
                "note": note,
            }
        )

    # 1. Local filesystem / tool dispatch / cache / shell / git benchmarks
    reg = build_default_registry(include_media=False)
    with tempfile.TemporaryDirectory(prefix="localagent_bench_") as tmp:
        tmp_path = Path(tmp)
        sample_file = tmp_path / "sample.py"
        sample_file.write_text("\n".join(f"x_{i} = {i}" for i in range(200)), encoding="utf-8")
        cache = SessionCache()
        perms = PermissionManager(cfg, auto_approve=True)
        ctx = ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=cache, permissions=perms)

        # Tool dispatch + cold read
        t0 = time.perf_counter()
        await reg.execute_one(ctx, "read_file", {"path": "sample.py"})
        cold_read_ms = (time.perf_counter() - t0) * 1000.0
        _add("File Read (cold)", cold_read_ms, "ms", "<= 25 ms", cold_read_ms <= 25.0)

        # Cached read
        t0 = time.perf_counter()
        await reg.execute_one(ctx, "read_file", {"path": "sample.py"})
        cached_read_ms = (time.perf_counter() - t0) * 1000.0
        _add("File Read (cached)", cached_read_ms, "ms", "<= 5 ms", cached_read_ms <= 5.0)

        # Dispatch overhead
        t0 = time.perf_counter()
        await reg.execute_one(ctx, "get_cwd", {})
        dispatch_ms = (time.perf_counter() - t0) * 1000.0
        _add("Tool Call Dispatch", dispatch_ms, "ms", "<= 200 ms", dispatch_ms <= 200.0)

        # File write
        t0 = time.perf_counter()
        await reg.execute_one(ctx, "write_file", {"path": "out.txt", "content": "hello localagent\n" * 50})
        write_ms = (time.perf_counter() - t0) * 1000.0
        _add("File Write (auto-approve)", write_ms, "ms", "<= 50 ms", write_ms <= 50.0)

        # Shell spawn
        t0 = time.perf_counter()
        sh_res = await reg.execute_one(ctx, "run_shell", {"command": "echo bench_ok"})
        shell_ms = (time.perf_counter() - t0) * 1000.0
        _add("Shell Run (echo)", shell_ms, "ms", "<= 100 ms", shell_ms <= 100.0, f"exit={sh_res.get('result', {}).get('exit_code')}")

        # Git op (in target cwd if git repo)
        git_cwd = cwd or cfg.project_root
        if (git_cwd / ".git").exists():
            git_ctx = ToolContext(cfg=cfg, cwd=git_cwd, mode=AgentMode.NORMAL, cache=cache, permissions=perms)
            t0 = time.perf_counter()
            await reg.execute_one(git_ctx, "git_status", {})
            git_ms = (time.perf_counter() - t0) * 1000.0
            _add("Git Status", git_ms, "ms", "<= 100 ms", git_ms <= 100.0)
        else:
            _add("Git Status", None, "ms", "<= 100 ms", None, "cwd is not a git repo")

    # 2. Live LLM server benchmarks (only if llama-swap is reachable)
    swap = SwapClient(cfg)
    llm = LocalLLMClient(cfg)
    try:
        online = await swap.health()
        if online:
            model = cfg.models.default_fast
            ok_pre, pre_ms, err = await swap.preload(model)
            _add(
                f"Model Warm/Swap ({model})",
                pre_ms if ok_pre else None,
                "ms",
                "<= 3000 ms",
                pre_ms <= 3000.0 if ok_pre else False,
                err or "warmed",
            )
            if ok_pre:
                turn = await llm.complete_streaming(
                    model=model,
                    messages=[{"role": "user", "content": "Say hello in one short sentence."}],
                    max_tokens=48,
                )
                _add("LLM TTFT (coder:fast)", turn.ttft_ms, "ms", "<= 1000 ms", turn.ttft_ms <= 1000.0)
                _add("LLM Full Short Q&A", turn.total_ms, "ms", "<= 5000 ms", turn.total_ms <= 5000.0)
                _add("LLM Throughput", turn.tokens_per_sec, "tok/s", ">= 30 tok/s", turn.tokens_per_sec >= 30.0)
                if turn.ttft_ms > 1000.0:
                    recs.append(
                        f"TTFT {turn.ttft_ms:.0f} ms > 1000 ms. Try a smaller Q4_K_M abliterated model, "
                        "verify -fa on and -ngl 99, or keep coder:fast preloaded."
                    )
                if pre_ms > 3000.0:
                    recs.append(
                        f"Model swap {pre_ms:.0f} ms > 3000 ms. Store GGUFs on NVMe SSD and pick a smaller quant."
                    )
            else:
                recs.append(f"Preload failed for '{model}': {err}")
        else:
            _add("LLM Server", None, "ms", "127.0.0.1:8090", None, "offline (start llama-swap to benchmark TTFT/tok/s)")
            recs.append(
                f"Model server offline. GPU detected: {hw.gpu_name} ({hw.vram_total_gb:.1f} GB VRAM, backend={hw.backend}). "
                f"Recommended tier: {hw.recommended_tier()}."
            )
            if hw.effective_gpu_memory_gb < 6.0 and hw.backend != "cpu":
                recs.append(
                    "Detected <= 6 GB VRAM. Prefer compact 3B-4B Q4_K_M abliterated coder or partial CPU offload, "
                    "and FLUX.2 Klein 4B with VAE tiling & attention slicing enabled."
                )
    finally:
        await llm.aclose()
        await swap.aclose()

    return {"hardware": hw.to_dict(), "results": results, "recommendations": recs}


def format_bench_table(report: dict[str, Any]) -> str:
    """Format benchmark report as crisp plain text for TUI or CLI."""
    hw = report["hardware"]
    lines = [
        f"Hardware: {hw['gpu_name']} | backend={hw['backend']} | VRAM={hw['vram_total_gb']:.1f}GB (free {hw['vram_free_gb']:.1f}GB) | RAM={hw['ram_total_gb']:.1f}GB",
        "",
        f"{'Metric':<28} {'Value':>12} {'Budget':>14} {'Status':>8}  Note",
        "-" * 88,
    ]
    for r in report["results"]:
        val = f"{r['value']:.2f} {r['unit']}" if r["value"] is not None else "n/a"
        status = "PASS" if r["passed"] is True else ("MISS" if r["passed"] is False else "SKIP")
        lines.append(f"{r['metric']:<28} {val:>12} {r['budget']:>14} {status:>8}  {r.get('note','')}")
    if report["recommendations"]:
        lines.append("")
        lines.append("Recommendations:")
        for rec in report["recommendations"]:
            lines.append(f"  - {rec}")
    return "\n".join(lines)


async def run_cli_bench(cfg: LocalAgentConfig, cwd: Path | None = None) -> int:
    report = await run_benchmarks(cfg, cwd=cwd)
    print(format_bench_table(report))
    return 0
