<#
.SYNOPSIS
  One-command installer for Thomas Agent (Windows).
.DESCRIPTION
  Sets up .venv, installs Python dependencies, builds the React WebUI (if Node.js is installed),
  and optionally launches Thomas Agent WebUI.
#>
param(
  [switch]$Launch,
  [switch]$WithModel
)
$ErrorActionPreference = "Stop"

Write-Host "`n=== Thomas Agent Installer (Windows) ===" -ForegroundColor Cyan

# 1. Check Python 3.11+
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { throw "Python 3.11+ is required. Install from https://www.python.org/downloads/" }
Write-Host "[ok] Python: $($py.Source)" -ForegroundColor Green

# 2. Check/use uv if present, else venv+pip
$uv = Get-Command uv -ErrorAction SilentlyContinue
if ($uv) {
  if (-not (Test-Path ".\.venv")) {
    & uv venv .venv
  }
  & uv pip install --python .\.venv\Scripts\python.exe -e ".[web,rag,docs,dev]"
} else {
  if (-not (Test-Path ".\.venv")) {
    & python -m venv .venv
  }
  & .\.venv\Scripts\python.exe -m pip install --upgrade pip
  & .\.venv\Scripts\python.exe -m pip install -e ".[web,rag,docs,dev]"
}
Write-Host "[ok] Python dependencies installed." -ForegroundColor Green

# 3. Build WebUI if Node/npm exists
$npm = Get-Command npm -ErrorAction SilentlyContinue
if ($npm -and (Test-Path ".\webui\package.json")) {
  Write-Host "[..] Building React WebUI..." -ForegroundColor Yellow
  & npm --prefix webui install --no-audit --no-fund
  & npm --prefix webui run build
  Write-Host "[ok] WebUI built." -ForegroundColor Green
} else {
  Write-Host "[!] Node.js not found — skipping WebUI rebuild (pre-built assets or TUI still work)." -ForegroundColor Yellow
}

# 4. Optional model pull (only if user explicitly passed -WithModel)
if ($WithModel) {
  Write-Host "[..] Pulling default Qwen2.5-Coder-3B Q4_K_M GGUF..." -ForegroundColor Yellow
  & .\.venv\Scripts\localagent.exe pull Qwen/Qwen2.5-Coder-3B-Instruct-GGUF --file qwen2.5-coder-3b-instruct-q4_k_m.gguf --alias coder
}

Write-Host "`nDone! Launch Thomas Agent:" -ForegroundColor Green
Write-Host "  Web UI : .\.venv\Scripts\thomas-agent.exe web   (http://127.0.0.1:8091)"
Write-Host "  TUI    : .\.venv\Scripts\thomas-agent.exe"
Write-Host "  Doctor : .\.venv\Scripts\thomas-agent.exe doctor"
Write-Host "  Tip    : Works with llama-swap (:8090), Ollama (:11434), or LM Studio (:1234)!`n"

if ($Launch) {
  & .\.venv\Scripts\thomas-agent.exe web
}
