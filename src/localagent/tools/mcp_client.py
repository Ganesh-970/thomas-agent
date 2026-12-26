"""Hardened pure-stdlib stdio + Streamable HTTP JSON-RPC 2.0 MCP client + ToolRegistry adapter.

Supports:
- STDIO transport: Windows .cmd/.bat resolution (npx.cmd, uvx.exe), background stderr drain,
  env vars, env_passthrough variable names, optional working directory (cwd), multiplexing.
- Streamable HTTP transport: JSON-RPC 2.0 POST with JSON or SSE response parsing,
  custom headers, and Mcp-Session-Id forwarding.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from collections import deque
from typing import Any

import httpx

from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


class MCPStdioClient:
    """Connects to a local MCP server speaking newline-delimited JSON-RPC 2.0 over stdio."""

    transport: str = "stdio"

    def __init__(
        self,
        name: str,
        command: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        env_passthrough: list[str] | None = None,
        cwd: str = "",
    ) -> None:
        self.name = name
        self.command = command
        self.args = args or []
        self.env = env or {}
        self.env_passthrough = env_passthrough or []
        self.cwd = cwd
        self._proc: asyncio.subprocess.Process | None = None
        self._next_id = 1
        self._pending: dict[int, asyncio.Future[Any]] = {}
        self._stdout_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._stderr_tail: deque[str] = deque(maxlen=25)
        self._write_lock = asyncio.Lock()
        self.tools: list[dict[str, Any]] = []
        self.resources: list[dict[str, Any]] = []
        self.last_error: str | None = None

    @property
    def connected(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    def _resolve_command(self) -> str:
        resolved = shutil.which(self.command)
        return resolved or self.command

    async def _drain_stderr(self) -> None:
        assert self._proc and self._proc.stderr
        while True:
            line = await self._proc.stderr.readline()
            if not line:
                break
            self._stderr_tail.append(line.decode("utf-8", errors="replace").rstrip())

    async def _read_stdout(self) -> None:
        assert self._proc and self._proc.stdout
        while True:
            raw = await self._proc.stdout.readline()
            if not raw:
                break
            try:
                obj = json.loads(raw.decode("utf-8", errors="replace"))
            except json.JSONDecodeError:
                continue
            req_id = obj.get("id")
            if req_id is not None and req_id in self._pending:
                fut = self._pending.pop(req_id)
                if not fut.done():
                    if "error" in obj:
                        fut.set_exception(RuntimeError(f"MCP error from '{self.name}': {obj['error']}"))
                    else:
                        fut.set_result(obj.get("result"))

        err_tail = " | ".join(list(self._stderr_tail)[-4:])
        exc = RuntimeError(f"MCP server '{self.name}' closed connection." + (f" stderr: {err_tail}" if err_tail else ""))
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.set_exception(exc)
        self._pending.clear()

    async def connect(self, timeout: float = 12.0) -> list[dict[str, Any]]:
        if self.connected:
            return self.tools
        await self.close()
        self._stderr_tail.clear()
        self.last_error = None

        exe = self._resolve_command()
        merged_env = os.environ.copy()
        for key in self.env_passthrough:
            k = key.strip()
            if k and k in os.environ:
                merged_env[k] = os.environ[k]
        merged_env.update(self.env)

        launch_cwd = self.cwd.strip() or None
        try:
            self._proc = await asyncio.create_subprocess_exec(
                exe,
                *self.args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=merged_env,
                cwd=launch_cwd,
            )
        except Exception as exc:
            self.last_error = f"Failed to launch '{exe}': {exc}"
            raise RuntimeError(self.last_error) from exc

        self._stdout_task = asyncio.create_task(self._read_stdout())
        self._stderr_task = asyncio.create_task(self._drain_stderr())

        try:
            await self._rpc(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "thomas-agent", "version": "0.2.0"},
                },
                timeout=timeout,
            )
            await self._notify("notifications/initialized", {})
            res = await self._rpc("tools/list", {}, timeout=timeout)
            self.tools = list(res.get("tools", [])) if isinstance(res, dict) else []
            try:
                rres = await self._rpc("resources/list", {}, timeout=5.0)
                self.resources = list(rres.get("resources", [])) if isinstance(rres, dict) else []
            except Exception:
                self.resources = []
            return self.tools
        except Exception as exc:
            self.last_error = str(exc)
            await self.close()
            raise

    async def call_tool(self, tool_name: str, arguments: dict[str, Any], timeout: float = 60.0) -> dict[str, Any]:
        if not self.connected:
            await self.connect()
        return await self._rpc(
            "tools/call",
            {"name": tool_name, "arguments": arguments},
            timeout=timeout,
        )

    async def read_resource(self, uri: str, timeout: float = 15.0) -> Any:
        if not self.connected:
            await self.connect()
        return await self._rpc("resources/read", {"uri": uri}, timeout=timeout)

    async def _notify(self, method: str, params: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            return
        async with self._write_lock:
            line = json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n"
            self._proc.stdin.write(line.encode("utf-8"))
            await self._proc.stdin.drain()

    async def _rpc(self, method: str, params: dict[str, Any], timeout: float = 15.0) -> Any:
        if self._proc is None or self._proc.stdin is None:
            raise RuntimeError(f"MCP server '{self.name}' is not connected.")
        req_id = self._next_id
        self._next_id += 1
        fut: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[req_id] = fut

        async with self._write_lock:
            msg = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}) + "\n"
            self._proc.stdin.write(msg.encode("utf-8"))
            await self._proc.stdin.drain()

        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        except TimeoutError as exc:
            self._pending.pop(req_id, None)
            raise TimeoutError(
                f"MCP call '{method}' on '{self.name}' timed out after {timeout}s."
            ) from exc

    async def close(self) -> None:
        for t in (self._stdout_task, self._stderr_task):
            if t and not t.done():
                t.cancel()
        for t in (self._stdout_task, self._stderr_task):
            if t:
                await asyncio.gather(t, return_exceptions=True)
        self._stdout_task = None
        self._stderr_task = None
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except TimeoutError:
                self._proc.kill()
                await self._proc.wait()
        self._proc = None
        self._pending.clear()

    def to_status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "transport": "stdio",
            "command": self.command,
            "args": self.args,
            "env": self.env,
            "env_passthrough": self.env_passthrough,
            "cwd": self.cwd,
            "url": "",
            "headers": {},
            "connected": self.connected,
            "tools": [t.get("name") for t in self.tools],
            "resources": [r.get("uri") for r in self.resources],
            "stderr_tail": list(self._stderr_tail)[-5:],
            "last_error": self.last_error,
        }


class MCPHttpClient:
    """Connects to an MCP server via Streamable HTTP (JSON-RPC 2.0 POST, JSON or SSE response)."""

    transport: str = "http"

    def __init__(
        self,
        name: str,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.name = name
        self.url = url.strip()
        self.headers = headers or {}
        self._next_id = 1
        self._session_id: str | None = None
        self._connected = False
        self.tools: list[dict[str, Any]] = []
        self.resources: list[dict[str, Any]] = []
        self.last_error: str | None = None

    @property
    def connected(self) -> bool:
        return self._connected

    def _build_headers(self) -> dict[str, str]:
        hdrs = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            **self.headers,
        }
        if self._session_id:
            hdrs["Mcp-Session-Id"] = self._session_id
        return hdrs

    def _parse_response(self, resp: httpx.Response, expected_id: int | None) -> Any:
        sid = resp.headers.get("mcp-session-id") or resp.headers.get("Mcp-Session-Id")
        if sid:
            self._session_id = sid
        ct = resp.headers.get("content-type", "").lower()
        if "text/event-stream" in ct:
            for line in resp.text.splitlines():
                if line.startswith("data:"):
                    raw = line[5:].strip()
                    if not raw:
                        continue
                    try:
                        obj = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if expected_id is None or obj.get("id") == expected_id:
                        if "error" in obj:
                            raise RuntimeError(f"MCP error from '{self.name}': {obj['error']}")
                        return obj.get("result")
            return {}
        obj = resp.json()
        if isinstance(obj, dict):
            if "error" in obj:
                raise RuntimeError(f"MCP error from '{self.name}': {obj['error']}")
            return obj.get("result")
        return obj

    async def _rpc(self, method: str, params: dict[str, Any], timeout: float = 15.0) -> Any:
        req_id = self._next_id
        self._next_id += 1
        payload = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.post(self.url, json=payload, headers=self._build_headers())
            resp.raise_for_status()
            return self._parse_response(resp, req_id)

    async def _notify(self, method: str, params: dict[str, Any], timeout: float = 10.0) -> None:
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                await client.post(self.url, json=payload, headers=self._build_headers())
        except Exception:
            pass

    async def connect(self, timeout: float = 12.0) -> list[dict[str, Any]]:
        self.last_error = None
        if not self.url:
            self.last_error = "Streamable HTTP URL is empty."
            raise ValueError(self.last_error)
        try:
            await self._rpc(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "thomas-agent", "version": "0.2.0"},
                },
                timeout=timeout,
            )
            await self._notify("notifications/initialized", {})
            res = await self._rpc("tools/list", {}, timeout=timeout)
            self.tools = list(res.get("tools", [])) if isinstance(res, dict) else []
            try:
                rres = await self._rpc("resources/list", {}, timeout=5.0)
                self.resources = list(rres.get("resources", [])) if isinstance(rres, dict) else []
            except Exception:
                self.resources = []
            self._connected = True
            return self.tools
        except Exception as exc:
            self._connected = False
            self.last_error = str(exc)
            raise

    async def call_tool(self, tool_name: str, arguments: dict[str, Any], timeout: float = 60.0) -> dict[str, Any]:
        if not self._connected:
            await self.connect()
        return await self._rpc("tools/call", {"name": tool_name, "arguments": arguments}, timeout=timeout)

    async def read_resource(self, uri: str, timeout: float = 15.0) -> Any:
        if not self._connected:
            await self.connect()
        return await self._rpc("resources/read", {"uri": uri}, timeout=timeout)

    async def close(self) -> None:
        self._connected = False
        self._session_id = None

    def to_status(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "transport": "http",
            "command": "",
            "args": [],
            "env": {},
            "env_passthrough": [],
            "cwd": "",
            "url": self.url,
            "headers": self.headers,
            "connected": self.connected,
            "tools": [t.get("name") for t in self.tools],
            "resources": [r.get("uri") for r in self.resources],
            "stderr_tail": [],
            "last_error": self.last_error,
        }


MCPClient = MCPStdioClient | MCPHttpClient


class MCPManager:
    def __init__(self) -> None:
        self.clients: dict[str, MCPClient] = {}

    def register_server(
        self,
        name: str,
        command: str = "",
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        *,
        transport: str = "stdio",
        env_passthrough: list[str] | None = None,
        cwd: str = "",
        url: str = "",
        headers: dict[str, str] | None = None,
    ) -> MCPClient:
        t = (transport or "stdio").lower().strip()
        if t in {"http", "streamable_http", "streamable-http", "sse"}:
            cli: MCPClient = MCPHttpClient(name=name, url=url, headers=headers)
        else:
            cli = MCPStdioClient(
                name=name,
                command=command,
                args=args,
                env=env,
                env_passthrough=env_passthrough,
                cwd=cwd,
            )
        self.clients[name] = cli
        return cli

    def sync_from_config(self, cfg_servers: dict[str, Any]) -> None:
        for name, sc in cfg_servers.items():
            if name in self.clients:
                continue
            self.register_server(
                name=name,
                command=getattr(sc, "command", "") or "",
                args=list(getattr(sc, "args", []) or []),
                env=dict(getattr(sc, "env", {}) or {}),
                transport=getattr(sc, "transport", "stdio") or "stdio",
                env_passthrough=list(getattr(sc, "env_passthrough", []) or []),
                cwd=getattr(sc, "cwd", "") or "",
                url=getattr(sc, "url", "") or "",
                headers=dict(getattr(sc, "headers", {}) or {}),
            )

    async def unregister_server(self, name: str, registry: ToolRegistry | None = None) -> bool:
        cli = self.clients.pop(name, None)
        if cli is None:
            return False
        await cli.close()
        if registry is not None:
            prefix = f"mcp__{name}__"
            for tool_name in list(registry._tools.keys()):
                if tool_name.startswith(prefix):
                    registry._tools.pop(tool_name, None)
        return True

    async def connect_and_mount(self, name: str, registry: ToolRegistry) -> list[str]:
        cli = self.clients.get(name)
        if cli is None:
            raise KeyError(f"MCP server '{name}' is not configured.")
        tools = await cli.connect()
        mounted: list[str] = []
        for t in tools:
            tname = str(t.get("name", ""))
            if not tname:
                continue
            full_name = f"mcp__{name}__{tname}"
            desc = str(t.get("description") or f"MCP tool {tname} from {name}")
            schema = t.get("inputSchema") or {"type": "object", "properties": {}}

            def _make_handler(client: MCPClient, remote_name: str, full: str):
                async def _handler(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
                    decision = await ctx.permissions.request_approval(
                        tool_name=full,
                        summary=f"Run MCP tool '{remote_name}' on server '{client.name}'",
                        preview=json.dumps(args, indent=2, ensure_ascii=False),
                        preview_kind="command",
                    )
                    if not decision.approved:
                        return {"approved": False, "reason": decision.reason}
                    res = await client.call_tool(remote_name, args)
                    return {"server": client.name, "tool": remote_name, "output": res}

                return _handler

            registry.register(
                ToolSpec(
                    name=full_name,
                    description=desc,
                    parameters=schema,
                    handler=_make_handler(cli, tname, full_name),
                    read_only=False,
                    parallel_safe=False,
                )
            )
            mounted.append(full_name)
        return mounted

    async def disconnect(self, name: str) -> bool:
        cli = self.clients.get(name)
        if cli is None:
            return False
        await cli.close()
        return True

    def status(self) -> list[dict[str, Any]]:
        return [cli.to_status() for cli in self.clients.values()]

    async def close_all(self) -> None:
        for cli in self.clients.values():
            await cli.close()


_GLOBAL_MCP = MCPManager()


def get_mcp_manager() -> MCPManager:
    return _GLOBAL_MCP


async def tool_mcp_list_servers(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {"servers": _GLOBAL_MCP.status()}


async def tool_mcp_read_resource(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    server = str(args["server"])
    uri = str(args["uri"])
    cli = _GLOBAL_MCP.clients.get(server)
    if cli is None:
        raise KeyError(f"MCP server '{server}' is not configured.")
    return {"server": server, "uri": uri, "content": await cli.read_resource(uri)}


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="mcp_list_servers",
            description="List configured local MCP servers, status, tools, and resources.",
            parameters={"type": "object", "properties": {}},
            handler=tool_mcp_list_servers,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="mcp_read_resource",
            description="Read an MCP resource URI from a connected local MCP server.",
            parameters={
                "type": "object",
                "properties": {"server": {"type": "string"}, "uri": {"type": "string"}},
                "required": ["server", "uri"],
            },
            handler=tool_mcp_read_resource,
            read_only=True,
            parallel_safe=True,
        )
    )
