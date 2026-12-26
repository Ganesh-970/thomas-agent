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


def test_registry_propagates_soft_errors_and_denials(tmp_path: Path) -> None:
    import asyncio

    from localagent.runtime.cache import SessionCache
    from localagent.runtime.modes import AgentMode
    from localagent.runtime.permissions import PermissionManager
    from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

    cfg = LocalAgentConfig(project_root=tmp_path)
    reg = ToolRegistry()

    async def soft_fail(_ctx, _args):
        return {"ok": False, "retryable": False, "error": "No SKILL.md found"}

    async def denied(_ctx, _args):
        return {"approved": False, "reason": "user cancelled"}

    reg.register(ToolSpec(name="soft_fail", description="x", parameters={"type": "object"}, handler=soft_fail))
    reg.register(ToolSpec(name="denied_op", description="x", parameters={"type": "object"}, handler=denied))

    ctx = ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=SessionCache(), permissions=PermissionManager(cfg))
    r1 = asyncio.run(reg.execute_one(ctx, "soft_fail", {}))
    assert r1["ok"] is False
    assert "No SKILL.md found" in r1["error"]

    r2 = asyncio.run(reg.execute_one(ctx, "denied_op", {}))
    assert r2["ok"] is False
    assert "Denied: user cancelled" in r2["error"]


def test_runtime_blocks_retry_loop_and_hallucinated_install(tmp_path: Path) -> None:
    import asyncio
    from types import SimpleNamespace

    from localagent.runtime.loop import AgentRuntime
    from localagent.tools.registry import ToolRegistry, ToolSpec

    cfg = LocalAgentConfig(project_root=tmp_path)
    cfg.app.name = "Thomas Agent"
    cfg.app.data_dir = str(tmp_path / "data")
    reg = ToolRegistry()
    calls = {"n": 0}

    async def fail_skill(_ctx, _args):
        calls["n"] += 1
        return {"ok": False, "retryable": False, "error": "Repository 'Ganesh-970/clipvault' has no SKILL.md"}

    reg.register(
        ToolSpec(
            name="install_skill_from_github",
            description="Install skill",
            parameters={"type": "object", "properties": {"url_or_repo": {"type": "string"}}},
            handler=fail_skill,
            read_only=False,
        )
    )

    rt = AgentRuntime(cfg=cfg, cwd=tmp_path, registry=reg)
    step = {"i": 0}

    async def fake_complete(**_kwargs):
        step["i"] += 1
        if step["i"] in (1, 2):
            # Model stubbornly tries calling the exact same failing URL twice
            return SimpleNamespace(
                content="",
                tool_calls=[
                    {
                        "id": f"c{step['i']}",
                        "type": "function",
                        "function": {
                            "name": "install_skill_from_github",
                            "arguments": '{"url_or_repo": "https://github.com/Ganesh-970/clipvault"}',
                        },
                    }
                ],
                ttft_ms=10.0,
                tokens_per_sec=50.0,
            )
        # Then model hallucinates success
        return SimpleNamespace(
            content="The skill from GitHub has been installed successfully.",
            tool_calls=[],
            ttft_ms=10.0,
            tokens_per_sec=50.0,
        )

    rt.llm.complete_streaming = fake_complete  # type: ignore[method-assign]
    events = []

    async def emit(ev):
        events.append(ev)

    out = asyncio.run(rt.run_turn("please install the clipvault skill now", emit))
    # Identical retryable=False call must only hit handler ONCE
    assert calls["n"] == 1
    # Final output AND history must reflect real failure, NOT fake success or media instructions
    assert "TOOL FAILED" in out["text"]
    assert "has no SKILL.md" in out["text"]
    assert "Real saved images" not in out["text"]
    assert "Thomas Agent Verification" in rt.history[-1]["content"]
    assert "installed successfully" not in rt.history[-1]["content"].lower()


def test_non_media_hallucination_guard_uses_app_name_not_media_hint(tmp_path: Path) -> None:
    import asyncio
    from types import SimpleNamespace

    from localagent.runtime.loop import AgentRuntime
    from localagent.tools.registry import ToolRegistry

    cfg = LocalAgentConfig(project_root=tmp_path)
    cfg.app.name = "Thomas Agent"
    cfg.app.data_dir = str(tmp_path / "data")
    rt = AgentRuntime(cfg=cfg, cwd=tmp_path, registry=ToolRegistry())

    async def fake_complete(**_kwargs):
        return SimpleNamespace(
            content="The skill was installed successfully at localagent/skills/clipvault.",
            tool_calls=[],
            ttft_ms=10.0,
            tokens_per_sec=50.0,
        )

    rt.llm.complete_streaming = fake_complete  # type: ignore[method-assign]
    events = []

    async def emit(ev):
        events.append(ev)

    out = asyncio.run(rt.run_turn("did u complete installing the skill?", emit))
    assert "Thomas Agent Verification — ACTION NOT EXECUTED" in out["text"]
    assert "Real saved images" not in out["text"]
    assert "/skills" in out["text"]
    assert "ACTION NOT EXECUTED" in rt.history[-1]["content"]


def test_deterministic_github_install_never_lies_when_no_skill_md(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    from unittest.mock import MagicMock

    import httpx

    from localagent.runtime.loop import AgentRuntime
    from localagent.tools.registry import ToolRegistry

    cfg = LocalAgentConfig(project_root=tmp_path)
    cfg.app.name = "Thomas Agent"
    cfg.app.data_dir = str(tmp_path / "data")
    rt = AgentRuntime(cfg=cfg, cwd=tmp_path, registry=ToolRegistry())

    async def fake_get(self, url, **kwargs):
        if "/git/trees/" in url:
            r = MagicMock(status_code=200)
            r.json.return_value = {"tree": [{"path": "README.md", "type": "blob"}]}
            return r
        r = MagicMock(status_code=200)
        r.json.return_value = {
            "full_name": "cjpais/Handy",
            "description": "Free open-source offline speech-to-text app",
            "language": "Rust",
            "clone_url": "https://github.com/cjpais/Handy.git",
        }
        return r

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    events = []

    async def emit(ev):
        events.append(ev)

    out = asyncio.run(rt.run_turn("https://github.com/cjpais/Handy can u install this?", emit))
    assert "NOT installed" in out["text"]
    assert "cjpais/Handy" in out["text"]
    assert "/clone https://github.com/cjpais/Handy" in out["text"]
    assert "NOT installed" in rt.history[-1]["content"]


def test_expanded_plugins_catalog_and_test_endpoint(tmp_path: Path, monkeypatch) -> None:
    with _make_client(tmp_path, monkeypatch) as client:
        plugins = client.get("/api/plugins").json()["plugins"]
        ids = {p["id"] for p in plugins}
        assert {"github", "supabase", "filesystem", "git", "docker", "sqlite", "postgres", "notion", "linear", "slack", "memory", "playwright", "fetch", "brave-search"} <= ids

        # Built-in zero-token plugin connects & passes live test immediately
        rc = client.post("/api/plugins/sqlite/connect", json={})
        assert rc.status_code == 200
        rt = client.post("/api/plugins/sqlite/test")
        assert rt.status_code == 200
        assert rt.json()["ok"] is True

        # Streamable HTTP plugin (Linear) registers HTTP MCP server
        rl = client.post("/api/plugins/linear/connect", json={"env": {"LINEAR_API_KEY": "lin_test"}})
        assert rl.status_code == 200
        mcps = client.get("/api/mcps").json()["servers"]
        assert any(m["name"] == "linear" and m["transport"] == "http" for m in mcps)


def test_oauth_pkce_urls_and_no_fake_google_drive_connect(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    from unittest.mock import patch

    from localagent.auth_flows import (
        OAUTH_SPECS,
        build_authorize_url,
        delete_credential,
        generate_pkce_pair,
        get_real_auth_status,
        save_credential,
    )
    from localagent.plugins import find_plugin_id_in_text
    from localagent.runtime.loop import AgentRuntime
    from localagent.tools.registry import ToolRegistry

    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))

    # Aliases incl. common typo 'calender'
    assert find_plugin_id_in_text("can u connect to my google drive?") == "google-drive"
    assert find_plugin_id_in_text("connect canva") == "canva"
    assert find_plugin_id_in_text("link my calender") == "google-calendar"

    # PKCE authorize URLs for Google Drive & Canva
    verifier, challenge = generate_pkce_pair()
    assert verifier and challenge and verifier != challenge
    gd_url = build_authorize_url(
        OAUTH_SPECS["google-drive"], "cid-123", "http://127.0.0.1:8765/callback", "st-1", challenge
    )
    assert "accounts.google.com/o/oauth2/v2/auth" in gd_url
    assert "code_challenge_method=S256" in gd_url
    cv_url = build_authorize_url(
        OAUTH_SPECS["canva"], "cv-123", "http://127.0.0.1:8765/callback", "st-2", challenge
    )
    assert "canva.com/api/oauth/authorize" in cv_url

    # Real auth status must start False, become True only when real credential saved, False after delete
    assert get_real_auth_status("google-drive")["authenticated"] is False
    save_credential("google-drive", {"access_token": "tok_real_test", "method": "oauth_pkce"})
    assert get_real_auth_status("google-drive")["authenticated"] is True
    assert delete_credential("google-drive") is True
    assert get_real_auth_status("google-drive")["authenticated"] is False

    # Deterministic chat flow: "can u connect to my google drive?" -> "then connect"
    cfg = LocalAgentConfig(project_root=tmp_path)
    cfg.app.name = "Thomas Agent"
    cfg.app.data_dir = str(tmp_path / "data")
    rt = AgentRuntime(cfg=cfg, cwd=tmp_path, registry=ToolRegistry())

    events = []

    async def emit(ev):
        events.append(ev)

    with patch("webbrowser.open") as mock_open:
        r1 = asyncio.run(rt.run_turn("can u connect to my google drive?", emit))
        assert "NOT connected" in r1["text"]
        assert "already connected" not in r1["text"].lower()
        assert "/connect google-drive" in r1["text"]

        # Follow-up "then connect" must detect google-drive from history and trigger browser auth flow
        r2 = asyncio.run(rt.run_turn("then connect", emit))
        assert "NOT connected" in r2["text"]
        assert "console.cloud.google.com" in r2["text"]
        assert mock_open.called


def test_plugins_oauth_endpoints_and_catalog(tmp_path: Path, monkeypatch) -> None:
    from unittest.mock import patch

    with _make_client(tmp_path, monkeypatch) as client:
        plugins = client.get("/api/plugins").json()["plugins"]
        ids = {p["id"] for p in plugins}
        assert {"google-drive", "google-calendar", "gmail", "canva", "figma", "github", "notion", "slack", "linear", "supabase"} <= ids

        with patch("webbrowser.open"):
            rs = client.post("/api/plugins/canva/oauth/start", json={})
            assert rs.status_code == 200
            assert rs.json()["status"] == "needs_client_id"
            assert "canva.com/developers" in rs.json()["console_url"]

        st = client.get("/api/plugins/canva/oauth/status")
        assert st.status_code == 200
        assert st.json()["auth"]["authenticated"] is False




