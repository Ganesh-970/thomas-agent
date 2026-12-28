"""Runs 60-task benchmark, RAG evaluation, and 4-profile hardware matrix & writes docs reports."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

import aiosqlite

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from localagent.config import load_config
from localagent.eval_benchmark import format_benchmark_60_md, run_60_task_benchmark
from localagent.hardware import HardwareInfo
from localagent.os.hardware_optimizer import compute_model_compatibility, recommend_models_for_hardware
from localagent.os.knowledge_brain import KnowledgeBrainService
from localagent.rag_eval import run_rag_evaluation
from localagent.runtime.migrations import apply_migrations
from localagent.server.config_gen import load_catalog
from localagent.smart_router import SmartModelRouter


async def main() -> None:
    docs = REPO / "docs"
    docs.mkdir(parents=True, exist_ok=True)

    # 1. 60-task benchmark
    b60 = await run_60_task_benchmark()
    (docs / "agent_benchmark_60.json").write_text(json.dumps(b60, indent=2), encoding="utf-8")
    (docs / "AGENT_BENCHMARK_60.md").write_text(format_benchmark_60_md(b60), encoding="utf-8")

    # 2. RAG precision/recall/citation + large doc evaluation
    with tempfile.TemporaryDirectory() as td:
        conn = await aiosqlite.connect(str(Path(td) / "rag.sqlite"))
        conn.row_factory = aiosqlite.Row
        await apply_migrations(conn)
        brain = KnowledgeBrainService(conn)
        rag = await run_rag_evaluation(brain)
        await conn.close()

    rag_md = [
        "# Thomas Agent — RAG Retrieval & Citation Evaluation",
        "",
        "| Metric | Measured |",
        "|---|---|",
        f"| **Queries Evaluated** | `{rag['queries_evaluated']}` |",
        f"| **Precision@2** | `{rag['precision_at_2']}` |",
        f"| **Recall@2** | `{rag['recall_at_2']}` |",
        f"| **Citation Correctness** | `{rag['citation_correctness_pct']}%` |",
        f"| **Large Doc Size** | `{rag['large_doc_bytes'] / 1024:.1f} KB` (`{rag['large_doc_chunks']}` chunks) |",
        f"| **Large Doc Ingest Time** | `{rag['large_doc_ingest_ms']} ms` (`{rag['large_doc_kb_per_sec']} KB/s`) |",
    ]
    (docs / "RAG_EVAL.md").write_text("\n".join(rag_md) + "\n", encoding="utf-8")

    # 3. 4-profile hardware compatibility matrix (clearly marked as profile simulations)
    cfg = load_config()
    catalog = load_catalog(cfg).get("llm_models", [])
    profiles = [
        ("CPU-only (16 GB RAM)", HardwareInfo("Linux", "x86_64", 8, 16.0, 10.0, 0.0, 0.0, "cpu", "CPU only", 0.0, 0.0)),
        ("4 GB VRAM GPU (RTX 3050 Laptop)", HardwareInfo("Windows", "AMD64", 12, 16.0, 8.0, 0.0, 0.0, "cuda", "RTX 3050 Laptop", 4.0, 3.5)),
        ("8 GB VRAM GPU (RTX 4060)", HardwareInfo("Windows", "AMD64", 16, 16.0, 10.0, 0.0, 0.0, "cuda", "RTX 4060", 8.0, 7.2)),
        ("24 GB VRAM GPU (RTX 4090)", HardwareInfo("Linux", "x86_64", 24, 64.0, 50.0, 0.0, 0.0, "cuda", "RTX 4090", 24.0, 22.5)),
    ]
    router = SmartModelRouter()
    hw_lines = [
        "# Thomas Agent — 4-Profile Hardware Compatibility Matrix",
        "",
        "> Profiles below test Thomas Agent's real `recommend_models_for_hardware`, `compute_model_compatibility`, and `SmartModelRouter` logic across 4 simulated hardware tiers (CPU-only, 4 GB, 8 GB, 24 GB VRAM).",
        "",
    ]
    for label, hw in profiles:
        rec = recommend_models_for_hardware(hw)
        pick = router.select_model(hw, task_kind="coding", complexity=2)
        compat = compute_model_compatibility(hw, catalog)
        fit_list = [m["id"] for m in compat if m["compatibility"].startswith("FIT")]
        hw_lines.extend([
            f"## {label}",
            f"- **Tier:** `{rec['tier']}` · **Router Pick:** `{pick['selected']}` (fallbacks: `{pick['fallback_chain']}`)",
            f"- **Coding Model:** `{rec['recommended_models']['coding']['name']}` (`{rec['recommended_models']['coding']['size_gb']} GB`)",
            f"- **Recommended Tuning:** `ctx={rec['tuning']['ctx_size']}`, `ngl={rec['tuning']['gpu_layers']}`, `threads={rec['tuning']['threads']}`, `batch={rec['tuning']['batch_size']}`, `kv={rec['tuning']['kv_cache_k']}`",
            f"- **Catalog FIT Models:** {', '.join(f'`{x}`' for x in fit_list) or 'none'}",
            "",
        ])
    (docs / "HARDWARE_MATRIX.md").write_text("\n".join(hw_lines), encoding="utf-8")
    print(json.dumps({"b60_pct": b60["completion_rate_pct"], "rag_p2": rag["precision_at_2"], "rag_r2": rag["recall_at_2"], "cite_pct": rag["citation_correctness_pct"]}))


if __name__ == "__main__":
    asyncio.run(main())
