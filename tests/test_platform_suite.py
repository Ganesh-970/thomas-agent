"""Tests for DB assistant, AST codebase index, Docker sandbox check, security audit, visual debug, observability, voice, remote token, browser URL norm, and LSP symbols."""

from __future__ import annotations

import sqlite3

import pytest
from PIL import Image

from localagent.config import LocalAgentConfig
from localagent.runtime.cache import SessionCache
from localagent.runtime.modes import AgentMode
from localagent.runtime.observability import get_observer
from localagent.runtime.permissions import PermissionManager
from localagent.runtime.voice import voice_capabilities
from localagent.tools.browser import normalize_browser_url
from localagent.tools.registry import ToolContext, build_default_registry
from localagent.web.remote import ensure_remote_token


def _ctx(tmp_path):
    cfg = LocalAgentConfig()
    cfg.app.data_dir = str(tmp_path / "data")
    pm = PermissionManager(cfg, auto_approve=True)
    return ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=SessionCache(), permissions=pm)


@pytest.mark.asyncio
async def test_db_schema_query_and_explain(tmp_path):
    db = tmp_path / "sample.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT)")
    con.execute("INSERT INTO users (name) VALUES ('Alice'), ('Bob')")
    con.commit()
    con.close()

    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)

    sc = await reg.execute_one(ctx, "db_schema", {"path": "sample.db"})
    assert sc["ok"] and sc["result"]["tables"]["users"]["rows"] == 2

    qr = await reg.execute_one(ctx, "db_query", {"path": "sample.db", "sql": "SELECT name FROM users ORDER BY id"})
    assert qr["ok"] and qr["result"]["rows"] == [["Alice"], ["Bob"]]

    ex = await reg.execute_one(ctx, "db_explain", {"path": "sample.db", "sql": "SELECT * FROM users WHERE id=1"})
    assert ex["ok"] and ex["result"]["read_only"] is True


@pytest.mark.asyncio
async def test_codebase_index_and_lsp_symbols(tmp_path):
    py_file = tmp_path / "mod.py"
    py_file.write_text("import json\nclass Demo:\n    def run(self):\n        pass\ndef helper():\n    return 1\n", encoding="utf-8")

    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)

    idx = await reg.execute_one(ctx, "codebase_index", {"path": "."})
    assert idx["ok"] and idx["result"]["files_indexed"] == 1
    assert "json" in idx["result"]["dependencies"]["mod.py"]
    assert any(s["name"] == "Demo" for s in idx["result"]["symbols"])

    syms = await reg.execute_one(ctx, "lsp_document_symbols", {"path": "mod.py"})
    assert syms["ok"] and any(s["name"] == "helper" for s in syms["result"]["symbols"])


@pytest.mark.asyncio
async def test_security_audit_and_visual_debug(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text('import subprocess\nsubprocess.run("ls", shell=True)\n', encoding="utf-8")
    shot = tmp_path / "shot.png"
    Image.new("RGB", (320, 200), (20, 24, 34)).save(shot)

    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)

    sec = await reg.execute_one(ctx, "security_audit", {"path": "."})
    assert sec["ok"] and sec["result"]["total_findings"] >= 1
    assert any(f["rule"] == "shell-true" for f in sec["result"]["findings"])

    vis = await reg.execute_one(ctx, "inspect_screenshot", {"path": "shot.png"})
    assert vis["ok"] and vis["result"]["width"] == 320 and vis["result"]["dark_theme"] is True


def test_browser_url_norm_observer_voice_remote(tmp_path):
    assert normalize_browser_url("example.com") == "https://example.com"
    assert normalize_browser_url("http://127.0.0.1:8091") == "http://127.0.0.1:8091"
    with pytest.raises(ValueError):
        normalize_browser_url("ftp://example.com")

    obs = get_observer()
    obs.record_run(agent="tester", model="coder:fast", task="smoke", tokens=42, elapsed_ms=10.0, ok=True)
    assert obs.summary()["total_runs"] >= 1

    vc = voice_capabilities()
    assert "tts_available" in vc and "stt_available" in vc

    tok1 = ensure_remote_token(tmp_path / "data")
    tok2 = ensure_remote_token(tmp_path / "data")
    assert tok1 == tok2 and len(tok1) >= 24
