"""CLI runner for the Thomas Agent Evaluation Suite (writes docs/EVAL_REPORT.md & docs/eval_results.json)."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from localagent.evals import format_eval_markdown, run_evaluation_suite

if __name__ == "__main__":
    report = asyncio.run(run_evaluation_suite())
    docs = REPO_ROOT / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "eval_results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (docs / "EVAL_REPORT.md").write_text(format_eval_markdown(report), encoding="utf-8")
    print(json.dumps({
        "success_rate": report["task_success_rate_pct"],
        "tool_accuracy": report["tool_call_accuracy_pct"],
        "recovery_rate": report["recovery_rate_pct"],
        "elapsed_ms": report["total_elapsed_ms"],
    }, indent=2))
    raise SystemExit(0 if report["tasks_passed"] == report["tasks_total"] else 1)
