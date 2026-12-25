"""One-command cross-platform LocalAgent installer (hardware detect + Python setup + optional model pull)."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(cmd: list[str], cwd: Path = ROOT) -> None:
    print(f"+ {' '.join(cmd)}")
    subprocess.check_call(cmd, cwd=str(cwd))


def main() -> int:
    parser = argparse.ArgumentParser(description="Install LocalAgent and detect hardware.")
    parser.add_argument("--extras", default="dev,web,rag", help="Optional pyproject extras (e.g. rag,media,edit,web,desktop).")
    parser.add_argument("--pull-recommended", action="store_true", help="Download recommended abliterated coder + embed + rerank GGUFs.")
    parser.add_argument("--build-webui", action="store_true", help="Install npm deps and build webui/dist.")
    args = parser.parse_args()

    # 1. Create virtualenv & install editable package
    uv = shutil.which("uv")
    extras = f"[{args.extras}]" if args.extras else ""
    if uv:
        if not (ROOT / ".venv").exists():
            _run([uv, "venv", str(ROOT / ".venv")])
        py = ROOT / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        _run([uv, "pip", "install", "--python", str(py), "-e", f".{extras}"])
    else:
        py = Path(sys.executable)
        _run([str(py), "-m", "pip", "install", "-e", f".{extras}"])

    # 2. Run doctor to detect GPU backend and binaries
    print("\n--- Hardware & Binary Check ---")
    subprocess.call([str(py), "-m", "localagent", "doctor"], cwd=str(ROOT))

    # 3. Optional WebUI build
    if args.build_webui and shutil.which("npm"):
        _run(["npm", "install"], cwd=ROOT / "webui")
        _run(["npm", "run", "build"], cwd=ROOT / "webui")

    # 4. Optional model downloads
    if args.pull_recommended:
        print("\nPulling recommended abliterated coder + embed + rerank GGUFs...")
        _run([str(py), "-m", "localagent", "pull", "bartowski/Qwen2.5-Coder-7B-Instruct-abliterated-GGUF", "--file", "Qwen2.5-Coder-7B-Instruct-abliterated-Q4_K_M.gguf", "--alias", "coder"])
        _run([str(py), "-m", "localagent", "pull", "Qwen/Qwen3-Embedding-0.6B-GGUF", "--file", "Qwen3-Embedding-0.6B-Q8_0.gguf", "--alias", "embed"])
        _run([str(py), "-m", "localagent", "pull", "mradermacher/Qwen3-Reranker-0.6B-GGUF", "--file", "Qwen3-Reranker-0.6B.Q8_0.gguf", "--alias", "rerank"])

    print("\nDone! Run:")
    print(f"  {py} -m localagent          # TUI")
    print(f"  {py} -m localagent web      # Local Web UI on http://127.0.0.1:8091")
    print(f"  {py} -m localagent bench    # Speed & latency benchmark")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
