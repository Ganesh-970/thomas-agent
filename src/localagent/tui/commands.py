"""Single-source-of-truth slash command catalog & dispatcher for LocalAgent TUI."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from localagent.tui.app import LocalAgentTUI


@dataclass(frozen=True)
class SlashCommand:
    name: str
    usage: str
    description: str


SLASH_COMMANDS: list[SlashCommand] = [
    SlashCommand("/help", "/help", "Show all available slash commands"),
    SlashCommand("/plan", "/plan", "Switch to Plan Mode (read-only tools)"),
    SlashCommand("/normal", "/normal", "Switch to Normal Mode (full read/write/shell/git)"),
    SlashCommand("/approve", "/approve", "Toggle auto-approve for non-destructive ops"),
    SlashCommand("/models", "/models [alias]", "List models or hot-swap (coder:fast, coder, architect)"),
    SlashCommand("/style", "/style <auto|default|deep|creative|docs>", "Switch writing/reasoning profile & sampling"),
    SlashCommand("/load", '/load "<path>"', "Load a long document/file into conversation context"),
    SlashCommand("/docs", '/docs [path]', "Generate structured technical docs for a file or project"),
    SlashCommand("/pdf", '/pdf "<path>"', "Extract readable text from a local PDF file"),
    SlashCommand("/ppt", '/ppt <title> [--theme dark|light|ocean] [--out "<path>"]', "Create an animated 16:9 PowerPoint (.pptx) deck"),
    SlashCommand("/xlsx", '/xlsx "<path>"', "Read sheets & cells from a local Excel (.xlsx) workbook"),
    SlashCommand("/skills", "/skills", "List installed System & Personal SKILL.md skills"),
    SlashCommand("/skill", "/skill <use|install|create|delete> ...", "Use, import (GitHub/local/ZIP), create, or delete skills"),
    SlashCommand("/clone", "/clone <github_url> [dest_dir]", "Clone a full GitHub repository to a verified local folder"),
    SlashCommand("/plugins", "/plugins [connect|disconnect id]", "List/manage 19 plugins (Drive, Calendar, Canva, GitHub, Notion...)"),
    SlashCommand("/connect", "/connect <plugin_id> [--client-id ID] [--client-secret SEC]", "Open real browser OAuth/login for Drive, Calendar, Canva, GitHub..."),
    SlashCommand("/tasks", "/tasks", "Show active multi-step task checklist"),
    SlashCommand("/memory", "/memory", "Show persistent local memory entries"),
    SlashCommand("/web", "/web <on|off>", "Toggle optional URL reading tool (OFF by default)"),
    SlashCommand("/mcp", "/mcp [list|add|add-http|connect|disconnect|remove]", "Manage STDIO & Streamable HTTP MCP servers"),
    SlashCommand("/hooks", "/hooks [add event cmd]", "List or add local lifecycle hooks (pre_tool, post_tool, etc.)"),
    SlashCommand("/subagent", "/subagent <research|docs|coder> <task>", "Run an isolated child subagent task"),
    SlashCommand("/lsp", "/lsp [diag path]", "List local LSP servers or run offline syntax diagnostics"),
    SlashCommand("/browser", "/browser <on|show|off>", "Toggle local Playwright browser (headless/visible/off)"),
    SlashCommand("/vscode", "/vscode [open]", "Inspect VS Code companion ext or open workspace in VS Code"),
    SlashCommand("/audit", "/audit [path]", "Run automated local security audit on workspace"),
    SlashCommand("/index", "/index [query]", "Build AST symbol index & import dependency graph"),
    SlashCommand("/metrics", "/metrics", "Show agent observability (runs, tokens, errors, latency)"),
    SlashCommand("/voice", "/voice [say text]", "Check local TTS/STT or speak a short message offline"),
    SlashCommand("/gh", "/gh <issues|prs|ci>", "Inspect GitHub issues, PRs, or CI status via gh CLI"),
    SlashCommand("/sandbox", "/sandbox [cmd]", "Check Docker sandbox status or run isolated command"),
    SlashCommand("/remote", "/remote", "Show local bearer token setup for opt-in remote monitoring"),
    SlashCommand("/edit", '/edit <prompt> --img "<src>" [--out "<dest>"]', "Edit a local photo on GPU and save verified output"),
    SlashCommand("/image", "/image <prompt>", "Generate a local image (if t2i model is installed)"),
    SlashCommand("/media", "/media", "Check image readiness & list real saved files in media/"),
    SlashCommand("/open", "/open [path]", "Open latest saved image (or folder/file) in OS viewer"),
    SlashCommand("/resume", "/resume [session_id]", "Resume latest or specified saved SQLite session"),
    SlashCommand("/cd", "/cd <path>", "Change active working directory / project root"),
    SlashCommand("/files", "/files [depth]", "Show project directory tree"),
    SlashCommand("/git", "/git [diff|log]", "Show git status, diff, or recent commits"),
    SlashCommand("/bench", "/bench", "Run offline latency & throughput benchmark suite"),
    SlashCommand("/pet", "/pet", "Interact with the red mascot (jump & wave!)"),
    SlashCommand("/rename", "/rename <name>", "Rename the assistant in localagent.toml"),
    SlashCommand("/clear", "/clear", "Clear conversation & start a fresh session"),
]


def filter_slash_commands(prefix: str) -> list[SlashCommand]:
    """Return slash commands matching the typed prefix (e.g. '/', '/m', '/ed')."""
    token = prefix.strip().split(None, 1)[0].lower() if prefix.strip() else "/"
    if not token.startswith("/"):
        return []
    if token == "/":
        return list(SLASH_COMMANDS)
    starts = [c for c in SLASH_COMMANDS if c.name.startswith(token)]
    if starts:
        return starts
    return [c for c in SLASH_COMMANDS if token[1:] in c.name or token[1:] in c.description.lower()]


def build_help_text() -> str:
    lines = ["Available slash commands (type `/` anytime for live autocomplete):"]
    for c in SLASH_COMMANDS:
        lines.append(f"  {c.usage:<46} {c.description}")
    return "\n".join(lines)


async def handle_slash_command(app: LocalAgentTUI, raw: str) -> bool:
    """Return True if raw was handled as a slash command."""
    if not raw.startswith("/"):
        return False

    parts = raw.strip().split(None, 1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "/help":
        app.log_system(build_help_text())
        return True

    if cmd == "/style":
        from localagent.runtime.profiles import PROFILES

        if not arg:
            cur = app.runtime.profile_override or "auto"
            lines = [f"Active style profile: {cur}"]
            for p in PROFILES.values():
                lines.append(f"  {p.name:<10} temp={p.temperature} max_tok={p.max_tokens} — {p.description}")
            lines.append("  auto       auto-detects creative / docs / deep / default per prompt")
            app.log_system("\n".join(lines))
            return True
        choice = arg.lower().strip()
        if choice == "auto":
            app.runtime.profile_override = None
            app.log_system("Style set to AUTO (detects deep / creative / docs / default).")
        elif choice in PROFILES:
            app.runtime.profile_override = choice
            p = PROFILES[choice]
            app.log_system(f"Style set to '{choice}' (temp={p.temperature}, top_p={p.top_p}, max_tokens={p.max_tokens}).")
        else:
            app.log_system(f"Unknown style '{choice}'. Choose: auto, default, deep, creative, docs.")
        return True

    if cmd == "/load":
        if not arg:
            app.log_system('Usage: /load "C:\\full\\path\\to\\file.txt"')
            return True
        from localagent.runtime.context_manager import read_text_for_context

        target = Path(arg.strip('"').strip("'")).expanduser()
        if not target.is_absolute():
            target = (app.runtime.cwd / target).resolve()
        if not target.is_file():
            app.log_system(f"File not found: {target}")
            return True
        raw_text = target.read_text(encoding="utf-8", errors="replace")
        snippet, was_trunc, est_tok = read_text_for_context(raw_text)
        msg = f"[Loaded local file into context: {target} (~{est_tok} tokens{' , middle trimmed' if was_trunc else ''})]\n\n{snippet}"
        app.runtime.history.append({"role": "user", "content": msg})
        if app.runtime.session_id:
            await app.runtime.store.append_message(app.runtime.session_id, "user", msg)
        app.log_system(f"Loaded '{target.name}' into context (~{est_tok} tokens). Ask any question about it!")
        return True

    if cmd == "/docs":
        import asyncio as _asyncio

        from localagent.runtime.context_manager import read_text_for_context

        target = Path(arg.strip('"').strip("'")).expanduser() if arg else app.runtime.cwd
        if not target.is_absolute():
            target = (app.runtime.cwd / target).resolve()
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        if target.is_file():
            raw_text = target.read_text(encoding="utf-8", errors="replace")
            snippet, _, _ = read_text_for_context(raw_text, max_chars=24000)
            prompt = f"Write detailed technical documentation for `{target.name}`:\n\n```\n{snippet}\n```"
        elif target.is_dir():
            scan = await app.runtime.registry.execute_one(ctx, "project_scan", {"path": str(target)})
            tree = await app.runtime.registry.execute_one(ctx, "tree", {"path": str(target), "max_depth": 3})
            prompt = (
                f"Write comprehensive technical documentation for the project at `{target}`.\n"
                f"Project scan: {scan.get('result')}\n\n"
                f"Directory tree:\n```\n{tree.get('result', {}).get('tree_text', '')}\n```"
            )
        else:
            app.log_system(f"Path not found: {target}")
            return True
        app._active_task = _asyncio.create_task(
            app.runtime.run_turn(prompt, app._emit_event, override_profile="docs")
        )
        return True

    if cmd == "/pdf":
        if not arg:
            app.log_system('Usage: /pdf "C:\\full\\path\\to\\file.pdf"')
            return True
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        res = await app.runtime.registry.execute_one(ctx, "read_file", {"path": arg.strip('"').strip("'")})
        if res.get("ok"):
            txt = res["result"].get("raw_content", "")
            app.log_system(txt[:6000] + ("\n... [truncated]" if len(txt) > 6000 else ""))
        else:
            app.log_system(f"PDF error: {res.get('error')}")
        return True

    if cmd == "/xlsx":
        if not arg:
            app.log_system('Usage: /xlsx "C:\\full\\path\\to\\sheet.xlsx"')
            return True
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        res = await app.runtime.registry.execute_one(ctx, "read_xlsx", {"path": arg.strip('"').strip("'")})
        if res.get("ok"):
            lines = [f"Sheets: {', '.join(res['result']['sheet_names'])}"]
            for sname, rows in res["result"]["sheets"].items():
                lines.append(f"\n=== {sname} ===")
                for r in rows[:30]:
                    lines.append(" | ".join(str(x) for x in r))
            app.log_system("\n".join(lines))
        else:
            app.log_system(f"Excel error: {res.get('error')}")
        return True

    if cmd == "/ppt":
        import asyncio as _asyncio

        if not arg:
            app.log_system('Usage: /ppt <topic> [--theme dark|light|ocean] [--out "C:\\path\\deck.pptx"]')
            return True
        prompt = (
            f"Create an animated 16:9 PowerPoint presentation (.pptx) using `create_pptx` with `animate=true` "
            f"and 4-6 concise, well-structured slides for: {arg}. "
            "Use real bullets and speaker notes."
        )
        app._active_task = _asyncio.create_task(app.runtime.run_turn(prompt, app._emit_event))
        return True

    if cmd == "/skills":
        from localagent.tools.skills import list_installed_skills, personal_skills_dir, system_skills_dir

        items = list_installed_skills(app.cfg)
        if not items:
            app.log_system(
                f"No skills installed yet.\n"
                f"  System dir:   {system_skills_dir(app.cfg)}\n"
                f"  Personal dir: {personal_skills_dir()}\n"
                "Import one with: /skill install <github_url_or_local_path>"
            )
            return True
        lines = [
            f"Installed skills ({len(items)}) — system: {system_skills_dir(app.cfg)} | personal: {personal_skills_dir()}:"
        ]
        for s in items:
            tag = "System" if s.get("scope") == "system" else "Personal"
            lines.append(f"  - [{tag}] {s['name']}: {s['description']}")
        app.log_system("\n".join(lines))
        return True

    if cmd == "/skill":
        from localagent.tools.skills import (
            create_skill,
            delete_skill,
            install_skill_from_github,
            install_skill_from_local,
            list_installed_skills,
        )

        usage = (
            "Usage:\n"
            "  /skill use <name>                         Activate an installed skill\n"
            "  /skill install <github_url|owner/repo>    Import SKILL.md from GitHub\n"
            "  /skill install <local_folder_or_zip>      Import local folder, SKILL.md, or ZIP\n"
            "  /skill create <name> <description>        Create a new personal skill\n"
            "  /skill delete <name>                      Delete a personal skill\n"
            "Example: /skill use deep-research"
        )
        if not arg or arg.lower().strip() == "list":
            items = list_installed_skills(app.cfg)
            if not items:
                app.log_system(usage)
                return True
            lines = [f"Installed skills ({len(items)}):"]
            for s in items:
                tag = "System" if s.get("scope") == "system" else "Personal"
                lines.append(f"  - [{tag}] {s['name']}: {s['description']}")
            lines.append("\n" + usage)
            app.log_system("\n".join(lines))
            return True

        # Guard against users copying the literal placeholder string
        if "<name>" in arg or "<github_url" in arg or " OR " in arg:
            app.log_system(usage)
            return True

        sub_parts = arg.split(None, 1)
        if len(sub_parts) < 2:
            app.log_system(usage)
            return True
        action, target = sub_parts[0].lower(), sub_parts[1].strip().strip('"').strip("'")
        if action == "install":
            p = Path(target).expanduser()
            if p.exists():
                app.log_system(f"Importing local skill from: {p} ...")
                try:
                    res = install_skill_from_local(app.cfg, str(p), scope="personal")
                    app.log_system(f"Installed personal skill '{res['name']}' -> {res['path']} ({res['bytes']} bytes)")
                except Exception as exc:
                    app.log_error(str(exc))
                return True
            app.log_system(f"Fetching SKILL.md from GitHub: {target} ...")
            try:
                res = await install_skill_from_github(app.cfg, target, scope="personal")
                app.log_system(
                    f"Installed personal skill '{res['name']}' -> {res['path']} ({res['bytes']} bytes)"
                )
            except Exception as exc:
                app.log_error(str(exc))
            return True
        if action == "use":
            found = next((s for s in list_installed_skills(app.cfg) if s["name"].lower() == target.lower()), None)
            if not found:
                app.log_system(f"Skill '{target}' not found. Run /skills to list installed skills.")
                return True
            text = Path(found["path"]).read_text(encoding="utf-8", errors="replace")
            msg = f"[Active Skill: {found['name']}]\n{text[:12000]}"
            app.runtime.history.append({"role": "system", "content": msg})
            app.log_system(f"Loaded skill '{found['name']}' into active session context.")
            return True
        if action == "create":
            cp = target.split(None, 1)
            sname = cp[0]
            sdesc = cp[1] if len(cp) > 1 else "Custom personal skill"
            res = create_skill(
                app.cfg,
                name=sname,
                description=sdesc,
                instructions=f"# {sname}\n\n{sdesc}\n\n1. Understand the user's goal.\n2. Execute step-by-step and verify results.\n",
                scope="personal",
            )
            app.log_system(f"Created personal skill '{res['name']}' -> {res['path']}")
            return True
        if action in {"delete", "rm", "remove"}:
            try:
                ok = delete_skill(app.cfg, target, scope="personal")
                app.log_system(f"Deleted personal skill '{target}'." if ok else f"Personal skill '{target}' not found.")
            except Exception as exc:
                app.log_error(str(exc))
            return True
        app.log_system("Unknown /skill action.\n" + usage)
        return True

    if cmd == "/clone":
        from localagent.tools.skills import clone_github_repo

        if not arg:
            app.log_system("Usage: /clone <github_url_or_owner/repo> [dest_dir]")
            return True
        cparts = arg.split(None, 1)
        url_t = cparts[0].strip().strip('"').strip("'")
        dest_t = cparts[1].strip().strip('"').strip("'") if len(cparts) > 1 else None
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        app.log_system(f"Cloning {url_t} ...")
        res = await clone_github_repo(ctx, url_t, dest_t)
        if res.get("ok"):
            app.log_system(f"Cloned `{res['repo']}` (verified on disk) -> {res['path']}")
        else:
            app.log_error(str(res.get("error") or res.get("reason") or "Clone failed."))
        return True

    if cmd == "/connect":
        import shlex

        from localagent.auth_flows import OAUTH_SPECS, start_browser_auth_flow
        from localagent.plugins import connect_plugin, find_plugin_id_in_text, get_plugin_def

        if not arg:
            ids = ", ".join(sorted(OAUTH_SPECS.keys()))
            app.log_system(
                f"Usage: /connect <plugin_id> [--client-id <ID>] [--client-secret <SECRET>]\n"
                f"Supported OAuth / browser plugins: {ids}"
            )
            return True
        try:
            tokens = shlex.split(arg)
        except ValueError:
            tokens = arg.split()
        raw_id = tokens[0]
        pid = get_plugin_def(raw_id).id if get_plugin_def(raw_id) else (find_plugin_id_in_text(arg) or raw_id.lower())
        pdef = get_plugin_def(pid)
        if not pdef:
            app.log_error(f"Unknown plugin '{raw_id}'. Run /plugins to see all available IDs.")
            return True
        cid = ""
        csec = ""
        i = 1
        while i < len(tokens):
            if tokens[i] == "--client-id" and i + 1 < len(tokens):
                cid = tokens[i + 1]
                i += 2
            elif tokens[i] == "--client-secret" and i + 1 < len(tokens):
                csec = tokens[i + 1]
                i += 2
            else:
                i += 1
        spec = OAUTH_SPECS.get(pdef.id)
        if spec and (cid or csec):
            extra_env: dict[str, str] = {}
            if cid:
                extra_env[spec.client_id_env] = cid
            if csec and spec.client_secret_env:
                extra_env[spec.client_secret_env] = csec
            connect_plugin(app.cfg, pdef.id, env=extra_env, register_mcp=True)
        ps = app.cfg.plugins.get(pdef.id)
        flow = await start_browser_auth_flow(
            pdef.id,
            client_id=cid,
            client_secret=csec,
            env_overrides=dict(ps.env) if ps else {},
            open_browser=True,
        )
        if flow.get("ok"):
            app.log_system(f"[{pdef.name}] {flow.get('message')}")
        else:
            app.log_system(f"[{pdef.name}] {flow.get('message')}")
        return True

    if cmd == "/plugins":
        from localagent.plugins import connect_plugin, disconnect_plugin, list_plugins
        from localagent.tools.mcp_client import get_mcp_manager

        if arg.startswith("connect "):
            pid = arg.split(None, 1)[1].strip()
            try:
                res = connect_plugin(app.cfg, pid, register_mcp=True)
                get_mcp_manager().sync_from_config(app.cfg.mcp_servers)
                app.log_system(f"Enabled plugin '{res['id']}'. Run `/connect {res['id']}` for browser OAuth login if needed.")
            except Exception as exc:
                app.log_error(str(exc))
            return True
        if arg.startswith("disconnect "):
            pid = arg.split(None, 1)[1].strip()
            try:
                res = disconnect_plugin(app.cfg, pid)
                if res.get("mcp_name"):
                    await get_mcp_manager().disconnect(res["mcp_name"])
                app.log_system(f"Disconnected plugin '{res['id']}' and cleared saved credentials.")
            except Exception as exc:
                app.log_error(str(exc))
            return True
        items = list_plugins(app.cfg)
        lines = ["Plugins (use `/connect <id>` for browser auth or `/plugins connect|disconnect <id>`):"]
        for p in items:
            if p.get("authenticated"):
                state = f"CONNECTED ({p.get('auth_method')})"
            elif p.get("kind") == "builtin" and p.get("ready"):
                state = "BUILT-IN READY"
            else:
                state = "NOT CONNECTED"
            lines.append(f"  - [{p['category']}] {p['id']} [{state}]: {p['description']}")
        app.log_system("\n".join(lines))
        return True

    if cmd == "/tasks":
        from localagent.tools.agent_utils import get_todos

        items = get_todos()
        if not items:
            app.log_system("Task checklist is empty.")
            return True
        app.log_system("\n".join(f"  [{it['status']}] {it['content']}" for it in items))
        return True

    if cmd == "/memory":
        from localagent.tools.agent_utils import load_memory

        mem = load_memory(app.cfg.data_path)
        if not mem:
            app.log_system("Local memory is empty.")
            return True
        app.log_system("\n".join(f"  {k}: {v}" for k, v in mem.items()))
        return True

    if cmd == "/web":
        from localagent.tools.agent_utils import is_web_enabled, set_web_enabled

        if arg.lower() == "on":
            set_web_enabled(True)
            app.log_system("Web link fetching ENABLED for this session (`fetch_url` active). Inference remains 100% local.")
        elif arg.lower() == "off":
            set_web_enabled(False)
            app.log_system("Web link fetching DISABLED (strict offline mode).")
        else:
            app.log_system(f"Web link fetching is currently {'ON' if is_web_enabled() else 'OFF'}. Use /web on or /web off.")
        return True

    if cmd == "/mcp":
        import shlex

        from localagent.config import MCPServerConfig
        from localagent.tools.mcp_client import get_mcp_manager

        mgr = get_mcp_manager()
        mgr.sync_from_config(app.cfg.mcp_servers)
        if arg.startswith("connect "):
            target = arg.split(" ", 1)[1].strip()
            try:
                mounted = await mgr.connect_and_mount(target, app.runtime.registry)
                app.log_system(f"Connected MCP '{target}' — mounted {len(mounted)} tool(s): {', '.join(mounted)}")
            except Exception as exc:
                app.log_error(str(exc))
            return True
        if arg.startswith("disconnect "):
            target = arg.split(" ", 1)[1].strip()
            ok = await mgr.disconnect(target)
            app.log_system(f"Disconnected MCP '{target}'." if ok else f"MCP '{target}' not found.")
            return True
        if arg.startswith("add-http "):
            parts_m = arg[9:].strip().split(None, 1)
            if len(parts_m) < 2:
                app.log_system("Usage: /mcp add-http <name> <url>")
                return True
            sname, url = parts_m[0], parts_m[1].strip()
            sc = MCPServerConfig(transport="http", url=url)
            app.cfg.mcp_servers[sname] = sc
            app.cfg.save()
            mgr.register_server(name=sname, transport="http", url=url)
            app.log_system(f"Saved Streamable HTTP MCP '{sname}' -> {url}")
            return True
        if arg.startswith("add "):
            try:
                tokens = shlex.split(arg[4:].strip())
            except ValueError as exc:
                app.log_error(f"Invalid arguments: {exc}")
                return True
            if len(tokens) < 2:
                app.log_system("Usage: /mcp add <name> <command> [args...]")
                return True
            sname, command, args_m = tokens[0], tokens[1], tokens[2:]
            sc = MCPServerConfig(transport="stdio", command=command, args=args_m)
            app.cfg.mcp_servers[sname] = sc
            app.cfg.save()
            mgr.register_server(name=sname, transport="stdio", command=command, args=args_m)
            app.log_system(f"Saved STDIO MCP '{sname}' -> {command} {' '.join(args_m)}")
            return True
        if arg.startswith("remove ") or arg.startswith("delete "):
            target = arg.split(None, 1)[1].strip()
            await mgr.unregister_server(target, app.runtime.registry)
            if target in app.cfg.mcp_servers:
                del app.cfg.mcp_servers[target]
                app.cfg.save()
            app.log_system(f"Removed MCP server '{target}'.")
            return True
        st = mgr.status()
        if not st:
            app.log_system(
                "No MCP servers configured.\n"
                "  /mcp add <name> <command> [args...]   Add a STDIO MCP server\n"
                "  /mcp add-http <name> <url>            Add a Streamable HTTP MCP server\n"
                "  Or manage visually in `localagent web` -> Plugins · Skills · MCPs"
            )
            return True
        lines = ["MCP servers:"]
        for s in st:
            t_label = "HTTP" if s.get("transport") == "http" else "STDIO"
            err = f" | err={s['last_error']}" if s.get("last_error") else ""
            lines.append(f"  - [{t_label}] {s['name']}: connected={s['connected']} tools={s['tools']}{err}")
        app.log_system("\n".join(lines))
        return True

    if cmd == "/hooks":
        if arg.startswith("add "):
            parts_h = arg[4:].strip().split(None, 1)
            if len(parts_h) < 2:
                app.log_system("Usage: /hooks add <pre_prompt|pre_tool|post_tool|post_turn|on_error> <command>")
                return True
            try:
                spec = app.runtime.hooks.add_hook(parts_h[0], parts_h[1])
                app.log_system(f"Added hook [{spec.event}]: {spec.command}")
            except Exception as exc:
                app.log_error(str(exc))
            return True
        if not app.runtime.hooks.hooks:
            app.log_system("No hooks configured. Add via `/hooks add post_tool <cmd>` or [[hooks]] in config/localagent.toml.")
            return True
        app.log_system(
            "\n".join(f"  [{h.event}] match={h.tool_match} -> {h.command}" for h in app.runtime.hooks.hooks)
        )
        return True

    if cmd == "/subagent":
        import asyncio as _asyncio

        from localagent.runtime.subagents import run_subagent_task

        sub_p = arg.split(None, 1)
        if len(sub_p) < 2:
            app.log_system("Usage: /subagent <research|docs|coder> <task>")
            return True
        role, task_txt = sub_p[0], sub_p[1]
        app.log_system(f"Starting isolated '{role}' subagent…")

        async def _sub() -> None:
            ctx = app.runtime._make_tool_ctx(app._emit_event)
            try:
                res = await run_subagent_task(ctx, role=role, task=task_txt)
                app.log_system(f"[Subagent:{role}] ({res['elapsed_ms']:.0f}ms, {res['tool_calls']} tools)\n{res['summary']}")
            except Exception as exc:
                app.log_error(str(exc))

        app._active_task = _asyncio.create_task(_sub())
        return True

    if cmd == "/lsp":
        from localagent.tools.lsp import detect_lsp_servers

        if arg.startswith("diag "):
            fp = arg[5:].strip().strip('"').strip("'")
            ctx = app.runtime._make_tool_ctx(app._emit_event)
            res = await app.runtime.registry.execute_one(ctx, "lsp_diagnostics", {"path": fp})
            app.log_system(str(res.get("result") or res.get("error")))
            return True
        servers = detect_lsp_servers()
        lines = [
            "Offline Python AST diagnostics: READY",
            "External LSP servers detected: " + (", ".join(f"{ext} ({cmd[0]})" for ext, cmd in servers.items()) or "none (install pyright-langserver, typescript-language-server, rust-analyzer, gopls)"),
        ]
        app.log_system("\n".join(lines))
        return True

    if cmd == "/browser":
        from localagent.tools.browser import is_browser_enabled, set_browser_enabled

        if arg.lower() == "on":
            set_browser_enabled(True, headless=True)
            app.log_system("Local Playwright browser ENABLED (headless). `/browser off` to disable.")
        elif arg.lower() == "show":
            set_browser_enabled(True, headless=False)
            app.log_system("Local Playwright browser ENABLED (visible window). `/browser off` to disable.")
        elif arg.lower() == "off":
            set_browser_enabled(False)
            app.log_system("Local browser automation DISABLED (strict offline mode).")
        else:
            app.log_system(
                f"Browser automation is {'ON' if is_browser_enabled() else 'OFF'}. "
                "Use `/browser on|show|off`. (Optional: uv pip install -e '.[browser]' && playwright install chromium)"
            )
        return True

    if cmd == "/vscode":
        import shutil
        import subprocess

        ext_dir = app.cfg.project_root / "vscode-localagent"
        if arg.lower() == "open" and shutil.which("code"):
            subprocess.Popen(["code", str(app.runtime.cwd)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            app.log_system(f"Opened {app.runtime.cwd} in VS Code.")
            return True
        app.log_system(
            f"VS Code companion extension: {ext_dir}\n"
            f"VS Code CLI detected: {bool(shutil.which('code'))}\n"
            "Run `/vscode open` to open the active workspace in VS Code."
        )
        return True

    if cmd == "/audit":
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        res = await app.runtime.registry.execute_one(ctx, "security_audit", {"path": arg or "."})
        if res.get("ok"):
            r = res["result"]
            lines = [f"Security audit: {r['files_scanned']} files scanned · {r['total_findings']} finding(s) {r['by_severity']}"]
            for f in r["findings"][:12]:
                lines.append(f"  [{f['severity'].upper()}] {f['file']}:{f['line']} ({f['rule']}) — {f['fix']}")
            app.log_system("\n".join(lines))
        else:
            app.log_error(str(res.get("error")))
        return True

    if cmd == "/index":
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        res = await app.runtime.registry.execute_one(ctx, "codebase_index", {"query": arg} if arg else {})
        if res.get("ok"):
            r = res["result"]
            lines = [f"AST Index: {r['files_indexed']} Python files · {len(r['symbols'])} matching symbols"]
            for s in r["symbols"][:15]:
                lines.append(f"  {s['kind']:<8} {s['name']} ({s['file']}:{s['line']})")
            app.log_system("\n".join(lines))
        else:
            app.log_error(str(res.get("error")))
        return True

    if cmd == "/metrics":
        from localagent.runtime.observability import get_observer

        s = get_observer().summary()
        lines = [f"Observability: {s['total_runs']} runs ({s['ok_runs']} ok, {s['error_runs']} err) · {s['total_tokens']} tokens"]
        for r in s["recent"][-8:]:
            lines.append(f"  [{r['agent']}] {r['model']} · {r['elapsed_ms']}ms · {'OK' if r['ok'] else 'ERR'} — {r['task']}")
        app.log_system("\n".join(lines))
        return True

    if cmd == "/voice":
        from localagent.runtime.voice import speak_text, voice_capabilities

        if arg.startswith("say "):
            ok = await speak_text(arg[4:].strip())
            app.log_system("Spoke message locally." if ok else "Local TTS unavailable.")
            return True
        app.log_system(f"Voice capabilities: {voice_capabilities()} · Use `/voice say <text>`")
        return True

    if cmd == "/gh":
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        sub = arg.lower().strip() or "issues"
        tool = {"issues": "gh_issues", "prs": "gh_prs", "ci": "gh_ci_status"}.get(sub, "gh_issues")
        res = await app.runtime.registry.execute_one(ctx, tool, {})
        app.log_system(str(res.get("result") or res.get("error"))[:4000])
        return True

    if cmd == "/sandbox":
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        if not arg:
            res = await app.runtime.registry.execute_one(ctx, "sandbox_status", {})
        else:
            res = await app.runtime.registry.execute_one(ctx, "sandbox_run", {"command": arg})
        app.log_system(str(res.get("result") or res.get("error"))[:4000])
        return True

    if cmd == "/remote":
        from localagent.web.remote import ensure_remote_token

        tok = ensure_remote_token(app.cfg.data_path)
        app.log_system(
            f"Remote access token saved in {app.cfg.data_path / 'remote_token.txt'} (len={len(tok)}).\n"
            "Start with `localagent web` behind a VPN/Tailscale/SSH tunnel for secure access from another device."
        )
        return True

    if cmd == "/pet":
        app.pet_mascot()
        return True

    if cmd == "/plan":
        app.runtime.set_mode("plan")
        app.sync_status()
        app.log_system("Switched to PLAN mode (read-only).")
        return True

    if cmd == "/normal":
        app.runtime.set_mode("normal")
        app.sync_status()
        app.log_system("Switched to NORMAL mode (full local read/write/shell/git access).")
        return True

    if cmd == "/approve":
        app.runtime.permissions.auto_approve = not app.runtime.permissions.auto_approve
        app.sync_status()
        state = "ON" if app.runtime.permissions.auto_approve else "OFF"
        app.log_system(f"Auto-approve is now {state} (destructive commands still require typed confirmation).")
        return True

    if cmd == "/clear":
        sid = await app.runtime.reset_session()
        app.clear_chat()
        app.log_system(f"Started new session: {sid}")
        return True

    if cmd == "/rename":
        if not arg:
            app.log_system("Usage: /rename <NewName>")
            return True
        app.cfg.app.name = arg
        app.cfg.save()
        app.sync_status()
        app.log_system(f"Renamed app to '{arg}'.")
        return True

    if cmd == "/cd":
        if not arg:
            app.log_system(f"Active cwd: {app.runtime.cwd}")
            return True
        target = Path(arg.strip('"').strip("'")).expanduser()
        if not target.is_absolute():
            target = (app.runtime.cwd / target).resolve()
        if not target.is_dir():
            app.log_system(f"Directory not found: {target}")
            return True
        app.runtime.set_cwd(target)
        app.sync_status()
        app.log_system(f"Changed cwd to: {target}")
        return True

    if cmd == "/files":
        depth = int(arg) if arg.isdigit() else 3
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        res = await app.runtime.registry.execute_one(ctx, "tree", {"path": ".", "max_depth": depth})
        if res.get("ok"):
            app.log_system(res["result"]["tree_text"])
        else:
            app.log_system(f"Error: {res.get('error')}")
        return True

    if cmd == "/git":
        ctx = app.runtime._make_tool_ctx(app._emit_event)
        if arg.startswith("diff"):
            res = await app.runtime.registry.execute_one(ctx, "git_diff", {"staged": "--staged" in arg})
            app.log_system(res.get("result", {}).get("diff") or "(no diff)")
        elif arg.startswith("log"):
            res = await app.runtime.registry.execute_one(ctx, "git_log", {"limit": 10})
            commits = res.get("result", {}).get("commits", [])
            text = "\n".join(f"{c['hash']} {c['subject']} ({c['author']})" for c in commits)
            app.log_system(text or res.get("error", "(no commits)"))
        else:
            res = await app.runtime.registry.execute_one(ctx, "git_status", {})
            if res.get("ok"):
                app.log_system(res["result"]["porcelain"])
            else:
                app.log_system(f"Git error: {res.get('error')}")
        return True

    if cmd == "/open":
        import os
        import platform
        import subprocess

        target: Path | None = None
        if arg:
            cand = Path(arg.strip('"').strip("'")).expanduser()
            target = cand if cand.is_absolute() else (app.runtime.cwd / cand)
        else:
            gallery = app.media.gallery(limit=1)
            target = Path(gallery[0]["path"]) if gallery else app.cfg.media_path
        if not target.exists():
            app.log_system(f"Path not found: {target}")
            return True
        sys_name = platform.system()
        if sys_name == "Windows":
            os.startfile(str(target))  # type: ignore[attr-defined]
        else:
            opener = "open" if sys_name == "Darwin" else "xdg-open"
            subprocess.Popen([opener, str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        app.log_system(f"Opened: {target}")
        return True

    if cmd == "/resume":
        if not arg:
            sessions = await app.runtime.store.list_sessions(limit=5)
            latest = await app.runtime.store.get_latest_session()
            if not latest:
                app.log_system("No saved sessions found yet.")
                return True
            target_sid = latest["id"]
            if len(sessions) > 1 and sessions[0]["id"] == app.runtime.session_id:
                target_sid = sessions[1]["id"]
        else:
            target_sid = arg.strip()
        msgs = await app.runtime.store.load_messages(target_sid)
        if not msgs:
            app.log_system(f"Session '{target_sid}' is empty or not found.")
            return True
        app.runtime.session_id = target_sid
        app.runtime.history = msgs
        app.clear_chat()
        app.log_system(f"Resumed session '{target_sid}' ({len(msgs)} messages).")
        for m in msgs[-12:]:
            role = m.get("role", "")
            content = str(m.get("content") or "")
            if role == "user" and content:
                app.log_system(f"You › {content[:400]}")
            elif role == "assistant" and content:
                app.log_system(f"LocalAgent › {content[:400]}")
        return True

    if cmd == "/models":
        if arg:
            app.log_system(f"Hot-swapping model to '{arg}'...")
            res = await app.server_mgr.swap.hot_swap(arg)
            if res["ok"]:
                app.runtime.active_model = arg
                app.sync_status()
                app.log_system(f"Switched to '{arg}' in {res['elapsed_ms']:.0f} ms.")
            else:
                app.log_system(f"Swap failed ({res['elapsed_ms']:.0f} ms): {res['error']}")
            return True
        await app.open_model_picker()
        return True

    if cmd == "/bench":
        from localagent.bench import format_bench_table, run_benchmarks

        app.log_system("Running offline benchmarks...")
        report = await run_benchmarks(app.cfg, cwd=app.runtime.cwd)
        app.log_system(format_bench_table(report))
        return True

    if cmd == "/media":
        t2i = app.media.readiness("t2i")
        edit = app.media.readiness("edit")
        gallery = app.media.gallery(limit=20)
        lines = [
            f"Image editing (edit):   {'READY' if edit['ready'] else 'NOT READY'} (model={edit['default_model']})",
            f"Image generation (t2i): {'READY' if t2i['ready'] else 'NOT READY'}",
            f"sd-cli binary: {t2i['sdcpp_available']} | Diffusers/PyTorch: {t2i['diffusers_available']}",
            f"Installed media models: {', '.join(edit['installed_models']) or 'none'}",
            f"Saved images in {app.cfg.media_path}: {len(gallery)}",
        ]
        for g in gallery[:10]:
            lines.append(f"  - {g['path']} (seed={g.get('seed')}, {g.get('elapsed_s')}s)")
        if not edit["ready"]:
            lines.append("")
            lines.append(app.media.format_unavailable_message("edit"))
        app.log_system("\n".join(lines))
        return True

    if cmd == "/image":
        if not arg:
            app.log_system("Usage: /image <prompt>")
            return True
        app.run_media_job("generate", {"prompt": arg})
        return True

    if cmd == "/edit":
        if "--img" not in arg:
            app.log_system(
                'Usage: /edit <prompt> --img "C:\\full\\path\\to\\photo.jpg" [--out "C:\\Users\\you\\Downloads\\edited_1.jpg"]'
            )
            return True
        out_path: str | None = None
        main_part = arg
        if "--out" in arg:
            main_part, out_raw = arg.split("--out", 1)
            out_path = out_raw.strip().strip('"').strip("'") or None
        pieces = main_part.split("--img")
        prompt = pieces[0].strip().strip('"').strip("'")
        imgs = [p.strip().strip('"').strip("'") for p in pieces[1:] if p.strip()]
        kwargs: dict = {"prompt": prompt, "images": imgs}
        if out_path:
            kwargs["output_path"] = out_path
        app.run_media_job("edit", kwargs)
        return True

    app.log_system(f"Unknown slash command: {cmd}. Type /help or press / to browse commands.")
    return True
