"""Idempotent SQLite schema migrations extending the single data/sessions.sqlite database."""

from __future__ import annotations

import time

import aiosqlite

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    applied_at REAL NOT NULL
);

-- Phase 1: Autonomous Project Builder
CREATE TABLE IF NOT EXISTS builder_projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    target_dir TEXT NOT NULL,
    stack_json TEXT NOT NULL,
    architecture_json TEXT NOT NULL,
    status TEXT NOT NULL,
    report_md TEXT DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS builder_tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    title TEXT NOT NULL,
    phase TEXT NOT NULL,
    status TEXT NOT NULL,
    output TEXT DEFAULT '',
    error TEXT DEFAULT '',
    files_json TEXT DEFAULT '[]',
    started_at REAL,
    finished_at REAL,
    FOREIGN KEY(project_id) REFERENCES builder_projects(id) ON DELETE CASCADE
);

-- Phase 2: AI GitHub Pull Request Reviewer
CREATE TABLE IF NOT EXISTS pr_reviews (
    id TEXT PRIMARY KEY,
    repo TEXT NOT NULL,
    pr_number INTEGER,
    title TEXT NOT NULL,
    base_ref TEXT DEFAULT '',
    head_ref TEXT DEFAULT '',
    files_changed INTEGER DEFAULT 0,
    summary TEXT DEFAULT '',
    diff_text TEXT DEFAULT '',
    status TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS pr_findings (
    id TEXT PRIMARY KEY,
    review_id TEXT NOT NULL,
    file TEXT NOT NULL,
    line INTEGER NOT NULL,
    severity TEXT NOT NULL,
    category TEXT NOT NULL,
    confidence TEXT NOT NULL,
    problem TEXT NOT NULL,
    why_it_matters TEXT NOT NULL,
    suggested_fix TEXT NOT NULL,
    patch_diff TEXT DEFAULT '',
    applied INTEGER DEFAULT 0,
    FOREIGN KEY(review_id) REFERENCES pr_reviews(id) ON DELETE CASCADE
);

-- Phase 3: Personal Knowledge Brain (Local RAG)
CREATE TABLE IF NOT EXISTS kb_collections (
    id TEXT PRIMARY KEY,
    name TEXT UNIQUE NOT NULL,
    description TEXT DEFAULT '',
    is_default INTEGER DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS kb_documents (
    id TEXT PRIMARY KEY,
    collection_id TEXT NOT NULL,
    filename TEXT NOT NULL,
    source_path TEXT NOT NULL,
    file_type TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    page_count INTEGER DEFAULT 0,
    chunk_count INTEGER DEFAULT 0,
    metadata_json TEXT DEFAULT '{}',
    indexed_at REAL NOT NULL,
    FOREIGN KEY(collection_id) REFERENCES kb_collections(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS kb_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id TEXT NOT NULL,
    collection_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    page_number INTEGER,
    start_line INTEGER,
    text TEXT NOT NULL,
    vector_json TEXT,
    FOREIGN KEY(document_id) REFERENCES kb_documents(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_kb_chunks_col ON kb_chunks(collection_id);
CREATE INDEX IF NOT EXISTS idx_kb_docs_sha ON kb_documents(sha256);

-- Phase 5: Multi-Agent Collaboration
CREATE TABLE IF NOT EXISTS ma_runs (
    id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    status TEXT NOT NULL,
    token_budget INTEGER DEFAULT 64000,
    tokens_used INTEGER DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ma_tasks (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL,
    agent_role TEXT NOT NULL,
    title TEXT NOT NULL,
    depends_on_json TEXT DEFAULT '[]',
    owned_files_json TEXT DEFAULT '[]',
    status TEXT NOT NULL,
    result_text TEXT DEFAULT '',
    error_text TEXT DEFAULT '',
    attempts INTEGER DEFAULT 0,
    started_at REAL,
    finished_at REAL,
    FOREIGN KEY(run_id) REFERENCES ma_runs(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS ma_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    from_agent TEXT NOT NULL,
    to_agent TEXT NOT NULL,
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    FOREIGN KEY(run_id) REFERENCES ma_runs(id) ON DELETE CASCADE
);

-- Phase 6: Computer Use & Desktop Automation
CREATE TABLE IF NOT EXISTS cu_sessions (
    id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    consent_granted INTEGER DEFAULT 0,
    status TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS cu_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    params_json TEXT NOT NULL,
    approved INTEGER DEFAULT 0,
    status TEXT NOT NULL,
    screenshot_path TEXT DEFAULT '',
    result_text TEXT DEFAULT '',
    created_at REAL NOT NULL,
    FOREIGN KEY(session_id) REFERENCES cu_sessions(id) ON DELETE CASCADE
);

-- Phase 7: Community Skills Marketplace metadata
CREATE TABLE IF NOT EXISTS skill_registry_meta (
    slug TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    author TEXT DEFAULT 'local',
    license TEXT DEFAULT 'MIT',
    category TEXT DEFAULT 'Automation',
    sha256 TEXT DEFAULT '',
    permissions_json TEXT DEFAULT '[]',
    disabled INTEGER DEFAULT 0,
    source TEXT DEFAULT 'local',
    prev_snapshot_path TEXT DEFAULT '',
    updated_at REAL NOT NULL
);
"""

DEFAULT_KB_COLLECTIONS: list[tuple[str, str, str]] = [
    ("personal-docs", "Personal Documents", "Notes, PDFs, receipts, and personal reference files."),
    ("academic-research", "Academic Research", "Papers, assignments, theses, and literature notes."),
    ("coding-projects", "Coding Projects", "Source code, READMEs, architecture specs, and configs."),
    ("business-docs", "Business Documents", "Reports, spreadsheets, proposals, and slide decks."),
]


async def apply_migrations(conn: aiosqlite.Connection) -> None:
    from localagent.memory_v2 import MEMORY_SCHEMA_SQL

    await conn.executescript(SCHEMA_SQL)
    await conn.executescript(MEMORY_SCHEMA_SQL)
    await conn.execute(
        "INSERT OR IGNORE INTO schema_migrations (version, name, applied_at) VALUES (?,?,?)",
        (1, "master_os_v1", time.time()),
    )
    await conn.execute(
        "INSERT OR IGNORE INTO schema_migrations (version, name, applied_at) VALUES (?,?,?)",
        (2, "memory_v2_and_permissions", time.time()),
    )
    now = time.time()
    for cid, name, desc in DEFAULT_KB_COLLECTIONS:
        await conn.execute(
            "INSERT OR IGNORE INTO kb_collections (id, name, description, is_default, created_at) VALUES (?,?,?,1,?)",
            (cid, name, desc, now),
        )
    await conn.commit()
