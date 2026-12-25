"""Async OpenAI-compatible SSE client pinned to localhost (127.0.0.1:8090/v1)."""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

import httpx

from localagent.config import LocalAgentConfig

_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def _assert_local_endpoint(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host not in _LOOPBACK_HOSTS:
        raise ValueError(
            f"Refusing non-local inference endpoint '{url}'. "
            "LocalAgent is strictly local-only (127.0.0.1 / localhost / ::1)."
        )


@dataclass
class StreamChunk:
    content: str = ""
    thinking: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    finish_reason: str | None = None
    usage: dict[str, Any] | None = None


@dataclass
class CompletedTurn:
    content: str
    thinking: str
    tool_calls: list[dict[str, Any]]
    finish_reason: str | None
    ttft_ms: float
    total_ms: float
    completion_tokens: int
    tokens_per_sec: float
    raw_content: str = ""


class LocalLLMClient:
    """Zero-buffering streaming client with keep-alive pool and prompt caching."""

    def __init__(self, cfg: LocalAgentConfig) -> None:
        _assert_local_endpoint(cfg.server.base_url)
        self.cfg = cfg
        self.base_url = cfg.server.base_url.rstrip("/")
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {cfg.server.api_key}",
                "Content-Type": "application/json",
            },
            timeout=httpx.Timeout(
                connect=2.0,
                read=cfg.server.request_timeout_s,
                write=15.0,
                pool=5.0,
            ),
            limits=httpx.Limits(max_keepalive_connections=10, max_connections=20),
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def stream_chat(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float = 0.2,
        top_p: float = 0.9,
        repeat_penalty: float = 1.02,
        max_tokens: int = 4096,
    ) -> AsyncIterator[StreamChunk]:
        """Yield SSE deltas immediately as llama-server emits them."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "cache_prompt": True,
            "temperature": temperature,
            "top_p": top_p,
            "repeat_penalty": repeat_penalty,
            "max_tokens": max_tokens,
            "stream_options": {"include_usage": True},
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        async with self._client.stream("POST", "/chat/completions", json=payload) as resp:
            if resp.status_code != 200:
                body = (await resp.aread()).decode("utf-8", errors="replace")
                raise RuntimeError(f"Model server HTTP {resp.status_code}: {body[:600]}")

            async for line in resp.aiter_lines():
                if not line:
                    continue
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if raw == "[DONE]":
                    break
                try:
                    evt = json.loads(raw)
                except json.JSONDecodeError:
                    continue

                usage = evt.get("usage")
                choices = evt.get("choices") or []
                if not choices:
                    if usage:
                        yield StreamChunk(usage=usage)
                    continue

                c0 = choices[0]
                delta = c0.get("delta") or {}
                content = delta.get("content") or ""
                thinking = delta.get("reasoning_content") or ""
                tcs = delta.get("tool_calls") or []
                finish = c0.get("finish_reason")
                yield StreamChunk(
                    content=content,
                    thinking=thinking,
                    tool_calls=tcs,
                    finish_reason=finish,
                    usage=usage,
                )

    async def complete_streaming(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        on_token: Any = None,
        on_thinking: Any = None,
        temperature: float = 0.2,
        top_p: float = 0.9,
        repeat_penalty: float = 1.02,
        max_tokens: int = 4096,
    ) -> CompletedTurn:
        """Stream chat while assembling deltas, tool calls, TTFT, and tok/s metrics."""
        t0 = time.perf_counter()
        ttft_ms: float | None = None
        content_parts: list[str] = []
        thinking_parts: list[str] = []
        tc_acc: dict[int, dict[str, Any]] = {}
        finish_reason: str | None = None
        usage: dict[str, Any] = {}

        async for chunk in self.stream_chat(
            model=model,
            messages=messages,
            tools=tools,
            temperature=temperature,
            top_p=top_p,
            repeat_penalty=repeat_penalty,
            max_tokens=max_tokens,
        ):
            if chunk.thinking:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t0) * 1000.0
                thinking_parts.append(chunk.thinking)
                if on_thinking is not None:
                    await on_thinking(chunk.thinking)

            if chunk.content:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t0) * 1000.0
                content_parts.append(chunk.content)
                if on_token is not None:
                    await on_token(chunk.content)

            for tc in chunk.tool_calls:
                idx = int(tc.get("index", 0))
                slot = tc_acc.setdefault(
                    idx,
                    {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                )
                if tc.get("id"):
                    slot["id"] = tc["id"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    slot["function"]["name"] += fn["name"]
                if fn.get("arguments"):
                    slot["function"]["arguments"] += fn["arguments"]

            if chunk.finish_reason:
                finish_reason = chunk.finish_reason
            if chunk.usage:
                usage = chunk.usage

        total_ms = (time.perf_counter() - t0) * 1000.0
        full_content = "".join(content_parts)
        full_thinking = "".join(thinking_parts)
        comp_tokens = int(usage.get("completion_tokens") or max(1, (len(full_content) + len(full_thinking)) // 4))
        gen_s = max(0.001, (total_ms - (ttft_ms or 0.0)) / 1000.0)
        tok_s = comp_tokens / gen_s

        assembled_calls = [tc_acc[i] for i in sorted(tc_acc)]
        return CompletedTurn(
            content=full_content,
            thinking=full_thinking,
            tool_calls=assembled_calls,
            finish_reason=finish_reason,
            ttft_ms=round(ttft_ms if ttft_ms is not None else total_ms, 1),
            total_ms=round(total_ms, 1),
            completion_tokens=comp_tokens,
            tokens_per_sec=round(tok_s, 1),
            raw_content=full_content,
        )

    async def embeddings(self, model: str, texts: list[str]) -> list[list[float]]:
        """Generate local embeddings via the resident `embed` alias."""
        resp = await self._client.post(
            "/embeddings",
            json={"model": model, "input": texts},
            timeout=60.0,
        )
        resp.raise_for_status()
        data = resp.json().get("data", [])
        return [item["embedding"] for item in sorted(data, key=lambda x: x.get("index", 0))]

    async def rerank(self, model: str, query: str, documents: list[str], top_n: int = 8) -> list[dict[str, Any]]:
        """Rerank local RAG chunks via llama-server's /v1/rerank endpoint (fallback-safe)."""
        try:
            resp = await self._client.post(
                "/rerank",
                json={"model": model, "query": query, "documents": documents, "top_n": top_n},
                timeout=30.0,
            )
            if resp.status_code == 200:
                return list(resp.json().get("results", []))
        except Exception:
            pass
        return [{"index": i, "relevance_score": 1.0 - (i * 0.01)} for i in range(min(top_n, len(documents)))]
