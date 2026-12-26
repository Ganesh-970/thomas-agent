---
name: deep-research
description: Orchestrate a structured multi-step Deep Research workflow with citations and synthesis.
---

# Deep Research Skill

When conducting deep research for the user:

1. **Scope the question**: Break the main topic into 3-5 concrete sub-questions and identify any constraints (time period, domain, audience, comparison criteria).
2. **Gather evidence**:
   - Inspect local workspace files first (`search_code`, `find_files`, `read_file`).
   - If web access is enabled (`/web on`), cross-check authoritative primary sources with `fetch_url`.
   - Use `run_subagent` (`research`) for independent sub-questions when helpful.
3. **Verify & triangulate**: Flag conflicting claims, missing data, or unverified assumptions explicitly.
4. **Synthesize clearly**:
   - Lead with an executive summary.
   - Present findings organized by theme with bullet points and comparison tables.
   - Cite exact file paths, line numbers, or source URLs.
   - End with actionable next steps and open questions.
