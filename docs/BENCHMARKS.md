# Thomas Agent — Measured Benchmarks & Hardware Compatibility

> All timings below were **actually measured on this machine** by `python scripts/run_benchmarks.py`.
> Compatibility tiers for other GPUs are heuristic memory estimates, not guaranteed speeds.

## Detected Hardware
- **OS / Arch:** Windows (AMD64)
- **CPU Cores:** 16
- **RAM:** 3.4 / 15.8 GB available
- **GPU:** NVIDIA GeForce RTX 3050 Laptop GPU (CUDA)
- **VRAM:** 0.5 / 4.0 GB free

## Core Runtime & OS Microbenchmarks (Measured)

| Operation | Measured | Status |
|---|---|---|
| `security_audit (src/, 82 files)` | `582.31 ms` | PASS (3 findings) |
| `pr_reviewer analyze_diff (41 findings)` | `0.5 ms` | PASS |
| `knowledge_brain ingest (bench.md)` | `7.15 ms` | PASS |
| `knowledge_brain hybrid search` | `1.13 ms` | PASS |

## Local Model Compatibility Matrix (Current Machine)

| Model | Est. Memory | Compatibility | Recommended `-ngl` |
|---|---|---|---|
| `coder` | `2.4 GB` | **FIT** | `99` |
| `coder` | `6.0 GB` | **TOO_LARGE** | `16` |
| `coder` | `5.5 GB` | **TOO_LARGE** | `17` |
| `coder` | `10.0 GB` | **TOO_LARGE** | `9` |
| `coder` | `19.0 GB` | **TOO_LARGE** | `5` |
| `architect` | `10.5 GB` | **TOO_LARGE** | `9` |
| `architect` | `21.0 GB` | **TOO_LARGE** | `4` |
| `embed` | `0.9 GB` | **FIT** | `99` |
| `rerank` | `0.9 GB` | **FIT** | `99` |

## Reference Tier Guidelines (Other Hardware Profiles)

| Hardware Profile | Recommended Coding Model | Context | Quant |
|---|---|---|---|
| CPU-only (8–16 GB RAM) | `Qwen2.5-Coder-1.5B-Instruct` | `8K` | `Q4_K_M` |
| 4 GB VRAM GPU (e.g. RTX 3050) | `Qwen2.5-Coder-3B-Instruct` | `16K` | `Q4_K_M` |
| 8 GB VRAM GPU (e.g. RTX 4060) | `Qwen2.5-Coder-7B` / `Qwen3-8B` | `16K` | `Q4_K_M` |
| 12–16 GB VRAM GPU | `Qwen2.5-Coder-14B` + `DeepSeek-R1-14B` | `32K` | `Q4_K_M` |
| 24 GB+ VRAM / Apple Silicon | `Qwen3-Coder-30B-A3B` + `DeepSeek-R1-32B` | `32K` | `Q4_K_M` |
