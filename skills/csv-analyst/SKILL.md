---
name: csv-analyst
description: Analyze local CSV/Excel datasets, compute summary statistics, detect anomalies, and produce clean business reports.
---

# CSV Analyst Skill

1. Load and inspect the file schema, row count, column types, and missing/duplicate values (`read_xlsx` or Python via `run_shell`).
2. Compute key descriptive stats (count, mean, median, min, max, top categories, trends over time).
3. Flag outliers, null spikes, formatting inconsistencies, or suspicious duplicates.
4. Present a concise executive summary, Markdown tables, and actionable insights.
5. Optionally save a formatted Excel report (`create_xlsx`) or PDF summary (`create_pdf`) when requested.
