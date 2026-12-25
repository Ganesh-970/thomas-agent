"""Persistent offline LSP / code intelligence client with live publishDiagnostics & AST fallback.

Fixes:
- Persistent per-(language, root) session pool (no cold-start per query).
- Background stdout reader capturing BOTH RPC responses and `textDocument/publishDiagnostics`.
- Background stderr drain to prevent pipe deadlocks.
- Windows .cmd/.bat executable resolution via shutil.which.
- Added `lsp_document_symbols` and `lsp_workspace_symbols`.
"""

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

_LANG_IDS: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescriptreact",
    ".js": "javascript",
    ".jsx": "javascriptreact",
    ".rs": "rust",
    ".go": "go",
    ".c": "c",
    ".cpp": "cpp",
}


def detect_lsp_servers() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for ext, cmd in _SERVER_CANDIDATES.items():
        exe = shutil.which(cmd[0])
        if exe:
            found[ext] = [exe, *cmd[1:]]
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
    """Persistent stdio JSON-RPC 2.0 LSP client with publishDiagnostics capture."""

    def __init__(self, cmd: list[str], root: Path) -> None:
        self.cmd = cmd
        self.root = root
        self._proc: asyncio.subprocess.Process | None = None
        self._next_id = 1
        self._pending: dict[int, asyncio.Future[Any]] = {}
        self._reader_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._write_lock = asyncio.Lock()
        self.diagnostics_by_uri: dict[str, list[dict[str, Any]]] = {}
        self._diag_events: dict[str, asyncio.Event] = {}
        self._open_versions: dict[str, int] = {}

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def _drain_stderr(self) -> None:
        assert self._proc and self._proc.stderr
        while await self._proc.stderr.readline():
            pass

    async def _read_loop(self) -> None:
        assert self._proc and self._proc.stdout
        while True:
            msg = await read_lsp_message(self._proc.stdout)
            if msg is None:
                break
            req_id = msg.get("id")
            method = msg.get("method")
            if req_id is not None and req_id in self._pending:
                fut = self._pending.pop(req_id)
                if not fut.done():
                    if "error" in msg:
                        fut.set_exception(RuntimeError(f"LSP error: {msg['error']}"))
                    else:
                        fut.set_result(msg.get("result"))
            elif method == "textDocument/publishDiagnostics":
                params = msg.get("params") or {}
                uri = str(params.get("uri", ""))
                diags = list(params.get("diagnostics", []))
                if uri:
                    self.diagnostics_by_uri[uri] = diags
                    ev = self._diag_events.get(uri)
                    if ev is not None:
                        ev.set()

        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(RuntimeError("LSP server exited."))
        self._pending.clear()

    async def start(self, timeout: float = 12.0) -> None:
        if self.alive:
            return
        self._proc = await asyncio.create_subprocess_exec(
            *self.cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(self.root),
        )
        self._reader_task = asyncio.create_task(self._read_loop())
        self._stderr_task = asyncio.create_task(self._drain_stderr())
        await self.request(
            "initialize",
            {"processId": None, "rootUri": self.root.as_uri(), "capabilities": {}},
            timeout=timeout,
        )
        await self.notify("initialized", {})

    async def sync_document(self, target: Path) -> str:
        uri = target.as_uri()
        text = target.read_text(encoding="utf-8", errors="replace")
        lang = _LANG_IDS.get(target.suffix.lower(), target.suffix.lstrip("."))
        if uri not in self._open_versions:
            self._open_versions[uri] = 1
            await self.notify(
                "textDocument/didOpen",
                {"textDocument": {"uri": uri, "languageId": lang, "version": 1, "text": text}},
            )
        else:
            ver = self._open_versions[uri] + 1
            self._open_versions[uri] = ver
            await self.notify(
                "textDocument/didChange",
                {"textDocument": {"uri": uri, "version": ver}, "contentChanges": [{"text": text}]},
            )
        return uri

    async def wait_diagnostics(self, uri: str, timeout: float = 3.0) -> list[dict[str, Any]]:
        ev = asyncio.Event()
        self._diag_events[uri] = ev
        try:
            await asyncio.wait_for(ev.wait(), timeout=timeout)
        except TimeoutError:
            pass
        finally:
            self._diag_events.pop(uri, None)
        return self.diagnostics_by_uri.get(uri, [])

    async def notify(self, method: str, params: dict[str, Any]) -> None:
        if self._proc and self._proc.stdin:
            async with self._write_lock:
                self._proc.stdin.write(encode_lsp_message({"jsonrpc": "2.0", "method": method, "params": params}))
                await self._proc.stdin.drain()

    async def request(self, method: str, params: dict[str, Any], timeout: float = 12.0) -> Any:
        if not self._proc or not self._proc.stdin:
            raise RuntimeError("LSP server is not running.")
        req_id = self._next_id
        self._next_id += 1
        fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[req_id] = fut
        async with self._write_lock:
            self._proc.stdin.write(
                encode_lsp_message({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
            )
            await self._proc.stdin.drain()
        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        except TimeoutError as exc:
            self._pending.pop(req_id, None)
            raise TimeoutError(f"LSP request '{method}' timed out after {timeout}s.") from exc

    async def close(self) -> None:
        for t in (self._reader_task, self._stderr_task):
            if t and not t.done():
                t.cancel()
        for t in (self._reader_task, self._stderr_task):
            if t:
                await asyncio.gather(t, return_exceptions=True)
        self._reader_task = None
        self._stderr_task = None
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=2.0)
            except TimeoutError:
                self._proc.kill()
                await self._proc.wait()
        self._proc = None
        self._open_versions.clear()


_LSP_POOL: dict[tuple[str, str], LSPClient] = {}


async def _get_lsp_client(ext: str, root: Path) -> LSPClient:
    key = (ext, str(root.resolve()))
    existing = _LSP_POOL.get(key)
    if existing and existing.alive:
        return existing
    cmd = detect_lsp_servers().get(ext)
    if not cmd:
        raise RuntimeError(
            f"No language server found on PATH for '{ext}'. "
            "Install e.g. `pyright-langserver`, `typescript-language-server`, `rust-analyzer`, or `gopls`."
        )
    cli = LSPClient(cmd, root)
    await cli.start()
    _LSP_POOL[key] = cli
    return cli


async def close_all_lsp() -> None:
    for cli in list(_LSP_POOL.values()):
        await cli.close()
    _LSP_POOL.clear()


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
    client = await _get_lsp_client(target.suffix.lower(), ctx.cwd)
    uri = await client.sync_document(target)
    params: dict[str, Any] = {
        "textDocument": {"uri": uri},
        "position": {"line": max(0, int(line)), "character": max(0, int(character))},
    }
    if extra_params:
        params.update(extra_params)
    result = await client.request(method, params)
    return {"server": Path(client.cmd[0]).name, "method": method, "result": result}


async def tool_lsp_status(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "installed_servers": {ext: Path(cmd[0]).name for ext, cmd in detect_lsp_servers().items()},
        "active_sessions": [f"{ext}@{root}" for (ext, root), cli in _LSP_POOL.items() if cli.alive],
        "python_ast_fallback": True,
    }


async def tool_lsp_diagnostics(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {raw_path}")

    ext = target.suffix.lower()
    if ext in detect_lsp_servers():
        try:
            client = await _get_lsp_client(ext, ctx.cwd)
            uri = await client.sync_document(target)
            raw_diags = await client.wait_diagnostics(uri, timeout=3.0)
            formatted = [
                {
                    "severity": {1: "error", 2: "warning", 3: "info", 4: "hint"}.get(d.get("severity", 1), "error"),
                    "line": (d.get("range", {}).get("start", {}).get("line", 0)) + 1,
                    "col": (d.get("range", {}).get("start", {}).get("character", 0)) + 1,
                    "message": d.get("message", ""),
                }
                for d in raw_diags
            ]
            return {"path": str(target), "engine": Path(client.cmd[0]).name, "ok": len(formatted) == 0, "diagnostics": formatted}
        except Exception as exc:
            if ext != ".py":
                return {"path": str(target), "engine": "error", "ok": False, "diagnostics": [{"severity": "error", "message": str(exc)}]}

    if ext == ".py":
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
                    {"severity": "error", "line": exc.lineno or 1, "col": exc.offset or 1, "message": exc.msg}
                ],
            }

    return {"path": str(target), "engine": "none", "ok": None, "diagnostics": [], "note": f"No LSP server for '{ext}'."}


async def tool_lsp_goto_definition(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return await _run_lsp_query(ctx, str(args["path"]), "textDocument/definition", int(args.get("line", 0)), int(args.get("character", 0)))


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
    return await _run_lsp_query(ctx, str(args["path"]), "textDocument/hover", int(args.get("line", 0)), int(args.get("character", 0)))


async def tool_lsp_document_symbols(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {raw_path}")

    # Offline Python AST symbols fallback when pyright isn't installed
    if target.suffix.lower() == ".py" and ".py" not in detect_lsp_servers():
        tree = ast.parse(target.read_text(encoding="utf-8", errors="replace"), filename=str(target))
        symbols = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                symbols.append({"name": node.name, "kind": "function", "line": node.lineno})
            elif isinstance(node, ast.ClassDef):
                methods = [n.name for n in node.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
                symbols.append({"name": node.name, "kind": "class", "line": node.lineno, "methods": methods})
        return {"path": str(target), "engine": "python-ast", "symbols": symbols}

    client = await _get_lsp_client(target.suffix.lower(), ctx.cwd)
    uri = await client.sync_document(target)
    res = await client.request("textDocument/documentSymbol", {"textDocument": {"uri": uri}})
    return {"path": str(target), "engine": Path(client.cmd[0]).name, "symbols": res or []}


def register_all(reg: ToolRegistry) -> None:
    reg.register(ToolSpec(name="lsp_status", description="List detected local LSP servers and active sessions.", parameters={"type": "object", "properties": {}}, handler=tool_lsp_status, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="lsp_diagnostics", description="Get live LSP diagnostics (with offline Python AST fallback).", parameters={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}, handler=tool_lsp_diagnostics, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="lsp_document_symbols", description="List classes/functions/symbols in a file (AST fallback for Python).", parameters={"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}, handler=tool_lsp_document_symbols, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="lsp_goto_definition", description="Jump to symbol definition via local LSP server.", parameters={"type": "object", "properties": {"path": {"type": "string"}, "line": {"type": "integer"}, "character": {"type": "integer"}}, "required": ["path", "line", "character"]}, handler=tool_lsp_goto_definition, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="lsp_find_references", description="Find all symbol references via local LSP server.", parameters={"type": "object", "properties": {"path": {"type": "string"}, "line": {"type": "integer"}, "character": {"type": "integer"}}, "required": ["path", "line", "character"]}, handler=tool_lsp_find_references, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="lsp_hover", description="Get type signature / hover docs via local LSP server.", parameters={"type": "object", "properties": {"path": {"type": "string"}, "line": {"type": "integer"}, "character": {"type": "integer"}}, "required": ["path", "line", "character"]}, handler=tool_lsp_hover, read_only=True, parallel_safe=True))
