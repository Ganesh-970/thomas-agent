"""Tests for Section 9.1, 9.2, and 9.4 filesystem, editing, caching, and project awareness tools."""

from __future__ import annotations

import pytest

from localagent.config import LocalAgentConfig
from localagent.runtime.cache import SessionCache
from localagent.runtime.modes import AgentMode
from localagent.runtime.permissions import ApprovalDecision, PermissionManager
from localagent.tools.registry import ToolContext, build_default_registry


def _make_ctx(tmp_path, mode=AgentMode.NORMAL, auto_approve=True):
    cfg = LocalAgentConfig()
    pm = PermissionManager(cfg, auto_approve=auto_approve)
    pm.set_handler(lambda req: _async_val(ApprovalDecision(approved=True, typed_confirmation="CONFIRM")))
    return ToolContext(cfg=cfg, cwd=tmp_path, mode=mode, cache=SessionCache(), permissions=pm)


async def _async_val(v):
    return v


@pytest.mark.asyncio
async def test_all_section9_tools_registered():
    reg = build_default_registry(include_media=False)
    names = set(reg.names())
    expected = {
        "list_dir", "read_file", "file_info", "find_files", "search_code", "tree",
        "write_file", "edit_file", "apply_patch", "create_file", "delete_file",
        "move_file", "copy_file", "mkdir", "make_dir",
        "run_shell", "run_tests", "run_build", "open_in_editor",
        "get_cwd", "set_cwd", "project_scan", "grep_project", "read_multiple",
        "git_status", "git_diff", "git_log", "git_branch_list", "git_checkout",
        "git_create_branch", "git_add", "git_commit", "git_stash", "git_stash_pop",
    }
    assert expected.issubset(names)


@pytest.mark.asyncio
async def test_read_write_edit_search_cache(tmp_path):
    reg = build_default_registry(include_media=False)
    ctx = _make_ctx(tmp_path)

    # Create & read
    res = await reg.execute_one(ctx, "create_file", {"path": "hello.py", "content": "def greet():\n    return 'hi'\n"})
    assert res["ok"] and res["result"]["created"] is True

    # Duplicate create fails
    dup = await reg.execute_one(ctx, "create_file", {"path": "hello.py", "content": "x"})
    assert dup["ok"] is False

    # Read cold + cached
    r1 = await reg.execute_one(ctx, "read_file", {"path": "hello.py"})
    assert r1["ok"] and "return 'hi'" in r1["result"]["raw_content"]
    r2 = await reg.execute_one(ctx, "read_file", {"path": "hello.py"})
    assert r2["ok"] and ctx.cache.hits >= 1

    # Edit file unique match
    ed = await reg.execute_one(ctx, "edit_file", {"path": "hello.py", "old_string": "'hi'", "new_string": "'hello'"})
    assert ed["ok"] and ed["result"]["replacements"] == 1
    assert "-    return 'hi'" in ed["result"]["diff"]

    # Search code
    sc = await reg.execute_one(ctx, "grep_project", {"query": "hello"})
    assert sc["ok"] and sc["result"]["total"] >= 1

    # Copy, move, mkdir, delete
    await reg.execute_one(ctx, "make_dir", {"path": "sub/dir"})
    cp = await reg.execute_one(ctx, "copy_file", {"src": "hello.py", "dst": "sub/dir/hello_copy.py"})
    assert cp["ok"]
    mv = await reg.execute_one(ctx, "move_file", {"src": "sub/dir/hello_copy.py", "dst": "moved.py"})
    assert mv["ok"]
    dl = await reg.execute_one(ctx, "delete_file", {"path": "moved.py"})
    assert dl["ok"] and dl["result"]["deleted"] is True

    # Batch parallel read_multiple
    await reg.execute_one(ctx, "write_file", {"path": "a.txt", "content": "AAA"})
    await reg.execute_one(ctx, "write_file", {"path": "b.txt", "content": "BBB"})
    bm = await reg.execute_one(ctx, "read_multiple", {"paths": ["a.txt", "b.txt"]})
    assert bm["ok"] and bm["result"]["files"]["a.txt"]["content"] == "AAA"
    assert bm["result"]["files"]["b.txt"]["content"] == "BBB"

    # Tree & list_dir & file_info & find_files
    tr = await reg.execute_one(ctx, "tree", {"max_depth": 2})
    assert tr["ok"] and "hello.py" in tr["result"]["tree_text"]
    ff = await reg.execute_one(ctx, "find_files", {"pattern": "*.py"})
    assert ff["ok"] and "hello.py" in ff["result"]["matches"]
    fi = await reg.execute_one(ctx, "file_info", {"path": "hello.py"})
    assert fi["ok"] and fi["result"]["language"] == "python"


@pytest.mark.asyncio
async def test_plan_mode_blocks_writes(tmp_path):
    reg = build_default_registry(include_media=False)
    ctx = _make_ctx(tmp_path, mode=AgentMode.PLAN)
    res = await reg.execute_one(ctx, "write_file", {"path": "blocked.txt", "content": "no"})
    assert res["ok"] is False
    assert "Plan Mode" in res["error"]
