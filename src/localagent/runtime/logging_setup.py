"""Structured JSON logging with secret redaction + crash-recovery checkpoint persistence."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

from localagent.security_hardening import redact_secrets


class RedactedJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": round(record.created, 3),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        return json.dumps(payload, ensure_ascii=False)


def configure_structured_logging(log_file: Path | None = None, level: int = logging.INFO) -> logging.Logger:
    logger = logging.getLogger("thomas_agent")
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(RedactedJsonFormatter())
        logger.addHandler(handler)
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        fh = logging.FileHandler(str(log_file), encoding="utf-8")
        fh.setFormatter(RedactedJsonFormatter())
        logger.addHandler(fh)
    return logger


def save_crash_checkpoint(data_dir: Path, state: dict[str, Any]) -> Path:
    data_dir.mkdir(parents=True, exist_ok=True)
    p = data_dir / "crash_checkpoint.json"
    safe_json = redact_secrets(json.dumps({**state, "saved_at": time.time()}, indent=2))
    p.write_text(safe_json, encoding="utf-8")
    return p


def load_crash_checkpoint(data_dir: Path) -> dict[str, Any] | None:
    p = data_dir / "crash_checkpoint.json"
    if not p.is_file():
        return None
    try:
        return dict(json.loads(p.read_text(encoding="utf-8")))
    except Exception:
        return None


def clear_crash_checkpoint(data_dir: Path) -> None:
    p = data_dir / "crash_checkpoint.json"
    if p.is_file():
        try:
            p.unlink()
        except OSError:
            pass
