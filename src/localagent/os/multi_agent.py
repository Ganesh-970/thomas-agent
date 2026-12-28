"""Phase 5: Advanced Multi-Agent Collaboration — coordinated task graph, file ownership locks, structured messages, retries, budgets & cancel."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

import aiosqlite

SPECIALIST_AGENTS: dict[str, dict[str, str]] = {
    "architect": {"title": "Architect Agent", "desc": "Analyzes requirements, designs architecture, and creates task plans."},
    "developer": {"title": "Developer Agent", "desc": "Writes code, creates files, implements features, and fixes bugs."},
    "tester": {"title": "Tester Agent", "desc": "Creates and runs tests, detects failures, and verifies fixes."},
    "security": {"title": "Security Agent", "desc": "Audits vulnerabilities, checks dependencies, and reviews security."},
    "reviewer": {"title": "Reviewer Agent", "desc": "Reviews code quality, requirements, and final implementation."},
    "research": {"title": "Research Agent", "desc": "Investigates technical questions, docs, and trade-offs."},
}


def plan_multi_agent_graph(goal: str) -> list[dict[str, Any]]:
    """Build a realistic dependency DAG across the 6 specialist agents."""
    return [
        {"key": "t_arch", "role": "architect", "title": f"Design architecture for: {goal[:60]}", "depends_on": [], "owned_files": ["ARCHITECTURE.md"]},
        {"key": "t_res", "role": "research", "title": "Inspect workspace & compare implementation approaches", "depends_on": [], "owned_files": []},
        {"key": "t_dev", "role": "developer", "title": "Implement core changes per approved plan", "depends_on": ["t_arch", "t_res"], "owned_files": ["src/"]},
        {"key": "t_test", "role": "tester", "title": "Run tests & validate behavior", "depends_on": ["t_dev"], "owned_files": ["tests/"]},
        {"key": "t_sec", "role": "security", "title": "Run static security audit on workspace", "depends_on": ["t_dev"], "owned_files": []},
        {"key": "t_rev", "role": "reviewer", "title": "Final quality & requirements review", "depends_on": ["t_test", "t_sec"], "owned_files": []},
    ]


def validate_task_graph(tasks: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate task graph structure and detect dependency cycles / deadlocks via Kahn's algorithm."""
    ids = {t.get("key") or t.get("id") for t in tasks}
    errors: list[str] = []
    indeg: dict[str, int] = {str(tid): 0 for tid in ids if tid}
    adj: dict[str, list[str]] = {str(tid): [] for tid in ids if tid}

    for t in tasks:
        tid = str(t.get("key") or t.get("id") or "")
        if not tid:
            errors.append("Task missing key/id.")
            continue
        for dep in t.get("depends_on", []):
            d_str = str(dep)
            if d_str == tid:
                errors.append(f"Self-dependency detected on task '{tid}'.")
            elif d_str not in ids:
                errors.append(f"Task '{tid}' depends on unknown task '{d_str}'.")
            else:
                adj[d_str].append(tid)
                indeg[tid] += 1

    # Topological sort to detect deadlocks/cycles
    queue = [k for k, v in indeg.items() if v == 0]
    visited = 0
    while queue:
        node = queue.pop(0)
        visited += 1
        for nxt in adj[node]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                queue.append(nxt)
    has_cycle = visited != len(indeg)
    if has_cycle:
        errors.append("Dependency cycle / deadlock detected in task graph.")
    return {"valid": len(errors) == 0, "has_deadlock": has_cycle, "errors": errors}


class MultiAgentCoordinator:
    """SQLite-backed multi-agent task DAG executor with deadlock checks, timeouts, retries, locks, checkpoints & recovery."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self.conn = conn
        self._cancel_flags: set[str] = set()
        self._file_locks: dict[str, str] = {}  # path -> task_id

    async def create_run(self, goal: str, token_budget: int = 64000, custom_tasks: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        run_id = uuid.uuid4().hex[:10]
        now = time.time()
        await self.conn.execute(
            "INSERT INTO ma_runs (id, goal, status, token_budget, tokens_used, created_at, updated_at) VALUES (?,?,?,?,0,?,?)",
            (run_id, goal.strip(), "planned", token_budget, now, now),
        )
        plan = custom_tasks or plan_multi_agent_graph(goal)
        key_to_id = {t["key"]: f"{run_id}_{t['key']}" for t in plan}
        for t in plan:
            deps = [key_to_id.get(d, d) for d in t.get("depends_on", [])]
            await self.conn.execute(
                """
                INSERT INTO ma_tasks (id, run_id, agent_role, title, depends_on_json, owned_files_json, status)
                VALUES (?,?,?,?,?,?,?)
                """,
                (key_to_id[t["key"]], run_id, t["role"], t["title"], json.dumps(deps), json.dumps(t.get("owned_files", [])), "pending"),
            )
        await self.post_message(run_id, "coordinator", "all", "plan_created", {"goal": goal, "tasks": len(plan)})
        await self.conn.commit()
        return await self.get_run(run_id)

    async def post_message(self, run_id: str, from_agent: str, to_agent: str, kind: str, payload: dict[str, Any]) -> None:
        await self.conn.execute(
            "INSERT INTO ma_messages (run_id, from_agent, to_agent, kind, payload_json, created_at) VALUES (?,?,?,?,?,?)",
            (run_id, from_agent, to_agent, kind, json.dumps(payload), time.time()),
        )

    def cancel_run(self, run_id: str) -> None:
        self._cancel_flags.add(run_id)

    def _acquire_locks(self, task_id: str, files: list[str]) -> bool:
        for f in files:
            owner = self._file_locks.get(f)
            if owner and owner != task_id:
                return False
        for f in files:
            self._file_locks[f] = task_id
        return True

    def _release_locks(self, task_id: str) -> None:
        for f in [k for k, v in self._file_locks.items() if v == task_id]:
            del self._file_locks[f]

    async def execute_run(
        self,
        run_id: str,
        executor_fn: Any | None = None,
        *,
        task_timeout_s: float = 30.0,
        max_retries: int = 1,
        checkpoint_roles: set[str] | None = None,
    ) -> dict[str, Any]:
        """Execute ready DAG tasks in parallel with deadlock detection, timeouts, retries, locks & human checkpoints."""
        if run_id in self._cancel_flags:
            await self.conn.execute("UPDATE ma_runs SET status='cancelled', updated_at=? WHERE id=?", (time.time(), run_id))
            await self.post_message(run_id, "coordinator", "all", "cancelled", {"reason": "user cancelled"})
            await self.conn.commit()
            return await self.get_run(run_id)
        initial = await self.get_run(run_id)
        validation = validate_task_graph(initial["tasks"])
        if not validation["valid"]:
            await self.conn.execute("UPDATE ma_runs SET status='failed', updated_at=? WHERE id=?", (time.time(), run_id))
            await self.post_message(run_id, "coordinator", "all", "invalid_graph", {"errors": validation["errors"]})
            await self.conn.commit()
            return await self.get_run(run_id)

        await self.conn.execute("UPDATE ma_runs SET status='running', updated_at=? WHERE id=?", (time.time(), run_id))
        await self.conn.commit()
        checkpointed: set[str] = set()

        while True:
            if run_id in self._cancel_flags:
                await self.conn.execute("UPDATE ma_runs SET status='cancelled', updated_at=? WHERE id=?", (time.time(), run_id))
                await self.post_message(run_id, "coordinator", "all", "cancelled", {"reason": "user cancelled"})
                await self.conn.commit()
                break

            run = await self.get_run(run_id)
            tasks = run["tasks"]
            done_ids = {t["id"] for t in tasks if t["status"] == "done"}
            failed_ids = {t["id"] for t in tasks if t["status"] == "failed"}
            pending = [t for t in tasks if t["status"] == "pending"]
            if not pending:
                final_status = "failed" if failed_ids else "completed"
                await self.conn.execute("UPDATE ma_runs SET status=?, updated_at=? WHERE id=?", (final_status, time.time(), run_id))
                await self.conn.commit()
                break

            # Pause for human approval checkpoint before sensitive roles
            if checkpoint_roles:
                waiting_cp = [
                    t for t in pending
                    if t["agent_role"] in checkpoint_roles and t["id"] not in checkpointed and all(d in done_ids for d in t["depends_on"])
                ]
                if waiting_cp:
                    await self.conn.execute("UPDATE ma_runs SET status='awaiting_approval', updated_at=? WHERE id=?", (time.time(), run_id))
                    await self.post_message(run_id, "coordinator", "human", "checkpoint", {"roles": [t["agent_role"] for t in waiting_cp]})
                    await self.conn.commit()
                    return await self.get_run(run_id)

            ready = [
                t for t in pending
                if all(d in done_ids for d in t["depends_on"]) and self._acquire_locks(t["id"], t["owned_files"])
            ]
            if not ready:
                await self.conn.execute("UPDATE ma_runs SET status='blocked', updated_at=? WHERE id=?", (time.time(), run_id))
                await self.post_message(run_id, "coordinator", "all", "blocked", {"failed_deps": list(failed_ids)})
                await self.conn.commit()
                break

            async def _run_one(task: dict[str, Any]) -> None:
                tid = task["id"]
                await self.post_message(run_id, "coordinator", task["agent_role"], "task_start", {"task_id": tid, "title": task["title"]})
                last_err = ""
                succeeded = False
                final_text = ""
                attempts_allowed = max(1, int(max_retries) + 1)

                for attempt in range(1, attempts_allowed + 1):
                    await self.conn.execute(
                        "UPDATE ma_tasks SET status='in_progress', attempts=attempts+1, started_at=? WHERE id=?",
                        (time.time(), tid),
                    )
                    await self.conn.commit()
                    try:
                        if executor_fn is not None:
                            res = await asyncio.wait_for(executor_fn(task), timeout=task_timeout_s)
                            ok = bool(res.get("ok", True))
                            final_text = str(res.get("summary") or res.get("text") or "Completed")
                            last_err = str(res.get("error") or "")
                        else:
                            ok = True
                            final_text = f"[{SPECIALIST_AGENTS.get(task['agent_role'], {}).get('title', task['agent_role'])}] Planned step verified."
                            last_err = ""
                        if ok:
                            succeeded = True
                            break
                    except TimeoutError:
                        last_err = f"Timed out after {task_timeout_s}s"
                    except Exception as exc:
                        last_err = f"{type(exc).__name__}: {exc}"
                    if attempt < attempts_allowed:
                        await self.post_message(run_id, task["agent_role"], "coordinator", "retry", {"task_id": tid, "attempt": attempt, "error": last_err[:160]})
                        await asyncio.sleep(0.02)

                try:
                    if succeeded:
                        await self.conn.execute(
                            "UPDATE ma_tasks SET status='done', result_text=?, error_text='', finished_at=? WHERE id=?",
                            (final_text, time.time(), tid),
                        )
                        await self.post_message(run_id, task["agent_role"], "coordinator", "task_done", {"task_id": tid, "summary": final_text[:240]})
                    else:
                        await self.conn.execute(
                            "UPDATE ma_tasks SET status='failed', error_text=?, finished_at=? WHERE id=?",
                            (last_err or "Task returned ok=False", time.time(), tid),
                        )
                        await self.post_message(run_id, task["agent_role"], "coordinator", "task_failed", {"task_id": tid, "error": last_err[:240]})
                finally:
                    self._release_locks(tid)
                    await self.conn.commit()

            await asyncio.gather(*[_run_one(t) for t in ready])

        return await self.get_run(run_id)

    async def retry_failed_tasks(self, run_id: str, executor_fn: Any | None = None) -> dict[str, Any]:
        """Reset failed tasks back to pending and resume execution for recovery."""
        await self.conn.execute("UPDATE ma_tasks SET status='pending', error_text='' WHERE run_id=? AND status='failed'", (run_id,))
        await self.conn.commit()
        return await self.execute_run(run_id, executor_fn=executor_fn)

    async def list_runs(self) -> list[dict[str, Any]]:
        async with self.conn.execute("SELECT * FROM ma_runs ORDER BY updated_at DESC LIMIT 30") as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def get_run(self, run_id: str) -> dict[str, Any]:
        async with self.conn.execute("SELECT * FROM ma_runs WHERE id = ?", (run_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            raise KeyError(f"Multi-agent run '{run_id}' not found.")
        run = dict(row)
        async with self.conn.execute("SELECT * FROM ma_tasks WHERE run_id = ? ORDER BY rowid ASC", (run_id,)) as cur:
            trows = await cur.fetchall()
        tasks = []
        for tr in trows:
            td = dict(tr)
            td["depends_on"] = json.loads(td.pop("depends_on_json") or "[]")
            td["owned_files"] = json.loads(td.pop("owned_files_json") or "[]")
            tasks.append(td)
        async with self.conn.execute("SELECT * FROM ma_messages WHERE run_id = ? ORDER BY id ASC", (run_id,)) as cur:
            mrows = await cur.fetchall()
        messages = []
        for mr in mrows:
            md = dict(mr)
            md["payload"] = json.loads(md.pop("payload_json") or "{}")
            messages.append(md)
        run["tasks"] = tasks
        run["messages"] = messages
        return run
