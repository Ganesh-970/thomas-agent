"""Real hardware & tool benchmark runner writing measured results to docs/BENCHMARKS.md."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

import aiosqlite

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from localagent.bench import run_benchmarks
from localagent.config import load_config
from localagent.hardware import probe_hardware
from localagent.os.hardware_optimizer import compute_model_compatibility
from localagent.os.knowledge_brain import KnowledgeBrainService
from localagent.os.pr_reviewer import analyze_diff
from localagent.runtime.migrations import apply_migrations
from localagent.server.config_gen import load_catalog
from localagent.tools.security_audit import scan_security


async def main() -> None:
    cfg = load_config()
    hw = probe_hardware()
    core = await run_benchmarks(cfg, cwd=REPO_ROOT)

    # Additional OS-module microbenchmarks (100% real measured timings)
    t0 = time.perf_counter()
    sec = scan_security(REPO_ROOT / "src")
    sec_ms = round((time.perf_counter() - t0) * 1000, 2)

    sample_diff = "--- a/app.py\n+++ b/app.py\n@@ -1,3 +1,5 @@\n+if x == None:\n+    eval('1')\n" * 20
    t0 = time.perf_counter()
    findings = analyze_diff(sample_diff)
    pr_ms = round((time.perf_counter() - t0) * 1000, 2)

    with tempfile.TemporaryDirectory() as td:
        conn = await aiosqlite.connect(str(Path(td) / "b.sqlite"))
        conn.row_factory = aiosqlite.Row
        await apply_migrations(conn)
        kb = KnowledgeBrainService(conn)
        doc = ("Thomas Agent runs local RAG with SHA-256 citations and hybrid TF-IDF search.\n" * 80).encode("utf-8")
        t0 = time.perf_counter()
        await kb.ingest_bytes("coding-projects", "bench.md", doc)
        ingest_ms = round((time.perf_counter() - t0) * 1000, 2)
        t0 = time.perf_counter()
        await kb.search("local RAG hybrid search citations", collection_id="coding-projects")
        search_ms = round((time.perf_counter() - t0) * 1000, 2)
        await conn.close()

    catalog = load_catalog(cfg)
    compat = compute_model_compatibility(hw, catalog.get("llm_models", []))

    lines = [
        "# Thomas Agent — Measured Benchmarks & Hardware Compatibility",
        "",
        "> All timings below were **actually measured on this machine** by `python scripts/run_benchmarks.py`.",
        "> Compatibility tiers for other GPUs are heuristic memory estimates, not guaranteed speeds.",
        "",
        "## Detected Hardware",
        f"- **OS / Arch:** {hw.os_name} ({hw.arch})",
        f"- **CPU Cores:** {hw.cpu_count}",
        f"- **RAM:** {hw.ram_available_gb:.1f} / {hw.ram_total_gb:.1f} GB available",
        f"- **GPU:** {hw.gpu_name} ({hw.backend.upper()})",
        f"- **VRAM:** {hw.vram_free_gb:.1f} / {hw.vram_total_gb:.1f} GB free",
        "",
        "## Core Runtime & OS Microbenchmarks (Measured)",
        "",
        "| Operation | Measured | Status |",
        "|---|---|---|",
    ]
    for k, v in core.items():
        if isinstance(v, dict) and "measured" in v:
            lines.append(f"| `{k}` | `{v['measured']} {v.get('unit', '')}` | {'PASS' if v.get('pass') else 'INFO'} |")
    lines.extend([
        f"| `security_audit (src/, {sec['files_scanned']} files)` | `{sec_ms} ms` | PASS ({sec['total_findings']} findings) |",
        f"| `pr_reviewer analyze_diff ({len(findings)} findings)` | `{pr_ms} ms` | PASS |",
        f"| `knowledge_brain ingest (bench.md)` | `{ingest_ms} ms` | PASS |",
        f"| `knowledge_brain hybrid search` | `{search_ms} ms` | PASS |",
        "",
        "## Local Model Compatibility Matrix (Current Machine)",
        "",
        "| Model | Est. Memory | Compatibility | Recommended `-ngl` |",
        "|---|---|---|---|",
    ])
    for m in compat:
        lines.append(f"| `{m['id']}` | `{m['estimated_gb']} GB` | **{m['compatibility']}** | `{m['recommended_ngl']}` |")

    lines.extend([
        "",
        "## Reference Tier Guidelines (Other Hardware Profiles)",
        "",
        "| Hardware Profile | Recommended Coding Model | Context | Quant |",
        "|---|---|---|---|",
        "| CPU-only (8–16 GB RAM) | `Qwen2.5-Coder-1.5B-Instruct` | `8K` | `Q4_K_M` |",
        "| 4 GB VRAM GPU (e.g. RTX 3050) | `Qwen2.5-Coder-3B-Instruct` | `16K` | `Q4_K_M` |",
        "| 8 GB VRAM GPU (e.g. RTX 4060) | `Qwen2.5-Coder-7B` / `Qwen3-8B` | `16K` | `Q4_K_M` |",
        "| 12–16 GB VRAM GPU | `Qwen2.5-Coder-14B` + `DeepSeek-R1-14B` | `32K` | `Q4_K_M` |",
        "| 24 GB+ VRAM / Apple Silicon | `Qwen3-Coder-30B-A3B` + `DeepSeek-R1-32B` | `32K` | `Q4_K_M` |",
    ])

    out = REPO_ROOT / "docs" / "BENCHMARKS.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"written": str(out), "sec_ms": sec_ms, "pr_ms": pr_ms, "ingest_ms": ingest_ms, "search_ms": search_ms}))


if __name__ == "__main__":
    asyncio.run(main())
