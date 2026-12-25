"""Docker sandboxing: execute untrusted commands in an isolated --network=none container."""

from __future__ import annotations

import asyncio
import shutil
import time
from typing import Any

from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


def docker_available() -> bool:
    return bool(shutil.which("docker"))


async def tool_sandbox_status(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    avail = docker_available()
    return {"docker_installed": avail, "default_image": "python:3.12-slim", "network": "none"}


async def tool_sandbox_run(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    command = str(args["command"])
    image = str(args.get("image", "python:3.12-slim"))
    timeout = max(5, min(300, int(args.get("timeout", 60))))
    if not docker_available():
        raise RuntimeError("Docker CLI is not installed or not on PATH. Install Docker Desktop to use sandbox_run.")

    preview = f"docker run --rm --network=none --cpus=2 --memory=1g -v {ctx.cwd}:/work -w /work {image} sh -c {command!r}"
    decision = await ctx.permissions.request_approval(
        tool_name="sandbox_run",
        summary=f"Run isolated Docker command in {image} (network=none)",
        preview=preview,
        preview_kind="command",
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}

    t0 = time.perf_counter()
    proc = await asyncio.create_subprocess_exec(
        "docker", "run", "--rm", "--network=none", "--cpus=2", "--memory=1g",
        "-v", f"{ctx.cwd}:/work", "-w", "/work", image, "sh", "-c", command,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        timed_out = False
    except TimeoutError:
        timed_out = True
        proc.kill()
        await proc.wait()
        out, err = b"", b"sandbox command timed out"

    return {
        "image": image,
        "command": command,
        "exit_code": proc.returncode,
        "stdout": out.decode("utf-8", errors="replace"),
        "stderr": err.decode("utf-8", errors="replace"),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
        "timed_out": timed_out,
        "approved": True,
    }


def register_all(reg: ToolRegistry) -> None:
    reg.register(ToolSpec(name="sandbox_status", description="Check whether Docker sandboxing is available.", parameters={"type": "object", "properties": {}}, handler=tool_sandbox_status, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="sandbox_run", description="Execute a command inside an isolated --network=none Docker container.", parameters={"type": "object", "properties": {"command": {"type": "string"}, "image": {"type": "string", "default": "python:3.12-slim"}, "timeout": {"type": "integer", "default": 60}}, "required": ["command"]}, handler=tool_sandbox_run, read_only=False, parallel_safe=False))
