"""Registry of installed local diffusion / editing models and draft/HQ presets."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.server.config_gen import load_catalog


class MediaModelRegistry:
    def __init__(self, cfg: LocalAgentConfig) -> None:
        self.cfg = cfg

    def catalog(self) -> list[dict[str, Any]]:
        return list(load_catalog(self.cfg).get("media_models", []))

    def get_spec(self, model_id: str) -> dict[str, Any] | None:
        for item in self.catalog():
            if item["id"] == model_id:
                return item
        return None

    def find_local_weights(self, model_id: str) -> Path | None:
        """Check local models/ directory for downloaded weights or GGUF files."""
        spec = self.get_spec(model_id)
        candidates = [
            self.cfg.models_path / model_id,
            self.cfg.models_path / "media" / model_id,
        ]
        if spec and spec.get("repo"):
            candidates.append(self.cfg.models_path / spec["repo"].replace("/", "__"))
        for c in candidates:
            if c.exists():
                return c
        # Scan for matching filename
        if self.cfg.models_path.exists():
            needle = model_id.replace("-", "").lower()
            for p in self.cfg.models_path.rglob("*"):
                if p.suffix.lower() in {".gguf", ".safetensors"} and needle in p.name.replace("-", "").replace("_", "").lower():
                    return p
        return None

    def list_installed(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for item in self.catalog():
            local_path = self.find_local_weights(item["id"])
            out.append(
                {
                    **item,
                    "installed": local_path is not None,
                    "local_path": str(local_path) if local_path else None,
                }
            )
        return out

    def resolve_preset(self, model_id: str, quality: str = "draft") -> dict[str, Any]:
        spec = self.get_spec(model_id) or {}
        if quality.lower() in {"hq", "high", "quality"}:
            steps = int(spec.get("hq_steps", self.cfg.media.hq_steps))
        else:
            steps = int(spec.get("draft_steps", self.cfg.media.draft_steps))
        return {
            "steps": steps,
            "sampler": spec.get("default_sampler", self.cfg.media.default_sampler),
            "guidance_scale": float(spec.get("default_guidance", self.cfg.media.omnigen2_guidance)),
            "vram_gb": float(spec.get("vram_gb", 8.0)),
        }
