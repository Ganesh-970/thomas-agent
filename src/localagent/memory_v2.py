"""Advanced persistent memory: project-specific & global preferences, importance scoring, search, edit, forget, and auto-retrieval."""

from __future__ import annotations

import re
import time
import uuid
from typing import Any

import aiosqlite

MEMORY_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS memory_entries (
    id TEXT PRIMARY KEY,
    scope TEXT NOT NULL,           -- global | project:<slug>
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    tags TEXT DEFAULT '',
    importance REAL DEFAULT 0.5,   -- 0.0 to 1.0
    access_count INTEGER DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mem_scope ON memory_entries(scope);
"""


def _norm_scope(project_id: str | None) -> str:
    if not project_id or project_id.strip().lower() in {"global", "all", "*"}:
        return "global"
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", project_id.strip().lower()).strip("-")
    return f"project:{slug}" if slug else "global"


class MemoryServiceV2:
    """SQLite-backed user-controlled persistent memory with importance scoring and retrieval."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self.conn = conn

    async def remember(
        self,
        key: str,
        value: str,
        *,
        project: str | None = None,
        tags: list[str] | None = None,
        importance: float = 0.6,
    ) -> dict[str, Any]:
        scope = _norm_scope(project)
        imp = max(0.0, min(1.0, float(importance)))
        tag_str = ",".join(t.strip().lower() for t in (tags or []) if t.strip())
        now = time.time()

        async with self.conn.execute(
            "SELECT id FROM memory_entries WHERE scope = ? AND key = ?", (scope, key.strip())
        ) as cur:
            row = await cur.fetchone()
        if row:
            mid = row["id"]
            await self.conn.execute(
                "UPDATE memory_entries SET value=?, tags=?, importance=?, updated_at=? WHERE id=?",
                (value.strip(), tag_str, imp, now, mid),
            )
        else:
            mid = uuid.uuid4().hex[:10]
            await self.conn.execute(
                """
                INSERT INTO memory_entries (id, scope, key, value, tags, importance, access_count, created_at, updated_at)
                VALUES (?,?,?,?,?,?,0,?,?)
                """,
                (mid, scope, key.strip(), value.strip(), tag_str, imp, now, now),
            )
        await self.conn.commit()
        return await self.get(mid)

    async def get(self, memory_id: str) -> dict[str, Any]:
        async with self.conn.execute("SELECT * FROM memory_entries WHERE id = ?", (memory_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            raise KeyError(f"Memory '{memory_id}' not found.")
        return dict(row)

    async def update(
        self,
        memory_id: str,
        *,
        value: str | None = None,
        importance: float | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        cur = await self.get(memory_id)
        new_val = value.strip() if value is not None else cur["value"]
        new_imp = max(0.0, min(1.0, float(importance))) if importance is not None else cur["importance"]
        new_tags = ",".join(t.strip().lower() for t in tags if t.strip()) if tags is not None else cur["tags"]
        await self.conn.execute(
            "UPDATE memory_entries SET value=?, importance=?, tags=?, updated_at=? WHERE id=?",
            (new_val, new_imp, new_tags, time.time(), memory_id),
        )
        await self.conn.commit()
        return await self.get(memory_id)

    async def forget(self, memory_id: str) -> bool:
        cur = await self.conn.execute("DELETE FROM memory_entries WHERE id = ?", (memory_id,))
        await self.conn.commit()
        return cur.rowcount > 0

    async def forget_project(self, project: str) -> int:
        scope = _norm_scope(project)
        if scope == "global":
            raise ValueError("Refusing to wipe global memory via forget_project.")
        cur = await self.conn.execute("DELETE FROM memory_entries WHERE scope = ?", (scope,))
        await self.conn.commit()
        return cur.rowcount

    async def list_memories(self, *, project: str | None = None, query: str = "") -> list[dict[str, Any]]:
        params: list[Any] = []
        where: list[str] = []
        if project:
            scope = _norm_scope(project)
            where.append("(scope = ? OR scope = 'global')")
            params.append(scope)
        sql = "SELECT * FROM memory_entries"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY importance DESC, updated_at DESC"
        async with self.conn.execute(sql, params) as cur:
            rows = [dict(r) for r in await cur.fetchall()]
        ql = query.strip().lower()
        if ql:
            rows = [
                r for r in rows
                if ql in r["key"].lower() or ql in r["value"].lower() or ql in (r["tags"] or "").lower()
            ]
        return rows

    async def retrieve_relevant(self, prompt: str, *, project: str | None = None, limit: int = 5) -> list[dict[str, Any]]:
        """Rank memories by keyword overlap + importance score for automatic context injection."""
        items = await self.list_memories(project=project)
        terms = {t.lower() for t in re.findall(r"[a-zA-Z0-9_]{3,}", prompt)}
        scored: list[tuple[float, dict[str, Any]]] = []
        for it in items:
            blob = f"{it['key']} {it['value']} {it['tags']}".lower()
            hits = sum(1 for t in terms if t in blob)
            score = hits * 0.4 + float(it["importance"]) * 0.6
            if hits > 0 or float(it["importance"]) >= 0.8:
                scored.append((round(score, 3), it))
        scored.sort(key=lambda x: x[0], reverse=True)
        out = [x[1] for x in scored[:limit]]
        for m in out:
            await self.conn.execute("UPDATE memory_entries SET access_count = access_count + 1 WHERE id = ?", (m["id"],))
        if out:
            await self.conn.commit()
        return out
