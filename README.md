<p align="center">
  <img src="assets/localagent-banner.jpg" alt="Thomas Agent — Local AI Coding & Photo Editing Assistant" width="100%" />
</p>

<p align="center">
  <img src="assets/demo_execution.gif" alt="Thomas Agent Real Autonomous Execution Trace Replay" width="100%" />
  <br />
  <sub><em>Verified real execution trace (zero mocks) — recorded by <code>python scripts/run_autonomous_demo.py</code> · <a href="docs/AUTONOMOUS_DEMO.md">Full Report</a> · <a href="docs/BENCHMARKS.md">Measured Benchmarks</a></em></sub>
</p>

<p align="center">
  <img src="assets/demo.gif" alt="Thomas Agent v0.2.0 Animated Feature Preview (20s)" width="100%" />
  <br />
  <sub><em>20-second animated feature preview — Chat honesty guards · Autonomous Project Builder · PR Reviewer · Local RAG Knowledge Brain · 19 Plugins &amp; 7 Skills</em></sub>
</p>

# Thomas Agent

[![CI](https://github.com/Ganesh-970/thomas-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/Ganesh-970/thomas-agent/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)](https://www.python.org/)
[![Release](https://img.shields.io/badge/Release-v0.2.0-orange.svg)](https://github.com/Ganesh-970/thomas-agent/releases)
[![Local-First](https://img.shields.io/badge/Inference-100%25%20Local-ff5555.svg)](#)

**A fully local, subscription-free, open-weight AI coding, document, and photo-editing OS — running 100% on your own GPU/CPU with zero cloud APIs, zero API keys, and zero telemetry.**

Works seamlessly with **`llama-swap` (`llama.cpp`)**, **Ollama**, and **LM Studio** (loopback-only — switch with one click in **Settings**).

### Quick Start (1 Command)

```powershell
# Windows
git clone https://github.com/Ganesh-970/thomas-agent.git; cd thomas-agent
.\install.ps1 -Launch
```

```bash
# macOS / Linux
git clone https://github.com/Ganesh-970/thomas-agent.git && cd thomas-agent
chmod +x install.sh && ./install.sh --launch
```

*(Add `-WithModel` / `--with-model` to also download `Qwen2.5-Coder-3B-Instruct Q4_K_M`, or point directly to your existing **Ollama** `:11434` / **LM Studio** `:1234` in **Settings**.)*

**7 Built-in Starter Skills:** `deep-research`, `skill-creator`, `pr-reviewer`, `csv-analyst`, `pdf-summarizer`, `fastapi-builder`, `security-reviewer`.

*(See [Launch Checklist](docs/LAUNCH_CHECKLIST.md) for the demo GIF storyboard, GitHub topics, and launch post template.)*

Built as a Claude Code–style terminal TUI **and** local Web/Desktop UI with an animated coral-red mascot, live `/` command autocomplete, real filesystem/shell/git tool power, hot-swappable local LLMs, and local GPU photo editing.

> **Open-Weight Model Notice:** LocalAgent supports any standard GGUF open-weight model compatible with `llama.cpp` (recommended defaults: `Qwen2.5-Coder-Instruct`, `Qwen3`, and `DeepSeek-R1-Distill-Qwen`). Local model output quality can vary compared to frontier cloud models — LocalAgent includes runtime honesty guards so small models cannot claim they edited or saved a file unless a real tool actually succeeded on disk.

---

## Master OS Modules (`v0.2.0` — Local-First AI Operating System)

All modules run inside the single unified FastAPI + React/Vite app (`localagent web` → `http://127.0.0.1:8091`) and share the single SQLite database (`data/sessions.sqlite`) via idempotent migrations:

- **Autonomous Project Builder** (`Builder` tab) — Natural-language app planning, real FastAPI + SQLite + React/Vite scaffolding, syntax checks, security audit, pause/resume/cancel, and `BUILD_REPORT.md`.
- **AI GitHub PR Reviewer** (`PR Review` tab) — Detects GitHub remotes, lists PRs, analyzes diffs across security/logic/perf/duplication/test gaps with Severity & Confidence, patch preview/apply/revert (never auto-pushes).
- **Personal Knowledge Brain** (`Knowledge` tab) — Multi-collection local RAG (PDF, DOCX, PPTX, XLSX, CSV, MD, TXT, code), SHA-256 change/dup detection, hybrid TF-IDF + keyword search with citations & explicit "not found" honesty.
- **Smart Hardware & Model Optimizer** (`Settings` tab) — Live CPU/RAM/disk/GPU/VRAM/utilization detection with model & `llama.cpp` tuning recommendations, low-memory warnings, and CPU fallback.
- **Multi-Agent Control Center** (`Agents` tab) — Coordinated 6-agent DAG (`Architect`, `Developer`, `Tester`, `Security`, `Reviewer`, `Research`) with dependencies, file locks, structured messaging, and cancellation.
- **Computer Use & Desktop Automation** (`Desktop` tab) — Strictly consent- and approval-gated screenshot capture, URL opening, app launching, pause/resume/stop, and SQLite audit history.
- **Plugins, Skills Marketplace & MCPs** (`Marketplace` tab) — 19 plugins with real OAuth 2.0 + PKCE & `gh` web login (Google Drive, Calendar, Gmail, Canva, Figma, GitHub, Notion, Slack, Linear, Supabase, etc.), validated skills with SHA-256 & rollback, and STDIO / Streamable HTTP MCP servers.
- **Integrated Terminal** (`Terminal` tab) — Local shell execution with destructive-command blocking.

### Feature Status Matrix (Honest & Verified)

| Feature | What Is Built & Tested Today | Optional / Next Step |
|---|---|---|
| **Project Builder** | Persistent SQLite planner, real FastAPI + SQLite + React/Vite scaffolding, `py_compile`, live `pytest` execution, `scan_security`, `BUILD_REPORT.md`, pause/resume/cancel | LLM-driven arbitrary stack generation |
| **GitHub PR Reviewer** | Remote detection, `gh pr list`, live `gh pr diff <num>`, unified diff parser, security/bug/perf/duplication/test-gap rules, Severity & Confidence, syntax-verified patch apply & revert | Multi-hunk AST auto-patchers |
| **Knowledge Brain** | Multi-collection local RAG (PDF/DOCX/PPTX/XLSX/CSV/MD/TXT/code), SHA-256 change/dup detection, hybrid TF-IDF + keyword search, `/brain/ask` grounded citations & "not found" honesty | Optional neural vector rerank when `embed`/`rerank` loaded |
| **Hardware Optimizer** | CPU/RAM/disk/GPU/VRAM/utilization probe, tier-based tuning recommendations, `FIT`/`TIGHT`/`TOO_LARGE` catalog compatibility matrix, low-memory warnings, CPU fallback | Automated live-prompt benchmark sweep |
| **Multi-Agent** | 6-agent dependency DAG (`Architect`, `Developer`, `Tester`, `Security`, `Reviewer`, `Research`), shared SQLite state, file ownership locks, structured messages, cancel & `live=true` `AgentRuntime` hook | Visual graph canvas editor |
| **Computer Use** | Explicit screen-capture consent, approval gate for risky actions, `PIL.ImageGrab` capture + `visual_debug` frame analysis, `launch_app`, `open_url`, audit log | Optional `pyautogui` raw mouse/keyboard extra |
| **Skills Marketplace** | 7 built-in skills, `discover` catalog, malicious-pattern rejection, SHA-256 hashing, versions, disable/enable, rollback snapshots, GitHub/local/ZIP import | Hosted public community index server |

Documentation: [Master Upgrade Roadmap](docs/MASTER_UPGRADE_ROADMAP.md) · [Master Architecture](docs/MASTER_ARCHITECTURE.md) · [100-Task Benchmark](docs/BENCHMARK_100.md) · [RAG Scale Eval](docs/RAG_SCALE_EVAL.md) · [Platform Validation](docs/PLATFORM_VALIDATION.md) · [Local-First Privacy](PRIVACY.md) · [Security Policy](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md)

---

## Measured Speed (RTX 3050 Laptop GPU · 4 GB VRAM · Windows)

| Path | Measured | Budget | Status |
|---|---|---|---|
| Short Q&A TTFT (`coder:fast`) | **349 ms** | ≤ 1000 ms | PASS |
| Throughput (`Qwen2.5-Coder-3B Q4_K_M`) | **69.4 tok/s** | ≥ 30 tok/s | PASS |
| File Read (cold / cached) | **20.17 ms / 1.88 ms** | ≤ 25 ms / ≤ 5 ms | PASS |
| Tool Call Dispatch | **0.01 ms** | ≤ 200 ms | PASS |
| File Write (atomic) | **5.29 ms** | ≤ 50 ms | PASS |
| Shell Run (`echo`) | **55.96 ms** | ≤ 100 ms | PASS |
| Offline Photo Edit (`instruct-pix2pix` 512×512, 8 steps) | **14.6 s** (1.93 it/s warm) | Local GPU | PASS |

---

## Features

- **Full Local Filesystem, Shell & Git Tooling**: Read/write/edit with unified diff previews, atomic multi-file `apply_patch`, `ripgrep`-powered `search_code`, `find_files`, `tree`, `read_multiple`, streaming `run_shell`, auto-detected `run_tests` / `run_build`, `project_scan`, and full `git` inspection/commit/branch tools.
- **Security & Responsible Use**:
  - **Loopback-only inference**: `LocalLLMClient` strictly refuses non-local hosts (`127.0.0.1` / `localhost` / `::1`) — zero cloud fallback.
  - **Approval previews & destructive-command guard**: Every file overwrite, delete, move, shell command, and git mutation previews a diff/command before running (toggle with `/approve`). Destructive commands (`rm -rf`, `dd`, `mkfs`, `git reset --hard`, `chmod -R`, `Remove-Item -Recurse -Force`) always require typed `CONFIRM`.
  - **Workspace & symlink checks**: Paths resolve to real canonical paths before writes, flagging symlinks and outside-root targets.
  - **Opt-in network access**: `fetch_url` is **OFF by default** (`/web on` to enable per session) and model downloads only run when explicitly invoked.
  - Users are responsible for selecting models appropriate for their use case and complying with applicable laws and model licenses.
- **Interactive TUI + Web/Desktop UI**:
  - Original animated coral-red jumping mascot (breathes/blinks idle, perks up while typing, jumps while thinking, sparkles on tool calls, waves on click or `/pet`).
  - Live **`/` slash-command popup** (`↑`/`↓` select, `Tab` fill, `Enter` run, `Esc` close).
  - Animated task loader (spinner, sliding progress bar, `COMPLEX` badge, elapsed timer, tool count, `Esc` cancel).
  - Inline JSON tool-call recovery (`{"name": ..., "arguments": ...}`, `<tool_call>`, fenced JSON) so even 3B local models execute real tools instead of dumping raw JSON.
  - Strict runtime honesty guard verifying real disk writes before claiming a file or image was saved.
- **Long Context, Nuanced Reasoning, Creative Writing & Technical Docs**:
  - Adaptive context window (`16K` on 4 GB VRAM with `q8_0` KV cache, auto-scales to **`32K`** on `>= 12 GB` VRAM) + **automatic rolling context compaction** so long chats never overflow.
  - Specialist prompt + sampling profiles: `default`, **`deep`** (nuanced long-form analysis), **`creative`** (stories, poems, essays — `temp=0.8`, `top_p=0.93`, `repeat_penalty=1.08`), and **`docs`** (structured technical documentation with `/docs [path]`).
  - Auto-detected per prompt, or switch manually with **`/style <auto|default|deep|creative|docs>`** and inject large documents with **`/load "<path>"`**.
  - *(Honest note: profiles and longer context windows significantly improve structure and output length on a 3B model, while deeper frontier-level nuance scales with larger open-weight models like `Qwen3-8B` / `14B` / `32B` in `config/models.catalog.json`.)*
- **Full Document, Office & Animated Presentation Suite (100% Offline)**:
  - Native reading of **`.pdf`** (`pypdf`), **`.docx`** (`python-docx`), **`.pptx`**, and **`.xlsx`** (`openpyxl`) via `read_file`, `/pdf`, and `/xlsx`.
  - **`create_pdf`**, **`create_docx`**, **`create_xlsx`** / **`edit_xlsx`** (styled headers, auto column widths, formulas, bar/line charts, cell edits & row appends with approval previews).
  - **`create_pptx`** — styled 16:9 widescreen PowerPoint decks (`dark`, `light`, `ocean` themes, bullet cards, speaker notes, optional images) with **real native OOXML slide transitions (`fade`, `push`, `wipe`, `cover`, `split`) and per-shape entrance animations** (`<p:timing>`).
- **Reusable Skills (GitHub Adapter) & Claude Code–Parity Extras**:
  - Load local `skills/<name>/SKILL.md` skills (`/skills`, `/skill use <name>`) or explicitly adapt a skill from GitHub (`/skill install <github_url_or_owner/repo>`).
  - Built-in **task checklist** (`todo_write` / `todo_read` / `/tasks`), **persistent local memory** (`remember` / `recall` / `/memory`), and optional toggleable **URL reader** (`/web on|off`, **OFF by default** for strict offline privacy).
- **MCP, Hooks, Subagents, LSP & Opt-In Browser Automation**:
  - **MCP (`stdio` JSON-RPC 2.0)**: Configure `[mcp_servers.<name>]` in `config/localagent.toml` and connect with `/mcp connect <name>` to mount external tools into `ToolRegistry` (with approval previews).
  - **Hooks**: Run local shell commands on `pre_prompt`, `pre_tool` (non-zero blocks tool), `post_tool`, `post_turn`, and `on_error` via `[[hooks]]` or `/hooks add <event> <cmd>`.
  - **Subagents**: Delegate focused tasks to isolated child runtimes via `run_subagent` or `/subagent <research|docs|coder> <task>` (recursion-capped).
  - **LSP / Code Intelligence**: Local stdio JSON-RPC client for `pyright-langserver`, `typescript-language-server`, `rust-analyzer`, `gopls`, `clangd` (`lsp_goto_definition`, `lsp_find_references`, `lsp_hover`, `lsp_diagnostics` with offline **Python AST fallback**).
  - **Local Browser Automation**: Playwright toolset (`browser_open`, `browser_click`, `browser_type`, `browser_read`, `browser_screenshot`) gated behind **`/browser on|off`** (**OFF by default**; optional extra: `uv pip install -e ".[browser]" && playwright install chromium`).
- **VS Code, Platform & Security Extensions**:
  - **VS Code Companion** (`vscode-localagent/`): Command palette actions to open TUI/Web UI, send selected code to LocalAgent, and run `/bench` (plus `/vscode open`).
  - **Database Assistant**: `db_schema`, `db_query` (approval required for writes), and `db_explain` for local SQLite databases.
  - **Codebase Indexing**: `codebase_index` & `/index [query]` building AST symbol indexes and import dependency graphs.
  - **Docker Sandboxing**: `sandbox_status` & `sandbox_run` (`/sandbox <cmd>`) running untrusted commands in isolated `--network=none` containers.
  - **Automated Security Auditing**: `security_audit` & `/audit` scanning for hardcoded secrets, `eval`/`exec`, `shell=True`, unsafe `pickle`/`yaml.load`, SQL f-strings, and weak hashes.
  - **GitHub Workflow**: `gh_issues`, `gh_prs`, `gh_ci_status` (`/gh <issues|prs|ci>`) via `gh` CLI.
  - **Visual Debugging**: `inspect_screenshot` inspecting UI screenshot dimensions, brightness, contrast, and blank-screen checks.
  - **Agent Observability, Voice & Remote Access**: `/metrics` (per-agent runs/tokens/errors/latency), `/voice [say text]` (offline OS TTS + optional `faster-whisper` STT check), and `/remote` (persistent bearer token for opt-in VPN/SSH remote monitoring).
- **Local Photo Editing (`Safe GPU Swap`)**: Instruction-based offline photo editing (`instruct-pix2pix` fp16 tuned for 4 GB VRAM, plus `FLUX.1 Kontext`, `OmniGen2`, and mask inpainting profiles for larger GPUs). Automatically probes VRAM/RAM, evicts the LLM if needed, runs with VAE tiling & attention slicing on low VRAM, saves to `media/` (and optional `--out` folder/file), and reloads the LLM afterward.

---

## How It Is Built (Brief Overview)

LocalAgent uses a clean **4-layer local stack** — nothing leaves `127.0.0.1`:

1. **Layer A — Model Server (`llama.cpp` + `llama-swap`)**
   Runs behind a single OpenAI-compatible localhost endpoint (`http://127.0.0.1:8090/v1`). `llama-swap` hot-swaps models on demand (`coder`, `coder:fast`, `architect`, `architect:fast`) and keeps optional RAG models (`embed`, `rerank`) resident. Uses `-fa on` (flash attention), `q8_0` quantized KV cache, `-ngl 99` (auto-scaled to VRAM), `--cache-reuse`, `--jinja`, and n-gram speculative lookup.
2. **Layer B — Async Python Agent Runtime**
   Connects strictly to loopback (`127.0.0.1` / `localhost` / `::1`). Combines a rule-based auto-router (short Q&A short-circuits tool schemas for sub-second TTFT; complex tasks route to `architect`), parallel async tool execution, SQLite session persistence (`data/sessions.sqlite`), mtime/size LRU file caching, inline tool-call recovery for small models, and factual verification guards.
3. **Layer C — Local Image Subsystem**
   Uses **PyTorch CUDA + Diffusers** (`timbrooks/instruct-pix2pix` fp16 safetensors by default on 4 GB GPUs) and/or **`stable-diffusion.cpp`** for quantized text-to-image (`FLUX.2 Klein 4B/9B`, `FLUX.1 [dev]`). All weights live in `models/` and load with `local_files_only=True`.
4. **Layer D — User Interfaces**
   **Textual** terminal TUI (`localagent`) + **FastAPI / WebSocket / React + Vite** local web/desktop UI (`localagent web` on `http://127.0.0.1:8091`, optional native window with `--desktop`).

**How the models are obtained/used:** LocalAgent does **not** train models from scratch. It runs existing open-weight community models locally:
- Default coding LLM: standard open-weight `Qwen2.5-Coder-3B-Instruct` (`Q4_K_M` GGUF, ~2 GB) — quantized for consumer GPUs via `llama.cpp`. Larger 7B / 8B / 14B / 30B / 32B open-weight options are listed in `config/models.catalog.json`.
- Default 4 GB photo editor: `timbrooks/instruct-pix2pix` (`fp16` safetensors, ~2.1 GB) — a diffusion model trained to follow natural-language photo-editing instructions directly from a source image.

---

## Installation (Windows · Step by Step)

### Prerequisites
- Python **3.11+** (3.13 recommended) and [`uv`](https://docs.astral.sh/uv/)
- Node.js **20+** *(only if rebuilding `webui/`)*
- NVIDIA GPU (CUDA 12.x), Apple Silicon (Metal), AMD (ROCm), Vulkan, or CPU fallback

### 1. Clone & install Python environment
```powershell
git clone https://github.com/Ganesh-970/thomas-agent.git
cd thomas-agent

uv venv --python 3.13 .venv
uv pip install --python .venv\Scripts\python.exe -e ".[web,rag,docs,dev]"
```

*(Optional: build the React WebUI)*
```powershell
npm --prefix webui install
npm --prefix webui run build
```

### 2. Install `llama-swap` and `ripgrep`
```powershell
winget install mostlygeek.llama-swap
winget install BurntSushi.ripgrep.MSVC
```

### 3. Download `llama-server.exe` (CUDA 12.4 build for NVIDIA GPUs)
```powershell
$ProgressPreference = 'SilentlyContinue'
New-Item -ItemType Directory -Force -Path .\bin | Out-Null
Invoke-WebRequest -Uri "https://github.com/ggml-org/llama.cpp/releases/download/b13710/llama-b13710-bin-win-cuda-12.4-x64.zip" -OutFile "$env:TEMP\llama_main.zip"
Invoke-WebRequest -Uri "https://github.com/ggml-org/llama.cpp/releases/download/b13710/cudart-llama-bin-win-cuda-12.4-x64.zip" -OutFile "$env:TEMP\llama_rt.zip"
Expand-Archive "$env:TEMP\llama_main.zip" -DestinationPath .\bin -Force
Expand-Archive "$env:TEMP\llama_rt.zip" -DestinationPath .\bin -Force
Remove-Item "$env:TEMP\llama_main.zip", "$env:TEMP\llama_rt.zip" -Force
```
*(For macOS/Linux/AMD/Vulkan, grab the matching release archive from [ggml-org/llama.cpp Releases](https://github.com/ggml-org/llama.cpp/releases) and place `llama-server` in `./bin/` or on `PATH`.)*

### 4. Download a local coding & reasoning model (by VRAM tier)

Pick the row that matches your GPU VRAM (or Apple Silicon unified memory). Copy and run the matching command(s):

| VRAM / Unified Memory | Recommended `coder` | Optional `architect` (planner/reasoning) | Est. Size |
|---|---|---|---|
| **4 GB VRAM** *(e.g. RTX 3050 Laptop)* | `Qwen2.5-Coder-3B-Instruct Q4_K_M` | *(reuses `coder`)* | ~2.0 GB |
| **6–8 GB VRAM** *(e.g. RTX 3060/4060)* | `Qwen2.5-Coder-7B-Instruct Q4_K_M` or `Qwen3-8B Q4_K_M` | *(reuses `coder`)* | ~4.7–5.5 GB |
| **12–16 GB VRAM** *(e.g. RTX 3060 12GB / 4070 Ti)* | `Qwen2.5-Coder-14B-Instruct Q4_K_M` | `DeepSeek-R1-Distill-Qwen-14B Q4_K_M` | ~9–10 GB each |
| **24 GB+ VRAM / Unified** *(e.g. RTX 3090/4090, M-series Pro/Max)* | `Qwen3-Coder-30B-A3B-Instruct Q4_K_M` (MoE) | `DeepSeek-R1-Distill-Qwen-32B Q4_K_M` | ~19–21 GB each |

**4 GB VRAM (fast daily driver):**
```powershell
.venv\Scripts\localagent.exe pull Qwen/Qwen2.5-Coder-3B-Instruct-GGUF --file qwen2.5-coder-3b-instruct-q4_k_m.gguf --alias coder
```

**6–8 GB VRAM (stronger coding or all-rounder for long context, creative writing & docs):**
```powershell
# Coding-focused (7B)
.venv\Scripts\localagent.exe pull Qwen/Qwen2.5-Coder-7B-Instruct-GGUF --file qwen2.5-coder-7b-instruct-q4_k_m.gguf --alias coder

# Or all-rounder (8B — great for creative writing, nuanced Q&A & technical docs)
.venv\Scripts\localagent.exe pull Qwen/Qwen3-8B-GGUF --file Qwen3-8B-Q4_K_M.gguf --alias coder
```

**12–16 GB VRAM (dedicated `coder` + `architect` reasoning pair):**
```powershell
.venv\Scripts\localagent.exe pull Qwen/Qwen2.5-Coder-14B-Instruct-GGUF --file qwen2.5-coder-14b-instruct-q4_k_m.gguf --alias coder
.venv\Scripts\localagent.exe pull bartowski/DeepSeek-R1-Distill-Qwen-14B-GGUF --file DeepSeek-R1-Distill-Qwen-14B-Q4_K_M.gguf --alias architect
```

**24 GB+ VRAM / Apple Silicon unified memory (flagship local pair):**
```powershell
.venv\Scripts\localagent.exe pull unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF --file Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf --alias coder
.venv\Scripts\localagent.exe pull bartowski/DeepSeek-R1-Distill-Qwen-32B-GGUF --file DeepSeek-R1-Distill-Qwen-32B-Q4_K_M.gguf --alias architect
```

**Optional — Resident local RAG models (works on all tiers, ~1.8 GB total):**
```powershell
.venv\Scripts\localagent.exe pull Qwen/Qwen3-Embedding-0.6B-GGUF --file Qwen3-Embedding-0.6B-Q8_0.gguf --alias embed
.venv\Scripts\localagent.exe pull mradermacher/Qwen3-Reranker-0.6B-GGUF --file Qwen3-Reranker-0.6B.Q8_0.gguf --alias rerank
```

### 5. *(Optional)* Enable local offline photo editing & image generation (by VRAM tier)

First install the Python media/edit backend (example for NVIDIA **CUDA 12.4**; use the matching PyTorch wheel for macOS MPS or AMD ROCm):
```powershell
uv pip install --python .venv\Scripts\python.exe torch torchvision --index-url https://download.pytorch.org/whl/cu124
uv pip install --python .venv\Scripts\python.exe -e ".[edit]" "diffusers>=0.32.0" "transformers>=4.48.0" "accelerate>=1.2.0" "safetensors>=0.4.5" "sentencepiece>=0.2.0"
```

Then pull the image model(s) that match your VRAM:

| VRAM / Unified Memory | Photo Editing (`edit` / `compose` / `inpaint`) | Text-to-Image (`t2i`, optional) | Notes |
|---|---|---|---|
| **4–6 GB VRAM** | `timbrooks/instruct-pix2pix` *(fp16, ~2.1 GB)* | `FLUX.2 Klein 4B` *(quantized via `sd-cli`)* | Auto-enables VAE tiling, attention slicing & CPU offload |
| **8–12 GB VRAM** | `timbrooks/instruct-pix2pix` *(fp16, 768px)* | `FLUX.2 Klein 4B` or `FLUX.2 Klein 9B` | Faster multi-step editing & higher resolution |
| **16–24 GB+ VRAM / Unified** | `FLUX.1 Kontext [dev]` (12B), `OmniGen2` (1–4 refs), `FLUX.1 Fill [dev]` | `FLUX.2 Klein 9B` or `FLUX.1 [dev]` | Safe GPU Swap evicts LLM during batches & reloads after |

**4–8 GB VRAM — Compact `instruct-pix2pix` photo editor (`fp16` safetensors, ~2.1 GB):**
```powershell
.venv\Scripts\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('timbrooks/instruct-pix2pix', local_dir=r'.\models\instruct-pix2pix', allow_patterns=['model_index.json','feature_extractor/preprocessor_config.json','scheduler/*','tokenizer/*','text_encoder/config.json','text_encoder/model.fp16.safetensors','unet/config.json','unet/diffusion_pytorch_model.fp16.safetensors','vae/config.json','vae/diffusion_pytorch_model.fp16.safetensors'])"
```

**8–12 GB+ VRAM — Text-to-image (`FLUX.2 Klein 4B` or `9B`):**
```powershell
# Fast default (4B)
.venv\Scripts\localagent.exe pull black-forest-labs/FLUX.2-klein-4B --alias flux2-klein-4b

# Higher detail (9B, 12 GB+ VRAM recommended)
.venv\Scripts\localagent.exe pull black-forest-labs/FLUX.2-klein-9B --alias flux2-klein-9b
```

**16–24 GB+ VRAM / Unified — Advanced editing, multi-image composition & inpainting:**
```powershell
# Instruction-based editing with high consistency (12B)
.venv\Scripts\localagent.exe pull black-forest-labs/FLUX.1-Kontext-dev --alias flux1-kontext-dev

# Multi-image composition (1–4 reference images, recommended guidance 1.2–2.0)
.venv\Scripts\localagent.exe pull OmniGen2/OmniGen2 --alias omnigen2

# Mask-based inpainting / outpainting
.venv\Scripts\localagent.exe pull black-forest-labs/FLUX.1-Fill-dev --alias flux-fill-dev

# High-quality text-to-image
.venv\Scripts\localagent.exe pull black-forest-labs/FLUX.1-dev --alias flux1-dev
```
*(Update `default_edit_model` / `default_t2i_model` in `config/localagent.toml` to switch which model runs by default; gated Hugging Face repos require accepting their license and logging in with `hf auth login` once.)*

### 6. Verify everything in a **new** terminal
```powershell
.venv\Scripts\localagent.exe doctor
.venv\Scripts\localagent.exe bench
```

---

## Usage

```powershell
# Launch Terminal UI (Claude Code–style)
.venv\Scripts\localagent.exe

# Launch Local Web UI (http://127.0.0.1:8091)
.venv\Scripts\localagent.exe web

# Optional native desktop window (requires: uv pip install -e ".[desktop]")
.venv\Scripts\localagent.exe web --desktop

# Run benchmarks
.venv\Scripts\localagent.exe bench
```

### Slash Commands (press `/` in the TUI for live autocomplete!)

| Command | Description |
|---|---|
| `/help` | List all commands |
| `/plan` / `/normal` | Switch between read-only Plan Mode and full Normal Mode |
| `/approve` | Toggle auto-approve for non-destructive edits/commands |
| `/models [alias]` | Open interactive model picker modal or hot-swap (`coder:fast`, `coder`, `architect`) |
| `/style <auto\|default\|deep\|creative\|docs>` | Switch reasoning / creative writing / technical docs profile & sampling |
| `/load "<path>"` | Load a large text/code/markdown file into conversation context with token estimate |
| `/docs [path]` | Generate structured Markdown technical docs for a file or project |
| `/pdf "<path>"` | Extract readable text from a local PDF file |
| `/ppt <topic>` | Create an animated 16:9 PowerPoint (`.pptx`) deck with OOXML transitions & animations |
| `/xlsx "<path>"` | Inspect sheets, formulas, and rows of an Excel workbook |
| `/skills` / `/skill <use\|install>` | List, activate, or import `SKILL.md` skills from GitHub |
| `/tasks` / `/memory` | View active task checklist or persistent local memory |
| `/web <on\|off>` | Toggle optional URL reading tool (`fetch_url`, OFF by default) |
| `/mcp [connect name]` | List configured MCP servers or mount remote tools locally |
| `/hooks [add event cmd]` | List or add lifecycle hooks (`pre_prompt`, `pre_tool`, `post_tool`, `post_turn`, `on_error`) |
| `/subagent <role> <task>` | Run an isolated `research` / `docs` / `coder` child subagent |
| `/lsp [diag path]` | List detected LSP servers or run offline syntax diagnostics |
| `/browser <on\|show\|off>` | Toggle optional local Playwright browser automation (headless/visible/off) |
| `/vscode [open]` | Inspect VS Code companion extension or open workspace in VS Code |
| `/audit [path]` | Run automated local static security audit |
| `/index [query]` | Build AST symbol index & import dependency graph |
| `/metrics` | View agent observability (runs, tokens, errors, latency) |
| `/voice [say text]` | Check offline TTS/STT or speak a short status message |
| `/gh <issues\|prs\|ci>` | View GitHub issues, PRs, or CI runs via `gh` CLI |
| `/sandbox [cmd]` | Check Docker sandbox or run an isolated `--network=none` command |
| `/remote` | Generate/show local bearer token for opt-in remote access |
| `/edit <prompt> --img "<src>" [--out "<dest>"]` | Edit a local photo on GPU and optionally save to any file/folder |
| `/image <prompt>` | Generate an image locally *(if a t2i model is installed)* |
| `/media` | Check image readiness & list real saved outputs in `media/` |
| `/open [path]` | Open latest saved image (or specified file/folder) in OS viewer |
| `/resume [session_id]` | Resume a previous SQLite session |
| `/cd <path>` | Change active project root |
| `/files [depth]` | Show project directory tree |
| `/git [diff\|log]` | Show git status, diff, or recent commits |
| `/bench` | Measure TTFT, tok/s, tool dispatch, FS read/write, shell, git |
| `/pet` | Make the red mascot hop and wave! |
| `/rename <name>` | Rename the app in `config/localagent.toml` |
| `/clear` | Clear chat and start a fresh session |

---

## Development & Tests

```powershell
.venv\Scripts\pytest.exe tests -v
```

---

## Suggestions & Feedback Welcome!

This is an actively evolving open-source project! If you test LocalAgent on your hardware or have ideas to make it faster, smarter, or easier to use:
- **Open an Issue** with suggestions, feature requests, bug reports, or UX ideas.
- **Share your `/bench` numbers** (GPU/CPU, VRAM, model quant, TTFT, tok/s) so we can tune better hardware defaults.
- **Pull Requests** are welcome — especially better low-VRAM model profiles, Mac Metal / Linux ROCm testing, new TUI widgets, and WebUI polish.

## License

MIT License — see [LICENSE](LICENSE).
