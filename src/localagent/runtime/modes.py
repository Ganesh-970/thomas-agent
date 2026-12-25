"""Normal Mode vs Plan Mode (read-only) definitions."""

from __future__ import annotations

from enum import Enum


class AgentMode(str, Enum):
    NORMAL = "normal"
    PLAN = "plan"


# Exact read-only allowlist for Plan Mode
PLAN_MODE_TOOLS: frozenset[str] = frozenset(
    {
        "list_dir",
        "read_file",
        "file_info",
        "find_files",
        "search_code",
        "tree",
        "get_cwd",
        "set_cwd",
        "project_scan",
        "grep_project",
        "read_multiple",
        "open_in_editor",
        "git_status",
        "git_diff",
        "git_log",
        "git_branch_list",
        "read_xlsx",
        "list_skills",
        "load_skill",
        "todo_read",
        "recall",
        "fetch_url",
    }
)


def is_tool_allowed_in_mode(tool_name: str, mode: AgentMode) -> bool:
    if mode == AgentMode.NORMAL:
        return True
    return tool_name in PLAN_MODE_TOOLS
