"""Permission & approval gate — explicit preview and confirmation for mutating actions."""

from __future__ import annotations

import re
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from localagent.config import LocalAgentConfig


@dataclass
class ApprovalRequest:
    id: str
    tool_name: str
    summary: str
    preview: str
    preview_kind: str  # diff | content | command | info
    destructive: bool = False
    confirm_phrase: str | None = None
    symlink_notice: str | None = None
    outside_root: bool = False
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass
class ApprovalDecision:
    approved: bool
    reason: str = ""
    typed_confirmation: str | None = None
    auto_approved: bool = False
    decided_at: float = field(default_factory=time.time)


ApprovalHandler = Callable[[ApprovalRequest], Awaitable[ApprovalDecision]]


class PermissionManager:
    """Evaluates whether an action needs preview/approval or mandatory typed confirmation."""

    def __init__(self, cfg: LocalAgentConfig, auto_approve: bool = False) -> None:
        self.cfg = cfg
        self.auto_approve = auto_approve
        self._destructive_re = [re.compile(p) for p in cfg.permissions.destructive_patterns]
        self.audit_log: list[dict[str, Any]] = []
        self._handler: ApprovalHandler | None = None

    def set_handler(self, handler: ApprovalHandler | None) -> None:
        self._handler = handler

    def is_destructive_command(self, command: str) -> tuple[bool, str | None]:
        for rx in self._destructive_re:
            m = rx.search(command)
            if m:
                return True, m.group(0)
        return False, None

    async def request_approval(
        self,
        *,
        tool_name: str,
        summary: str,
        preview: str,
        preview_kind: str = "diff",
        destructive: bool = False,
        symlink_notice: str | None = None,
        outside_root: bool = False,
        arguments: dict[str, Any] | None = None,
    ) -> ApprovalDecision:
        """Gate a mutating action with preview and explicit user approval."""
        confirm_phrase = "CONFIRM" if destructive else None

        # Even in auto-approve mode, clearly destructive commands or outside-root writes ask
        if self.auto_approve and not destructive and not outside_root:
            decision = ApprovalDecision(approved=True, reason="auto-approve enabled", auto_approved=True)
            self._record(tool_name, summary, preview_kind, destructive, decision)
            return decision

        req = ApprovalRequest(
            id=uuid.uuid4().hex[:12],
            tool_name=tool_name,
            summary=summary,
            preview=preview,
            preview_kind=preview_kind,
            destructive=destructive,
            confirm_phrase=confirm_phrase,
            symlink_notice=symlink_notice,
            outside_root=outside_root,
            arguments=arguments or {},
        )

        if self._handler is None:
            decision = ApprovalDecision(approved=False, reason="no interactive approval handler attached")
            self._record(tool_name, summary, preview_kind, destructive, decision)
            return decision

        decision = await self._handler(req)

        # Enforce exact typed confirmation phrase for clearly destructive commands
        if decision.approved and destructive and confirm_phrase:
            if (decision.typed_confirmation or "").strip() != confirm_phrase:
                decision = ApprovalDecision(
                    approved=False,
                    reason=f"destructive command requires typing '{confirm_phrase}'",
                    typed_confirmation=decision.typed_confirmation,
                )

        self._record(tool_name, summary, preview_kind, destructive, decision)
        return decision

    def _record(
        self,
        tool_name: str,
        summary: str,
        preview_kind: str,
        destructive: bool,
        decision: ApprovalDecision,
    ) -> None:
        self.audit_log.append(
            {
                "ts": decision.decided_at,
                "tool": tool_name,
                "summary": summary,
                "preview_kind": preview_kind,
                "destructive": destructive,
                "approved": decision.approved,
                "auto_approved": decision.auto_approved,
                "reason": decision.reason,
            }
        )
