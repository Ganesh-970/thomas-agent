"""Automated end-to-end integration tests for autonomous coding, error recovery, and multi-agent coordination."""

from __future__ import annotations

import asyncio
from pathlib import Path

import aiosqlite

from localagent.os.multi_agent import MultiAgentCoordinator
from localagent.os.pr_reviewer import PRReviewerService
from localagent.runtime.migrations import apply_migrations


def test_full_autonomous_demo_script(tmp_path: Path) -> None:
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from scripts.run_autonomous_demo import run_live_demo

    trace = asyncio.run(run_live_demo(work_root=tmp_path))
    assert trace["ok"] is True
    assert trace["project_status"] == "completed"
    assert trace["pr_findings_count"] >= 2
    assert len(trace["multiagent_tasks"]) == 6
    assert len(trace["multiagent_messages"]) >= 12


def test_pr_patch_auto_reverts_on_syntax_error(tmp_path: Path) -> None:
    async def _go() -> None:
        conn = await aiosqlite.connect(str(tmp_path / "t.sqlite"))
        conn.row_factory = aiosqlite.Row
        await apply_migrations(conn)
        try:
            src = tmp_path / "bad.py"
            original = "def foo():\n    if x == None:\n        return 1\n"
            src.write_text(original, encoding="utf-8")
            rev_svc = PRReviewerService(conn, tmp_path / "bak")
            # Insert a deliberately syntax-breaking patch
            await conn.execute(
                "INSERT INTO pr_reviews (id, repo, title, status, created_at) VALUES ('r1','local','t','completed',0)"
            )
            await conn.execute(
                """
                INSERT INTO pr_findings (id, review_id, file, line, severity, category, confidence, problem, why_it_matters, suggested_fix, patch_diff, applied)
                VALUES ('f1','r1','bad.py',2,'Low','bug','high','p','w','s','--- a/bad.py\n+++ b/bad.py\n@@ -2,1 +2,1 @@\n-    if x == None:\n+    if x is (:\n',0)
                """
            )
            await conn.commit()
            try:
                await rev_svc.apply_finding_patch("f1", tmp_path)
                raise AssertionError("Should reject syntax-breaking patch")
            except ValueError as exc:
                assert "syntax error" in str(exc).lower()
            # Original file MUST remain intact!
            assert src.read_text(encoding="utf-8") == original
        finally:
            await conn.close()

    asyncio.run(_go())


def test_multi_agent_failure_blocks_downstream_tasks(tmp_path: Path) -> None:
    async def _go() -> None:
        conn = await aiosqlite.connect(str(tmp_path / "ma.sqlite"))
        conn.row_factory = aiosqlite.Row
        await apply_migrations(conn)
        try:
            ma = MultiAgentCoordinator(conn)
            run = await ma.create_run("Failure recovery test")

            async def _fail_dev(task):
                if task["agent_role"] == "developer":
                    return {"ok": False, "error": "Simulated build error"}
                return {"ok": True, "summary": "OK"}

            final = await ma.execute_run(run["id"], executor_fn=_fail_dev)
            assert final["status"] == "blocked"
            statuses = {t["agent_role"]: t["status"] for t in final["tasks"]}
            assert statuses["developer"] == "failed"
            assert statuses["tester"] == "pending"  # downstream blocked, never lied as done!
        finally:
            await conn.close()

    asyncio.run(_go())
