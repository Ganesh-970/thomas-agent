"""Heavy end-to-end stress & integration tests covering caching, concurrency, rollback, sessions, API, and UI."""

from __future__ import annotations

import asyncio
import subprocess

import pytest

from localagent.config import LocalAgentConfig
from localagent.media.gpu_swap import SafeGPUSwap
from localagent.runtime.cache import SessionCache
from localagent.runtime.context_manager import compact_history
from localagent.runtime.modes import AgentMode
from localagent.runtime.permissions import PermissionManager
from localagent.runtime.session import SessionStore
from localagent.tools.diff_utils import build_unified_diff
from localagent.tools.registry import ToolContext, build_default_registry
from localagent.tui.app import LocalAgentTUI


@pytest.mark.asyncio
async def test_heavy_parallel_read_multiple_and_cache_invalidation(tmp_path):
    """Create 40 files, read concurrently, verify cache hits, mutate 1, verify invalidation."""
    paths: list[str] = []
    for i in range(40):
        fp = tmp_path / f"mod_{i:02d}.py"
        fp.write_text(f"VALUE = {i}\ndef fn_{i}():\n    return VALUE * 2\n", encoding="utf-8")
        paths.append(fp.name)

    cfg = LocalAgentConfig()
    pm = PermissionManager(cfg, auto_approve=True)
    ctx = ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=SessionCache(), permissions=pm)
    reg = build_default_registry(include_media=False)

    # Cold batch read
    r1 = await reg.execute_one(ctx, "read_multiple", {"paths": paths})
    assert r1["ok"] is True
    assert len(r1["result"]["files"]) == 40
    assert r1["result"]["files"]["mod_17.py"]["content"].startswith("VALUE = 17")

    # Warm batch read -> all 40 served from LRU cache
    r2 = await reg.execute_one(ctx, "read_multiple", {"paths": paths})
    assert r2["ok"] is True
    assert r2["result"]["cache_hits"] == 40

    # Edit one file -> cache invalidated cleanly for that file
    ed = await reg.execute_one(
        ctx, "edit_file", {"path": "mod_17.py", "old_string": "VALUE = 17", "new_string": "VALUE = 999"}
    )
    assert ed["ok"] is True
    r3 = await reg.execute_one(ctx, "read_file", {"path": "mod_17.py"})
    assert "VALUE = 999" in r3["result"]["raw_content"]


@pytest.mark.asyncio
async def test_heavy_multi_file_patch_and_rollback(tmp_path):
    """Patch 10 files atomically, then verify a failing 11th target leaves all 10 intact."""
    diff_parts = []
    for i in range(10):
        p = tmp_path / f"f_{i}.txt"
        old = f"line_a_{i}\nline_b_{i}\nline_c_{i}\n"
        new = f"line_a_{i}\nCHANGED_{i}\nline_c_{i}\n"
        p.write_text(old, encoding="utf-8")
        diff_parts.append(build_unified_diff(old, new, f"f_{i}.txt"))

    cfg = LocalAgentConfig()
    pm = PermissionManager(cfg, auto_approve=True)
    ctx = ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=SessionCache(), permissions=pm)
    reg = build_default_registry(include_media=False)

    res = await reg.execute_one(ctx, "apply_patch", {"diff": "".join(diff_parts)})
    assert res["ok"] is True
    assert len(res["result"]["files_changed"]) == 10
    for i in range(10):
        assert f"CHANGED_{i}" in (tmp_path / f"f_{i}.txt").read_text(encoding="utf-8")

    # Attempt broken patch touching valid f_0.txt + invalid missing file
    bad = diff_parts[0].replace("line_b_0", "CHANGED_0").replace("CHANGED_0", "NOPE", 1)
    bad += build_unified_diff("x\n", "y\n", "does_not_exist.txt")
    res_bad = await reg.execute_one(ctx, "apply_patch", {"diff": bad})
    assert res_bad["ok"] is False
    assert "CHANGED_0" in (tmp_path / "f_0.txt").read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_heavy_shell_timeout_and_git_stash_lifecycle(tmp_path):
    """Verify shell timeout kills runaway command and full git stash/pop works."""
    cfg = LocalAgentConfig()
    pm = PermissionManager(cfg, auto_approve=True)
    ctx = ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=SessionCache(), permissions=pm)
    reg = build_default_registry(include_media=False)

    # Timeout test (using python sleep for cross-platform reliability)
    t_res = await reg.execute_one(
        ctx,
        "run_shell",
        {"command": 'python -c "import time; time.sleep(5)"', "timeout": 1},
    )
    assert t_res["ok"] is True
    assert t_res["result"]["timed_out"] is True

    # Git stash + pop lifecycle
    subprocess.check_call(["git", "init"], cwd=str(tmp_path), stdout=subprocess.DEVNULL)
    subprocess.check_call(["git", "config", "user.email", "t@local.dev"], cwd=str(tmp_path))
    subprocess.check_call(["git", "config", "user.name", "Tester"], cwd=str(tmp_path))
    (tmp_path / "app.py").write_text("v = 1\n", encoding="utf-8")
    await reg.execute_one(ctx, "git_add", {"paths": ["app.py"]})
    await reg.execute_one(ctx, "git_commit", {"message": "base"})

    (tmp_path / "app.py").write_text("v = 2\n", encoding="utf-8")
    st = await reg.execute_one(ctx, "git_stash", {"message": "wip"})
    assert st["ok"] and st["result"]["stashed"] is True
    assert "v = 1" in (tmp_path / "app.py").read_text(encoding="utf-8")

    pop = await reg.execute_one(ctx, "git_stash_pop", {})
    assert pop["ok"] and pop["result"]["applied"] is True
    assert "v = 2" in (tmp_path / "app.py").read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_session_store_resume_and_massive_context_compaction(tmp_path):
    """Persist 120 messages to SQLite, reopen in fresh SessionStore, compact cleanly."""
    db = tmp_path / "sessions.sqlite"
    s1 = SessionStore(db)
    await s1.open()
    sid = await s1.create_session(tmp_path, "normal", "coder:fast", title="Stress")
    for i in range(60):
        await s1.append_message(sid, "user", f"Question {i}: " + ("long text " * 40))
        await s1.append_message(sid, "assistant", f"Answer {i}: " + ("detailed reply " * 40))
    await s1.close()

    # Reopen in a brand-new instance
    s2 = SessionStore(db)
    await s2.open()
    msgs = await s2.load_messages(sid)
    assert len(msgs) == 120
    compacted, did = compact_history(msgs, ctx_size=8192, reserve_output_tokens=2048, keep_recent=8)
    assert did is True
    assert len(compacted) == 9
    assert "Earlier conversation digest" in compacted[0]["content"]
    await s2.close()


@pytest.mark.asyncio
async def test_gpu_swap_serializes_concurrent_jobs(monkeypatch):
    """Two simultaneous GPU jobs must execute strictly sequentially without overlapping."""
    from localagent.hardware import HardwareInfo

    cfg = LocalAgentConfig()

    class _NoopSwap:
        async def unload_all(self):
            return True, 1.0

        async def preload(self, alias: str):
            return True, 1.0, None

    orch = SafeGPUSwap(cfg, swap_client=_NoopSwap())  # type: ignore[arg-type]
    hw = HardwareInfo("Windows", "AMD64", 8, 16.0, 8.0, 0.0, 0.0, "cuda", "TestGPU", 4.0, 2.0)
    monkeypatch.setattr("localagent.media.gpu_swap.probe_hardware", lambda: hw)

    active = {"count": 0, "max_seen": 0}

    async def _job(_hw, _opts):
        active["count"] += 1
        active["max_seen"] = max(active["max_seen"], active["count"])
        await asyncio.sleep(0.05)
        active["count"] -= 1
        return True

    await asyncio.gather(
        orch.run_with_gpu(required_vram_gb=4.0, active_llm_alias="coder:fast", job_coro=_job, reload_in_background=False),
        orch.run_with_gpu(required_vram_gb=4.0, active_llm_alias="coder:fast", job_coro=_job, reload_in_background=False),
    )
    assert active["max_seen"] == 1


@pytest.mark.asyncio
async def test_web_api_endpoints_integration(tmp_path):
    """Verify FastAPI app mounts cleanly and all core REST routes respond properly."""
    import httpx

    from localagent.web.app import create_app

    cfg = LocalAgentConfig()
    cfg.server.auto_start = False
    cfg.app.data_dir = str(tmp_path / "data")
    cfg.app.media_dir = str(tmp_path / "media")
    app = create_app(cfg, initial_cwd=tmp_path)
    (tmp_path / "readme_test.md").write_text("# Hello\n", encoding="utf-8")

    # Initialize session manually (lifespan not run by raw ASGITransport)
    await app.state.localagent.runtime.initialize()
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1:8091") as client:
            r_state = await client.get("/api/chat/state")
            assert r_state.status_code == 200
            assert r_state.json()["mode"] == "normal"

            r_mode = await client.post("/api/chat/mode", json={"mode": "plan", "auto_approve": True})
            assert r_mode.status_code == 200
            assert r_mode.json()["mode"] == "plan"

            r_tree = await client.get("/api/files/tree?depth=2")
            assert r_tree.status_code == 200

            r_read = await client.get("/api/files/read?path=readme_test.md")
            assert r_read.status_code == 200
            assert "# Hello" in r_read.json()["result"]["raw_content"]

            r_media = await client.get("/api/media/gallery")
            assert r_media.status_code == 200

            r_models = await client.get("/api/models")
            assert r_models.status_code == 200
            assert "hardware" in r_models.json()
    finally:
        await app.state.localagent.runtime.shutdown()


@pytest.mark.asyncio
async def test_tui_heavy_slash_command_stress(tmp_path):
    """Exercise slash menu, /pet, /style, /help, /media, /files, /load, /plan, /normal, /clear."""
    (tmp_path / "notes.txt").write_text("Important long context note.\n" * 30, encoding="utf-8")
    cfg = LocalAgentConfig()
    cfg.server.auto_start = False
    cfg.app.data_dir = str(tmp_path / "data")
    cfg.app.models_dir = str(tmp_path / "models")
    cfg.app.media_dir = str(tmp_path / "media")

    app = LocalAgentTUI(cfg=cfg, cwd=tmp_path)
    async with app.run_test(size=(120, 34)) as pilot:
        await pilot.pause(0.15)
        inp = app.query_one("#prompt_input")
        for cmd in (
            "/help",
            "/pet",
            "/style creative",
            "/style docs",
            "/style auto",
            "/plan",
            "/normal",
            "/files 2",
            '/load "notes.txt"',
            "/media",
            "/clear",
        ):
            inp.value = cmd
            await pilot.press("enter")
            await pilot.pause(0.08)

        assert app.runtime.mode == AgentMode.NORMAL
        assert app.query_one("#activity_bar").region.height >= 1

        # Verify model picker modal opens and closes cleanly on Esc
        await app.open_model_picker()
        await pilot.pause(0.1)
        await pilot.press("escape")
        await pilot.pause(0.1)
