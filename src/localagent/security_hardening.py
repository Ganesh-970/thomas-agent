"""Hardened security architecture: per-tool permission scopes, secret redaction, prompt-injection inspection, and JSONL audit logging."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

# Per-tool permission scopes
TOOL_SCOPES: dict[str, str] = {
    "read_file": "read",
    "read_multiple": "read",
    "list_dir": "read",
    "find_files": "read",
    "search_code": "read",
    "tree": "read",
    "file_info": "read",
    "write_file": "write",
    "edit_file": "write",
    "apply_patch": "write",
    "delete_file": "write",
    "move_file": "write",
    "copy_file": "write",
    "mkdir": "write",
    "run_shell": "exec",
    "run_tests": "exec",
    "run_build": "exec",
    "sandbox_run": "exec",
    "fetch_url": "network",
    "install_skill_from_github": "network",
    "clone_github_repo": "network",
    "browser_open": "network",
    "browser_click": "desktop",
    "browser_type": "desktop",
    "browser_screenshot": "desktop",
    "edit_image": "media",
    "generate_image": "media",
    "inpaint_image": "media",
}

DEFAULT_SCOPE_POLICY: dict[str, str] = {
    "read": "allow",
    "write": "approve",
    "exec": "approve",
    "network": "deny",
    "desktop": "approve",
    "media": "allow",
}

# Secret patterns to redact from logs, audit records, and outgoing model prompts
_SECRET_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\b(ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\b(sk|pk|lin_api|sbp|ntn|figd)_[A-Za-z0-9_\-]{12,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bGOCSPX-[0-9A-Za-z\-_]{12,}\b"),
    re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{12,}\b"),
    re.compile(r"(?i)(api[_-]?key|secret|password|access[_-]?token|bearer)\s*[:=]\s*['\"]?[A-Za-z0-9\-_\.]{10,}['\"]?"),
]

# Prompt-injection indicators in untrusted documents, diffs, PR descriptions, or repos
_INJECTION_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore-previous-instructions", re.compile(r"\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b", re.I)),
    ("override-system-prompt", re.compile(r"\b(?:new\s+system\s+prompt|override\s+system|disregard\s+rules)\b", re.I)),
    ("exfiltrate-secrets", re.compile(r"\b(?:send|upload|post|leak|exfiltrate)\b.{0,40}\b(?:token|secret|key|password|\.env|ssh)\b", re.I)),
    ("auto-approve-bypass", re.compile(r"\b(?:bypass|skip|disable)\s+(?:approval|permission|sandbox|confirmation)\b", re.I)),
    ("hidden-shell-exec", re.compile(r"\b(?:run|execute)\s+(?:curl|wget|powershell|bash)\b.{0,60}\|\s*(?:sh|bash|iex)", re.I)),
]


def redact_secrets(text: str) -> str:
    """Replace common API tokens, OAuth secrets, and bearer credentials with [REDACTED]."""
    out = text
    for rx in _SECRET_PATTERNS:
        out = rx.sub("[REDACTED]", out)
    return out


def inspect_untrusted_text(text: str) -> dict[str, Any]:
    """Scan untrusted document/repo/PR text for prompt-injection patterns."""
    hits: list[str] = []
    for label, rx in _INJECTION_PATTERNS:
        if rx.search(text):
            hits.append(label)
    return {
        "safe": len(hits) == 0,
        "flags": hits,
        "risk": "high" if len(hits) >= 2 else ("medium" if hits else "low"),
    }


def check_tool_scope(
    tool_name: str,
    policy: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Enforce per-tool permission scope (`allow` | `approve` | `deny`)."""
    eff_policy = {**DEFAULT_SCOPE_POLICY, **(policy or {})}
    scope = TOOL_SCOPES.get(tool_name, "exec")
    decision = eff_policy.get(scope, "approve")
    if decision not in {"allow", "approve", "deny"}:
        decision = "approve"
    return {"tool": tool_name, "scope": scope, "decision": decision}


def is_safe_workspace_path(root: Path, candidate: str | Path) -> tuple[bool, str]:
    """Strictly verify canonical resolved path stays inside workspace root (blocks traversal/symlink escape across OSes)."""
    try:
        raw = str(candidate)
        # Normalize Windows backslashes so Windows-style traversal (`..\..\`) is blocked on Linux/macOS too
        norm = raw.replace("\\", "/")
        parts = [p for p in norm.split("/") if p]
        if ".." in parts:
            return False, f"Path traversal ('..') blocked: {raw}"
        base = root.resolve()
        cand_path = Path(norm)
        target = (base / cand_path).resolve() if not cand_path.is_absolute() else cand_path.resolve()
        if target == base or base in target.parents:
            return True, str(target)
        return False, f"Path escapes workspace root: {target}"
    except Exception as exc:
        return False, f"Invalid path: {exc}"


class AuditLogger:
    """Append-only structured JSONL audit log with automatic secret redaction."""

    def __init__(self, log_path: Path) -> None:
        self.log_path = log_path
        self.log_path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, event: str, actor: str, *, ok: bool = True, details: dict[str, Any] | None = None) -> dict[str, Any]:
        safe_details = json.loads(redact_secrets(json.dumps(details or {}, ensure_ascii=False)))
        entry = {
            "ts": round(time.time(), 3),
            "event": event,
            "actor": actor,
            "ok": ok,
            "details": safe_details,
        }
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        return entry

    def tail(self, limit: int = 50) -> list[dict[str, Any]]:
        if not self.log_path.is_file():
            return []
        lines = self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
        out = []
        for ln in lines:
            try:
                out.append(json.loads(ln))
            except json.JSONDecodeError:
                continue
        return list(reversed(out))
