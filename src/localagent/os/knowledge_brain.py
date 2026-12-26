"""Phase 3: Personal Knowledge Brain (Local RAG) — persistent multi-collection indexing, SHA-256 change/dup detection, hybrid semantic+keyword search with citations."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import time
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import aiosqlite

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]{2,}")
_STOPWORDS = frozenset({"the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have", "has", "not", "but", "you", "your", "can", "will", "into", "about", "what", "which", "when", "where", "how", "who"})


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text) if t.lower() not in _STOPWORDS]


def extract_document_pages(filename: str, data: bytes) -> list[tuple[int | None, str]]:
    """Extract (page_number_or_None, text) from PDF, DOCX, PPTX, XLSX, CSV, MD, TXT, code."""
    ext = Path(filename).suffix.lower()

    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        pages: list[tuple[int | None, str]] = []
        for idx, page in enumerate(reader.pages, start=1):
            txt = (page.extract_text() or "").strip()
            if txt:
                pages.append((idx, txt))
        return pages or [(1, "")]

    if ext == ".docx":
        from docx import Document

        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(c.text.strip() for c in row.cells))
        return [(1, "\n".join(parts))]

    if ext == ".pptx":
        from pptx import Presentation

        prs = Presentation(io.BytesIO(data))
        slides: list[tuple[int | None, str]] = []
        for idx, slide in enumerate(prs.slides, start=1):
            lines = [sh.text for sh in slide.shapes if hasattr(sh, "text") and sh.text.strip()]
            if lines:
                slides.append((idx, "\n".join(lines)))
        return slides

    if ext == ".xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        out: list[tuple[int | None, str]] = []
        for idx, name in enumerate(wb.sheetnames, start=1):
            ws = wb[name]
            rows = [f"Sheet: {name}"]
            for r in ws.iter_rows(values_only=True):
                vals = [str(c) for c in r if c is not None]
                if vals:
                    rows.append(" | ".join(vals))
            out.append((idx, "\n".join(rows)))
        return out

    if ext == ".csv":
        txt = data.decode("utf-8", errors="replace")
        reader = csv.reader(io.StringIO(txt))
        lines = [" | ".join(row) for row in reader]
        return [(1, "\n".join(lines))]

    return [(None, data.decode("utf-8", errors="replace"))]


def chunk_pages(
    pages: list[tuple[int | None, str]],
    chunk_chars: int = 1100,
    overlap_chars: int = 180,
) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    idx = 0
    step = max(200, chunk_chars - overlap_chars)
    for page_no, text in pages:
        if not text.strip():
            continue
        if page_no is None:
            # Code / plain text: track start line numbers
            lines = text.splitlines()
            buf: list[str] = []
            start_line = 1
            cur_len = 0
            for ln_no, ln in enumerate(lines, start=1):
                buf.append(ln)
                cur_len += len(ln) + 1
                if cur_len >= chunk_chars:
                    chunks.append({"chunk_index": idx, "page_number": None, "start_line": start_line, "text": "\n".join(buf)})
                    idx += 1
                    keep = buf[-4:] if len(buf) > 4 else []
                    start_line = max(1, ln_no - len(keep) + 1)
                    buf = keep
                    cur_len = sum(len(x) + 1 for x in buf)
            if buf:
                chunks.append({"chunk_index": idx, "page_number": None, "start_line": start_line, "text": "\n".join(buf)})
                idx += 1
        else:
            for pos in range(0, len(text), step):
                part = text[pos : pos + chunk_chars].strip()
                if part:
                    chunks.append({"chunk_index": idx, "page_number": page_no, "start_line": None, "text": part})
                    idx += 1
                if pos + chunk_chars >= len(text):
                    break
    return chunks


class KnowledgeBrainService:
    """Persistent local-first RAG engine supporting hybrid TF-IDF + keyword search & citations."""

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self.conn = conn

    async def list_collections(self) -> list[dict[str, Any]]:
        async with self.conn.execute(
            """
            SELECT c.id, c.name, c.description, c.is_default, c.created_at,
                   COUNT(DISTINCT d.id) AS doc_count,
                   COALESCE(SUM(d.chunk_count), 0) AS chunk_count
            FROM kb_collections c
            LEFT JOIN kb_documents d ON d.collection_id = c.id
            GROUP BY c.id
            ORDER BY c.is_default DESC, c.name ASC
            """
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def create_collection(self, name: str, description: str = "") -> dict[str, Any]:
        cid = re.sub(r"[^a-z0-9-]+", "-", name.strip().lower()).strip("-") or uuid.uuid4().hex[:8]
        await self.conn.execute(
            "INSERT INTO kb_collections (id, name, description, is_default, created_at) VALUES (?,?,?,0,?)",
            (cid, name.strip(), description.strip(), time.time()),
        )
        await self.conn.commit()
        return {"id": cid, "name": name.strip(), "description": description.strip(), "doc_count": 0, "chunk_count": 0}

    async def list_documents(self, collection_id: str | None = None) -> list[dict[str, Any]]:
        if collection_id:
            async with self.conn.execute(
                "SELECT * FROM kb_documents WHERE collection_id = ? ORDER BY indexed_at DESC", (collection_id,)
            ) as cur:
                return [dict(r) for r in await cur.fetchall()]
        async with self.conn.execute("SELECT * FROM kb_documents ORDER BY indexed_at DESC") as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def ingest_bytes(
        self,
        collection_id: str,
        filename: str,
        data: bytes,
        source_path: str = "",
    ) -> dict[str, Any]:
        sha = hashlib.sha256(data).hexdigest()

        # Duplicate / unchanged detection inside same collection
        async with self.conn.execute(
            "SELECT id, filename FROM kb_documents WHERE collection_id = ? AND sha256 = ?",
            (collection_id, sha),
        ) as cur:
            dup = await cur.fetchone()
        if dup:
            return {"status": "duplicate", "document_id": dup["id"], "filename": dup["filename"], "sha256": sha}

        # If same source_path/filename changed, replace old doc (incremental re-index)
        async with self.conn.execute(
            "SELECT id FROM kb_documents WHERE collection_id = ? AND filename = ?",
            (collection_id, filename),
        ) as cur:
            existing = await cur.fetchone()
        if existing:
            await self.delete_document(existing["id"])

        pages = extract_document_pages(filename, data)
        chunks = chunk_pages(pages)
        doc_id = uuid.uuid4().hex[:12]
        meta = {"filename": filename, "ext": Path(filename).suffix.lower(), "pages": len(pages)}
        await self.conn.execute(
            """
            INSERT INTO kb_documents (id, collection_id, filename, source_path, file_type, sha256, size_bytes, page_count, chunk_count, metadata_json, indexed_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (doc_id, collection_id, filename, source_path or filename, Path(filename).suffix.lower() or "txt", sha, len(data), len(pages), len(chunks), json.dumps(meta), time.time()),
        )
        for ch in chunks:
            await self.conn.execute(
                """
                INSERT INTO kb_chunks (document_id, collection_id, chunk_index, page_number, start_line, text, vector_json)
                VALUES (?,?,?,?,?,?,?)
                """,
                (doc_id, collection_id, ch["chunk_index"], ch["page_number"], ch["start_line"], ch["text"], None),
            )
        await self.conn.commit()
        return {
            "status": "updated" if existing else "indexed",
            "document_id": doc_id,
            "filename": filename,
            "sha256": sha,
            "pages": len(pages),
            "chunks": len(chunks),
        }

    async def delete_document(self, document_id: str) -> bool:
        cur = await self.conn.execute("DELETE FROM kb_documents WHERE id = ?", (document_id,))
        await self.conn.execute("DELETE FROM kb_chunks WHERE document_id = ?", (document_id,))
        await self.conn.commit()
        return cur.rowcount > 0

    async def search(
        self,
        query: str,
        *,
        collection_id: str | None = None,
        top_k: int = 8,
    ) -> dict[str, Any]:
        """Hybrid local TF-IDF cosine + keyword boost search with strict citations."""
        q_tokens = _tokenize(query)
        if not q_tokens:
            return {"query": query, "found": False, "answer_note": "Query has no searchable terms.", "results": []}

        sql = """
            SELECT k.id, k.document_id, k.collection_id, k.page_number, k.start_line, k.text,
                   d.filename, c.name AS collection_name
            FROM kb_chunks k
            JOIN kb_documents d ON d.id = k.document_id
            JOIN kb_collections c ON c.id = k.collection_id
        """
        params: list[Any] = []
        if collection_id and collection_id != "all":
            sql += " WHERE k.collection_id = ?"
            params.append(collection_id)

        async with self.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        if not rows:
            return {
                "query": query,
                "found": False,
                "answer_note": "No matching information found in the Knowledge Brain (collection is empty).",
                "results": [],
            }

        # Compute DF for BM25/TF-IDF weighting
        doc_tokens = [_tokenize(r["text"]) for r in rows]
        n_docs = len(rows)
        df: Counter[str] = Counter()
        for toks in doc_tokens:
            for t in set(toks):
                df[t] += 1

        q_counts = Counter(q_tokens)
        ql = query.lower().strip()
        scored: list[dict[str, Any]] = []
        for row, toks in zip(rows, doc_tokens):
            if not toks:
                continue
            tf = Counter(toks)
            dot = 0.0
            q_norm = 0.0
            d_norm = 0.0
            for t, qc in q_counts.items():
                idf = math.log((n_docs + 1) / (df.get(t, 0) + 1)) + 1.0
                qw = qc * idf
                q_norm += qw * qw
                if t in tf:
                    dw = (1.0 + math.log(tf[t])) * idf
                    dot += qw * dw
            for t, c in tf.items():
                idf = math.log((n_docs + 1) / (df.get(t, 0) + 1)) + 1.0
                dw = (1.0 + math.log(c)) * idf
                d_norm += dw * dw
            cosine = dot / (math.sqrt(q_norm) * math.sqrt(d_norm) + 1e-8)
            # Exact phrase / filename keyword boost
            exact_boost = 0.25 if ql in row["text"].lower() else 0.0
            name_boost = 0.15 if any(t in row["filename"].lower() for t in q_counts) else 0.0
            score = round(cosine + exact_boost + name_boost, 4)
            if score > 0.02:
                loc = f"page {row['page_number']}" if row["page_number"] else f"line {row['start_line'] or 1}"
                scored.append({
                    "document_id": row["document_id"],
                    "filename": row["filename"],
                    "collection_id": row["collection_id"],
                    "collection": row["collection_name"],
                    "page_number": row["page_number"],
                    "start_line": row["start_line"],
                    "citation": f"{row['filename']} ({loc})",
                    "snippet": row["text"][:500],
                    "score": score,
                })

        scored.sort(key=lambda x: x["score"], reverse=True)
        top = scored[:top_k]
        if not top:
            return {
                "query": query,
                "found": False,
                "answer_note": f"Could not find relevant information for '{query}' in the indexed documents.",
                "results": [],
            }
        return {"query": query, "found": True, "count": len(top), "results": top}
