"""Automated local static security auditor: detect secrets, injection risks & unsafe calls."""

from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from typing import Any

from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

_SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", "dist", "build", "models", "data", "media"}
_CODE_EXTS = {".py", ".js", ".jsx", ".ts", ".tsx", ".sh", ".ps1", ".env", ".toml", ".yaml", ".yml"}

_RULES: list[tuple[str, str, re.Pattern[str], str]] = [
    ("high", "hardcoded-secret", re.compile(r"""(?:api_key|secret|password|token)\s*=\s*["'][^"']{12,}["']""", re.I), "Move secrets to environment variables or a secret manager."),
    ("high", "code-exec", re.compile(r"\b(eval|exec)\s*\("), "Avoid eval/exec on dynamic input; use ast.literal_eval or explicit dispatch."),
    ("medium", "shell-true", re.compile(r"shell\s*=\s*True"), "Prefer argument list with shell=False to prevent command injection."),
    ("high", "unsafe-pickle", re.compile(r"\bpickle\.loads?\s*\("), "Avoid unpickling untrusted data; prefer JSON."),
    ("medium", "unsafe-yaml", re.compile(r"\byaml\.load\s*\([^)]*\)"), "Use yaml.safe_load() unless Loader=SafeLoader is explicit."),
    ("medium", "sql-fstring", re.compile(r"""execute\(\s*f["']\s*(?:SELECT|INSERT|UPDATE|DELETE)""", re.I), "Use parameterized SQL placeholders (?) instead of f-strings."),
    ("low", "weak-hash", re.compile(r"\bhashlib\.(md5|sha1)\s*\("), "Use SHA-256/SHA-512 for security-sensitive hashing."),
]


def scan_security(root: Path, max_files: int = 300) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    scanned = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if d not in _SKIP]
        for fn in sorted(filenames):
            fp = Path(dirpath) / fn
            if fp.suffix.lower() not in _CODE_EXTS:
                continue
            scanned += 1
            if scanned > max_files:
                break
            rel = os.path.relpath(fp, root).replace("\\", "/")
            try:
                lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
            except OSError:
                continue
            for lineno, line in enumerate(lines, start=1):
                if "safe_load" in line or "noqa" in line:
                    continue
                for sev, rule_id, rx, fix in _RULES:
                    if rx.search(line):
                        findings.append({"severity": sev, "rule": rule_id, "file": rel, "line": lineno, "snippet": line.strip()[:140], "fix": fix})
    return {
        "root": str(root),
        "files_scanned": scanned,
        "total_findings": len(findings),
        "by_severity": {s: sum(1 for f in findings if f["severity"] == s) for s in ("high", "medium", "low")},
        "findings": findings[:150],
    }


async def tool_security_audit(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rp = resolve_path(str(args.get("path", ".")), ctx.cwd, ctx.allowed_extra_roots)
    return await asyncio.to_thread(scan_security, rp.real_path, int(args.get("max_files", 300)))


def register_all(reg: ToolRegistry) -> None:
    reg.register(ToolSpec(name="security_audit", description="Scan workspace for hardcoded secrets, injection risks, and unsafe calls.", parameters={"type": "object", "properties": {"path": {"type": "string", "default": "."}, "max_files": {"type": "integer", "default": 300}}}, handler=tool_security_audit, read_only=True, parallel_safe=True))
