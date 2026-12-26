# Contributing to Thomas Agent

Thank you for helping improve **Thomas Agent**!

## Development Setup
```bash
uv venv --python 3.13 .venv
uv pip install --python .venv/bin/python -e ".[web,rag,docs,dev]"
npm --prefix webui install
npm --prefix webui run build
```

## Before Submitting a PR
1. Run `ruff check src --select E9,F63,F7,F82,F401,F841`.
2. Run `pytest tests -q` (never delete existing tests to make CI pass).
3. Run `npm --prefix webui run build` if you edited `webui/`.
4. Keep changes modular — reuse existing `data/sessions.sqlite`, `ToolRegistry`, `PermissionManager`, and `AgentRuntime`.
5. Never commit credentials, OAuth tokens, `.env` files, or model weights.
