# Thomas Agent — 100-Task Repeatable AI Evaluation Benchmark

## Live Model Comparison Table

> **Honesty Note:** Only the deterministic tool/recovery harness was executed directly in this CI run.
> Live local LLM rows (Qwen / DeepSeek / Ollama / LM Studio) are marked **Pending live GPU run** — run `python scripts/run_eval_100.py --model <alias>` on your GPU machine to record real scores.

| Model / Harness | Tasks | Completion | Code Test Pass | Tool Accuracy | Recovery | Avg Time | Est. Tokens |
|---|---|---|---|---|---|---|---|
| `deterministic-harness` *(measured)* | 100 | **100.0%** | 100.0% | 100.0% | 100.0% | `2.47 ms` | `14000` |
| `Qwen2.5-Coder-3B Q4_K_M` | 100 | Pending live GPU run | — | — | — | — | — |
| `Qwen3-8B Q4_K_M` | 100 | Pending live GPU run | — | — | — | — | — |
| `DeepSeek-R1-Distill-Qwen-7B Q4_K_M` | 100 | Pending live GPU run | — | — | — | — | — |
| `Qwen2.5-Coder-14B Q4_K_M` | 100 | Pending live GPU run | — | — | — | — | — |

## Category Breakdown (Measured Harness)

| Category | Passed | Total | Avg Time |
|---|---|---|---|
| `code_generation` | 20 | 20 | `12.29 ms` |
| `bug_fixing` | 20 | 20 | `0.045 ms` |
| `test_verification` | 20 | 20 | `0.0 ms` |
| `pr_security_review` | 20 | 20 | `0.009 ms` |
| `tool_and_recovery` | 20 | 20 | `0.005 ms` |
