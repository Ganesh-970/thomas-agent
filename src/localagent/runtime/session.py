"""Async SQLite session persistence for conversation history, tool logs, approvals, and cwd."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path
from typing import Any

import aiosqlite


class SessionStore:
    """Persists sessions locally in data/sessions.sqlite for seamless restart resume."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def open(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(str(self.db_path))
        self._conn.row_factory = aiosqlite.Row
        await self._conn.executescript(
            """
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                cwd TEXT NOT NULL,
                mode TEXT NOT NULL,
                model TEXT NOT NULL,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT,
                tool_calls_json TEXT,
                tool_call_id TEXT,
                name TEXT,
                meta_json TEXT,
                created_at REAL NOT NULL,
                FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS tool_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                args_json TEXT,
                result_json TEXT,
                ok INTEGER NOT NULL,
                dispatch_ms REAL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS approvals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                summary TEXT NOT NULL,
                destructive INTEGER NOT NULL,
                approved INTEGER NOT NULL,
                auto_approved INTEGER NOT NULL,
                reason TEXT,
                created_at REAL NOT NULL
            );
            """
        )
        from localagent.runtime.migrations import apply_migrations

        await apply_migrations(self._conn)

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    def _require(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("SessionStore is not open.")
        return self._conn

    async def create_session(self, cwd: Path, mode: str, model: str, title: str = "New Session") -> str:
        conn = self._require()
        sid = uuid.uuid4().hex[:12]
        now = time.time()
        await conn.execute(
            "INSERT INTO sessions (id, title, cwd, mode, model, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
            (sid, title, str(cwd), mode, model, now, now),
        )
        await conn.commit()
        return sid

    async def update_session(
        self,
        session_id: str,
        *,
        cwd: Path | None = None,
        mode: str | None = None,
        model: str | None = None,
        title: str | None = None,
    ) -> None:
        conn = self._require()
        fields: list[str] = ["updated_at = ?"]
        vals: list[Any] = [time.time()]
        if cwd is not None:
            fields.append("cwd = ?")
            vals.append(str(cwd))
        if mode is not None:
            fields.append("mode = ?")
            vals.append(mode)
        if model is not None:
            fields.append("model = ?")
            vals.append(model)
        if title is not None:
            fields.append("title = ?")
            vals.append(title)
        vals.append(session_id)
        await conn.execute(f"UPDATE sessions SET {', '.join(fields)} WHERE id = ?", vals)
        await conn.commit()

    async def list_sessions(self, limit: int = 30) -> list[dict[str, Any]]:
        conn = self._require()
        async with conn.execute(
            "SELECT * FROM sessions ORDER BY updated_at DESC LIMIT ?", (limit,)
        ) as cur:
            rows = await cur.fetchall()
            return [dict(r) for r in rows]

    async def get_latest_session(self) -> dict[str, Any] | None:
        rows = await self.list_sessions(limit=1)
        return rows[0] if rows else None

    async def append_message(
        self,
        session_id: str,
        role: str,
        content: str | None = None,
        *,
        tool_calls: list[dict[str, Any]] | None = None,
        tool_call_id: str | None = None,
        name: str | None = None,
        meta: dict[str, Any] | None = None,
    ) -> None:
        conn = self._require()
        await conn.execute(
            """
            INSERT INTO messages (session_id, role, content, tool_calls_json, tool_call_id, name, meta_json, created_at)
            VALUES (?,?,?,?,?,?,?,?)
            """,
            (
                session_id,
                role,
                content,
                json.dumps(tool_calls) if tool_calls else None,
                tool_call_id,
                name,
                json.dumps(meta) if meta else None,
                time.time(),
            ),
        )
        await conn.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (time.time(), session_id))
        await conn.commit()

    async def load_messages(self, session_id: str) -> list[dict[str, Any]]:
        conn = self._require()
        async with conn.execute(
            "SELECT role, content, tool_calls_json, tool_call_id, name FROM messages WHERE session_id = ? ORDER BY id ASC",
            (session_id,),
        ) as cur:
            rows = await cur.fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            msg: dict[str, Any] = {"role": r["role"]}
            if r["content"] is not None:
                msg["content"] = r["content"]
            if r["tool_calls_json"]:
                msg["tool_calls"] = json.loads(r["tool_calls_json"])
            if r["tool_call_id"]:
                msg["tool_call_id"] = r["tool_call_id"]
            if r["name"]:
                msg["name"] = r["name"]
            out.append(msg)
        return out

    async def log_tool_call(
        self,
        session_id: str,
        tool_name: str,
        args: dict[str, Any],
        result: dict[str, Any],
        ok: bool,
        dispatch_ms: float,
    ) -> None:
        conn = self._require()
        await conn.execute(
            "INSERT INTO tool_logs (session_id, tool_name, args_json, result_json, ok, dispatch_ms, created_at) VALUES (?,?,?,?,?,?,?)",
            (
                session_id,
                tool_name,
                json.dumps(args, ensure_ascii=False)[:8000],
                json.dumps(result, ensure_ascii=False)[:16000],
                1 if ok else 0,
                dispatch_ms,
                time.time(),
            ),
        )
        await conn.commit()

    async def log_approval(self, session_id: str, entry: dict[str, Any]) -> None:
        conn = self._require()
        await conn.execute(
            "INSERT INTO approvals (session_id, tool_name, summary, destructive, approved, auto_approved, reason, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                session_id,
                entry.get("tool", ""),
                entry.get("summary", ""),
                1 if entry.get("destructive") else 0,
                1 if entry.get("approved") else 0,
                1 if entry.get("auto_approved") else 0,
                entry.get("reason", ""),
                entry.get("ts", time.time()),
            ),
        )
        await conn.commit()
