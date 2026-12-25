"""Tests for AgentRuntime loop, Q&A short-circuit, non-local host rejection, and router."""

from __future__ import annotations

import pytest

from localagent.config import LocalAgentConfig
from localagent.runtime.llm_client import CompletedTurn, LocalLLMClient
from localagent.runtime.loop import AgentRuntime
from localagent.runtime.router import route_request


def test_non_local_endpoint_rejected():
    cfg = LocalAgentConfig()
    cfg.server.base_url = "https://api.openai.com/v1"
    with pytest.raises(ValueError, match="strictly local-only"):
        LocalLLMClient(cfg)


def test_router_short_circuits_qa_and_routes_architect():
    cfg = LocalAgentConfig()
    qa = route_request("What is a closure in Python?", cfg)
    assert qa.qa_short_circuit is True
    assert qa.model == "coder:fast"

    arch = route_request("Refactor the entire codebase architecture across multiple files.", cfg)
    assert arch.qa_short_circuit is False
    assert arch.model == "architect"

    edit = route_request("Remove the background from this image", cfg)
    assert edit.task_kind == "image_edit"
    assert edit.is_complex is True

    typo_gen = route_request("can you genetate images?", cfg)
    assert typo_gen.task_kind == "image_gen_check"

    edit_check = route_request("can u edit image?", cfg)
    assert edit_check.task_kind == "image_edit_check"

    file_img = route_request(r"edit C:\Users\chram\Pictures\cat.png", cfg)
    assert file_img.task_kind == "image_edit"

    followup = route_request("where did u downlaod pic?", cfg)
    assert followup.qa_short_circuit is False


@pytest.mark.asyncio
async def test_honesty_guard_when_media_not_installed(tmp_path):
    from localagent.media.edit_pipeline import MediaOrchestrator

    cfg = LocalAgentConfig()
    cfg.app.data_dir = str(tmp_path / "data")
    cfg.app.models_dir = str(tmp_path / "empty_models")
    cfg.app.media_dir = str(tmp_path / "media")
    orch = MediaOrchestrator(cfg)
    rt = AgentRuntime(cfg=cfg, cwd=tmp_path, media_orchestrator=orch)
    await rt.initialize()

    emitted: list[str] = []

    async def _emit(evt):
        if evt.kind == "token":
            emitted.append(evt.data["text"])

    res = await rt.run_turn("edit photo.jpg and remove background", _emit)
    assert res["ok"] is False
    assert res["error"] == "media_backend_unavailable"
    joined = "".join(emitted)
    assert "NO image was created or modified" in joined
    assert "[Insert" not in joined
    await rt.shutdown()


@pytest.mark.asyncio
async def test_placeholder_link_guard_catches_fake_links(tmp_path):
    from localagent.media.edit_pipeline import MediaOrchestrator

    cfg = LocalAgentConfig()
    cfg.app.data_dir = str(tmp_path / "data")
    cfg.app.media_dir = str(tmp_path / "media")
    rt = AgentRuntime(cfg=cfg, cwd=tmp_path, media_orchestrator=MediaOrchestrator(cfg))
    await rt.initialize()

    async def _fake_complete(**kwargs):
        return CompletedTurn(
            content="Here is your image: [Insert image link here]",
            thinking="",
            tool_calls=[],
            finish_reason="stop",
            ttft_ms=80.0,
            total_ms=120.0,
            completion_tokens=10,
            tokens_per_sec=80.0,
        )

    rt.llm.complete_streaming = _fake_complete  # type: ignore[method-assign]
    events = []

    async def _emit(evt):
        events.append(evt)

    res = await rt.run_turn("give me link for the pic", _emit)
    assert "ACTION NOT EXECUTED" in res["text"]
    assert "No tool actually ran" in res["text"]

    async def _fake_download_lie(**kwargs):
        return CompletedTurn(
            content="The edited image has been downloaded to C:\\Users\\chram\\Downloads\\edited_1.jpg.",
            thinking="",
            tool_calls=[],
            finish_reason="stop",
            ttft_ms=80.0,
            total_ms=120.0,
            completion_tokens=12,
            tokens_per_sec=80.0,
        )

    rt.llm.complete_streaming = _fake_download_lie  # type: ignore[method-assign]
    res2 = await rt.run_turn("download it to downloads", _emit)
    assert "ACTION NOT EXECUTED" in res2["text"]
    await rt.shutdown()


def test_mascot_and_activity_bar_states():
    from localagent.tui.widgets.activity_bar import ActivityBar
    from localagent.tui.widgets.mascot import MascotHeader

    m = MascotHeader()
    for state in ("idle", "thinking", "working", "done", "error"):
        m.set_state(state)
        m.advance_frame()

    ab = ActivityBar()
    ab.start(phase="thinking", model="coder:fast", is_complex=True, detail="Planning…")
    ab.advance()
    ab.update_phase("tool", detail="Running read_file…", tool_inc=True)
    ab.advance()
    ab.stop()


@pytest.mark.asyncio
async def test_agent_loop_with_mocked_tool_call(tmp_path):
    cfg = LocalAgentConfig()
    cfg.app.data_dir = str(tmp_path / "data")
    cfg.app.auto_approve = True
    (tmp_path / "note.txt").write_text("secret_value_123", encoding="utf-8")

    rt = AgentRuntime(cfg=cfg, cwd=tmp_path)
    await rt.initialize()

    calls = {"n": 0}

    async def _fake_complete(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return CompletedTurn(
                content="",
                thinking="",
                tool_calls=[
                    {
                        "id": "tc1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": '{"path": "note.txt"}'},
                    }
                ],
                finish_reason="tool_calls",
                ttft_ms=120.0,
                total_ms=220.0,
                completion_tokens=18,
                tokens_per_sec=90.0,
            )
        if kwargs.get("on_token"):
            await kwargs["on_token"]("Found secret_value_123.")
        return CompletedTurn(
            content="Found secret_value_123.",
            thinking="",
            tool_calls=[],
            finish_reason="stop",
            ttft_ms=100.0,
            total_ms=200.0,
            completion_tokens=8,
            tokens_per_sec=80.0,
        )

    rt.llm.complete_streaming = _fake_complete  # type: ignore[method-assign]
    events = []

    async def _emit(evt):
        events.append(evt.kind)

    res = await rt.run_turn("Read note.txt and tell me its contents", _emit)
    assert res["ok"] is True
    assert "secret_value_123" in res["text"]
    assert res["tool_calls"] == 1
    assert "preparing" in events and "tool_result" in events and "done" in events
    await rt.shutdown()
