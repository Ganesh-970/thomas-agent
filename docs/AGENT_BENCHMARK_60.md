# Thomas Agent — 60-Task Repeatable Agent Evaluation Benchmark

> **Runner:** `deterministic-harness` — tests Thomas Agent's real tool/analyzer/recovery harness.
> To compare live local LLMs (`Qwen2.5-Coder-3B`, `Qwen3-8B`, `Qwen2.5-Coder-14B`), pass `--model <alias>` when `llama-swap` / Ollama / LM Studio is running.

## Aggregate Metrics

| Metric | Measured |
|---|---|
| **Tasks Total** | `60` |
| **Task Completion Rate** | `100.0%` (60/60) |
| **Correct Tool Selection** | `100.0%` |
| **Code Test Pass Rate** | `100.0%` |
| **Recovery After Failure** | `100.0%` |
| **Average Execution Time** | `3.488 ms/task` |
| **Total Wall Time** | `224.82 ms` |
| **Est. Token Consumption** | `8013 tokens` |

## Results by Category

| Category | Passed | Total | Avg Time |
|---|---|---|---|
| `code_generation` | 10 | 10 | `10.62 ms` |
| `bug_fixing` | 10 | 10 | `0.057 ms` |
| `test_verification` | 10 | 10 | `0.001 ms` |
| `refactoring` | 10 | 10 | `10.221 ms` |
| `pr_security_review` | 10 | 10 | `0.021 ms` |
| `tool_recovery` | 10 | 10 | `0.007 ms` |
