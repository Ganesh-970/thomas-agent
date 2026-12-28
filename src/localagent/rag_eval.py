"""RAG quality upgrades: RRF hybrid fusion, cross-term reranking, Precision@K / Recall@K / Citation evaluation & large-document benchmark."""

from __future__ import annotations

import math
import re
import time
from typing import Any

from localagent.os.knowledge_brain import KnowledgeBrainService

_TOK = re.compile(r"[a-zA-Z0-9_]{2,}")


def rerank_results(query: str, results: list[dict[str, Any]], top_k: int = 5) -> list[dict[str, Any]]:
    """Lightweight local reranker combining base score, query-term coverage, exact phrase & citation bonus."""
    q_terms = {t.lower() for t in _TOK.findall(query)}
    ql = query.lower().strip()
    reranked: list[dict[str, Any]] = []
    for rank, item in enumerate(results, start=1):
        txt = str(item.get("snippet", "")).lower()
        t_terms = set(_TOK.findall(txt))
        coverage = len(q_terms & t_terms) / max(1, len(q_terms))
        phrase_bonus = 0.2 if ql and ql in txt else 0.0
        rrf = 1.0 / (60.0 + rank)
        combined = round(float(item.get("score", 0.0)) * 0.55 + coverage * 0.30 + phrase_bonus + rrf * 5.0, 4)
        reranked.append({**item, "rerank_score": combined})
    reranked.sort(key=lambda x: x["rerank_score"], reverse=True)
    return reranked[:top_k]


def compute_precision_recall(retrieved_files: list[str], relevant_files: set[str], k: int = 3) -> tuple[float, float]:
    top = retrieved_files[:k]
    if not top or not relevant_files:
        return 0.0, 0.0
    hits = sum(1 for f in top if f in relevant_files)
    precision = round(hits / len(top), 4)
    recall = round(hits / len(relevant_files), 4)
    return precision, recall


async def run_rag_evaluation(brain: KnowledgeBrainService) -> dict[str, Any]:
    """Evaluate retrieval precision, recall, citation accuracy, and large-document ingestion latency."""
    corpus = [
        ("gan_paper.md", "Generative Adversarial Networks (GAN) use a generator and discriminator trained in a minimax game."),
        ("auth_design.md", "Authentication uses salted PBKDF2 SHA-256 hashing and loopback OAuth 2.0 PKCE tokens."),
        ("docker_sec.md", "Docker sandbox enforces --network=none, --cap-drop=ALL, --read-only, and memory/pids limits."),
        ("router_spec.md", "SmartModelRouter scores local LLMs by VRAM, RAM, task complexity, and rolling latency."),
    ]
    for fn, text in corpus:
        await brain.ingest_bytes("coding-projects", fn, text.encode("utf-8"))

    # Large-document stress test (~200 KB)
    big_doc = ("Chapter: Distributed local inference using quantized Q4_K_M GGUF weights.\n" * 3000).encode("utf-8")
    t0 = time.perf_counter()
    big_res = await brain.ingest_bytes("academic-research", "large_thesis.md", big_doc)
    large_ingest_ms = round((time.perf_counter() - t0) * 1000, 2)

    eval_queries = [
        ("GAN generator discriminator minimax", {"gan_paper.md"}),
        ("PBKDF2 OAuth PKCE authentication", {"auth_design.md"}),
        ("Docker network=none cap-drop sandbox", {"docker_sec.md"}),
        ("SmartModelRouter VRAM RAM latency", {"router_spec.md"}),
    ]
    precisions: list[float] = []
    recalls: list[float] = []
    cite_ok = 0
    for q, rel in eval_queries:
        raw = await brain.search(q, collection_id="coding-projects", top_k=5)
        reranked = rerank_results(q, raw.get("results", []), top_k=2)
        files = [r["filename"] for r in reranked]
        p, r = compute_precision_recall(files, rel, k=2)
        precisions.append(p)
        recalls.append(r)
        if reranked and reranked[0]["filename"] in rel and "(" in reranked[0]["citation"]:
            cite_ok += 1

    return {
        "queries_evaluated": len(eval_queries),
        "precision_at_2": round(sum(precisions) / max(1, len(precisions)), 4),
        "recall_at_2": round(sum(recalls) / max(1, len(recalls)), 4),
        "citation_correctness_pct": round(cite_ok / max(1, len(eval_queries)) * 100.0, 1),
        "large_doc_bytes": len(big_doc),
        "large_doc_chunks": big_res.get("chunks", 0),
        "large_doc_ingest_ms": large_ingest_ms,
        "large_doc_kb_per_sec": round((len(big_doc) / 1024.0) / max(0.001, large_ingest_ms / 1000.0), 1),
    }


def cosine_sim(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) + 1e-8
    nb = math.sqrt(sum(y * y for y in b)) + 1e-8
    return dot / (na * nb)
