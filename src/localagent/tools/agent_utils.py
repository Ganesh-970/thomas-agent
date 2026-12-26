"""Claude Code-parity extras: todo tracker, persistent local memory, and opt-in /web fetch_url."""

from __future__ import annotations

import json
import re
from html import unescape
from pathlib import Path
from typing import Any

import httpx

from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

# Opt-in toggle (OFF by default to guarantee strict offline privacy unless user enables `/web on`)
_WEB_ENABLED: bool = False
_TODOS: list[dict[str, str]] = []


def set_web_enabled(enabled: bool) -> bool:
    global _WEB_ENABLED
    _WEB_ENABLED = bool(enabled)
    return _WEB_ENABLED


def is_web_enabled() -> bool:
    return _WEB_ENABLED


def get_todos() -> list[dict[str, str]]:
    return list(_TODOS)


def _memory_file(ctx: ToolContext) -> Path:
    return ctx.cfg.data_path / "memory.json"


def load_memory(data_path: Path) -> dict[str, str]:
    mf = data_path / "memory.json"
    if not mf.is_file():
        return {}
    try:
        return dict(json.loads(mf.read_text(encoding="utf-8")))
    except Exception:
        return {}


async def tool_todo_write(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    global _TODOS
    items = list(args.get("items", []))
    _TODOS = [
        {"content": str(it.get("content", "")), "status": str(it.get("status", "pending"))}
        for it in items
        if isinstance(it, dict) and it.get("content")
    ]
    return {"count": len(_TODOS), "items": _TODOS}


async def tool_todo_read(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {"count": len(_TODOS), "items": list(_TODOS)}


async def tool_remember(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    key = str(args["key"]).strip()
    value = str(args["value"]).strip()
    mem = load_memory(ctx.cfg.data_path)
    mem[key] = value
    _memory_file(ctx).write_text(json.dumps(mem, indent=2, ensure_ascii=False), encoding="utf-8")
    return {"saved": True, "key": key, "total_keys": len(mem)}


async def tool_recall(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args.get("query", "")).strip().lower()
    mem = load_memory(ctx.cfg.data_path)
    if not query:
        return {"entries": mem, "total": len(mem)}
    matched = {k: v for k, v in mem.items() if query in k.lower() or query in v.lower()}
    return {"entries": matched, "total": len(matched)}


def _html_to_text(html: str) -> str:
    cleaned = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


async def tool_fetch_url(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if not _WEB_ENABLED:
        raise PermissionError(
            "Web access is OFF (offline mode). Enable explicitly with `/web on` to fetch URLs."
        )
    url = str(args["url"]).strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("URL must start with http:// or https://")

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(url, headers={"User-Agent": "ThomasAgent/0.2"})
        resp.raise_for_status()
        ctype = resp.headers.get("content-type", "")
        raw = resp.text
    text = _html_to_text(raw) if "html" in ctype.lower() else raw
    return {"url": url, "status": resp.status_code, "content_type": ctype, "text": text[:20000]}


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="todo_write",
            description="Create or update the active multi-step task checklist.",
            parameters={
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "content": {"type": "string"},
                                "status": {"type": "string", "enum": ["pending", "in_progress", "done"]},
                            },
                            "required": ["content"],
                        },
                    }
                },
                "required": ["items"],
            },
            handler=tool_todo_write,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="todo_read",
            description="Read the active task checklist.",
            parameters={"type": "object", "properties": {}},
            handler=tool_todo_read,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="remember",
            description="Persist a key-value preference or project note locally across sessions.",
            parameters={
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "value": {"type": "string"},
                },
                "required": ["key", "value"],
            },
            handler=tool_remember,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="recall",
            description="Search persistent local memory entries.",
            parameters={
                "type": "object",
                "properties": {"query": {"type": "string"}},
            },
            handler=tool_recall,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="fetch_url",
            description="Fetch plain text from an HTTP/HTTPS URL (requires explicit `/web on`).",
            parameters={
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
            handler=tool_fetch_url,
            read_only=True,
            parallel_safe=True,
        )
    )
