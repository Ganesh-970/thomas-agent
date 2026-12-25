"""Tests for long-context compaction, specialist writing/docs/deep profiles, and auto-routing."""

from __future__ import annotations

from localagent.config import LocalAgentConfig
from localagent.runtime.context_manager import compact_history, estimate_tokens, read_text_for_context
from localagent.runtime.profiles import get_profile
from localagent.runtime.router import route_request


def test_context_compaction_keeps_recent_turns():
    history = [
        {"role": "user", "content": f"message {i} " + ("detail " * 120)}
        for i in range(20)
    ]
    compacted, did_compact = compact_history(history, ctx_size=4096, reserve_output_tokens=1024, keep_recent=4)
    assert did_compact is True
    assert compacted[0]["role"] == "system"
    assert "Earlier conversation digest" in compacted[0]["content"]
    assert len(compacted) == 5  # 1 digest + 4 recent


def test_read_text_for_context_truncates_large_doc():
    big = "HEADER\n" + ("x" * 10000) + "\nFOOTER"
    out, trunc, tok = read_text_for_context(big, max_chars=2000)
    assert trunc is True
    assert "HEADER" in out and "FOOTER" in out
    assert tok == estimate_tokens(out)


def test_profiles_and_router_detection():
    cfg = LocalAgentConfig()

    creative = route_request("Write a short poem about a rainy night in Tokyo", cfg)
    assert creative.profile == "creative"
    assert creative.task_kind == "creative"
    cp = get_profile(creative.profile)
    assert cp.temperature >= 0.7 and cp.repeat_penalty > 1.05

    docs = route_request("Write technical documentation for this Python API module", cfg)
    assert docs.profile == "docs"
    assert docs.task_kind == "docs"

    deep = route_request("Give me a detailed explanation and compare and contrast REST vs GraphQL trade-offs", cfg)
    assert deep.profile == "deep"
    assert deep.is_complex is True
