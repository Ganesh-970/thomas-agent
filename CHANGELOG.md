# Changelog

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
