# Changelog

## `v0.5.0` — 100-Task Benchmark, Adversarial Security Proofs, 50-Doc RAG Scale Eval, Multi-Agent Chaos Tests & Privacy Boundary
- **100-Task Repeatable AI Evaluation Benchmark** (`src/localagent/eval_benchmark_100.py`, `docs/BENCHMARK_100.md`): 5 categories × 20 tasks + Qwen/DeepSeek comparison table (clearly marking live GPU runs pending).
- **Adversarial Sandbox & Security Tests** (`tests/test_adversarial_security.py`): proves resistance to path traversal, symlink escape, command injection, resource exhaustion, repo prompt injection, and approval bypass.
- **50-Document Dense-Embedding RAG Scale Eval** (`src/localagent/rag_eval.py`, `scripts/run_rag_scale_eval.py`, `docs/RAG_SCALE_EVAL.md`): local offline dense embeddings fused with TF-IDF + reranking, Precision@3, Recall@3 & citation accuracy.
- **Multi-Agent Chaos Tests** (`tests/test_multiagent_chaos.py`): verifies crash recovery, shared-file lock contention, dependency failure blocking, model timeout handling, and workflow cancellation.
- **Cross-Platform Validation & Privacy Boundary** (`docs/PLATFORM_VALIDATION.md`, `PRIVACY.md`): transparent distinction between locally verified Windows hardware vs. CI-matrix Linux/macOS, and exact local-vs-external network boundary.

## `v0.4.0` — 60-Task Benchmark, Hardened Sandbox, Deadlock-Safe Multi-Agent, RAG Eval & 4-Profile HW Matrix
- **60-Task Agent Evaluation Benchmark** (`src/localagent/eval_benchmark.py`, `docs/AGENT_BENCHMARK_60.md`): 6 categories × 10 tasks measuring completion, tool selection, code test pass rate, recovery, latency, and estimated tokens.
- **Hardened Sandbox Policy** (`src/localagent/sandbox_policy.py`): isolated-by-default Docker args (`--network=none`, `--read-only`, `--cap-drop=ALL`, `no-new-privileges`, `--memory=512m`, `--pids-limit=64`, `nobody`) + pre-execution escape, network, exhaustion, and privilege-escalation checks.
- **Multi-Agent Reliability** (`src/localagent/os/multi_agent.py`): Kahn's cycle/deadlock detection, task graph validation, per-task timeouts, automatic retries, `retry_failed_tasks()`, and human approval checkpoints (`awaiting_approval`).
- **RAG Quality & Evaluation** (`src/localagent/rag_eval.py`, `docs/RAG_EVAL.md`): RRF + coverage reranker, Precision@2, Recall@2, Citation Correctness, and ~200 KB large-document ingestion benchmark.
- **4-Profile Hardware Compatibility Matrix** (`docs/HARDWARE_MATRIX.md`): CPU-only, 4 GB, 8 GB, and 24 GB VRAM compatibility & tuning tables.

## `v0.3.0` — Priority 1, 2 & 3 Complete Upgrade
- **P0 Security Hardening** (`src/localagent/security_hardening.py`): per-tool permission scopes (`allow`/`approve`/`deny`), path traversal checks, secret redaction in logs/audit, prompt-injection scanner, append-only redacted JSONL `AuditLogger`.
- **P0 AI Agent Evaluation Suite** (`src/localagent/evals.py`, `scripts/run_evals.py`, `docs/EVAL_REPORT.md`): 6-task benchmark measuring task success rate (**100.0%**), tool-call accuracy (**94.1%**), recovery rate (**100.0%**), token budget, and wall time.
- **P0 Cross-Platform CI/CD** (`.github/workflows/ci.yml`): matrix `pytest` on Ubuntu/Windows/macOS, `ruff`, advisory `pip-audit`, `tsc --noEmit`, and production Vite build.
- **P2 Visual Agent Workflow Builder** (`webui/src/components/WorkflowBuilder.tsx`): add/reorder/connect/configure agent nodes and execute custom DAGs (`/api/os/multiagent/custom-run`).
- **P2 VS Code Companion v0.3.0** (`vscode-localagent/`): Explain Selection, Generate Unit Tests, Refactor Selection, Diagnose Active File Error, Context-Aware Project Chat + right-click context menu.
- **P2 Advanced Persistent Memory v2** (`src/localagent/memory_v2.py`): project-scoped & global SQLite memory with importance scoring, search, edit, forget, and auto context retrieval.
- **P2 Project Builder Checkpoints** (`POST /api/os/builder/projects/{id}/approve`): pause, inspect, approve, and resume stage-by-stage.
- **P2 Smarter Model Router** (`src/localagent/smart_router.py`): VRAM/RAM/complexity/capability/rolling-latency scoring with automatic crash/OOM fallback.
- **P3 Professional Polish**: Plugin Developer SDK (`src/localagent/plugin_sdk.py`, `docs/PLUGIN_SDK.md`), structured redacted JSON logging & crash checkpoints (`src/localagent/runtime/logging_setup.py`), settings import/export with loopback validation, safe release update checker (`scripts/check_update.py`), and `v0.3.0` release versioning.

## Unreleased — Master OS Upgrade (`v0.2.0`)
- **Phase 0**: Full codebase audit, `docs/MASTER_UPGRADE_ROADMAP.md`, `docs/MASTER_ARCHITECTURE.md`, and idempotent SQLite migrations (`src/localagent/runtime/migrations.py`).
- **Phase 1 — Autonomous Project Builder**: Natural-language app planner, real FastAPI + SQLite + React/Vite scaffolding, syntax check, security audit, report generation, pause/resume/cancel, SQLite history.
- **Phase 2 — AI GitHub PR Reviewer**: Unified diff parser, security/bug/perf/duplication/test-gap rules, Severity & Confidence scoring, patch preview/apply/revert without auto-push.
- **Phase 3 — Personal Knowledge Brain**: Local persistent multi-collection RAG (PDF, DOCX, PPTX, XLSX, CSV, MD, TXT, code), SHA-256 change/dup detection, hybrid TF-IDF + keyword search with citations.
- **Phase 4 — Smart Hardware & Model Optimizer**: Extended CPU/RAM/disk/GPU/VRAM/utilization probe, tier-based model & `llama.cpp` tuning recommendations, low-memory warnings & CPU fallback.
- **Phase 5 — Multi-Agent Collaboration**: Coordinated 6-agent DAG (`Architect`, `Developer`, `Tester`, `Security`, `Reviewer`, `Research`) with dependencies, file locks, structured messaging, and cancellation.
- **Phase 6 — Computer Use**: Strictly consent- and approval-gated screenshot capture, URL opening, app launching, pause/resume/stop, and SQLite audit log.
- **Phase 7 — Community Skills Marketplace**: Package validation (malicious pattern rejection + SHA-256), categories, version metadata, disable/enable, rollback snapshots, uninstall.
- **Phase 8 — Unified OS WebUI**: 12-tab dark React + Vite shell integrating all modules cleanly.
- **Earlier v0.2 updates**: Real OAuth 2.0 + PKCE browser auth engine (Google Drive, Calendar, Gmail, Canva, Figma, GitHub, Notion, Slack, Linear, Supabase), 19-plugin catalog, deterministic GitHub install/clone fast-path, soft-error propagation, and retry/hallucination guards.
