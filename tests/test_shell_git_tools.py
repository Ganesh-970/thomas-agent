"""Tests for streaming shell execution, project scan, and git tools."""

from __future__ import annotations

import subprocess

import pytest

from localagent.config import LocalAgentConfig
from localagent.runtime.cache import SessionCache
from localagent.runtime.modes import AgentMode
from localagent.runtime.permissions import PermissionManager
from localagent.tools.registry import ToolContext, build_default_registry


@pytest.mark.asyncio
async def test_shell_streaming_and_git_workflow(tmp_path):
    cfg = LocalAgentConfig()
    pm = PermissionManager(cfg, auto_approve=True)
    chunks: list[str] = []

    async def _emit(evt):
        if evt.kind == "tool_output_chunk":
            chunks.append(evt.data["chunk"])

    ctx = ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=SessionCache(), permissions=pm, emit=_emit)
    reg = build_default_registry(include_media=False)

    sh = await reg.execute_one(ctx, "run_shell", {"command": "echo stream_hello"})
    assert sh["ok"] and sh["result"]["exit_code"] == 0
    assert "stream_hello" in sh["result"]["stdout"]
    assert "".join(chunks).strip() != ""

    # Initialize a tiny git repo and exercise git tools
    subprocess.check_call(["git", "init"], cwd=str(tmp_path), stdout=subprocess.DEVNULL)
    subprocess.check_call(["git", "config", "user.email", "test@local.dev"], cwd=str(tmp_path))
    subprocess.check_call(["git", "config", "user.name", "Local Test"], cwd=str(tmp_path))
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")

    scan = await reg.execute_one(ctx, "project_scan", {})
    assert scan["ok"] and "python" in scan["result"]["languages"]
    assert scan["result"]["git"]["is_repo"] is True

    st = await reg.execute_one(ctx, "git_status", {})
    assert st["ok"] and "pyproject.toml" in st["result"]["untracked"]

    add = await reg.execute_one(ctx, "git_add", {"paths": ["pyproject.toml"]})
    assert add["ok"]
    cm = await reg.execute_one(ctx, "git_commit", {"message": "init commit"})
    assert cm["ok"] and cm["result"]["commit_hash"]

    log = await reg.execute_one(ctx, "git_log", {"limit": 5})
    assert log["ok"] and log["result"]["commits"][0]["subject"] == "init commit"

    br = await reg.execute_one(ctx, "git_create_branch", {"name": "feature-x"})
    assert br["ok"]
    bl = await reg.execute_one(ctx, "git_branch_list", {})
    assert bl["ok"] and bl["result"]["current"] == "feature-x"
