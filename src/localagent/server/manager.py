"""Supervise the local llama-swap process on 127.0.0.1:8090."""

from __future__ import annotations

import asyncio
import os
import subprocess
from pathlib import Path

from localagent.config import LocalAgentConfig
from localagent.hardware import probe_hardware
from localagent.server.backend import find_binary, list_local_ggufs
from localagent.server.config_gen import generate_llama_swap_config
from localagent.server.swap_client import SwapClient


class ModelServerManager:
    """Starts/stops llama-swap only when needed and preloads the default fast model."""

    def __init__(self, cfg: LocalAgentConfig) -> None:
        self.cfg = cfg
        self.swap = SwapClient(cfg)
        self._proc: asyncio.subprocess.Process | None = None
        self._config_path: Path | None = None
        self.status_message: str = "stopped"

    @property
    def is_managed(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def start(self, preload: bool = True) -> bool:
        """Connect to an already-running server or launch llama-swap locally."""
        if await self.swap.health():
            self.status_message = f"connected ({self.cfg.server.base_url})"
            if preload and self.cfg.server.preload_model:
                asyncio.create_task(self.swap.preload(self.cfg.server.preload_model))
            return True

        swap_bin = find_binary("llama-swap", self.cfg)
        if not swap_bin:
            self.status_message = (
                "llama-swap binary not found (install: `winget install mostlygeek.llama-swap` "
                "or place binary in localagent/bin/)"
            )
            return False

        ggufs = list_local_ggufs(self.cfg)
        if not ggufs:
            self.status_message = f"no GGUF models found in {self.cfg.models_path}"
            return False

        hw = probe_hardware()
        self._config_path = generate_llama_swap_config(self.cfg, hw=hw)
        listen_addr = f"{self.cfg.server.host}:{self.cfg.server.swap_port}"
        log_path = self.cfg.data_path / "llama-swap.log"
        log_file = log_path.open("ab")

        creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self._proc = await asyncio.create_subprocess_exec(
            swap_bin,
            "-config",
            str(self._config_path),
            "-listen",
            listen_addr,
            stdout=log_file,
            stderr=log_file,
            creationflags=creationflags,
        )

        # Poll /health up to 15s
        for _ in range(75):
            if self._proc.returncode is not None:
                self.status_message = f"llama-swap exited ({self._proc.returncode}); check {log_path}"
                return False
            if await self.swap.health():
                self.status_message = f"running ({self.cfg.server.base_url})"
                if preload and self.cfg.server.preload_model:
                    asyncio.create_task(self.swap.preload(self.cfg.server.preload_model))
                return True
            await asyncio.sleep(0.2)

        self.status_message = f"timed out waiting for llama-swap on {listen_addr}"
        return False

    async def stop(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=5.0)
            except TimeoutError:
                self._proc.kill()
        await self.swap.aclose()
        self.status_message = "stopped"
