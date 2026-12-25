"""Tests for atomic multi-file apply_patch and unique edit_file enforcement."""

from __future__ import annotations

import pytest

from localagent.config import LocalAgentConfig
from localagent.runtime.cache import SessionCache
from localagent.runtime.modes import AgentMode
from localagent.runtime.permissions import PermissionManager
from localagent.tools.diff_utils import apply_exact_replace, build_unified_diff
from localagent.tools.registry import ToolContext, build_default_registry


def test_exact_replace_uniqueness():
    with pytest.raises(ValueError, match="2 locations"):
        apply_exact_replace("foo bar foo", "foo", "baz", replace_all=False)
    out, n = apply_exact_replace("foo bar foo", "foo", "baz", replace_all=True)
    assert out == "baz bar baz" and n == 2


@pytest.mark.asyncio
async def test_apply_patch_multi_file_atomic(tmp_path):
    (tmp_path / "one.txt").write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    (tmp_path / "two.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    diff = (
        build_unified_diff("alpha\nbeta\ngamma\n", "alpha\nBETA\ngamma\n", "one.txt")
        + build_unified_diff("one\ntwo\nthree\n", "one\nTWO\nthree\n", "two.txt")
    )

    cfg = LocalAgentConfig()
    pm = PermissionManager(cfg, auto_approve=True)
    ctx = ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=SessionCache(), permissions=pm)
    reg = build_default_registry(include_media=False)

    res = await reg.execute_one(ctx, "apply_patch", {"diff": diff})
    assert res["ok"] is True
    assert (tmp_path / "one.txt").read_text(encoding="utf-8") == "alpha\nBETA\ngamma\n"
    assert (tmp_path / "two.txt").read_text(encoding="utf-8") == "one\nTWO\nthree\n"

    # Bad patch must leave files untouched
    bad_diff = build_unified_diff("alpha\nWRONG\ngamma\n", "alpha\nX\ngamma\n", "one.txt")
    bad_res = await reg.execute_one(ctx, "apply_patch", {"diff": bad_diff})
    assert bad_res["ok"] is False
    assert (tmp_path / "one.txt").read_text(encoding="utf-8") == "alpha\nBETA\ngamma\n"
