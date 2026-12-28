# Local-First Privacy & Network Boundary

**Thomas Agent** guarantees that **core AI inference and local developer workflows never leave your machine by default**.

## Strictly Local / Offline (No External Calls)

| Capability | Where Data Lives | Network Calls? |
|---|---|---|
| LLM Chat & Coding (`llama-swap` / Ollama / LM Studio) | `127.0.0.1` loopback only | **None** |
| Session History, Projects, Reviews, Memory, Audit Log | `data/sessions.sqlite`, `data/audit.jsonl` | **None** |
| Personal Knowledge Brain (RAG extraction, chunking, TF-IDF + local embeddings) | Local SQLite | **None** |
| Local Photo Editing (`instruct-pix2pix` via PyTorch CUDA) | `models/` & `media/` | **None** |
| Static Security Audit, Diff Review, AST Index & Terminal | Local filesystem | **None** |
| Built-in Plugins (`Git`, `Docker`, `SQLite`, `Memory`) | Local tools | **None** |

## Optional External Integrations (Explicit User Opt-In Only)

| Integration | When It Communicates Externally | User Control |
|---|---|---|
| `/web on` (`fetch_url`) | Only when explicitly toggled ON for a session | OFF by default; `/web off` restores strict offline mode |
| `/browser on` (Playwright) | Only when explicitly toggled ON | OFF by default |
| OAuth Plugins (`Google Drive`, `Calendar`, `Gmail`, `Canva`, `Figma`, `Notion`, `Slack`, `Linear`, `Supabase`) | Only when you click **Authorize in Browser** / run `/connect <id>` | Tokens stored locally in `~/.thomas-agent/credentials/` (`0600`); deleted on Disconnect |
| GitHub CLI / Skill Import / Repo Clone | Only when you explicitly invoke `/gh`, `/skill install`, `/clone`, or `PR Review` | Never auto-pushes or auto-posts PR comments |
| External Streamable HTTP MCP Servers | Only when you add and click **Connect** | Per-tool approval preview before calls |
| Model Downloads (`pull` / `-WithModel`) | Only when explicitly requested | Zero silent downloads |

> **Security Note:** Static scanning of untrusted downloaded skills reduces risk, but cannot guarantee complete safety. Always review third-party skills and scripts before running them.
