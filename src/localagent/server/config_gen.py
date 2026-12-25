"""Generate llama-swap.yaml dynamically from discovered local models and hardware."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from localagent.config import LocalAgentConfig
from localagent.hardware import HardwareInfo, probe_hardware
from localagent.server.backend import build_llama_server_cmd, find_binary, list_local_ggufs


def load_catalog(cfg: LocalAgentConfig) -> dict[str, Any]:
    if not cfg.catalog_file.exists():
        return {"notice": "", "llm_models": [], "media_models": []}
    return json.loads(cfg.catalog_file.read_text(encoding="utf-8"))


def _match_alias_files(cfg: LocalAgentConfig, ggufs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Map stable aliases (coder, architect, embed, rerank) to discovered local GGUF files."""
    catalog = load_catalog(cfg).get("llm_models", [])
    by_name = {g["name"].lower(): g for g in ggufs}
    matched: dict[str, dict[str, Any]] = {}

    # 1. Exact catalog match
    for entry in catalog:
        alias = entry["alias"]
        if alias in matched:
            continue
        fn = entry["filename"].lower()
        if fn in by_name:
            matched[alias] = {**entry, "path": Path(by_name[fn]["path"])}

    # 2. Subfolder / filename heuristic fallback (e.g. models/coder/*.gguf)
    for g in ggufs:
        low_name = g["name"].lower()
        low_parent = g["parent"].lower()
        if "embed" in low_name or low_parent == "embed":
            matched.setdefault("embed", {"alias": "embed", "path": Path(g["path"]), "vram_gb": g["size_gb"] + 0.5, "embedding": True})
        elif "rerank" in low_name or low_parent == "rerank":
            matched.setdefault("rerank", {"alias": "rerank", "path": Path(g["path"]), "vram_gb": g["size_gb"] + 0.5, "rerank": True})
        elif "architect" in low_parent or "deepseek" in low_name or "32b" in low_name:
            matched.setdefault("architect", {"alias": "architect", "path": Path(g["path"]), "vram_gb": g["size_gb"] + 1.0})
        elif "coder" in low_parent or "coder" in low_name or "qwen" in low_name:
            matched.setdefault("coder", {"alias": "coder", "path": Path(g["path"]), "vram_gb": g["size_gb"] + 1.0})

    # 3. Single-model convenience fallback: if only coder or architect exists, alias both
    if "coder" not in matched and ggufs:
        non_rag = [g for g in ggufs if "embed" not in g["name"].lower() and "rerank" not in g["name"].lower()]
        if non_rag:
            g = non_rag[0]
            matched["coder"] = {"alias": "coder", "path": Path(g["path"]), "vram_gb": g["size_gb"] + 1.0}
    if "coder" in matched and "architect" not in matched:
        matched["architect"] = dict(matched["coder"], alias="architect")

    return matched


def generate_llama_swap_config(
    cfg: LocalAgentConfig,
    *,
    hw: HardwareInfo | None = None,
    output_path: Path | None = None,
) -> Path:
    """Write a complete llama-swap YAML config with groups, hot-swap, and :fast aliases."""
    hw = hw or probe_hardware()
    ggufs = list_local_ggufs(cfg)
    matched = _match_alias_files(cfg, ggufs)
    llama_bin = find_binary("llama-server", cfg) or "llama-server"

    models_yaml: dict[str, Any] = {}
    llm_members: list[str] = []
    rag_members: list[str] = []

    for base_alias in ("coder", "architect"):
        if base_alias not in matched:
            continue
        info = matched[base_alias]
        est_vram = float(info.get("vram_gb", 6.0))
        model_path = Path(info["path"])

        # Thinking-enabled full alias
        models_yaml[base_alias] = {
            "cmd": build_llama_server_cmd(
                cfg,
                model_path,
                llama_server_bin=llama_bin,
                hw=hw,
                fast_variant=False,
                estimated_vram_gb=est_vram,
            ),
            "proxy": "http://127.0.0.1:${PORT}",
            "checkEndpoint": "/health",
            "ttl": 0,  # Keep active model preloaded until explicitly swapped/evicted
        }
        llm_members.append(base_alias)

        # :fast alias with thinking disabled
        fast_alias = f"{base_alias}:fast"
        models_yaml[fast_alias] = {
            "cmd": build_llama_server_cmd(
                cfg,
                model_path,
                llama_server_bin=llama_bin,
                hw=hw,
                fast_variant=True,
                estimated_vram_gb=est_vram,
            ),
            "proxy": "http://127.0.0.1:${PORT}",
            "checkEndpoint": "/health",
            "ttl": 0,
        }
        llm_members.append(fast_alias)

    for rag_alias, flag_key in (("embed", "embedding"), ("rerank", "rerank")):
        if rag_alias not in matched:
            continue
        info = matched[rag_alias]
        models_yaml[rag_alias] = {
            "cmd": build_llama_server_cmd(
                cfg,
                Path(info["path"]),
                llama_server_bin=llama_bin,
                hw=hw,
                embedding=(flag_key == "embedding"),
                rerank=(flag_key == "rerank"),
                estimated_vram_gb=float(info.get("vram_gb", 1.0)),
            ),
            "proxy": "http://127.0.0.1:${PORT}",
            "checkEndpoint": "/health",
            "ttl": 0,
        }
        rag_members.append(rag_alias)

    doc: dict[str, Any] = {
        "healthCheckTimeout": cfg.server.swap_timeout_s,
        "logLevel": "info",
        "startPort": 10001,
        "groups": {},
        "models": models_yaml,
    }
    if llm_members:
        doc["groups"]["llm"] = {
            "swap": True,
            "exclusive": False,
            "members": llm_members,
        }
    if rag_members:
        doc["groups"]["rag"] = {
            "swap": False,
            "exclusive": False,
            "persistent": True,
            "members": rag_members,
        }

    out = output_path or (cfg.data_path / "llama-swap.yaml")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return out
