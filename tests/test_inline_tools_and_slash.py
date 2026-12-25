"""Tests for inline JSON tool-call recovery, find_files drive-path normalization, live / menu, and mascot actions."""

from __future__ import annotations

import pytest

from localagent.config import LocalAgentConfig
from localagent.runtime.cache import SessionCache
from localagent.runtime.llm_client import CompletedTurn
from localagent.runtime.loop import AgentRuntime, extract_inline_tool_calls
from localagent.runtime.modes import AgentMode
from localagent.runtime.permissions import PermissionManager
from localagent.tools.registry import ToolContext, build_default_registry
from localagent.tui.app import LocalAgentTUI


def test_extract_inline_tool_calls_variants():
    valid = {"find_files", "read_file"}

    bare = '{"name": "find_files", "arguments": {"pattern": "C:\\\\*/*", "path": "C:\\\\Users\\\\chram"}}'
    calls, clean = extract_inline_tool_calls(bare, valid)
    assert len(calls) == 1
    assert calls[0]["function"]["name"] == "find_files"
    assert clean == ""

    xml = 'Let me check.\n<tool_call>{"name": "read_file", "arguments": {"path": "a.py"}}</tool_call>'
    calls2, clean2 = extract_inline_tool_calls(xml, valid)
    assert len(calls2) == 1
    assert calls2[0]["function"]["name"] == "read_file"
    assert clean2 == "Let me check."

    fenced = 'Checking:\n```json\n{"name": "find_files", "arguments": {"pattern": "*.py"}}\n```'
    calls3, clean3 = extract_inline_tool_calls(fenced, valid)
    assert len(calls3) == 1
    assert "```" not in clean3

    unknown = '{"name": "not_a_tool", "arguments": {}}'
    calls4, _ = extract_inline_tool_calls(unknown, valid)
    assert calls4 == []


@pytest.mark.asyncio
async def test_inline_find_files_actually_executes_in_loop(tmp_path):
    (tmp_path / "sample_doc.txt").write_text("hello", encoding="utf-8")
    cfg = LocalAgentConfig()
    cfg.app.data_dir = str(tmp_path / "data")
    rt = AgentRuntime(cfg=cfg, cwd=tmp_path)
    await rt.initialize()

    calls = {"n": 0}

    async def _fake_stream(**kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return CompletedTurn(
                content='{"name": "find_files", "arguments": {"pattern": "C:\\\\*/*", "path": "'
                + str(tmp_path).replace("\\", "\\\\")
                + '"}}',
                thinking="",
                tool_calls=[],
                finish_reason="stop",
                ttft_ms=50.0,
                total_ms=90.0,
                completion_tokens=20,
                tokens_per_sec=100.0,
            )
        return CompletedTurn(
            content="I picked sample_doc.txt!",
            thinking="",
            tool_calls=[],
            finish_reason="stop",
            ttft_ms=40.0,
            total_ms=80.0,
            completion_tokens=8,
            tokens_per_sec=100.0,
        )

    rt.llm.complete_streaming = _fake_stream  # type: ignore[method-assign]
    events = []

    async def _emit(evt):
        events.append(evt.kind)

    res = await rt.run_turn("from c: choose one file", _emit)
    assert res["ok"] is True
    assert res["tool_calls"] == 1
    assert "sample_doc.txt" in res["text"]
    assert "tool_call_recovered" in events
    await rt.shutdown()


@pytest.mark.asyncio
async def test_find_files_normalizes_drive_glob(tmp_path):
    (tmp_path / "alpha.txt").write_text("a", encoding="utf-8")
    cfg = LocalAgentConfig()
    ctx = ToolContext(
        cfg=cfg,
        cwd=tmp_path,
        mode=AgentMode.NORMAL,
        cache=SessionCache(),
        permissions=PermissionManager(cfg),
    )
    reg = build_default_registry(include_media=False)
    res = await reg.execute_one(ctx, "find_files", {"pattern": "C:\\*/*", "path": str(tmp_path)})
    assert res["ok"] is True
    assert "alpha.txt" in res["result"]["matches"]


@pytest.mark.asyncio
async def test_slash_menu_autocomplete_and_mascot_wave(tmp_path):
    cfg = LocalAgentConfig()
    cfg.server.auto_start = False
    cfg.app.data_dir = str(tmp_path / "data")
    cfg.app.models_dir = str(tmp_path / "models")
    cfg.app.media_dir = str(tmp_path / "media")

    app = LocalAgentTUI(cfg=cfg, cwd=tmp_path)
    async with app.run_test(size=(120, 32)) as pilot:
        await pilot.pause(0.2)
        menu = app.query_one("#slash_menu")
        mascot = app.query_one("#mascot_header")
        inp = app.query_one("#prompt_input")

        # Type '/' -> popup opens with all commands
        inp.value = "/"
        await pilot.pause(0.1)
        assert menu.is_open is True
        assert len(menu.matches) >= 10

        # Filter to '/e' -> matches /edit
        inp.value = "/e"
        await pilot.pause(0.1)
        assert any(c.name == "/edit" for c in menu.matches)

        # Navigate down / up & press Escape to close
        menu.move(1)
        menu.move(-1)
        await pilot.press("escape")
        await pilot.pause(0.1)
        assert menu.is_open is False

        # Trigger mascot wave action
        app.pet_mascot()
        assert mascot.state == "wave"
        await pilot.pause(0.2)
