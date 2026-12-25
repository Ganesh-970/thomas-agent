"""Lightweight pure-stdlib stdio JSON-RPC 2.0 MCP client + dynamic ToolRegistry adapter."""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any

from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


class MCPStdioClient:
    """Connects to a local MCP server speaking newline-delimited JSON-RPC 2.0 over stdio."""

    def __init__(self, name: str, command: str, args: list[str] | None = None, env: dict[str, str] | None = None) -> None:
        self.name = name
        self.command = command
        self.args = args or []
        self.env = env or {}
        self._proc: asyncio.subprocess.Process | None = None
        self._next_id = 1
        self._lock = asyncio.Lock()
        self.tools: list[dict[str, Any]] = []

    @property
    def connected(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def connect(self, timeout: float = 10.0) -> list[dict[str, Any]]:
        if self.connected:
            return self.tools
        merged_env = os.environ.copy()
        merged_env.update(self.env)
        self._proc = await asyncio.create_subprocess_exec(
            self.command,
            *self.args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=merged_env,
        )
        await self._rpc(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "localagent", "version": "0.1.0"},
            },
            timeout=timeout,
        )
        await self._notify("notifications/initialized", {})
        res = await self._rpc("tools/list", {}, timeout=timeout)
        self.tools = list(res.get("tools", [])) if isinstance(res, dict) else []
        return self.tools

    async def call_tool(self, tool_name: str, arguments: dict[str, Any], timeout: float = 60.0) -> dict[str, Any]:
        if not self.connected:
            await self.connect()
        return await self._rpc(
            "tools/call",
            {"name": tool_name, "arguments": arguments},
            timeout=timeout,
        )

    async def _notify(self, method: str, params: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            return
        line = json.dumps({"jsonrpc": "2.0", "method": method, "params": params}) + "\n"
        self._proc.stdin.write(line.encode("utf-8"))
        await self._proc.stdin.drain()

    async def _rpc(self, method: str, params: dict[str, Any], timeout: float = 15.0) -> Any:
        async with self._lock:
            if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
                raise RuntimeError(f"MCP server '{self.name}' is not connected.")
            req_id = self._next_id
            self._next_id += 1
            msg = json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}) + "\n"
            self._proc.stdin.write(msg.encode("utf-8"))
            await self._proc.stdin.drain()

            async def _read_matching() -> Any:
                assert self._proc and self._proc.stdout
                while True:
                    raw = await self._proc.stdout.readline()
                    if not raw:
                        raise RuntimeError(f"MCP server '{self.name}' closed stdout unexpectedly.")
                    try:
                        obj = json.loads(raw.decode("utf-8", errors="replace"))
                    except json.JSONDecodeError:
                        continue
                    if obj.get("id") == req_id:
                        if "error" in obj:
                            raise RuntimeError(f"MCP error: {obj['error']}")
                        return obj.get("result")

            return await asyncio.wait_for(_read_matching(), timeout=timeout)

    async def close(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except TimeoutError:
                self._proc.kill()
                await self._proc.wait()
        self._proc = None


class MCPManager:
    def __init__(self) -> None:
        self.clients: dict[str, MCPStdioClient] = {}

    def register_server(self, name: str, command: str, args: list[str] | None = None, env: dict[str, str] | None = None) -> MCPStdioClient:
        cli = MCPStdioClient(name=name, command=command, args=args, env=env)
        self.clients[name] = cli
        return cli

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

            def _make_handler(client: MCPStdioClient, remote_name: str, full: str):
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

    def status(self) -> list[dict[str, Any]]:
        return [
            {
                "name": name,
                "command": cli.command,
                "args": cli.args,
                "connected": cli.connected,
                "tools": [t.get("name") for t in cli.tools],
            }
            for name, cli in self.clients.items()
        ]

    async def close_all(self) -> None:
        for cli in self.clients.values():
            await cli.close()


_GLOBAL_MCP = MCPManager()


def get_mcp_manager() -> MCPManager:
    return _GLOBAL_MCP


async def tool_mcp_list_servers(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {"servers": _GLOBAL_MCP.status()}


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="mcp_list_servers",
            description="List configured local MCP servers and their discovered tools.",
            parameters={"type": "object", "properties": {}},
            handler=tool_mcp_list_servers,
            read_only=True,
            parallel_safe=True,
        )
    )
