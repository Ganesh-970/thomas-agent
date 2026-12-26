"""Regression tests for image path repair, hallucinated edit model fallback, and instruct-pix2pix guidance defaults."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock

from localagent.config import LocalAgentConfig
from localagent.media.edit_pipeline import MediaOrchestrator
from localagent.media.storage import validate_input_image


def test_validate_input_image_repairs_extension_and_drive(tmp_path: Path) -> None:
    img = tmp_path / "photo_sample.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0dummy")

    # Missing extension resolves automatically
    resolved = validate_input_image(str(tmp_path / "photo_sample"))
    assert resolved == img.resolve()

    # Check drive-letter repair logic doesn't crash on missing leading 'C'
    try:
        validate_input_image(r":\NonExistentFolderXYZ\missing_pic")
        raise AssertionError("Should raise FileNotFoundError")
    except FileNotFoundError as exc:
        assert "missing_pic" in str(exc)


def test_edit_pipeline_falls_back_from_hallucinated_model_and_fixes_guidance(tmp_path: Path, monkeypatch) -> None:
    cfg = LocalAgentConfig(project_root=tmp_path)
    cfg.app.models_dir = str(tmp_path / "models")
    cfg.media.default_edit_model = "instruct-pix2pix"
    (tmp_path / "models" / "instruct-pix2pix").mkdir(parents=True, exist_ok=True)
    img = tmp_path / "shirt.jpg"
    img.write_bytes(b"\xff\xd8\xff\xe0dummy")

    orch = MediaOrchestrator(cfg)
    monkeypatch.setattr(orch.diffusers, "available", lambda: True)
    fake_edit = AsyncMock(return_value={"paths": [str(tmp_path / "out.png")], "model": "instruct-pix2pix"})
    (tmp_path / "out.png").write_bytes(b"png")
    monkeypatch.setattr(orch.diffusers, "edit_images", fake_edit)

    async def fake_run_with_gpu(*, required_vram_gb, active_llm_alias, job_coro, on_status=None):
        from localagent.hardware import HardwareInfo

        hw = HardwareInfo("Windows", "AMD64", 8, 16.0, 8.0, 0.0, 0.0, "cuda", "RTX 3050", 4.0, 3.5)
        res = await job_coro(hw, {"vae_tiling": True, "attention_slicing": True})
        return res, {"evicted_llm": False}

    monkeypatch.setattr(orch.gpu_swap, "run_with_gpu", fake_run_with_gpu)

    # Small 3B LLM passes nonexistent "stable-diffusion-2.1", low guidance 1.5, and huge steps 50
    res = asyncio.run(
        orch.edit(
            prompt="Make the shirt color red",
            images=[str(tmp_path / "shirt")],  # omitted extension!
            model="stable-diffusion-2.1",
            guidance_scale=1.5,
            steps=50,
        )
    )
    assert res["model"] == "instruct-pix2pix"
    assert "stable-diffusion-2.1" in res["note"]
    call_kwargs = fake_edit.call_args.kwargs
    assert call_kwargs["model_id"] == "instruct-pix2pix"
    assert call_kwargs["guidance_scale"] == 7.5
    assert call_kwargs["steps"] == 30
