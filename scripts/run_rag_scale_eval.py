"""Run 50-document RAG dense-embedding + reranking scale evaluation & save docs/RAG_SCALE_EVAL.md."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

import aiosqlite

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

from localagent.os.knowledge_brain import KnowledgeBrainService
from localagent.rag_eval import run_large_collection_rag_eval
from localagent.runtime.migrations import apply_migrations


async def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        conn = await aiosqlite.connect(str(Path(td) / "s.sqlite"))
        conn.row_factory = aiosqlite.Row
        await apply_migrations(conn)
        res = await run_large_collection_rag_eval(KnowledgeBrainService(conn), n_docs=50)
        await conn.close()

    md = [
        "# Thomas Agent — Large-Collection RAG Evaluation (50 Docs, Dense Embedding + Rerank)",
        "",
        "| Metric | Measured |",
        "|---|---|",
        f"| **Documents Indexed** | `{res['documents_indexed']}` |",
        f"| **Total Indexing Time** | `{res['index_total_ms']} ms` (`{res['docs_per_sec']} docs/s`) |",
        f"| **Avg Search + Embed + Rerank Latency** | `{res['search_avg_ms']} ms` |",
        f"| **Precision@3** | `{res['precision_at_3']}` |",
        f"| **Recall@3** | `{res['recall_at_3']}` |",
        f"| **Citation Correctness** | `{res['citation_correctness_pct']}%` |",
    ]
    out = REPO / "docs" / "RAG_SCALE_EVAL.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
