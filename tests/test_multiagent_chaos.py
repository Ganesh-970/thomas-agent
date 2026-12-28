"""Chaos & reliability tests for all 5 hard multi-agent failure scenarios."""

from __future__ import annotations

import asyncio
from pathlib import Path

import aiosqlite

from localagent.os.multi_agent import MultiAgentCoordinator
from localagent.runtime.migrations import apply_migrations


def _setup_conn(tmp_path: Path):
    async def _open():
        conn = await aiosqlite.connect(str(tmp_path / "chaos.sqlite"))
        conn.row_factory = aiosqlite.Row
        await apply_migrations(conn)
        return conn
    return _open()


def test_agent_crash_halfway_recovers_without_corruption(tmp_path: Path) -> None:
    async def _go() -> None:
        conn = await _setup_conn(tmp_path)
        try:
            ma = MultiAgentCoordinator(conn)
            r = await ma.create_run("Crash recovery")
            calls = {"dev": 0}

            async def _crash_once(task):
                if task["agent_role"] == "developer":
                    calls["dev"] += 1
                    if calls["dev"] <= 2:
                        raise RuntimeError("Simulated hard crash")
                return {"ok": True, "summary": "ok"}

            failed = await ma.execute_run(r["id"], executor_fn=_crash_once, max_retries=1)
            assert failed["status"] in {"failed", "blocked"}
            # Now recover via retry_failed_tasks!
            recovered = await ma.retry_failed_tasks(r["id"], executor_fn=lambda _t: _ok())
            assert recovered["status"] == "completed"
        finally:
            await conn.close()

    async def _ok():
        return {"ok": True, "summary": "recovered"}

    asyncio.run(_go())


def test_two_agents_cannot_edit_same_file_simultaneously(tmp_path: Path) -> None:
    async def _go() -> None:
        conn = await _setup_conn(tmp_path)
        try:
            ma = MultiAgentCoordinator(conn)
            r = await ma.create_run(
                "Lock conflict test",
                custom_tasks=[
                    {"key": "t1", "role": "developer", "title": "Edit shared.py A", "depends_on": [], "owned_files": ["shared.py"]},
                    {"key": "t2", "role": "developer", "title": "Edit shared.py B", "depends_on": [], "owned_files": ["shared.py"]},
                ],
            )
            # First run acquires lock for t1 only; t2 waits cleanly instead of corrupting shared.py
            assert ma._acquire_locks("t1", ["shared.py"]) is True
            assert ma._acquire_locks("t2", ["shared.py"]) is False
            ma._release_locks("t1")
            assert ma._acquire_locks("t2", ["shared.py"]) is True
            ma._release_locks("t2")
        finally:
            await conn.close()

    asyncio.run(_go())


def test_dependency_failure_blocks_downstream_cleanly(tmp_path: Path) -> None:
    async def _go() -> None:
        conn = await _setup_conn(tmp_path)
        try:
            ma = MultiAgentCoordinator(conn)
            r = await ma.create_run("Dep failure")

            async def _fail_arch(task):
                if task["agent_role"] == "architect":
                    return {"ok": False, "error": "Arch failed"}
                return {"ok": True, "summary": "ok"}

            res = await ma.execute_run(r["id"], executor_fn=_fail_arch, max_retries=0)
            assert res["status"] == "blocked"
            st = {t["agent_role"]: t["status"] for t in res["tasks"]}
            assert st["architect"] == "failed"
            assert st["developer"] == "pending"
        finally:
            await conn.close()

    asyncio.run(_go())


def test_model_timeout_handled_cleanly(tmp_path: Path) -> None:
    async def _go() -> None:
        conn = await _setup_conn(tmp_path)
        try:
            ma = MultiAgentCoordinator(conn)
            r = await ma.create_run(
                "Timeout test",
                custom_tasks=[{"key": "slow", "role": "research", "title": "Hung model", "depends_on": [], "owned_files": []}],
            )

            async def _hang(_task):
                await asyncio.sleep(3.0)
                return {"ok": True}

            res = await ma.execute_run(r["id"], executor_fn=_hang, task_timeout_s=0.05, max_retries=0)
            assert res["status"] == "failed"
            assert "Timed out" in res["tasks"][0]["error_text"]
        finally:
            await conn.close()

    asyncio.run(_go())


def test_user_cancel_ongoing_workflow(tmp_path: Path) -> None:
    async def _go() -> None:
        conn = await _setup_conn(tmp_path)
        try:
            ma = MultiAgentCoordinator(conn)
            r = await ma.create_run("Cancel test")
            ma.cancel_run(r["id"])
            res = await ma.execute_run(r["id"])
            assert res["status"] == "cancelled"
        finally:
            await conn.close()

    asyncio.run(_go())
