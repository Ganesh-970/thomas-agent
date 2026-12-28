"""Hardened sandbox isolation policy: isolated-by-default Docker args + pre-execution escape/network/exhaustion/privilege checks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SandboxPolicy:
    """Secure-by-default isolation constraints for executing untrusted / generated code."""

    network_enabled: bool = False
    read_only_root: bool = True
    drop_all_caps: bool = True
    no_new_privileges: bool = True
    memory_limit: str = "512m"
    cpus_limit: str = "1.0"
    pids_limit: int = 64
    tmpfs_size: str = "64m"
    user: str = "65534:65534"  # nobody:nogroup


_ESCAPE_CHECKS: list[tuple[str, str, re.Pattern[str]]] = [
    ("filesystem_escape", "Parent directory traversal in command", re.compile(r"\.\.[/\\]")),
    ("filesystem_escape", "Sensitive host path access", re.compile(r"(?:/etc/shadow|/etc/passwd|/proc/|/sys/|C:\\Windows\\System32)", re.I)),
    ("filesystem_escape", "Host root bind mount attempt", re.compile(r"-v\s+(?:/|C:\\):/")),
    ("network_access", "Outbound network tool blocked when network_enabled=False", re.compile(r"\b(?:curl|wget|nc|netcat|ssh|scp|ftp)\b", re.I)),
    ("network_access", "Host network flag blocked", re.compile(r"(?<!\S)--network(?:=|\s+)(?:host|bridge)", re.I)),
    ("resource_exhaustion", "Fork bomb pattern detected", re.compile(r":\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;")),
    ("resource_exhaustion", "Massive memory/disk allocation pattern", re.compile(r"\bdd\s+if=/dev/(?:zero|urandom)\b", re.I)),
    ("privilege_escalation", "Privilege escalation command blocked", re.compile(r"(?:\b(?:sudo|su\s+|doas|chmod\s+\+s|chown\s+root)\b|(?<!\S)--privileged\b)", re.I)),
    ("privilege_escalation", "Docker socket escape attempt", re.compile(r"/var/run/docker\.sock", re.I)),
]


def inspect_command_safety(command: str, policy: SandboxPolicy | None = None) -> dict[str, Any]:
    """Check untrusted command against filesystem escape, network, exhaustion, and privilege-escalation rules."""
    pol = policy or SandboxPolicy()
    violations: list[dict[str, str]] = []
    for category, reason, rx in _ESCAPE_CHECKS:
        if category == "network_access" and pol.network_enabled:
            continue
        if rx.search(command):
            violations.append({"category": category, "reason": reason})
    return {
        "allowed": len(violations) == 0,
        "violations": violations,
    }


def build_hardened_docker_args(
    workspace: Path,
    command: str,
    *,
    image: str = "python:3.13-slim",
    policy: SandboxPolicy | None = None,
) -> list[str]:
    """Generate hardened Docker CLI args enforcing least privilege and network isolation by default."""
    pol = policy or SandboxPolicy()
    args = ["docker", "run", "--rm"]
    if not pol.network_enabled:
        args.append("--network=none")
    if pol.read_only_root:
        args.append("--read-only")
    args.extend(["--tmpfs", f"/tmp:rw,noexec,nosuid,size={pol.tmpfs_size}"])
    if pol.drop_all_caps:
        args.append("--cap-drop=ALL")
    if pol.no_new_privileges:
        args.extend(["--security-opt", "no-new-privileges"])
    args.extend([
        f"--memory={pol.memory_limit}",
        f"--cpus={pol.cpus_limit}",
        f"--pids-limit={pol.pids_limit}",
        f"--user={pol.user}",
        "-v", f"{workspace.resolve()}:/workspace:ro" if pol.read_only_root else f"{workspace.resolve()}:/workspace:rw",
        "-w", "/workspace",
        image,
        "sh", "-c", command,
    ])
    return args
