"""Comprehensive tests for offline PDF/DOCX/animated PPTX/XLSX, skills, todos, memory, and /web gate."""

from __future__ import annotations

import zipfile

import pytest

from localagent.config import LocalAgentConfig
from localagent.runtime.cache import SessionCache
from localagent.runtime.modes import AgentMode
from localagent.runtime.permissions import PermissionManager
from localagent.runtime.router import route_request
from localagent.tools.agent_utils import set_web_enabled
from localagent.tools.registry import ToolContext, build_default_registry
from localagent.tools.skills import normalize_github_skill_url


def _ctx(tmp_path, cfg=None):
    cfg = cfg or LocalAgentConfig()
    cfg.app.data_dir = str(tmp_path / "data")
    pm = PermissionManager(cfg, auto_approve=True)
    return ToolContext(cfg=cfg, cwd=tmp_path, mode=AgentMode.NORMAL, cache=SessionCache(), permissions=pm)


@pytest.mark.asyncio
async def test_pdf_create_and_read_via_read_file(tmp_path):
    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)

    res = await reg.execute_one(
        ctx,
        "create_pdf",
        {"path": "hello.pdf", "title": "LocalAgent PDF Test", "content": "Hello from offline PDF extraction!"},
    )
    assert res["ok"] is True
    assert (tmp_path / "hello.pdf").exists()

    rd = await reg.execute_one(ctx, "read_file", {"path": "hello.pdf"})
    assert rd["ok"] is True
    assert "Hello from offline PDF extraction!" in rd["result"]["raw_content"]


@pytest.mark.asyncio
async def test_docx_create_and_read_via_read_file(tmp_path):
    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)

    res = await reg.execute_one(
        ctx,
        "create_docx",
        {
            "path": "report.docx",
            "title": "Engineering Report",
            "sections": [{"heading": "Summary", "bullets": ["Fast local inference", "Offline security"]}],
        },
    )
    assert res["ok"] is True
    rd = await reg.execute_one(ctx, "read_file", {"path": "report.docx"})
    assert rd["ok"] is True
    assert "Fast local inference" in rd["result"]["raw_content"]


@pytest.mark.asyncio
async def test_animated_pptx_ooxml_transitions_and_read(tmp_path):
    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)

    res = await reg.execute_one(
        ctx,
        "create_pptx",
        {
            "path": "deck.pptx",
            "title": "LocalAgent Demo",
            "subtitle": "Offline Animated Deck",
            "theme": "dark",
            "animate": True,
            "transition": "push",
            "slides": [
                {
                    "title": "Speed Benchmarks",
                    "bullets": ["TTFT 349 ms", "69.4 tok/s on RTX 3050"],
                    "notes": "Highlight local CUDA speed.",
                }
            ],
        },
    )
    assert res["ok"] is True
    assert res["result"]["slides"] == 2
    assert res["result"]["animated"] is True

    # Inspect real OOXML XML inside the .pptx zip to confirm transitions & animations exist!
    pptx_path = tmp_path / "deck.pptx"
    with zipfile.ZipFile(pptx_path, "r") as zf:
        slide2_xml = zf.read("ppt/slides/slide2.xml").decode("utf-8")
        assert "transition" in slide2_xml and "push" in slide2_xml
        assert "timing" in slide2_xml and "animEffect" in slide2_xml

    rd = await reg.execute_one(ctx, "read_file", {"path": "deck.pptx"})
    assert rd["ok"] is True
    assert "TTFT 349 ms" in rd["result"]["raw_content"]
    assert "Highlight local CUDA speed" in rd["result"]["raw_content"]


@pytest.mark.asyncio
async def test_xlsx_create_read_edit_with_chart(tmp_path):
    reg = build_default_registry(include_media=False)
    ctx = _ctx(tmp_path)

    cr = await reg.execute_one(
        ctx,
        "create_xlsx",
        {
            "path": "sales.xlsx",
            "sheets": [
                {
                    "name": "Q1",
                    "headers": ["Month", "Revenue"],
                    "rows": [["Jan", 100], ["Feb", 150]],
                    "chart": "bar",
                    "chart_title": "Q1 Revenue",
                }
            ],
        },
    )
    assert cr["ok"] is True

    ed = await reg.execute_one(
        ctx,
        "edit_xlsx",
        {
            "path": "sales.xlsx",
            "sheet": "Q1",
            "updates": {"B2": 120, "C1": "Double", "C2": "=B2*2"},
            "append_rows": [["Mar", 200, "=B4*2"]],
        },
    )
    assert ed["ok"] is True
    assert ed["result"]["cells_updated"] == 3
    assert ed["result"]["rows_appended"] == 1

    rd = await reg.execute_one(ctx, "read_xlsx", {"path": "sales.xlsx", "sheet": "Q1"})
    assert rd["ok"] is True
    rows = rd["result"]["sheets"]["Q1"]
    assert rows[1][1] == 120
    assert rows[1][2] == "=B2*2"
    assert rows[3][0] == "Mar"


@pytest.mark.asyncio
async def test_skills_memory_todo_and_web_gate(tmp_path):
    cfg = LocalAgentConfig()
    cfg.project_root = tmp_path
    cfg.app.data_dir = str(tmp_path / "data")
    ctx = _ctx(tmp_path, cfg=cfg)
    reg = build_default_registry(include_media=False)

    # URL normalization checks
    raw1, name1 = normalize_github_skill_url("octocat/my-skill")
    assert raw1 == "https://raw.githubusercontent.com/octocat/my-skill/main/SKILL.md"
    assert name1 == "my-skill"
    raw2, _ = normalize_github_skill_url("https://github.com/org/repo/tree/main/skills/ppt")
    assert raw2 == "https://raw.githubusercontent.com/org/repo/main/skills/ppt/SKILL.md"

    # Local skill roundtrip
    sk_dir = tmp_path / "skills" / "demo-skill"
    sk_dir.mkdir(parents=True)
    (sk_dir / "SKILL.md").write_text("---\nname: demo-skill\ndescription: Test skill\n---\nAlways be awesome.", encoding="utf-8")
    ls = await reg.execute_one(ctx, "list_skills", {})
    assert ls["ok"] and ls["result"]["skills"][0]["name"] == "demo-skill"
    ld = await reg.execute_one(ctx, "load_skill", {"name": "demo-skill"})
    assert ld["ok"] and "Always be awesome" in ld["result"]["instructions"]

    # Todo & memory
    tw = await reg.execute_one(ctx, "todo_write", {"items": [{"content": "Build PPT", "status": "done"}]})
    assert tw["ok"] and tw["result"]["count"] == 1
    tr = await reg.execute_one(ctx, "todo_read", {})
    assert tr["ok"] and tr["result"]["items"][0]["content"] == "Build PPT"

    rm = await reg.execute_one(ctx, "remember", {"key": "theme", "value": "dark"})
    assert rm["ok"]
    rc = await reg.execute_one(ctx, "recall", {"query": "theme"})
    assert rc["ok"] and rc["result"]["entries"]["theme"] == "dark"

    # Offline safety: fetch_url MUST be blocked while /web is off
    set_web_enabled(False)
    blocked = await reg.execute_one(ctx, "fetch_url", {"url": "https://example.com"})
    assert blocked["ok"] is False
    assert "/web on" in blocked["error"]


def test_router_office_and_skills():
    cfg = LocalAgentConfig()
    assert route_request("go to downloads and take hello.pdf and copy text", cfg).task_kind == "office"
    assert route_request("make an animated ppt on AI", cfg).task_kind == "office"
    assert route_request("edit my excel sheet sales.xlsx", cfg).task_kind == "office"
    assert route_request("adapt skill from https://github.com/org/repo", cfg).qa_short_circuit is False
