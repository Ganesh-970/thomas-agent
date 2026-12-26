# Thomas Agent — Master Upgrade Roadmap

> Vision: Transform **Thomas Agent** into a fully local, open-source **AI Operating System for Developers**, extending its existing FastAPI + WebSocket + React/Vite + `llama.cpp`/`llama-swap` + SQLite architecture with zero duplicate subsystems.

## Completed Baseline (Pre-Upgrade)
- **Layer A**: `llama.cpp` + `llama-swap` hot-swap client (`127.0.0.1:8090/v1`).
- **Layer B**: Async `AgentRuntime`, `ToolRegistry`, `PermissionManager`, `HookManager`, `SessionStore` (SQLite), `LocalCodeRAG`, `subagents.py`, `security_audit.py`, `code_index.py`, `db_tools.py`, `docker_sandbox.py`, `github_workflow.py`, `lsp.py`, `browser.py`, `skills.py`, `mcp_client.py`, `plugins.py` (19 apps), and `auth_flows.py` (real OAuth 2.0 + PKCE loopback & CLI web auth).
- **Layer C**: Offline photo editing & generation (`MediaOrchestrator` + Safe GPU Swap).
- **Layer D**: Textual TUI + FastAPI/WebSocket/React+Vite WebUI.

## Incremental Upgrade Phases

| Phase | Module | Scope | Status |
|---|---|---|---|
| **0** | Audit & Docs | Full repo inspection, `MASTER_UPGRADE_ROADMAP.md`, `MASTER_ARCHITECTURE.md`, SQLite migrations | **In Progress → Done** |
| **1** | Autonomous Project Builder | Natural-language project spec → architecture & task plan → real scaffold/write/test/security scan/report with pause/resume/cancel & SQLite history | Planned |
| **2** | AI GitHub PR Reviewer | Real `gh`/git diff & PR parsing, multi-rule static + logic/security/perf/validation/test-gap analyzer, patch preview/apply/revert, severity & confidence scoring | Planned |
| **3** | Personal Knowledge Brain | Local persistent multi-collection RAG (PDF, DOCX, TXT, MD, CSV, XLSX, PPTX, code) with chunking, SHA-256 change/dup detection, hybrid semantic+BM25/TF-IDF search, citations & page numbers | Planned |
| **4** | Smart Hardware & Model Optimizer | Extended CPU/RAM/disk/GPU/VRAM/utilization probe, model compatibility & tuning recommendations (ctx, ngl, threads, batch, KV cache), memory warnings, CPU fallback | Planned |
| **5** | Multi-Agent Collaboration | Coordinated Architect/Developer/Tester/Security/Reviewer/Research graph with shared state, task dependencies, file-lock conflict prevention, structured messages, budgets, retry/cancel | Planned |
| **6** | Computer Use & Desktop Automation | Consent-gated screenshot capture (PIL/OS), inspection, action planner, approval-gated GUI actions (mouse/keyboard/launch) with audit log & pause/resume/stop | Planned |
| **7** | Community Skills Marketplace | Rich skill manifest (`version`, `author`, `license`, `category`, `permissions`, `sha256`), discovery/search/filters, validation & malicious-pattern rejection, install/update/disable/uninstall/rollback, NL skill generator | Planned |
| **8** | Unified OS Web Interface | Single React + Vite dark OS shell with navigation: Chat, Project Builder, GitHub Reviewer, Knowledge Brain, Multi-Agent, Computer Use, Model Manager, Skills Marketplace, Terminal, File Explorer, Settings | Planned |
| **9** | Security, Testing & Performance | Automated tests for every phase, `ruff`, production Vite build, workspace boundary/traversal & secret checks | Planned |
| **10** | Documentation & Release | Updated `README.md`, `docs/`, `CHANGELOG.md`, `SECURITY.md`, `CONTRIBUTING.md`, GitHub Actions CI | Planned |

## Core Engineering Rules
- Every displayed action corresponds to a real execution or verified disk/DB state.
- Zero fake "connected", "installed", or "succeeded" claims.
- All persistence reuses `data/sessions.sqlite` via idempotent migrations.
- No automatic GitHub pushes, PR submissions, destructive commands, screen capture, or untrusted script execution without explicit user approval.
