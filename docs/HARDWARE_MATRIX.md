# Thomas Agent — 4-Profile Hardware Compatibility Matrix

> Profiles below test Thomas Agent's real `recommend_models_for_hardware`, `compute_model_compatibility`, and `SmartModelRouter` logic across 4 simulated hardware tiers (CPU-only, 4 GB, 8 GB, 24 GB VRAM).

## CPU-only (16 GB RAM)
- **Tier:** `cpu_low` · **Router Pick:** `cpu:small` (fallbacks: `['coder', 'coder:fast', 'architect']`)
- **Coding Model:** `Qwen2.5-Coder-1.5B-Instruct Q4_K_M` (`1.1 GB`)
- **Recommended Tuning:** `ctx=8192`, `ngl=0`, `threads=7`, `batch=256`, `kv=q8_0`
- **Catalog FIT Models:** `coder`, `coder`, `coder`, `embed`, `rerank`

## 4 GB VRAM GPU (RTX 3050 Laptop)
- **Tier:** `vram_4gb` · **Router Pick:** `coder` (fallbacks: `['coder:fast', 'cpu:small', 'architect']`)
- **Coding Model:** `Qwen2.5-Coder-3B-Instruct Q4_K_M` (`2.0 GB`)
- **Recommended Tuning:** `ctx=16384`, `ngl=99`, `threads=6`, `batch=512`, `kv=q8_0`
- **Catalog FIT Models:** `coder`, `embed`, `rerank`

## 8 GB VRAM GPU (RTX 4060)
- **Tier:** `vram_8gb` · **Router Pick:** `coder` (fallbacks: `['coder:fast', 'architect', 'cpu:small']`)
- **Coding Model:** `Qwen2.5-Coder-7B-Instruct Q4_K_M` (`4.7 GB`)
- **Recommended Tuning:** `ctx=16384`, `ngl=99`, `threads=8`, `batch=512`, `kv=q8_0`
- **Catalog FIT Models:** `coder`, `coder`, `coder`, `embed`, `rerank`

## 24 GB VRAM GPU (RTX 4090)
- **Tier:** `vram_24gb_plus` · **Router Pick:** `coder` (fallbacks: `['coder:fast', 'architect', 'cpu:small']`)
- **Coding Model:** `Qwen3-Coder-30B-A3B-Instruct Q4_K_M` (`19.0 GB`)
- **Recommended Tuning:** `ctx=32768`, `ngl=99`, `threads=12`, `batch=1024`, `kv=f16`
- **Catalog FIT Models:** `coder`, `coder`, `coder`, `coder`, `coder`, `architect`, `architect`, `embed`, `rerank`
