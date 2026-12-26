---
name: pr-reviewer
description: Review a GitHub pull request or local git diff for bugs, security risks, performance issues, and missing tests.
---

# PR Reviewer Skill

1. Inspect changes via `git_diff` (or `gh_prs` when checking GitHub pull requests).
2. Check every changed file for:
   - Logic bugs, edge cases, and unhandled exceptions
   - Security issues (hardcoded secrets, injection, path traversal, unsafe deserialization)
   - Performance regressions (blocking I/O in async code, unbounded queries, nested loops)
   - Missing input validation and missing test coverage
3. Present findings sorted by severity (`Critical`, `High`, `Medium`, `Low`, `Informational`) with `file:line`, explanation, and suggested patch.
4. Never push changes or post PR comments automatically without explicit user approval.
