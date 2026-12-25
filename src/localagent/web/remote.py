"""Opt-in remote access token helper for securely monitoring LocalAgent Web UI from another device."""

from __future__ import annotations

import secrets
from pathlib import Path


def ensure_remote_token(data_dir: Path) -> str:
    """Generate or load a persistent bearer token stored locally in data/remote_token.txt."""
    data_dir.mkdir(parents=True, exist_ok=True)
    tf = data_dir / "remote_token.txt"
    if tf.is_file():
        tok = tf.read_text(encoding="utf-8").strip()
        if len(tok) >= 24:
            return tok
    tok = secrets.token_urlsafe(32)
    tf.write_text(tok, encoding="utf-8")
    return tok
