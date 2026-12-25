"""Typed async event objects shared by the agent loop, TUI, and WebSocket UI."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Literal

EventKind = Literal[
    "preparing",
    "model_route",
    "token",
    "thinking_token",
    "tool_call_recovered",
    "tool_call_preview",
    "tool_start",
    "tool_output_chunk",
    "tool_result",
    "approval_request",
    "gpu_swap_status",
    "image_progress",
    "image_done",
    "status",
    "error",
    "done",
]


@dataclass
class AgentEvent:
    kind: EventKind
    data: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "data": self.data, "ts": self.ts}
