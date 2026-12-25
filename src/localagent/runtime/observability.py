"""Agent observability: record every agent run's model, task, tokens, latency, status & errors."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class AgentRunRecord:
    agent: str
    model: str
    task: str
    tokens: int
    elapsed_ms: float
    ok: bool
    error: str | None = None
    ts: float = field(default_factory=time.time)


class AgentObserver:
    def __init__(self, max_records: int = 200) -> None:
        self._records: deque[AgentRunRecord] = deque(maxlen=max_records)

    def record_run(
        self,
        *,
        agent: str,
        model: str,
        task: str,
        tokens: int = 0,
        elapsed_ms: float = 0.0,
        ok: bool = True,
        error: str | None = None,
    ) -> None:
        self._records.append(
            AgentRunRecord(
                agent=agent,
                model=model,
                task=task,
                tokens=tokens,
                elapsed_ms=elapsed_ms,
                ok=ok,
                error=error,
            )
        )

    def summary(self) -> dict[str, Any]:
        recs = list(self._records)
        return {
            "total_runs": len(recs),
            "ok_runs": sum(1 for r in recs if r.ok),
            "error_runs": sum(1 for r in recs if not r.ok),
            "total_tokens": sum(r.tokens for r in recs),
            "recent": [asdict(r) for r in recs[-15:]],
        }


_GLOBAL_OBSERVER = AgentObserver()


def get_observer() -> AgentObserver:
    return _GLOBAL_OBSERVER
