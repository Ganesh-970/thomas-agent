"""Tests for Safe GPU Swap decision logic, OOM guard, and media sidecar storage."""

from __future__ import annotations

import pytest

from localagent.config import LocalAgentConfig
from localagent.hardware import HardwareInfo
from localagent.media.gpu_swap import SafeGPUSwap
from localagent.media.storage import list_gallery, make_output_path, write_sidecar


class _FakeSwap:
    def __init__(self):
        self.unloaded = 0
        self.preloaded: list[str] = []

    async def unload_all(self):
        self.unloaded += 1
        return True, 12.0

    async def preload(self, alias: str):
        self.preloaded.append(alias)
        return True, 25.0, None


@pytest.mark.asyncio
async def test_gpu_swap_evicts_and_reloads(monkeypatch):
    cfg = LocalAgentConfig()
    fake_swap = _FakeSwap()
    orch = SafeGPUSwap(cfg, swap_client=fake_swap)  # type: ignore[arg-type]

    low_vram_hw = HardwareInfo(
        os_name="Windows",
        arch="AMD64",
        cpu_count=8,
        ram_total_gb=16.0,
        ram_available_gb=8.0,
        swap_total_gb=8.0,
        swap_used_gb=0.5,
        backend="cuda",
        gpu_name="RTX 3050 Laptop",
        vram_total_gb=4.0,
        vram_free_gb=2.5,
    )
    monkeypatch.setattr("localagent.media.gpu_swap.probe_hardware", lambda: low_vram_hw)

    events: list[str] = []

    async def _on_status(p):
        events.append(p["phase"])

    async def _job(hw, mem_opts):
        assert mem_opts["vae_tiling"] is True
        assert mem_opts["attention_slicing"] is True
        return {"ok": True}

    res, report = await orch.run_with_gpu(
        required_vram_gb=6.5,
        active_llm_alias="coder:fast",
        job_coro=_job,
        on_status=_on_status,
        reload_in_background=False,
    )
    assert res == {"ok": True}
    assert report["evicted_llm"] is True
    assert fake_swap.unloaded == 1
    assert fake_swap.preloaded == ["coder:fast"]
    assert "evicting_llm" in events and "llm_ready" in events


def test_media_sidecar_and_gallery(tmp_path):
    p = make_output_path(tmp_path, prefix="gen", ext="png")
    p.write_bytes(b"\x89PNG\r\n\x1a\n")
    write_sidecar(p, {"model": "flux2-klein-4b", "seed": 42, "prompt": "cat on mars", "elapsed_s": 4.2})
    items = list_gallery(tmp_path)
    assert len(items) == 1
    assert items[0]["seed"] == 42
    assert items[0]["prompt"] == "cat on mars"


def test_copy_to_output_dest_and_ext_fallback(tmp_path):
    from PIL import Image

    from localagent.media.storage import copy_to_output_dest, validate_input_image

    src = tmp_path / "photo.png"
    Image.new("RGB", (64, 64), (10, 20, 30)).save(src)

    # Missing extension fallback
    found = validate_input_image(tmp_path / "photo")
    assert found == src.resolve()

    # Copy to explicit JPG file path inside a new subfolder
    out_jpg = tmp_path / "new_folder" / "edited_1.jpg"
    dest = copy_to_output_dest(src, out_jpg)
    assert dest.exists() and dest.suffix == ".jpg" and dest.stat().st_size > 0

    # Copy to directory path
    out_dir = tmp_path / "downloads_dir"
    dest2 = copy_to_output_dest(src, out_dir)
    assert dest2.exists() and dest2.parent == out_dir.resolve()
