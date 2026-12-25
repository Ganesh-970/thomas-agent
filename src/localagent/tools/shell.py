"""Section 9.3 — Async streaming shell execution, test/build runners, and editor launch."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


def detect_test_command(cwd: Path) -> str | None:
    if (cwd / "pytest.ini").exists() or (cwd / "pyproject.toml").exists():
        return "pytest"
    if (cwd / "package.json").exists():
        try:
            pkg = json.loads((cwd / "package.json").read_text(encoding="utf-8"))
            if "test" in pkg.get("scripts", {}):
                return "npm test"
        except Exception:
            pass
    if (cwd / "Cargo.toml").exists():
        return "cargo test"
    if (cwd / "go.mod").exists():
        return "go test ./..."
    return None


def detect_build_command(cwd: Path) -> str | None:
    if (cwd / "package.json").exists():
        try:
            pkg = json.loads((cwd / "package.json").read_text(encoding="utf-8"))
            if "build" in pkg.get("scripts", {}):
                return "npm run build"
        except Exception:
            pass
    if (cwd / "Cargo.toml").exists():
        return "cargo build"
    if (cwd / "go.mod").exists():
        return "go build ./..."
    if (cwd / "pyproject.toml").exists():
        return "python -m build"
    if (cwd / "Makefile").exists():
        return "make"
    return None


async def _run_streaming_shell(
    ctx: ToolContext,
    command: str,
    cwd: Path,
    timeout: int = 120,
    env: dict[str, str] | None = None,
    tool_name: str = "run_shell",
) -> dict[str, Any]:
    destructive, matched = ctx.permissions.is_destructive_command(command)
    summary = (
        f"DESTRUCTIVE shell command ({matched}): {command[:120]}"
        if destructive
        else f"Run shell command in {cwd.name}: {command[:120]}"
    )
    decision = await ctx.permissions.request_approval(
        tool_name=tool_name,
        summary=summary,
        preview=f"$ {command}\n(cwd: {cwd})",
        preview_kind="command",
        destructive=destructive,
        arguments={"command": command, "cwd": str(cwd)},
    )
    if not decision.approved:
        return {
            "command": command,
            "cwd": str(cwd),
            "approved": False,
            "reason": decision.reason,
            "exit_code": None,
            "stdout": "",
            "stderr": "",
            "elapsed_ms": 0.0,
            "timed_out": False,
            "cancelled": False,
        }

    merged_env = os.environ.copy()
    merged_env["PYTHONUNBUFFERED"] = "1"
    if env:
        merged_env.update({str(k): str(v) for k, v in env.items()})

    t0 = time.perf_counter()
    proc = await asyncio.create_subprocess_shell(
        command,
        cwd=str(cwd),
        env=merged_env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    out_chunks: list[str] = []
    err_chunks: list[str] = []

    async def _pump(stream: asyncio.StreamReader | None, bucket: list[str], stream_name: str) -> None:
        if stream is None:
            return
        while True:
            chunk = await stream.read(4096)
            if not chunk:
                break
            text = chunk.decode("utf-8", errors="replace")
            bucket.append(text)
            await ctx.notify(
                "tool_output_chunk",
                {"tool": tool_name, "stream": stream_name, "chunk": text},
            )

    async def _watch_cancel() -> None:
        await ctx.cancel_event.wait()
        if proc.returncode is None:
            try:
                proc.terminate()
            except ProcessLookupError:
                pass

    pump_out = asyncio.create_task(_pump(proc.stdout, out_chunks, "stdout"))
    pump_err = asyncio.create_task(_pump(proc.stderr, err_chunks, "stderr"))
    cancel_task = asyncio.create_task(_watch_cancel())

    timed_out = False
    cancelled = False
    try:
        await asyncio.wait_for(asyncio.gather(proc.wait(), pump_out, pump_err), timeout=timeout)
    except TimeoutError:
        timed_out = True
        try:
            proc.kill()
        except ProcessLookupError:
            pass
        for t in (pump_out, pump_err):
            if not t.done():
                t.cancel()
        await asyncio.gather(pump_out, pump_err, return_exceptions=True)
        try:
            await asyncio.wait_for(proc.wait(), timeout=2.0)
        except Exception:
            pass
    finally:
        if ctx.cancel_event.is_set():
            cancelled = True
        cancel_task.cancel()
        await asyncio.gather(cancel_task, return_exceptions=True)
        for t in (pump_out, pump_err):
            if not t.done():
                t.cancel()
        await asyncio.gather(pump_out, pump_err, return_exceptions=True)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    # Shell commands may mutate files; clear stale FS cache safely
    ctx.cache.clear()
    return {
        "command": command,
        "cwd": str(cwd),
        "approved": True,
        "exit_code": proc.returncode,
        "stdout": "".join(out_chunks),
        "stderr": "".join(err_chunks),
        "elapsed_ms": round(elapsed_ms, 1),
        "timed_out": timed_out,
        "cancelled": cancelled,
    }


async def tool_run_shell(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    command = str(args["command"])
    raw_cwd = args.get("cwd")
    cwd = resolve_path(str(raw_cwd), ctx.cwd, ctx.allowed_extra_roots).real_path if raw_cwd else ctx.cwd
    timeout = max(1, min(1800, int(args.get("timeout", 120))))
    env = args.get("env")
    return await _run_streaming_shell(ctx, command, cwd, timeout=timeout, env=env, tool_name="run_shell")


async def tool_run_tests(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_cwd = args.get("cwd")
    cwd = resolve_path(str(raw_cwd), ctx.cwd, ctx.allowed_extra_roots).real_path if raw_cwd else ctx.cwd
    cmd = args.get("cmd") or detect_test_command(cwd)
    if not cmd:
        return {"ok": False, "error": "Could not auto-detect test runner. Pass cmd explicitly."}
    res = await _run_streaming_shell(ctx, str(cmd), cwd, timeout=300, tool_name="run_tests")
    res["detected_runner"] = str(cmd)
    return res


async def tool_run_build(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_cwd = args.get("cwd")
    cwd = resolve_path(str(raw_cwd), ctx.cwd, ctx.allowed_extra_roots).real_path if raw_cwd else ctx.cwd
    cmd = args.get("cmd") or detect_build_command(cwd)
    if not cmd:
        return {"ok": False, "error": "Could not auto-detect build command. Pass cmd explicitly."}
    res = await _run_streaming_shell(ctx, str(cmd), cwd, timeout=300, tool_name="run_build")
    res["detected_builder"] = str(cmd)
    return res


async def tool_open_in_editor(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    line = args.get("line")
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.exists():
        raise FileNotFoundError(f"File not found: {raw_path}")

    editor = os.environ.get("EDITOR") or shutil.which("code") or shutil.which("cursor")
    if editor and ("code" in editor.lower() or "cursor" in editor.lower()) and line:
        cmd = [editor, "--goto", f"{target}:{int(line)}"]
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"path": str(target), "line": line, "editor": editor, "launched": True}

    if editor:
        subprocess.Popen([editor, str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"path": str(target), "line": line, "editor": editor, "launched": True}

    sys_name = platform.system()
    if sys_name == "Windows":
        os.startfile(str(target))  # type: ignore[attr-defined]
        return {"path": str(target), "line": line, "editor": "os.startfile", "launched": True}
    opener = "open" if sys_name == "Darwin" else "xdg-open"
    subprocess.Popen([opener, str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"path": str(target), "line": line, "editor": opener, "launched": True}


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="run_shell",
            description="Run a shell command in project root with live streaming output.",
            parameters={
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                    "cwd": {"type": "string"},
                    "timeout": {"type": "integer", "default": 120},
                    "env": {"type": "object"},
                },
                "required": ["command"],
            },
            handler=tool_run_shell,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="run_tests",
            description="Run auto-detected project test suite (pytest, npm test, cargo test, go test).",
            parameters={
                "type": "object",
                "properties": {
                    "cmd": {"type": "string"},
                    "cwd": {"type": "string"},
                },
            },
            handler=tool_run_tests,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="run_build",
            description="Run auto-detected project build command.",
            parameters={
                "type": "object",
                "properties": {
                    "cmd": {"type": "string"},
                    "cwd": {"type": "string"},
                },
            },
            handler=tool_run_build,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="open_in_editor",
            description="Open a file in the user's local editor.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "line": {"type": "integer"},
                },
                "required": ["path"],
            },
            handler=tool_open_in_editor,
            read_only=True,
            parallel_safe=True,
        )
    )
