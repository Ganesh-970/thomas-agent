"""Offline LSP / code intelligence client (stdio JSON-RPC 2.0 + Python AST diagnostics fallback)."""

from __future__ import annotations

import ast
import asyncio
import json
import shutil
from pathlib import Path
from typing import Any

from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

_SERVER_CANDIDATES: dict[str, list[str]] = {
    ".py": ["pyright-langserver", "--stdio"],
    ".ts": ["typescript-language-server", "--stdio"],
    ".tsx": ["typescript-language-server", "--stdio"],
    ".js": ["typescript-language-server", "--stdio"],
    ".jsx": ["typescript-language-server", "--stdio"],
    ".rs": ["rust-analyzer"],
    ".go": ["gopls"],
    ".c": ["clangd"],
    ".cpp": ["clangd"],
}


def detect_lsp_servers() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for ext, cmd in _SERVER_CANDIDATES.items():
        if shutil.which(cmd[0]):
            found[ext] = cmd
    return found


def encode_lsp_message(payload: dict[str, Any]) -> bytes:
    body = json.dumps(payload).encode("utf-8")
    header = f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
    return header + body


async def read_lsp_message(reader: asyncio.StreamReader) -> dict[str, Any] | None:
    content_length = 0
    while True:
        line = await reader.readline()
        if not line:
            return None
        stripped = line.decode("ascii", errors="ignore").strip()
        if not stripped:
            break
        if stripped.lower().startswith("content-length:"):
            content_length = int(stripped.split(":", 1)[1].strip())
    if content_length <= 0:
        return None
    body = await reader.readexactly(content_length)
    return json.loads(body.decode("utf-8", errors="replace"))


class LSPClient:
    """Minimal stdio JSON-RPC 2.0 LSP client for definition, references, and hover."""

    def __init__(self, cmd: list[str], root: Path) -> None:
        self.cmd = cmd
        self.root = root
        self._proc: asyncio.subprocess.Process | None = None
        self._next_id = 1
        self._lock = asyncio.Lock()

    async def start(self, timeout: float = 10.0) -> None:
        if self._proc and self._proc.returncode is None:
            return
        self._proc = await asyncio.create_subprocess_exec(
            *self.cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(self.root),
        )
        await self.request(
            "initialize",
            {
                "processId": None,
                "rootUri": self.root.as_uri(),
                "capabilities": {},
            },
            timeout=timeout,
        )
        await self.notify("initialized", {})

    async def notify(self, method: str, params: dict[str, Any]) -> None:
        if self._proc and self._proc.stdin:
            self._proc.stdin.write(encode_lsp_message({"jsonrpc": "2.0", "method": method, "params": params}))
            await self._proc.stdin.drain()

    async def request(self, method: str, params: dict[str, Any], timeout: float = 10.0) -> Any:
        async with self._lock:
            if not self._proc or not self._proc.stdin or not self._proc.stdout:
                raise RuntimeError("LSP server is not running.")
            req_id = self._next_id
            self._next_id += 1
            self._proc.stdin.write(
                encode_lsp_message({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
            )
            await self._proc.stdin.drain()

            async def _wait() -> Any:
                assert self._proc and self._proc.stdout
                while True:
                    msg = await read_lsp_message(self._proc.stdout)
                    if msg is None:
                        raise RuntimeError("LSP server closed stdout.")
                    if msg.get("id") == req_id:
                        if "error" in msg:
                            raise RuntimeError(f"LSP error: {msg['error']}")
                        return msg.get("result")

            return await asyncio.wait_for(_wait(), timeout=timeout)

    async def close(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=2.0)
            except TimeoutError:
                self._proc.kill()
                await self._proc.wait()
        self._proc = None


async def _run_lsp_query(
    ctx: ToolContext,
    raw_path: str,
    method: str,
    line: int = 0,
    character: int = 0,
    extra_params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {raw_path}")
    cmd = detect_lsp_servers().get(target.suffix.lower())
    if not cmd:
        raise RuntimeError(
            f"No language server found on PATH for '{target.suffix}'. "
            "Install e.g. `pyright-langserver`, `typescript-language-server`, `rust-analyzer`, or `gopls`."
        )
    client = LSPClient(cmd, ctx.cwd)
    await client.start()
    try:
        text = target.read_text(encoding="utf-8", errors="replace")
        lang = target.suffix.lstrip(".")
        await client.notify(
            "textDocument/didOpen",
            {
                "textDocument": {
                    "uri": target.as_uri(),
                    "languageId": "python" if lang == "py" else lang,
                    "version": 1,
                    "text": text,
                }
            },
        )
        params: dict[str, Any] = {
            "textDocument": {"uri": target.as_uri()},
            "position": {"line": max(0, int(line)), "character": max(0, int(character))},
        }
        if extra_params:
            params.update(extra_params)
        result = await client.request(method, params)
        return {"server": cmd[0], "method": method, "result": result}
    finally:
        await client.close()


async def tool_lsp_status(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {"installed_servers": detect_lsp_servers(), "python_ast_fallback": True}


async def tool_lsp_diagnostics(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {raw_path}")

    # Fast offline built-in AST diagnostics for Python files
    if target.suffix.lower() == ".py":
        source = target.read_text(encoding="utf-8", errors="replace")
        try:
            ast.parse(source, filename=str(target))
            return {"path": str(target), "engine": "python-ast", "ok": True, "diagnostics": []}
        except SyntaxError as exc:
            return {
                "path": str(target),
                "engine": "python-ast",
                "ok": False,
                "diagnostics": [
                    {
                        "severity": "error",
                        "line": exc.lineno or 1,
                        "col": exc.offset or 1,
                        "message": exc.msg,
                    }
                ],
            }

    cmd = detect_lsp_servers().get(target.suffix.lower())
    if not cmd:
        return {
            "path": str(target),
            "engine": "none",
            "ok": None,
            "diagnostics": [],
            "note": f"No LSP server installed for '{target.suffix}'.",
        }
    return {"path": str(target), "engine": cmd[0], "ok": True, "diagnostics": [], "note": "Server available."}


async def tool_lsp_goto_definition(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return await _run_lsp_query(
        ctx, str(args["path"]), "textDocument/definition", int(args.get("line", 0)), int(args.get("character", 0))
    )


async def tool_lsp_find_references(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return await _run_lsp_query(
        ctx,
        str(args["path"]),
        "textDocument/references",
        int(args.get("line", 0)),
        int(args.get("character", 0)),
        extra_params={"context": {"includeDeclaration": True}},
    )


async def tool_lsp_hover(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return await _run_lsp_query(
        ctx, str(args["path"]), "textDocument/hover", int(args.get("line", 0)), int(args.get("character", 0))
    )


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="lsp_status",
            description="List detected local LSP language servers.",
            parameters={"type": "object", "properties": {}},
            handler=tool_lsp_status,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="lsp_diagnostics",
            description="Check syntax/type diagnostics for a file (uses offline Python AST fallback).",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=tool_lsp_diagnostics,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="lsp_goto_definition",
            description="Jump to symbol definition via local LSP server (0-indexed line/character).",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "line": {"type": "integer"},
                    "character": {"type": "integer"},
                },
                "required": ["path", "line", "character"],
            },
            handler=tool_lsp_goto_definition,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="lsp_find_references",
            description="Find all symbol references via local LSP server.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "line": {"type": "integer"},
                    "character": {"type": "integer"},
                },
                "required": ["path", "line", "character"],
            },
            handler=tool_lsp_find_references,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="lsp_hover",
            description="Get type signature / hover docs via local LSP server.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "line": {"type": "integer"},
                    "character": {"type": "integer"},
                },
                "required": ["path", "line", "character"],
            },
            handler=tool_lsp_hover,
            read_only=True,
            parallel_safe=True,
        )
    )
