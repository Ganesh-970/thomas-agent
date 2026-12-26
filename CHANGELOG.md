# Changelog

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
