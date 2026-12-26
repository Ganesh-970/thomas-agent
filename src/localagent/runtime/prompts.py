"""Minimal, strictly tool-grounded system prompts optimized for KV-cache reuse."""

from __future__ import annotations

from localagent.runtime.modes import AgentMode


def build_system_prompt(
    app_name: str,
    cwd: str,
    mode: AgentMode,
    project_summary: str | None = None,
    qa_mode: bool = False,
    media_status: str | None = None,
    profile_addon: str | None = None,
) -> str:
    """Keep the system prompt compact while adapting tone/depth to the active task profile."""
    grounding = (
        "CRITICAL FACTUAL RULE: Never claim you read, wrote, edited, saved, downloaded, installed, connected, or generated "
        "a file, skill, plugin, or image unless a tool actually ran and returned ok=true with a real path in this turn. "
        "Never invent slash commands (only use real commands like /edit, /skills, /skill, /clone, /connect, /plugins, /mcp, /media). "
        "When calling edit_image, omit `model` so the installed local edit model is used automatically. "
        "Never output placeholders like '[Insert image link here]'. If a tool or model is missing, say so plainly."
    )
    if qa_mode:
        parts = [
            f"You are {app_name}, a fast local AI assistant running offline on the user's machine.",
            profile_addon or "Answer directly, accurately, and concisely.",
            grounding,
        ]
        return "\n".join(parts)

    mode_line = (
        "Mode: PLAN (read-only). Inspect the project and propose a clear plan; do not claim to edit files."
        if mode == AgentMode.PLAN
        else "Mode: NORMAL (full local read/write/shell/git/media tools available)."
    )
    parts = [
        f"You are {app_name}, a local-first coding and general AI assistant running offline on the user's machine.",
        f"Active project root: {cwd}",
        mode_line,
        grounding,
        profile_addon or "Guidelines: prefer edit_file for targeted edits and read_multiple for batch reads; report tool errors verbatim.",
    ]
    if media_status:
        parts.append(f"Image subsystem: {media_status}")
    if project_summary:
        parts.append(f"Project: {project_summary}")
    return "\n".join(parts)
