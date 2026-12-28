"""Thomas Agent Plugin Developer SDK — build validated, permission-scoped plugins cleanly."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

VALID_PERMISSIONS = frozenset({"read", "write", "exec", "network", "oauth"})

PluginHandler = Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass
class PluginTool:
    name: str
    description: str
    permission: str
    handler: PluginHandler


@dataclass
class ThomasPlugin:
    """Base SDK descriptor for third-party and local Thomas Agent plugins."""

    id: str
    name: str
    version: str = "1.0.0"
    author: str = "community"
    description: str = ""
    permissions: list[str] = field(default_factory=list)
    tools: list[PluginTool] = field(default_factory=list)

    def tool(self, name: str, description: str, permission: str = "read"):
        if permission not in VALID_PERMISSIONS:
            raise ValueError(f"Invalid permission '{permission}'. Must be one of {sorted(VALID_PERMISSIONS)}.")

        def _decorator(fn: PluginHandler) -> PluginHandler:
            self.tools.append(PluginTool(name=name, description=description, permission=permission, handler=fn))
            return fn

        return _decorator

    def validate(self) -> dict[str, Any]:
        issues: list[str] = []
        if not self.id or " " in self.id:
            issues.append("Plugin id must be non-empty and contain no spaces.")
        if not self.name:
            issues.append("Plugin name is required.")
        for perm in self.permissions:
            if perm not in VALID_PERMISSIONS:
                issues.append(f"Unknown permission scope: {perm}")
        return {"valid": len(issues) == 0, "issues": issues, "tool_count": len(self.tools)}

    def manifest(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "author": self.author,
            "description": self.description,
            "permissions": sorted(set(self.permissions)),
            "tools": [{"name": t.name, "description": t.description, "permission": t.permission} for t in self.tools],
        }
