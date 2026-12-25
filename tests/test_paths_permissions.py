"""Tests for workspace path resolution, symlinks, approval gate, and destructive confirmation."""

from __future__ import annotations

import pytest

from localagent.config import LocalAgentConfig
from localagent.runtime.permissions import ApprovalDecision, ApprovalRequest, PermissionManager
from localagent.tools.paths import resolve_path


def test_resolve_path_within_and_outside(tmp_path):
    inside = tmp_path / "src" / "main.py"
    inside.parent.mkdir(parents=True)
    inside.write_text("print(1)", encoding="utf-8")

    rp_in = resolve_path("src/main.py", tmp_path)
    assert rp_in.within_root is True
    assert rp_in.real_path == inside.resolve()

    rp_out = resolve_path("../outside.txt", tmp_path)
    assert rp_out.within_root is False


@pytest.mark.asyncio
async def test_destructive_requires_typed_confirm():
    cfg = LocalAgentConfig()
    pm = PermissionManager(cfg, auto_approve=True)

    is_dest, match = pm.is_destructive_command("rm -rf /tmp/something")
    assert is_dest is True
    assert match is not None

    is_dest_win, _ = pm.is_destructive_command("Remove-Item -Recurse -Force foo")
    assert is_dest_win is True

    is_dest_git, _ = pm.is_destructive_command("git reset --hard HEAD~1")
    assert is_dest_git is True

    async def deny_wrong_phrase(req: ApprovalRequest) -> ApprovalDecision:
        assert req.destructive is True
        assert req.confirm_phrase == "CONFIRM"
        return ApprovalDecision(approved=True, typed_confirmation="yes")

    pm.set_handler(deny_wrong_phrase)
    dec = await pm.request_approval(
        tool_name="run_shell",
        summary="danger",
        preview="rm -rf /",
        destructive=True,
    )
    assert dec.approved is False
    assert "CONFIRM" in dec.reason

    async def allow_right_phrase(req: ApprovalRequest) -> ApprovalDecision:
        return ApprovalDecision(approved=True, typed_confirmation="CONFIRM")

    pm.set_handler(allow_right_phrase)
    dec2 = await pm.request_approval(
        tool_name="run_shell",
        summary="danger",
        preview="rm -rf build",
        destructive=True,
    )
    assert dec2.approved is True
