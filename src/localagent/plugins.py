"""Expanded plugin catalog with live CLI detection, built-in tools, STDIO & HTTP MCP presets."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from typing import Any

from localagent.auth_flows import get_real_auth_status
from localagent.config import LocalAgentConfig, MCPServerConfig, PluginStateConfig


@dataclass(frozen=True)
class PluginDefinition:
    id: str
    name: str
    category: str
    description: str
    icon: str
    kind: str = "mcp_stdio"  # builtin | mcp_stdio | mcp_http
    mcp_name: str = ""
    mcp_command: str = ""
    mcp_args: list[str] = field(default_factory=list)
    mcp_url: str = ""
    required_cli: str = ""
    builtin_tools: list[str] = field(default_factory=list)
    env_fields: list[dict[str, str]] = field(default_factory=list)
    note: str = ""


PLUGIN_CATALOG: list[PluginDefinition] = [
    # ---------- Google Workspace ----------
    PluginDefinition(
        id="google-drive",
        name="Google Drive",
        category="Google Workspace",
        description="Search, read, and organize files in Google Drive",
        icon="gdrive",
        kind="mcp_stdio",
        mcp_name="google-drive",
        mcp_command="npx",
        mcp_args=["-y", "@modelcontextprotocol/server-gdrive"],
        required_cli="npx",
        env_fields=[
            {"key": "GOOGLE_CLIENT_ID", "label": "Google OAuth Client ID", "placeholder": "...apps.googleusercontent.com"},
            {"key": "GOOGLE_CLIENT_SECRET", "label": "Google OAuth Client Secret", "placeholder": "GOCSPX-..."},
        ],
        note="Click Authorize in Browser (OAuth 2.0 + PKCE) after entering your Google Desktop OAuth Client ID.",
    ),
    PluginDefinition(
        id="google-calendar",
        name="Google Calendar",
        category="Google Workspace",
        description="List, create, and manage calendar events",
        icon="gcal",
        kind="mcp_stdio",
        mcp_name="google-calendar",
        mcp_command="npx",
        mcp_args=["-y", "@cocal/google-calendar-mcp"],
        required_cli="npx",
        env_fields=[
            {"key": "GOOGLE_CLIENT_ID", "label": "Google OAuth Client ID", "placeholder": "...apps.googleusercontent.com"},
            {"key": "GOOGLE_CLIENT_SECRET", "label": "Google OAuth Client Secret", "placeholder": "GOCSPX-..."},
        ],
        note="Click Authorize in Browser (OAuth 2.0 + PKCE) after entering your Google Desktop OAuth Client ID.",
    ),
    PluginDefinition(
        id="gmail",
        name="Gmail",
        category="Google Workspace",
        description="Read and search Gmail messages",
        icon="gmail",
        kind="mcp_stdio",
        mcp_name="gmail",
        mcp_command="npx",
        mcp_args=["-y", "@gongrzhe/server-gmail-autoauth-mcp"],
        required_cli="npx",
        env_fields=[
            {"key": "GOOGLE_CLIENT_ID", "label": "Google OAuth Client ID", "placeholder": "...apps.googleusercontent.com"},
            {"key": "GOOGLE_CLIENT_SECRET", "label": "Google OAuth Client Secret", "placeholder": "GOCSPX-..."},
        ],
        note="Click Authorize in Browser (OAuth 2.0 + PKCE) after entering your Google Desktop OAuth Client ID.",
    ),
    # ---------- Design & Media ----------
    PluginDefinition(
        id="canva",
        name="Canva",
        category="Design & Media",
        description="Browse, create, and export Canva designs",
        icon="canva",
        kind="mcp_http",
        mcp_name="canva",
        mcp_url="https://mcp.canva.com/mcp",
        env_fields=[
            {"key": "CANVA_CLIENT_ID", "label": "Canva Integration Client ID", "placeholder": "OC-..."},
            {"key": "CANVA_CLIENT_SECRET", "label": "Canva Integration Client Secret", "placeholder": "cnvca..."},
        ],
        note="Authorizes via Canva Connect OAuth 2.0 + PKCE in your browser.",
    ),
    PluginDefinition(
        id="figma",
        name="Figma",
        category="Design & Media",
        description="Inspect Figma files, frames, and design tokens",
        icon="figma",
        kind="mcp_stdio",
        mcp_name="figma",
        mcp_command="npx",
        mcp_args=["-y", "figma-developer-mcp"],
        required_cli="npx",
        env_fields=[
            {"key": "FIGMA_API_KEY", "label": "Figma Personal Access Token (optional if using OAuth)", "placeholder": "figd_..."},
            {"key": "FIGMA_CLIENT_ID", "label": "Figma OAuth Client ID (optional)", "placeholder": "..."},
            {"key": "FIGMA_CLIENT_SECRET", "label": "Figma OAuth Client Secret (optional)", "placeholder": "..."},
        ],
        note="Authorize via Figma OAuth in your browser or paste a Figma Personal Access Token.",
    ),
    # ---------- Developer Tools ----------
    PluginDefinition(
        id="github",
        name="GitHub",
        category="Developer Tools",
        description="Triage PRs, issues, CI, and publish flows",
        icon="github",
        kind="mcp_stdio",
        mcp_name="github",
        mcp_command="npx",
        mcp_args=["-y", "@modelcontextprotocol/server-github"],
        required_cli="gh",
        builtin_tools=["gh_issues", "gh_prs", "gh_ci_status"],
        env_fields=[
            {
                "key": "GITHUB_PERSONAL_ACCESS_TOKEN",
                "label": "Personal Access Token (optional if gh CLI is signed in)",
                "placeholder": "ghp_...",
            }
        ],
        note="Works immediately with built-in gh_issues, gh_prs, and gh_ci_status tools when gh CLI is installed, or via the GitHub MCP server with a PAT.",
    ),
    PluginDefinition(
        id="supabase",
        name="Supabase",
        category="Developer Tools",
        description="Manage and query databases",
        icon="supabase",
        kind="mcp_stdio",
        mcp_name="supabase",
        mcp_command="npx",
        mcp_args=["-y", "@supabase/mcp-server-supabase@latest"],
        required_cli="npx",
        env_fields=[
            {"key": "SUPABASE_ACCESS_TOKEN", "label": "Supabase Access Token", "placeholder": "sbp_..."},
            {"key": "SUPABASE_PROJECT_REF", "label": "Project Reference (optional)", "placeholder": "abcdefghijklmnop"},
        ],
        note="Registers the official Supabase MCP server (stdio via npx) to inspect schemas and query tables.",
    ),
    PluginDefinition(
        id="filesystem",
        name="Filesystem",
        category="Developer Tools",
        description="Browse, search, and edit local folders via MCP",
        icon="folder",
        kind="mcp_stdio",
        mcp_name="filesystem",
        mcp_command="npx",
        mcp_args=["-y", "@modelcontextprotocol/server-filesystem", "."],
        required_cli="npx",
        builtin_tools=["read_file", "write_file", "edit_file", "find_files", "search_code"],
        note="Zero-token local MCP preset + built-in filesystem tools.",
    ),
    PluginDefinition(
        id="git",
        name="Git",
        category="Developer Tools",
        description="Inspect history, diffs, branches, and commits",
        icon="git",
        kind="builtin",
        required_cli="git",
        builtin_tools=["git_status", "git_diff", "git_log", "git_branch_list", "git_commit"],
        note="Uses Thomas Agent's built-in local Git toolset directly — zero API keys needed.",
    ),
    PluginDefinition(
        id="docker",
        name="Docker",
        category="Developer Tools",
        description="Run untrusted code inside isolated containers",
        icon="docker",
        kind="builtin",
        required_cli="docker",
        builtin_tools=["sandbox_status", "sandbox_run"],
        note="Uses built-in Docker sandbox tools (--network=none isolation).",
    ),
    PluginDefinition(
        id="sqlite",
        name="SQLite",
        category="Developer Tools",
        description="Inspect schemas, explain, and query local SQLite DBs",
        icon="database",
        kind="builtin",
        builtin_tools=["db_schema", "db_query", "db_explain"],
        note="Built-in offline SQLite toolset — works instantly with zero external dependencies.",
    ),
    PluginDefinition(
        id="postgres",
        name="PostgreSQL",
        category="Developer Tools",
        description="Query and inspect PostgreSQL databases via MCP",
        icon="database",
        kind="mcp_stdio",
        mcp_name="postgres",
        mcp_command="npx",
        mcp_args=["-y", "@modelcontextprotocol/server-postgres"],
        required_cli="npx",
        env_fields=[
            {"key": "POSTGRES_URL", "label": "Connection String", "placeholder": "postgresql://user:pass@localhost:5432/db"},
        ],
        note="Connects to local or remote PostgreSQL via the official MCP server.",
    ),
    # ---------- Productivity ----------
    PluginDefinition(
        id="notion",
        name="Notion",
        category="Productivity",
        description="Create docs, tasks, databases",
        icon="notion",
        kind="mcp_stdio",
        mcp_name="notion",
        mcp_command="npx",
        mcp_args=["-y", "@notionhq/notion-mcp-server"],
        required_cli="npx",
        env_fields=[{"key": "NOTION_TOKEN", "label": "Notion Integration Token", "placeholder": "ntn_..."}],
        note="Registers the Notion MCP server (stdio via npx) for pages, tasks, and databases.",
    ),
    PluginDefinition(
        id="linear",
        name="Linear",
        category="Productivity",
        description="Track issues, cycles, and engineering projects",
        icon="linear",
        kind="mcp_http",
        mcp_name="linear",
        mcp_url="https://mcp.linear.app/mcp",
        env_fields=[{"key": "LINEAR_API_KEY", "label": "Linear API Key", "placeholder": "lin_api_..."}],
        note="Connects to Linear via Streamable HTTP MCP endpoint.",
    ),
    PluginDefinition(
        id="slack",
        name="Slack",
        category="Productivity",
        description="Read channels, search threads, and post updates",
        icon="slack",
        kind="mcp_stdio",
        mcp_name="slack",
        mcp_command="npx",
        mcp_args=["-y", "@modelcontextprotocol/server-slack"],
        required_cli="npx",
        env_fields=[
            {"key": "SLACK_BOT_TOKEN", "label": "Slack Bot Token", "placeholder": "xoxb-..."},
            {"key": "SLACK_TEAM_ID", "label": "Slack Team ID", "placeholder": "T01234567"},
        ],
        note="Connects via the official Slack MCP server.",
    ),
    PluginDefinition(
        id="memory",
        name="Memory",
        category="Productivity",
        description="Persistent local knowledge graph & user notes",
        icon="memory",
        kind="builtin",
        builtin_tools=["remember", "recall", "todo_write", "todo_read"],
        note="Built-in local memory & checklist — 100% offline, zero API keys needed.",
    ),
    # ---------- Web & Browser ----------
    PluginDefinition(
        id="playwright",
        name="Playwright Browser",
        category="Web & Browser",
        description="Automate pages, click, type, and inspect UI",
        icon="browser",
        kind="mcp_stdio",
        mcp_name="playwright",
        mcp_command="npx",
        mcp_args=["-y", "@playwright/mcp@latest"],
        required_cli="npx",
        builtin_tools=["browser_open", "browser_click", "browser_type", "browser_read", "browser_screenshot"],
        note="Works via built-in `/browser on` or the official Playwright MCP server.",
    ),
    PluginDefinition(
        id="fetch",
        name="Web Fetch",
        category="Web & Browser",
        description="Fetch and extract clean text from web URLs",
        icon="globe",
        kind="builtin",
        builtin_tools=["fetch_url"],
        note="Built-in opt-in URL reader (toggle anytime with `/web on|off`).",
    ),
    PluginDefinition(
        id="brave-search",
        name="Brave Search",
        category="Web & Browser",
        description="Live web and local search via MCP",
        icon="globe",
        kind="mcp_stdio",
        mcp_name="brave-search",
        mcp_command="npx",
        mcp_args=["-y", "@modelcontextprotocol/server-brave-search"],
        required_cli="npx",
        env_fields=[{"key": "BRAVE_API_KEY", "label": "Brave Search API Key", "placeholder": "BSA..."}],
        note="Connects to Brave Search MCP server for grounded web search.",
    ),
]


def get_plugin_def(plugin_id: str) -> PluginDefinition | None:
    pid = plugin_id.strip().lower()
    for p in PLUGIN_CATALOG:
        if p.id == pid:
            return p
    return None


def _check_plugin_readiness(p: PluginDefinition, env: dict[str, str]) -> dict[str, Any]:
    cli_ok = True if not p.required_cli else bool(shutil.which(p.required_cli) or shutil.which(f"{p.required_cli}.cmd"))
    missing_env = [
        f["key"]
        for f in p.env_fields
        if "optional" not in f["label"].lower() and not env.get(f["key"], "").strip()
    ]
    if p.kind == "builtin":
        ready = cli_ok
        reason = "" if cli_ok else f"Missing required CLI: {p.required_cli}"
    else:
        if missing_env:
            ready = False
            reason = f"Set {', '.join(missing_env)}"
        elif p.required_cli and not cli_ok and not p.builtin_tools:
            ready = False
            reason = f"Install {p.required_cli} (Node.js/CLI) to launch MCP server"
        else:
            ready = True
            reason = ""
    return {
        "cli_available": cli_ok,
        "missing_env": missing_env,
        "ready": ready,
        "readiness_note": reason,
    }


def list_plugins(cfg: LocalAgentConfig, query: str = "") -> list[dict[str, Any]]:
    q = query.strip().lower()
    out: list[dict[str, Any]] = []
    for p in PLUGIN_CATALOG:
        if q and q not in p.name.lower() and q not in p.description.lower() and q not in p.category.lower():
            continue
        ps = cfg.plugins.get(p.id)
        env = dict(ps.env) if ps else {}
        mcp_cfg = cfg.mcp_servers.get(p.mcp_name) if p.mcp_name else None
        status = _check_plugin_readiness(p, env)
        auth = get_real_auth_status(p.id, env)
        out.append(
            {
                "id": p.id,
                "name": p.name,
                "category": p.category,
                "description": p.description,
                "icon": p.icon,
                "kind": p.kind,
                "enabled": bool(ps and ps.enabled),
                "authenticated": bool(auth.get("authenticated")),
                "auth_method": auth.get("method", "none"),
                "auth_detail": auth.get("detail", ""),
                "oauth_supported": bool(auth.get("oauth_supported")),
                "console_url": auth.get("console_url", ""),
                "client_id_configured": bool(auth.get("client_id_configured")),
                "cli_auth_available": bool(auth.get("cli_auth_available")),
                "mcp_name": p.mcp_name,
                "mcp_configured": mcp_cfg is not None,
                "required_cli": p.required_cli,
                "builtin_tools": p.builtin_tools,
                "env_fields": p.env_fields,
                "env_keys_set": sorted(k for k, v in env.items() if v),
                "note": p.note,
                **status,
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

    use_mcp = bool(register_mcp and p.mcp_name and p.kind in {"mcp_stdio", "mcp_http"})
    cfg.plugins[p.id] = PluginStateConfig(
        enabled=True,
        env=merged_env,
        mcp_server=p.mcp_name if use_mcp else "",
    )

    if use_mcp:
        if p.kind == "mcp_http":
            headers = {}
            api_key = merged_env.get("LINEAR_API_KEY") or merged_env.get("API_KEY") or ""
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            cfg.mcp_servers[p.mcp_name] = MCPServerConfig(
                transport="http",
                url=p.mcp_url,
                headers=headers,
            )
        else:
            args = list(p.mcp_args)
            if p.id == "postgres" and merged_env.get("POSTGRES_URL"):
                args.append(merged_env["POSTGRES_URL"])
            cfg.mcp_servers[p.mcp_name] = MCPServerConfig(
                transport="stdio",
                command=p.mcp_command,
                args=args,
                env=merged_env,
            )
    cfg.save()
    readiness = _check_plugin_readiness(p, merged_env)
    return {
        "id": p.id,
        "kind": p.kind,
        "enabled": True,
        "mcp_name": p.mcp_name if use_mcp else "",
        "builtin_tools": p.builtin_tools,
        **readiness,
    }


def disconnect_plugin(cfg: LocalAgentConfig, plugin_id: str) -> dict[str, Any]:
    from localagent.auth_flows import delete_credential

    p = get_plugin_def(plugin_id)
    if p is None:
        raise KeyError(f"Unknown plugin: {plugin_id}")
    if p.id in cfg.plugins:
        cfg.plugins[p.id].enabled = False
    delete_credential(p.id)
    cfg.save()
    return {"id": p.id, "enabled": False, "mcp_name": p.mcp_name}


_PLUGIN_ALIASES: list[tuple[str, str]] = [
    ("google drive", "google-drive"),
    ("google-drive", "google-drive"),
    ("gdrive", "google-drive"),
    ("my drive", "google-drive"),
    ("drive", "google-drive"),
    ("google calendar", "google-calendar"),
    ("google-calendar", "google-calendar"),
    ("gcal", "google-calendar"),
    ("calendar", "google-calendar"),
    ("calender", "google-calendar"),  # common misspelling
    ("gmail", "gmail"),
    ("canva", "canva"),
    ("figma", "figma"),
    ("github", "github"),
    ("notion", "notion"),
    ("slack", "slack"),
    ("linear", "linear"),
    ("supabase", "supabase"),
    ("postgres", "postgres"),
    ("postgresql", "postgres"),
    ("sqlite", "sqlite"),
    ("docker", "docker"),
    ("playwright", "playwright"),
    ("brave search", "brave-search"),
    ("brave", "brave-search"),
]


def find_plugin_id_in_text(text: str) -> str | None:
    """Match a plugin/app mention in natural language (handles typos like 'calender')."""
    import re

    tl = text.lower()
    for phrase, pid in _PLUGIN_ALIASES:
        if re.search(rf"\b{re.escape(phrase)}\b", tl):
            return pid
    return None
