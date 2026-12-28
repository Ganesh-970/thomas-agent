"""Smarter model router: selects best local model by VRAM, RAM, task complexity, capabilities, rolling latency & crash/OOM fallback."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

from localagent.hardware import HardwareInfo


@dataclass
class ModelCandidate:
    alias: str
    min_vram_gb: float
    min_ram_gb: float
    capabilities: set[str] = field(default_factory=lambda: {"chat", "coding"})
    complexity_tier: int = 1  # 1=fast/simple, 2=balanced, 3=deep/architect


DEFAULT_CANDIDATES: list[ModelCandidate] = [
    ModelCandidate("coder:fast", min_vram_gb=2.0, min_ram_gb=4.0, capabilities={"chat", "coding", "qa"}, complexity_tier=1),
    ModelCandidate("coder", min_vram_gb=3.5, min_ram_gb=6.0, capabilities={"chat", "coding", "refactor", "tests"}, complexity_tier=2),
    ModelCandidate("architect", min_vram_gb=8.0, min_ram_gb=12.0, capabilities={"chat", "coding", "architecture", "reasoning", "review"}, complexity_tier=3),
    ModelCandidate("cpu:small", min_vram_gb=0.0, min_ram_gb=3.0, capabilities={"chat", "coding", "qa"}, complexity_tier=1),
]


class SmartModelRouter:
    """Scores models against live hardware headroom + observed latency and maintains crash/OOM fallbacks."""

    def __init__(self, candidates: list[ModelCandidate] | None = None) -> None:
        self.candidates = candidates or list(DEFAULT_CANDIDATES)
        self._latencies: dict[str, deque[float]] = {}
        self._unhealthy: set[str] = set()

    def record_latency(self, alias: str, ms: float) -> None:
        self._latencies.setdefault(alias, deque(maxlen=20)).append(max(0.0, float(ms)))
        self._unhealthy.discard(alias)

    def mark_failed(self, alias: str, reason: str = "") -> None:
        self._unhealthy.add(alias)

    def clear_health(self) -> None:
        self._unhealthy.clear()

    def avg_latency_ms(self, alias: str) -> float:
        q = self._latencies.get(alias)
        if not q:
            return 0.0
        return round(sum(q) / len(q), 1)

    def select_model(
        self,
        hw: HardwareInfo,
        *,
        task_kind: str = "coding",
        complexity: int = 1,
        available_aliases: set[str] | None = None,
    ) -> dict[str, Any]:
        """Choose best healthy model that fits VRAM/RAM with ranked crash/OOM fallback chain."""
        eff_vram = hw.effective_gpu_memory_gb
        avail_ram = hw.ram_available_gb
        is_cpu = hw.backend == "cpu" or eff_vram < 1.5

        scored: list[tuple[float, ModelCandidate, str]] = []
        for c in self.candidates:
            if available_aliases is not None and c.alias not in available_aliases:
                continue
            if c.alias in self._unhealthy:
                continue
            fits_ram = avail_ram >= c.min_ram_gb or hw.ram_total_gb >= c.min_ram_gb * 1.25
            fits_vram = is_cpu and c.min_vram_gb == 0.0 or (not is_cpu and eff_vram >= c.min_vram_gb)
            if not fits_ram:
                continue
            score = 0.0
            reason_parts: list[str] = []
            if fits_vram:
                score += 40.0
                reason_parts.append("fits-vram" if not is_cpu else "cpu-safe")
            else:
                score += 5.0
                reason_parts.append("partial-offload")
            if task_kind in c.capabilities:
                score += 25.0
                reason_parts.append(f"cap:{task_kind}")
            # Match complexity tier
            tier_diff = abs(c.complexity_tier - max(1, min(3, complexity)))
            score += max(0.0, 20.0 - tier_diff * 10.0)
            # Favor faster observed models
            lat = self.avg_latency_ms(c.alias)
            if lat > 0:
                score += max(0.0, 15.0 - min(15.0, lat / 500.0))
                reason_parts.append(f"avg={lat}ms")
            scored.append((round(score, 2), c, ",".join(reason_parts)))

        if not scored:
            return {
                "selected": "cpu:small",
                "fallback_chain": [],
                "reason": "no healthy GPU candidate fit available memory — safe CPU fallback",
                "score": 0.0,
            }

        scored.sort(key=lambda x: x[0], reverse=True)
        best_score, best, best_reason = scored[0]
        return {
            "selected": best.alias,
            "fallback_chain": [x[1].alias for x in scored[1:]],
            "reason": best_reason,
            "score": best_score,
        }

    def fallback_after_error(self, failed_alias: str, hw: HardwareInfo, *, task_kind: str = "coding") -> dict[str, Any]:
        """Mark failed/OOM model unhealthy and return next best fallback model."""
        self.mark_failed(failed_alias, reason="runtime error or OOM")
        return self.select_model(hw, task_kind=task_kind, complexity=1)
