#!/usr/bin/env bash
set -euo pipefail

LAUNCH=0
WITH_MODEL=0
for arg in "$@"; do
  case "$arg" in
    --launch) LAUNCH=1 ;;
    --with-model) WITH_MODEL=1 ;;
  esac
done

echo ""
echo "=== Thomas Agent Installer (macOS / Linux) ==="

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: Python 3.11+ is required." >&2
  exit 1
fi
echo "[ok] Python: $(command -v python3)"

if command -v uv >/dev/null 2>&1; then
  [ -d .venv ] || uv venv .venv
  uv pip install --python .venv/bin/python -e ".[web,rag,docs,dev]"
else
  [ -d .venv ] || python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -e ".[web,rag,docs,dev]"
fi
echo "[ok] Python dependencies installed."

if command -v npm >/dev/null 2>&1 && [ -f webui/package.json ]; then
  echo "[..] Building React WebUI..."
  npm --prefix webui install --no-audit --no-fund
  npm --prefix webui run build
  echo "[ok] WebUI built."
else
  echo "[!] Node.js not found — skipping WebUI rebuild."
fi

if [ "$WITH_MODEL" -eq 1 ]; then
  .venv/bin/localagent pull Qwen/Qwen2.5-Coder-3B-Instruct-GGUF --file qwen2.5-coder-3b-instruct-q4_k_m.gguf --alias coder
fi

echo ""
echo "Done! Launch Thomas Agent:"
echo "  Web UI : .venv/bin/thomas-agent web   (http://127.0.0.1:8091)"
echo "  TUI    : .venv/bin/thomas-agent"
echo "  Doctor : .venv/bin/thomas-agent doctor"
echo "  Tip    : Works with llama-swap (:8090), Ollama (:11434), or LM Studio (:1234)!"
echo ""

if [ "$LAUNCH" -eq 1 ]; then
  exec .venv/bin/thomas-agent web
fi
