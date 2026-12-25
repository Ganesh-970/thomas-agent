"""Database assistant: inspect SQLite schemas, run SQL with approval on writes, and EXPLAIN QUERY PLAN."""

from __future__ import annotations

import asyncio
import sqlite3
from typing import Any

from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

_READ_PREFIXES = ("select", "pragma", "explain", "with")


async def tool_db_schema(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rp = resolve_path(str(args["path"]), ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_file():
        raise FileNotFoundError(f"Database file not found: {args['path']}")

    def _inspect() -> dict[str, Any]:
        con = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
        try:
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
            schema: dict[str, Any] = {}
            for tbl in tables:
                cols = [{"cid": c[0], "name": c[1], "type": c[2], "notnull": bool(c[3]), "pk": bool(c[5])} for c in con.execute(f'PRAGMA table_info("{tbl}")').fetchall()]
                count = con.execute(f'SELECT COUNT(*) FROM "{tbl}"').fetchone()[0]
                schema[tbl] = {"rows": count, "columns": cols}
            return {"path": str(target), "tables": schema}
        finally:
            con.close()

    return await asyncio.to_thread(_inspect)


async def tool_db_query(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    rp = resolve_path(str(args["path"]), ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    sql = str(args["sql"]).strip()
    max_rows = max(1, min(500, int(args.get("max_rows", 100))))
    is_read = sql.lower().lstrip().startswith(_READ_PREFIXES)

    if not is_read:
        decision = await ctx.permissions.request_approval(
            tool_name="db_query",
            summary=f"Execute mutating SQL on '{target.name}'",
            preview=sql,
            preview_kind="command",
            destructive=any(k in sql.lower() for k in ("drop table", "delete from", "truncate", "alter table")),
        )
        if not decision.approved:
            return {"approved": False, "reason": decision.reason}

    def _exec() -> dict[str, Any]:
        con = sqlite3.connect(f"file:{target}?mode=ro", uri=True) if is_read else sqlite3.connect(str(target))
        try:
            cur = con.execute(sql)
            if is_read:
                cols = [d[0] for d in (cur.description or [])]
                rows = cur.fetchmany(max_rows)
                return {"columns": cols, "rows": [list(r) for r in rows], "row_count": len(rows), "read_only": True}
            con.commit()
            return {"rows_affected": cur.rowcount, "read_only": False, "approved": True}
        finally:
            con.close()

    return await asyncio.to_thread(_exec)


async def tool_db_explain(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    sql = str(args["sql"]).strip()
    if not sql.lower().startswith("explain"):
        sql = f"EXPLAIN QUERY PLAN {sql}"
    return await tool_db_query(ctx, {"path": args["path"], "sql": sql})


def register_all(reg: ToolRegistry) -> None:
    reg.register(ToolSpec(name="db_schema", description="Inspect tables, columns, and row counts of a local SQLite database.", parameters={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}, handler=tool_db_schema, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="db_query", description="Execute SQL on a local SQLite database (approval required for writes).", parameters={"type": "object", "properties": {"path": {"type": "string"}, "sql": {"type": "string"}, "max_rows": {"type": "integer", "default": 100}}, "required": ["path", "sql"]}, handler=tool_db_query, read_only=False, parallel_safe=False))
    reg.register(ToolSpec(name="db_explain", description="Run EXPLAIN QUERY PLAN to debug slow SQLite queries.", parameters={"type": "object", "properties": {"path": {"type": "string"}, "sql": {"type": "string"}}, "required": ["path", "sql"]}, handler=tool_db_explain, read_only=True, parallel_safe=True))
