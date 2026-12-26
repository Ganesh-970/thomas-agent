# Thomas Agent — Master Architecture

## High-Level Architecture

```text
┌───────────────────────────────────────────────────────────────────────────┐
│                   Unified React + Vite OS Web Interface                   │
│  Chat · Project Builder · PR Reviewer · Knowledge Brain · Multi-Agent     │
│  Computer Use · Model Manager · Skills Marketplace · Terminal · Files     │
│  Settings · Plugins · MCPs                                                │
└───────────────────────────────┬───────────────────────────────────────────┘
                                │ REST + WebSocket (/ws)
┌───────────────────────────────▼───────────────────────────────────────────┐
│                     FastAPI Application (web/app.py)                      │
│  routes_chat · routes_files · routes_media · routes_models                │
│  routes_extensions · routes_os (builder, review, brain, hardware,         │
│  multiagent, computer, marketplace, terminal)                             │
└───────────────────────────────┬───────────────────────────────────────────┘
                                │
┌───────────────────────────────▼───────────────────────────────────────────┐
│                    Shared Core Runtime & Services                         │
│  AgentRuntime · ToolRegistry · PermissionManager · HookManager            │
│  project_builder.py · pr_reviewer.py · knowledge_brain.py                 │
│  hardware_optimizer.py · multi_agent.py · computer_use.py                 │
│  marketplace.py · auth_flows.py · plugins.py · skills.py                  │
└──────────┬────────────────────┬────────────────────┬──────────────────────┘
           │                    │                    │
┌──────────▼──────────┐ ┌───────▼──────────┐ ┌──────▼───────────────────────┐
│  SQLite (Single DB) │ │ Local Inference  │ │ Local Media & Automation     │
│ data/sessions.sqlite│ │ llama-swap :8090 │ │ Diffusers / sd-cli / GPU swap│
│ + WAL + migrations  │ │ Qwen / DeepSeek  │ │ Playwright · OS GUI (gated)  │
└─────────────────────┘ └──────────────────┘ └──────────────────────────────┘
```

## Single-Database Schema Extensions (`data/sessions.sqlite`)

Managed via `src/localagent/runtime/migrations.py` (`CREATE TABLE IF NOT EXISTS`):
- Existing: `sessions`, `messages`, `tool_logs`, `approvals`.
- Phase 1: `builder_projects`, `builder_tasks`.
- Phase 2: `pr_reviews`, `pr_findings`.
- Phase 3: `kb_collections`, `kb_documents`, `kb_chunks`.
- Phase 5: `ma_runs`, `ma_tasks`, `ma_messages`.
- Phase 6: `cu_sessions`, `cu_actions`.
- Phase 7: `skill_registry_meta` (versions, hashes, disabled flag, rollback snapshots).

## Security & Trust Boundaries
- **Loopback-only LLM**: `LocalLLMClient` rejects non-loopback hosts.
- **Path Safety**: All reads/writes go through canonical `resolve_path` traversal/symlink checks.
- **Approval Gate**: File overwrites, shell commands, dependency installs, clones, PR patch writes, screen capture, GUI input, and untrusted skill imports are permission-checked.
- **Credential Hygiene**: OAuth tokens live strictly in `~/.thomas-agent/credentials/` (`0600`), never committed or logged.
- **Untrusted Content**: Downloaded skills are scanned statically (blocking `eval`/`exec`/obfuscated download-exec/credential theft patterns) and hashed with SHA-256 before install.
- **Local-First RAG**: Document extraction, chunking, TF-IDF/hybrid indexing, and optional local `embed` vectors stay strictly offline.
