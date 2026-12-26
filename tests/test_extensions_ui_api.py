"""Tests for Plugins, Skills (System/Personal/local/ZIP/create/delete), and MCP (STDIO/HTTP/JSON) APIs."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from localagent.config import LocalAgentConfig
from localagent.web.app import create_app


def _make_client(tmp_path: Path, monkeypatch) -> TestClient:
    # Isolate personal skills dir and project config in tmp_path
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    cfg = LocalAgentConfig(project_root=tmp_path)
    cfg.server.auto_start = False
    (tmp_path / "skills" / "deep-research").mkdir(parents=True, exist_ok=True)
    (tmp_path / "skills" / "deep-research" / "SKILL.md").write_text(
        "---\nname: deep-research\ndescription: Structured research workflow\n---\n\n# Deep Research\nStep 1.",
        encoding="utf-8",
    )
    app = create_app(cfg, initial_cwd=tmp_path)
    return TestClient(app)


def test_plugins_list_connect_disconnect(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        r = client.get("/api/plugins")
        assert r.status_code == 200
        ids = {p["id"] for p in r.json()["plugins"]}
        assert {"github", "supabase", "notion"} <= ids

        r2 = client.post("/api/plugins/supabase/connect", json={"env": {"SUPABASE_ACCESS_TOKEN": "sbp_test"}})
        assert r2.status_code == 200
        assert r2.json()["enabled"] is True

        # Registered MCP preset automatically
        mcps = client.get("/api/mcps").json()["servers"]
        assert any(m["name"] == "supabase" and m["transport"] == "stdio" for m in mcps)

        r3 = client.post("/api/plugins/supabase/disconnect")
        assert r3.status_code == 200
        assert r3.json()["enabled"] is False


def test_skills_system_personal_create_zip_delete(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        # System skill visible
        r = client.get("/api/skills?scope=system")
        assert r.status_code == 200
        assert any(s["name"] == "deep-research" and s["scope"] == "system" for s in r.json()["skills"])

        # Create personal skill
        r2 = client.post(
            "/api/skills/create",
            json={"name": "my-helper", "description": "Test personal skill", "instructions": "Do X then Y."},
        )
        assert r2.status_code == 200
        assert r2.json()["skill"]["scope"] == "personal"

        # Upload ZIP skill
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("zip-skill/SKILL.md", "---\nname: zip-skill\ndescription: From ZIP\n---\n\nHello ZIP.")
        buf.seek(0)
        r3 = client.post(
            "/api/skills/import/upload",
            files={"file": ("zip-skill.zip", buf.getvalue(), "application/zip")},
            data={"scope": "personal"},
        )
        assert r3.status_code == 200
        assert r3.json()["skill"]["name"] == "zip-skill"

        # Local folder import
        local_dir = tmp_path / "local_skill_src"
        local_dir.mkdir()
        (local_dir / "SKILL.md").write_text("---\nname: local-skill\ndescription: Local dir\n---\n\nBody.", encoding="utf-8")
        r4 = client.post("/api/skills/import/local", json={"path": str(local_dir)})
        assert r4.status_code == 200
        assert r4.json()["skill"]["name"] == "local-skill"

        # List personal skills
        ps = client.get("/api/skills?scope=personal").json()["skills"]
        pnames = {s["name"] for s in ps}
        assert {"my-helper", "zip-skill", "local-skill"} <= pnames

        # Delete personal skill
        rd = client.delete("/api/skills/my-helper?scope=personal")
        assert rd.status_code == 200
        assert all(s["name"] != "my-helper" for s in client.get("/api/skills?scope=personal").json()["skills"])


def test_mcps_stdio_http_json_crud(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        # Add STDIO with args, env, env_passthrough, cwd
        r1 = client.post(
            "/api/mcps",
            json={
                "name": "fs-test",
                "transport": "stdio",
                "command": "npx",
                "args": ["-y", "@modelcontextprotocol/server-filesystem", "."],
                "env": {"FOO": "bar"},
                "env_passthrough": ["PATH"],
                "cwd": str(tmp_path),
            },
        )
        assert r1.status_code == 200
        s1 = r1.json()["server"]
        assert s1["transport"] == "stdio"
        assert s1["env_passthrough"] == ["PATH"]
        assert s1["cwd"] == str(tmp_path)

        # Add Streamable HTTP
        r2 = client.post(
            "/api/mcps",
            json={
                "name": "remote-http",
                "transport": "http",
                "url": "https://example.com/mcp",
                "headers": {"Authorization": "Bearer secret"},
            },
        )
        assert r2.status_code == 200
        assert r2.json()["server"]["transport"] == "http"

        # Add via JSON
        r3 = client.post(
            "/api/mcps/json",
            json={
                "raw_json": {
                    "mcpServers": {
                        "json-srv": {"command": "uvx", "args": ["some-mcp-server"]},
                    }
                }
            },
        )
        assert r3.status_code == 200

        names = {s["name"] for s in client.get("/api/mcps").json()["servers"]}
        assert {"fs-test", "remote-http", "json-srv"} <= names

        # Delete
        assert client.delete("/api/mcps/json-srv").status_code == 200
        assert all(s["name"] != "json-srv" for s in client.get("/api/mcps").json()["servers"])


def test_parse_owner_repo_and_github_missing_skill_no_retry(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    import httpx

    from localagent.tools.skills import _parse_owner_repo, install_skill_from_github

    assert _parse_owner_repo("https://github.com/Ganesh-970/clipvault") == ("Ganesh-970", "clipvault")
    assert _parse_owner_repo("Ganesh-970/clipvault") == ("Ganesh-970", "clipvault")

    # Mock 404 on raw SKILL.md and empty tree on GitHub API
    r404 = MagicMock(status_code=404, text="Not Found")
    rtree = MagicMock(status_code=200)
    rtree.json.return_value = {"tree": [{"path": "README.md", "type": "blob"}]}

    async def fake_get(self, url, **kwargs):
        if "api.github.com" in url:
            return rtree
        return r404

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    cfg = LocalAgentConfig(project_root=tmp_path)
    try:
        asyncio.run(install_skill_from_github(cfg, "https://github.com/Ganesh-970/clipvault"))
        raise AssertionError("Expected FileNotFoundError")
    except FileNotFoundError as exc:
        assert "does not contain a SKILL.md" in str(exc)
        assert "/skill create" in str(exc)

    # Also verify fallback finds nested SKILL.md via GitHub API
    rtree_found = MagicMock(status_code=200)
    rtree_found.json.return_value = {"tree": [{"path": "skills/my-skill/SKILL.md", "type": "blob"}]}
    r_ok = MagicMock(status_code=200, text="---\nname: my-skill\ndescription: Nested skill\n---\n\nHi.")

    async def fake_get_nested(self, url, **kwargs):
        if "api.github.com" in url:
            return rtree_found
        if "HEAD/skills/my-skill/SKILL.md" in url:
            return r_ok
        return r404

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get_nested)
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    res = asyncio.run(install_skill_from_github(cfg, "https://github.com/owner/repo"))
    assert res["name"] == "my-skill"
    assert res["scope"] == "personal"

