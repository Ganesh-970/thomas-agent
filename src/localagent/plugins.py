"""Built-in plugin catalog (GitHub, Supabase, Notion) with MCP preset wiring."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from localagent.config import LocalAgentConfig, MCPServerConfig, PluginStateConfig


@dataclass(frozen=True)
class PluginDefinition:
    id: str
    name: str
    category: str
    description: str
    icon: str
    mcp_name: str
    mcp_command: str
    mcp_args: list[str] = field(default_factory=list)
    env_fields: list[dict[str, str]] = field(default_factory=list)
    note: str = ""


PLUGIN_CATALOG: list[PluginDefinition] = [
    PluginDefinition(
        id="github",
        name="GitHub",
        category="Developer Tools",
        description="Triage PRs, issues, CI, and publish flows",
        icon="github",
        mcp_name="github",
        mcp_command="npx",
        mcp_args=["-y", "@modelcontextprotocol/server-github"],
        env_fields=[
            {
                "key": "GITHUB_PERSONAL_ACCESS_TOKEN",
                "label": "Personal Access Token (optional if gh CLI is signed in)",
                "placeholder": "ghp_...",
            }
        ],
        note="Built-in gh_issues, gh_prs, and gh_ci_status tools work out of the box when gh CLI is authenticated.",
    ),
    PluginDefinition(
        id="supabase",
        name="Supabase",
        category="Developer Tools",
        description="Manage and query databases",
        icon="supabase",
        mcp_name="supabase",
        mcp_command="npx",
        mcp_args=["-y", "@supabase/mcp-server-supabase@latest"],
        env_fields=[
            {
                "key": "SUPABASE_ACCESS_TOKEN",
                "label": "Supabase Access Token",
                "placeholder": "sbp_...",
            },
            {
                "key": "SUPABASE_PROJECT_REF",
                "label": "Project Reference (optional)",
                "placeholder": "abcdefghijklmnop",
            },
        ],
        note="Registers the Supabase MCP server (stdio via npx) so you can inspect schemas and query tables.",
    ),
    PluginDefinition(
        id="notion",
        name="Notion",
        category="Productivity",
        description="Create docs, tasks, databases",
        icon="notion",
        mcp_name="notion",
        mcp_command="npx",
        mcp_args=["-y", "@notionhq/notion-mcp-server"],
        env_fields=[
            {
                "key": "NOTION_TOKEN",
                "label": "Notion Integration Token",
                "placeholder": "ntn_...",
            }
        ],
        note="Registers the Notion MCP server (stdio via npx) for pages, tasks, and databases.",
    ),
]


def get_plugin_def(plugin_id: str) -> PluginDefinition | None:
    pid = plugin_id.strip().lower()
    for p in PLUGIN_CATALOG:
        if p.id == pid:
            return p
    return None


def list_plugins(cfg: LocalAgentConfig, query: str = "") -> list[dict[str, Any]]:
    q = query.strip().lower()
    out: list[dict[str, Any]] = []
    for p in PLUGIN_CATALOG:
        if q and q not in p.name.lower() and q not in p.description.lower() and q not in p.category.lower():
            continue
        ps = cfg.plugins.get(p.id)
        mcp_cfg = cfg.mcp_servers.get(p.mcp_name)
        env_keys_set = sorted(k for k, v in (ps.env.items() if ps else []) if v)
        out.append(
            {
                "id": p.id,
                "name": p.name,
                "category": p.category,
                "description": p.description,
                "icon": p.icon,
                "enabled": bool(ps and ps.enabled),
                "mcp_name": p.mcp_name,
                "mcp_configured": mcp_cfg is not None,
                "env_fields": p.env_fields,
                "env_keys_set": env_keys_set,
                "note": p.note,
            }
        )
    return out


def connect_plugin(
    cfg: LocalAgentConfig,
    plugin_id: str,
    env: dict[str, str] | None = None,
    register_mcp: bool = True,
) -> dict[str, Any]:
    p = get_plugin_def(plugin_id)
    if p is None:
        raise KeyError(f"Unknown plugin: {plugin_id}")

    clean_env = {k.strip(): str(v).strip() for k, v in (env or {}).items() if k.strip() and str(v).strip()}
    prev = cfg.plugins.get(p.id)
    merged_env = dict(prev.env) if prev else {}
    merged_env.update(clean_env)

    cfg.plugins[p.id] = PluginStateConfig(
        enabled=True,
        env=merged_env,
        mcp_server=p.mcp_name if register_mcp else "",
    )
    if register_mcp:
        cfg.mcp_servers[p.mcp_name] = MCPServerConfig(
            transport="stdio",
            command=p.mcp_command,
            args=list(p.mcp_args),
            env=merged_env,
        )
    cfg.save()
    return {
        "id": p.id,
        "enabled": True,
        "mcp_name": p.mcp_name if register_mcp else "",
    }


def disconnect_plugin(cfg: LocalAgentConfig, plugin_id: str) -> dict[str, Any]:
    p = get_plugin_def(plugin_id)
    if p is None:
        raise KeyError(f"Unknown plugin: {plugin_id}")
    if p.id in cfg.plugins:
        cfg.plugins[p.id].enabled = False
    cfg.save()
    return {"id": p.id, "enabled": False, "mcp_name": p.mcp_name}
