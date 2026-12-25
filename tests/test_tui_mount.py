"""Headless TUI mount smoke test confirming CSS, mascot header, and activity bar render cleanly."""

from __future__ import annotations

import pytest

from localagent.config import LocalAgentConfig
from localagent.tui.app import LocalAgentTUI


@pytest.mark.asyncio
async def test_tui_mounts_with_mascot_and_loader(tmp_path):
    cfg = LocalAgentConfig()
    cfg.server.auto_start = False
    cfg.app.data_dir = str(tmp_path / "data")
    cfg.app.models_dir = str(tmp_path / "models")
    cfg.app.media_dir = str(tmp_path / "media")

    app = LocalAgentTUI(cfg=cfg, cwd=tmp_path)
    async with app.run_test(size=(120, 30)) as pilot:
        await pilot.pause(0.2)
        mascot = app.query_one("#mascot_header")
        activity = app.query_one("#activity_bar")
        prompt = app.query_one("#prompt_input")
        assert mascot is not None
        assert activity is not None
        assert activity.region.height >= 1
        assert activity.region.y < prompt.region.y
        mascot.set_state("thinking")
        activity.start(phase="thinking", model="coder:fast", is_complex=True, detail="Planning steps…")
        await pilot.pause(0.3)
        assert activity.region.height >= 2
        assert activity.region.y < prompt.region.y
        mascot.set_state("done")
        activity.stop()
        await pilot.pause(0.1)
