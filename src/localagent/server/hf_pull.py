"""Explicit user-triggered Hugging Face model downloader (never called at runtime)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from localagent.config import LocalAgentConfig


def pull_model(
    cfg: LocalAgentConfig,
    repo_id: str,
    filename: str | None = None,
    alias: str | None = None,
    progress_cb: Callable[[str], None] | None = None,
) -> Path:
    """Download a GGUF file or full safetensors repo into local models/ directory.

    This function is strictly opt-in from the CLI (`localagent pull`), installer,
    or the Model Manager UI button. It is NEVER invoked during chat or tool calls.
    """
    try:
        from huggingface_hub import hf_hub_download, snapshot_download  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "huggingface-hub is not installed. Run: uv pip install -e '.[rag]'"
        ) from exc

    target_dir = cfg.models_path / (alias or repo_id.replace("/", "__"))
    target_dir.mkdir(parents=True, exist_ok=True)

    if progress_cb:
        progress_cb(f"Downloading {repo_id} {filename or '(snapshot)'} -> {target_dir}")

    if filename:
        downloaded = hf_hub_download(
            repo_id=repo_id,
            filename=filename,
            local_dir=str(target_dir),
        )
        out = Path(downloaded)
    else:
        downloaded = snapshot_download(
            repo_id=repo_id,
            local_dir=str(target_dir),
        )
        out = Path(downloaded)

    if progress_cb:
        progress_cb(f"Completed: {out}")
    return out
