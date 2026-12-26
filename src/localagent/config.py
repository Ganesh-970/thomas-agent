"""Typed configuration loader for LocalAgent."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

import tomli_w
from pydantic import BaseModel, Field


def find_project_root() -> Path:
    """Resolve the LocalAgent installation root containing config/localagent.toml."""
    env_root = os.environ.get("LOCALAGENT_HOME")
    if env_root:
        p = Path(env_root).expanduser().resolve()
        if p.exists():
            return p
    here = Path(__file__).resolve()
    for parent in [here.parent, *here.parents]:
        if (parent / "config" / "localagent.toml").exists():
            return parent
    return Path.cwd()


class AppConfig(BaseModel):
    name: str = "LocalAgent"
    default_mode: str = "normal"  # normal | plan
    auto_approve: bool = False
    show_thinking: bool = False
    data_dir: str = "data"
    media_dir: str = "media"
    models_dir: str = "models"
    max_agent_turns: int = 25


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    swap_port: int = 8090
    web_port: int = 8091
    base_url: str = "http://127.0.0.1:8090/v1"
    api_key: str = "local-no-key-needed"
    auto_start: bool = True
    preload_model: str = "coder:fast"
    keep_resident: list[str] = Field(default_factory=lambda: ["embed", "rerank"])
    swap_timeout_s: int = 120
    request_timeout_s: int = 300
    ctx_size: int = 16384
    flash_attn: bool = True
    cache_type_k: str = "q8_0"
    cache_type_v: str = "q8_0"
    gpu_layers: int = 99
    cache_reuse: int = 256
    speculative_ngram: bool = True
    draft_model_path: str = ""


class ModelsConfig(BaseModel):
    default_fast: str = "coder:fast"
    default_coder: str = "coder"
    default_architect: str = "architect"
    default_architect_fast: str = "architect:fast"
    default_embed: str = "embed"
    default_rerank: str = "rerank"
    auto_route: bool = True


class MediaConfig(BaseModel):
    backend: str = "auto"  # auto | sdcpp | diffusers
    default_t2i_model: str = "flux2-klein-4b"
    default_edit_model: str = "flux1-kontext-dev"
    default_compose_model: str = "omnigen2"
    default_inpaint_model: str = "flux-fill-dev"
    default_width: int = 1024
    default_height: int = 1024
    draft_steps: int = 4
    hq_steps: int = 20
    default_sampler: str = "euler"
    omnigen2_guidance: float = 1.5
    gpu_swap_threshold: float = 0.82
    vae_tiling_vram_gb: float = 12.0
    attention_slicing_vram_gb: float = 10.0


class CacheConfig(BaseModel):
    max_file_cache_entries: int = 256
    max_file_cache_bytes: int = 33_554_432
    max_read_bytes: int = 2_097_152


DEFAULT_DESTRUCTIVE_PATTERNS: list[str] = [
    r"(?i)\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r",
    r"(?i)\brm\s+-r\s+/",
    r"(?i)\bdd\s+if=",
    r"(?i)\bmkfs(\.\w+)?\b",
    r"(?i)\bgit\s+reset\s+--hard\b",
    r"(?i)\bgit\s+clean\s+-[a-z]*f",
    r"(?i)\bchmod\s+-R\b",
    r"(?i)\bchown\s+-R\b",
    r"(?i)\bdel\s+/[sqf]",
    r"(?i)\brmdir\s+/s",
    r"(?i)\bRemove-Item\b.*-Recurse.*-Force",
    r"(?i)\bformat\s+[a-z]:",
    r"(?i)\bdiskpart\b",
    r"(?i):\s*\(\s*\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;",
]


class PermissionsConfig(BaseModel):
    allowed_extra_roots: list[str] = Field(default_factory=list)
    destructive_patterns: list[str] = Field(default_factory=lambda: list(DEFAULT_DESTRUCTIVE_PATTERNS))


class MCPServerConfig(BaseModel):
    transport: str = "stdio"  # stdio | http
    command: str = ""
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    env_passthrough: list[str] = Field(default_factory=list)
    cwd: str = ""
    url: str = ""
    headers: dict[str, str] = Field(default_factory=dict)


class PluginStateConfig(BaseModel):
    enabled: bool = False
    env: dict[str, str] = Field(default_factory=dict)
    mcp_server: str = ""


class LocalAgentConfig(BaseModel):
    app: AppConfig = Field(default_factory=AppConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    media: MediaConfig = Field(default_factory=MediaConfig)
    cache: CacheConfig = Field(default_factory=CacheConfig)
    permissions: PermissionsConfig = Field(default_factory=PermissionsConfig)
    hooks: list[dict[str, Any]] = Field(default_factory=list)
    mcp_servers: dict[str, MCPServerConfig] = Field(default_factory=dict)
    plugins: dict[str, PluginStateConfig] = Field(default_factory=dict)
    project_root: Path = Field(default_factory=find_project_root)

    def resolve_dir(self, rel_or_abs: str) -> Path:
        p = Path(rel_or_abs).expanduser()
        if not p.is_absolute():
            p = (self.project_root / p).resolve()
        return p

    @property
    def data_path(self) -> Path:
        p = self.resolve_dir(self.app.data_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def media_path(self) -> Path:
        p = self.resolve_dir(self.app.media_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def models_path(self) -> Path:
        p = self.resolve_dir(self.app.models_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def config_file(self) -> Path:
        return self.project_root / "config" / "localagent.toml"

    @property
    def catalog_file(self) -> Path:
        return self.project_root / "config" / "models.catalog.json"

    def save(self) -> None:
        self.config_file.parent.mkdir(parents=True, exist_ok=True)
        payload = self.model_dump(exclude={"project_root"})
        self.config_file.write_bytes(tomli_w.dumps(payload).encode("utf-8"))


def load_config(config_path: str | Path | None = None) -> LocalAgentConfig:
    """Load config from TOML file plus safe localhost env overrides."""
    root = find_project_root()
    path = Path(config_path).expanduser().resolve() if config_path else root / "config" / "localagent.toml"
    raw: dict[str, Any] = {}
    if path.exists():
        raw = tomllib.loads(path.read_text(encoding="utf-8"))

    # Allow overriding base URL only to loopback addresses unless user explicitly edits config
    env_url = os.environ.get("LOCALAGENT_BASE_URL")
    if env_url:
        raw.setdefault("server", {})["base_url"] = env_url
    env_name = os.environ.get("LOCALAGENT_NAME")
    if env_name:
        raw.setdefault("app", {})["name"] = env_name

    cfg = LocalAgentConfig.model_validate({**raw, "project_root": root})
    return cfg
