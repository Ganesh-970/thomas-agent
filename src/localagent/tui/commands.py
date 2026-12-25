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
                'Usage: /edit <prompt> --img "C:\\full\\path\\to\\photo.jpg" [--out "C:\\Users\\chram\\Downloads\\edited_1.jpg"]'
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
