"""Lifecycle hooks engine: run local shell commands on pre_prompt, pre_tool, post_tool, post_turn, on_error."""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

HOOK_EVENTS = frozenset({"pre_prompt", "pre_tool", "post_tool", "post_turn", "on_error"})


@dataclass
class HookSpec:
    event: str
    command: str
    tool_match: str = "*"  # fnmatch / exact tool name or "*"
    timeout: int = 15
    enabled: bool = True


@dataclass
class HookResult:
    event: str
    command: str
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    blocked: bool = False
    timed_out: bool = False


@dataclass
class HookManager:
    hooks: list[HookSpec] = field(default_factory=list)

    @classmethod
    def from_raw(cls, raw_hooks: list[dict[str, Any]] | None) -> "HookManager":
        specs: list[HookSpec] = []
        for item in raw_hooks or []:
            ev = str(item.get("event", "")).strip()
            cmd = str(item.get("command", "")).strip()
            if ev in HOOK_EVENTS and cmd:
                specs.append(
                    HookSpec(
                        event=ev,
                        command=cmd,
                        tool_match=str(item.get("tool_match", "*")),
                        timeout=max(1, min(120, int(item.get("timeout", 15)))),
                        enabled=bool(item.get("enabled", True)),
                    )
                )
        return cls(hooks=specs)

    def add_hook(self, event: str, command: str, tool_match: str = "*", timeout: int = 15) -> HookSpec:
        if event not in HOOK_EVENTS:
            raise ValueError(f"Unknown hook event '{event}'. Valid: {', '.join(sorted(HOOK_EVENTS))}")
        spec = HookSpec(event=event, command=command, tool_match=tool_match, timeout=timeout)
        self.hooks.append(spec)
        return spec

    def matching(self, event: str, tool_name: str = "") -> list[HookSpec]:
        import fnmatch

        out: list[HookSpec] = []
        for h in self.hooks:
            if not h.enabled or h.event != event:
                continue
            if tool_name and h.tool_match != "*" and not fnmatch.fnmatch(tool_name, h.tool_match):
                continue
            out.append(h)
        return out

    async def run(
        self,
        event: str,
        *,
        cwd: Path,
        tool_name: str = "",
        payload: dict[str, Any] | None = None,
    ) -> list[HookResult]:
        """Run all matching hooks; for `pre_tool`, a non-zero exit code signals a block."""
        targets = self.matching(event, tool_name=tool_name)
        if not targets:
            return []

        results: list[HookResult] = []
        env_base = os.environ.copy()
        env_base["LOCALAGENT_HOOK_EVENT"] = event
        env_base["LOCALAGENT_CWD"] = str(cwd)
        if tool_name:
            env_base["LOCALAGENT_TOOL"] = tool_name
        if payload:
            env_base["LOCALAGENT_PAYLOAD"] = json.dumps(payload, ensure_ascii=False)[:8000]

        for h in targets:
            proc = await asyncio.create_subprocess_shell(
                h.command,
                cwd=str(cwd),
                env=env_base,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            timed_out = False
            try:
                out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=h.timeout)
            except TimeoutError:
                timed_out = True
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                await proc.wait()
                out_b, err_b = b"", b"hook timed out"

            rc = proc.returncode if proc.returncode is not None else -1
            blocked = (event == "pre_tool") and (rc != 0)
            results.append(
                HookResult(
                    event=event,
                    command=h.command,
                    exit_code=rc,
                    stdout=out_b.decode("utf-8", errors="replace").strip(),
                    stderr=err_b.decode("utf-8", errors="replace").strip(),
                    blocked=blocked,
                    timed_out=timed_out,
                )
            )
            if blocked:
                break
        return results
