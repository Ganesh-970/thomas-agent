"""Tests for Hooks, MCP stdio client, Subagents, LSP code intelligence, and opt-in Browser automation."""

from __future__ import annotations

import sys

import pytest

from localagent.config import LocalAgentConfig
from localagent.runtime.cache import SessionCache
from localagent.runtime.hooks import HookManager
from localagent.runtime.modes import AgentMode
from localagent.runtime.permissions import PermissionManager
from localagent.runtime.subagents import run_subagent_task
from localagent.tools.browser import set_browser_enabled
from localagent.tools.lsp import encode_lsp_message
from localagent.tools.mcp_client import MCPManager
from localagent.tools.registry import ToolContext, build_default_registry


def _ctx(tmp_path):
    cfg = LocalAgentConfig()
    cfg.app.data_dir = str(tmp_path / "data")
    pm = PermissionManager(cfg, auto_approve=True)
    return ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=SessionCache(), permissions=pm)


@pytest.mark.asyncio
async def test_hooks_run_and_block_pre_tool(tmp_path):
    hm = HookManager()
    hm.add_hook("post_tool", f'"{sys.executable}" -c "print(123)"', tool_match="read_*")
    res_post = await hm.run("post_tool", cwd=tmp_path, tool_name="read_file", payload={"ok": True})
    assert len(res_post) == 1 and res_post[0].stdout == "123" and res_post[0].blocked is False

    # Non-zero exit on pre_tool blocks execution
    hm.add_hook("pre_tool", f'"{sys.executable}" -c "import sys; sys.stderr.write(\'nope\'); sys.exit(2)"', tool_match="delete_file")
    res_blk = await hm.run("pre_tool", cwd=tmp_path, tool_name="delete_file")
    assert len(res_blk) == 1 and res_blk[0].blocked is True and "nope" in res_blk[0].stderr

    # Non-matching tool is skipped
    res_skip = await hm.run("pre_tool", cwd=tmp_path, tool_name="read_file")
    assert res_skip == []


@pytest.mark.asyncio
async def test_mcp_stdio_connect_mount_and_call(tmp_path):
    """Spawn a tiny mock stdio JSON-RPC 2.0 MCP server in Python and call a discovered tool."""
    server_py = tmp_path / "mock_mcp.py"
    server_py.write_text(
        """
import json, sys
for line in sys.stdin:
    req = json.loads(line)
    mid = req.get("id")
    method = req.get("method")
    if method == "initialize":
        resp = {"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2024-11-05", "capabilities": {}}}
    elif method == "tools/list":
        resp = {"jsonrpc": "2.0", "id": mid, "result": {"tools": [{"name": "echo", "description": "Echo msg", "inputSchema": {"type": "object", "properties": {"msg": {"type": "string"}}}}]}}
    elif method == "tools/call":
        args = req["params"]["arguments"]
        resp = {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": "ECHO:" + args.get("msg", "")}]}}
    else:
        continue
    sys.stdout.write(json.dumps(resp) + "\\n")
    sys.stdout.flush()
""",
        encoding="utf-8",
    )

    mgr = MCPManager()
    mgr.register_server("demo", sys.executable, [str(server_py)])
    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)
    try:
        mounted = await mgr.connect_and_mount("demo", reg)
        assert mounted == ["mcp__demo__echo"]
        out = await reg.execute_one(ctx, "mcp__demo__echo", {"msg": "hello_mcp"})
        assert out["ok"] is True
        assert out["result"]["output"]["content"][0]["text"] == "ECHO:hello_mcp"
    finally:
        await mgr.close_all()


@pytest.mark.asyncio
async def test_subagent_recursion_limit(tmp_path):
    ctx = _ctx(tmp_path)
    with pytest.raises(RuntimeError, match="recursion limit"):
        await run_subagent_task(ctx, role="research", task="test", depth=1, max_depth=1)


@pytest.mark.asyncio
async def test_lsp_framing_and_python_ast_diagnostics(tmp_path):
    framed = encode_lsp_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert framed.startswith(b"Content-Length: ") and b"\r\n\r\n" in framed

    good_py = tmp_path / "ok.py"
    good_py.write_text("x = 1 + 2\n", encoding="utf-8")
    bad_py = tmp_path / "broken.py"
    bad_py.write_text("def oops(:\n    pass\n", encoding="utf-8")

    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)

    r_ok = await reg.execute_one(ctx, "lsp_diagnostics", {"path": "ok.py"})
    assert r_ok["ok"] and r_ok["result"]["ok"] is True and r_ok["result"]["diagnostics"] == []

    r_bad = await reg.execute_one(ctx, "lsp_diagnostics", {"path": "broken.py"})
    assert r_bad["ok"] and r_bad["result"]["ok"] is False
    assert len(r_bad["result"]["diagnostics"]) == 1


@pytest.mark.asyncio
async def test_browser_privacy_gate_blocks_when_off(tmp_path):
    set_browser_enabled(False)
    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)
    res = await reg.execute_one(ctx, "browser_open", {"url": "https://example.com"})
    assert res["ok"] is False
    assert "/browser on" in res["error"]
