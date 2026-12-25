"""Async client for llama-swap control plane (hot-swap, preload, unload/evict)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from localagent.config import LocalAgentConfig


class SwapClient:
    """Talks strictly to http://127.0.0.1:<swap_port> for model lifecycle management."""

    def __init__(self, cfg: LocalAgentConfig) -> None:
        self.cfg = cfg
        # Strip trailing /v1 to reach llama-swap root control routes
        base = cfg.server.base_url.rstrip("/")
        base = base.removesuffix("/v1")
        self.root_url = base
        self.api_url = f"{base}/v1"
        self._client = httpx.AsyncClient(
            base_url=self.root_url,
            timeout=httpx.Timeout(connect=2.0, read=cfg.server.swap_timeout_s, write=10.0, pool=5.0),
            limits=httpx.Limits(max_keepalive_connections=8, max_connections=16),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def health(self) -> bool:
        try:
            resp = await self._client.get("/health", timeout=1.5)
            return resp.status_code == 200
        except Exception:
            try:
                resp = await self._client.get("/v1/models", timeout=1.5)
                return resp.status_code == 200
            except Exception:
                return False

    async def list_models(self) -> list[dict[str, Any]]:
        try:
            resp = await self._client.get("/v1/models", timeout=3.0)
            resp.raise_for_status()
            data = resp.json()
            return list(data.get("data", []))
        except Exception:
            return []

    async def list_running(self) -> list[dict[str, Any]]:
        try:
            resp = await self._client.get("/running", timeout=3.0)
            if resp.status_code != 200:
                return []
            data = resp.json()
            return list(data.get("running", data if isinstance(data, list) else []))
        except Exception:
            return []

    async def unload_all(self) -> tuple[bool, float]:
        """Evict loaded models from GPU (used by Safe GPU Swap)."""
        t0 = time.perf_counter()
        try:
            resp = await self._client.get("/unload", timeout=15.0)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return resp.status_code in (200, 204), elapsed_ms
        except Exception:
            return False, (time.perf_counter() - t0) * 1000.0

    async def unload_model(self, alias: str) -> tuple[bool, float]:
        """Evict a specific model alias if supported by llama-swap."""
        t0 = time.perf_counter()
        try:
            resp = await self._client.post(f"/api/models/unload/{alias}", timeout=15.0)
            if resp.status_code == 404:
                return await self.unload_all()
            return resp.status_code in (200, 204), (time.perf_counter() - t0) * 1000.0
        except Exception:
            return False, (time.perf_counter() - t0) * 1000.0

    async def preload(self, alias: str) -> tuple[bool, float, str | None]:
        """Trigger llama-swap to load an alias into VRAM without waiting for a user turn."""
        t0 = time.perf_counter()
        try:
            resp = await self._client.get(f"/upstream/{alias}/health", timeout=self.cfg.server.swap_timeout_s)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if resp.status_code == 200:
                return True, elapsed_ms, None
        except Exception:
            pass

        # Fallback: tiny 1-token chat completion to force lazy load
        try:
            resp = await self._client.post(
                "/v1/chat/completions",
                json={
                    "model": alias,
                    "messages": [{"role": "user", "content": "ok"}],
                    "max_tokens": 1,
                    "stream": False,
                },
                timeout=self.cfg.server.swap_timeout_s,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            if resp.status_code == 200:
                return True, elapsed_ms, None
            return False, elapsed_ms, f"HTTP {resp.status_code}: {resp.text[:240]}"
        except Exception as exc:
            return False, (time.perf_counter() - t0) * 1000.0, str(exc)

    async def hot_swap(self, target_alias: str) -> dict[str, Any]:
        """Hot-swap active LLM alias and measure elapsed time."""
        ok, elapsed_ms, err = await self.preload(target_alias)
        return {
            "alias": target_alias,
            "ok": ok,
            "elapsed_ms": round(elapsed_ms, 1),
            "error": err,
        }
