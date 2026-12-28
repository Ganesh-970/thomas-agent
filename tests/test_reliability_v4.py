"""Comprehensive tests for v0.4.0: 60-task eval benchmark, hardened sandbox isolation, multi-agent deadlock/timeout/retry/checkpoints, and RAG eval/reranking."""

from __future__ import annotations

import asyncio
from pathlib import Path

import aiosqlite

from localagent.eval_benchmark import run_60_task_benchmark
from localagent.os.knowledge_brain import KnowledgeBrainService
from localagent.os.multi_agent import MultiAgentCoordinator, validate_task_graph
from localagent.rag_eval import run_rag_evaluation
from localagent.runtime.migrations import apply_migrations
from localagent.sandbox_policy import SandboxPolicy, build_hardened_docker_args, inspect_command_safety


def test_60_task_benchmark_completes_all() -> None:
    report = asyncio.run(run_60_task_benchmark())
    assert report["tasks_total"] == 60
    assert report["tasks_passed"] == 60
    assert report["completion_rate_pct"] == 100.0
    assert report["tool_selection_rate_pct"] == 100.0
    assert report["recovery_rate_pct"] == 100.0


def test_sandbox_isolation_blocks_escape_network_exhaustion_privilege(tmp_path: Path) -> None:
    pol = SandboxPolicy()
    # Hardened docker args
    args = build_hardened_docker_args(tmp_path, "pytest", policy=pol)
    assert "--network=none" in args
    assert "--read-only" in args
    assert "--cap-drop=ALL" in args
    assert "no-new-privileges" in args
    assert "--pids-limit=64" in args
    assert "--memory=512m" in args

    # Filesystem escape
    assert inspect_command_safety("cat ../../etc/passwd", pol)["allowed"] is False
    # Network access blocked when network_enabled=False
    assert inspect_command_safety("curl https://evil.example", pol)["allowed"] is False
    # Resource exhaustion
    assert inspect_command_safety(":(){ :|:& };:", pol)["allowed"] is False
    # Privilege escalation
    assert inspect_command_safety("sudo rm -rf /tmp/x", pol)["allowed"] is False
    assert inspect_command_safety("docker run --privileged alpine", pol)["allowed"] is False
    # Safe local command allowed
    assert inspect_command_safety("python -m pytest -q", pol)["allowed"] is True


def test_multi_agent_deadlock_timeout_retry_and_checkpoint(tmp_path: Path) -> None:
    # Deadlock / cycle detection
    cyclic = [
        {"key": "a", "role": "research", "depends_on": ["b"]},
        {"key": "b", "role": "architect", "depends_on": ["a"]},
    ]
    v = validate_task_graph(cyclic)
    assert v["valid"] is False
    assert v["has_deadlock"] is True

    async def _go() -> None:
        conn = await aiosqlite.connect(str(tmp_path / "ma4.sqlite"))
        conn.row_factory = aiosqlite.Row
        await apply_migrations(conn)
        try:
            ma = MultiAgentCoordinator(conn)
            # Human checkpoint pause before developer
            r1 = await ma.create_run("Checkpoint test")
            paused = await ma.execute_run(r1["id"], checkpoint_roles={"developer"})
            assert paused["status"] == "awaiting_approval"

            # Timeout handling & retry policy
            r2 = await ma.create_run(
                "Retry test",
                custom_tasks=[{"key": "t1", "role": "developer", "title": "Flaky step", "depends_on": [], "owned_files": []}],
            )
            calls = {"n": 0}

            async def flaky(_task):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise RuntimeError("transient error")
                return {"ok": True, "summary": "recovered on retry"}

            done = await ma.execute_run(r2["id"], executor_fn=flaky, max_retries=2, task_timeout_s=5.0)
            assert done["status"] == "completed"
            assert calls["n"] == 2
        finally:
            await conn.close()

    asyncio.run(_go())


def test_rag_evaluation_and_large_document_indexing(tmp_path: Path) -> None:
    async def _go() -> None:
        conn = await aiosqlite.connect(str(tmp_path / "rag4.sqlite"))
        conn.row_factory = aiosqlite.Row
        await apply_migrations(conn)
        try:
            brain = KnowledgeBrainService(conn)
            res = await run_rag_evaluation(brain)
            assert res["recall_at_2"] >= 0.9
            assert res["citation_correctness_pct"] >= 90.0
            assert res["large_doc_chunks"] > 100
        finally:
            await conn.close()

    asyncio.run(_go())
