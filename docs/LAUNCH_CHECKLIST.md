# Thomas Agent — Open-Source Launch Checklist

## 1. GitHub Repository Topics (Settings → About → Topics)
Add these tags on `https://github.com/Ganesh-970/thomas-agent`:
`local-ai`, `coding-agent`, `llama-cpp`, `ollama`, `lm-studio`, `rag`, `mcp`, `developer-tools`, `privacy-first`, `open-source-ai`

## 2. 20-Second Demo GIF Storyboard
Record at 1080p (or 720p), 20–25 seconds, save as `assets/demo.gif` and embed at the top of `README.md`:
1. **0–5s**: `thomas-agent web` opens — show clean dark OS tabs + hardware badge (`RTX 3050 4GB`).
2. **5–10s**: **Builder** tab plans and generates a real FastAPI + SQLite + React app.
3. **10–15s**: **PR Review** tab detects a Critical `eval()` bug and applies/reverts a fix.
4. **15–20s**: **Knowledge** tab searches an uploaded PDF and returns exact page citation.
5. **20–25s**: **Marketplace** tab shows 19 plugins (Browser OAuth) + 7 built-in skills.

## 3. Ready-to-Post Launch Blurb (`r/LocalLLaMA`, `Show HN`, X)
> **Show HN: Thomas Agent – Local-first AI Developer OS running on a 4 GB laptop GPU**
>
> I built **Thomas Agent** (`https://github.com/Ganesh-970/thomas-agent`) — an open-source, 100% local coding & productivity OS that works with `llama-swap` (`llama.cpp`), **Ollama**, or **LM Studio** (loopback only, zero cloud APIs).
>
> Highlights:
> - **Honesty guards**: blocks small local models from claiming fake file edits, installs, or connections
> - **Unified OS UI + TUI**: Chat, Project Builder, PR Reviewer, Local RAG Knowledge Brain (PDF/DOCX/code citations), Multi-Agent DAG, Consent-Gated Desktop Automation, Integrated Terminal
> - **19 Plugins + real OAuth 2.0 PKCE** (Google Drive, Calendar, Gmail, Canva, GitHub, Notion, Slack, Linear, Supabase) + **7 starter skills** + STDIO/HTTP MCP support
> - **Measured on RTX 3050 Laptop (4 GB VRAM)**: 349 ms TTFT, 69.4 tok/s (`Qwen2.5-Coder-3B Q4_K_M`)
>
> One-command setup: `./install.ps1` (Windows) or `./install.sh` (macOS/Linux). Feedback & PRs welcome!
