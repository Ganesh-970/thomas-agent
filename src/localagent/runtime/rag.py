"""Local code RAG using resident Qwen3 `embed` + `rerank` aliases on 127.0.0.1:8090/v1."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.runtime.llm_client import LocalLLMClient

_CODE_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".rs", ".go", ".c", ".cpp", ".h", ".md", ".toml", ".yaml"}
_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "dist", "build", "data", "media", "models"}


class LocalCodeRAG:
    """In-memory / local index backed by localhost Qwen3 embeddings and reranking."""

    def __init__(self, cfg: LocalAgentConfig, llm: LocalLLMClient) -> None:
        self.cfg = cfg
        self.llm = llm
        self.chunks: list[dict[str, Any]] = []
        self._vectors: Any = None  # numpy ndarray when indexed

    def _chunk_file(self, path: Path, root: Path, lines_per_chunk: int = 80, overlap: int = 16) -> list[dict[str, Any]]:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return []
        lines = text.splitlines()
        if not lines:
            return []
        rel = os.path.relpath(path, root).replace("\\", "/")
        out: list[dict[str, Any]] = []
        step = max(1, lines_per_chunk - overlap)
        for start in range(0, len(lines), step):
            block = lines[start : start + lines_per_chunk]
            out.append(
                {
                    "file": rel,
                    "start_line": start + 1,
                    "end_line": start + len(block),
                    "text": "\n".join(block),
                }
            )
            if start + lines_per_chunk >= len(lines):
                break
        return out

    async def index_workspace(self, root: Path, max_files: int = 250) -> dict[str, Any]:
        import numpy as np

        files: list[Path] = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in sorted(dirnames) if d not in _SKIP_DIRS]
            for fn in sorted(filenames):
                p = Path(dirpath) / fn
                if p.suffix.lower() in _CODE_EXTS and p.stat().st_size < 512_000:
                    files.append(p)
                    if len(files) >= max_files:
                        break
            if len(files) >= max_files:
                break

        self.chunks = []
        for fp in files:
            self.chunks.extend(self._chunk_file(fp, root))
        if not self.chunks:
            self._vectors = None
            return {"files": 0, "chunks": 0}

        batch_size = 32
        all_vecs: list[list[float]] = []
        for i in range(0, len(self.chunks), batch_size):
            batch_texts = [f"{c['file']}:{c['start_line']}\n{c['text']}" for c in self.chunks[i : i + batch_size]]
            vecs = await self.llm.embeddings(self.cfg.models.default_embed, batch_texts)
            all_vecs.extend(vecs)

        mat = np.asarray(all_vecs, dtype=np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True) + 1e-8
        self._vectors = mat / norms
        return {"files": len(files), "chunks": len(self.chunks)}

    async def query(self, question: str, top_k: int = 6) -> list[dict[str, Any]]:
        if not self.chunks or self._vectors is None:
            return []
        import numpy as np

        qvec = np.asarray(
            (await self.llm.embeddings(self.cfg.models.default_embed, [question]))[0],
            dtype=np.float32,
        )
        qvec = qvec / (np.linalg.norm(qvec) + 1e-8)
        scores = self._vectors @ qvec
        cand_k = min(len(self.chunks), max(top_k * 3, 18))
        cand_idx = np.argsort(scores)[::-1][:cand_k].tolist()
        docs = [self.chunks[i]["text"] for i in cand_idx]
        reranked = await self.llm.rerank(self.cfg.models.default_rerank, question, docs, top_n=top_k)

        out: list[dict[str, Any]] = []
        for r in reranked:
            ci = cand_idx[int(r["index"])]
            chunk = dict(self.chunks[ci])
            chunk["score"] = round(float(r.get("relevance_score", scores[ci])), 4)
            out.append(chunk)
        return out
