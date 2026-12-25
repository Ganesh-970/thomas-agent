"""Opt-in local browser automation via Playwright (OFF by default; enable with `/browser on`)."""

from __future__ import annotations

import time
from typing import Any

from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

_BROWSER_ENABLED = False
_STATE: dict[str, Any] = {"pw": None, "browser": None, "page": None}


def set_browser_enabled(enabled: bool) -> bool:
    global _BROWSER_ENABLED
    _BROWSER_ENABLED = bool(enabled)
    return _BROWSER_ENABLED


def is_browser_enabled() -> bool:
    return _BROWSER_ENABLED


async def _ensure_page() -> Any:
    if not _BROWSER_ENABLED:
        raise PermissionError(
            "Browser automation is OFF (offline mode). Enable explicitly with `/browser on`."
        )
    if _STATE["page"] is not None:
        return _STATE["page"]
    try:
        from playwright.async_api import async_playwright  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run: uv pip install -e '.[browser]' && playwright install chromium"
        ) from exc

    pw = await async_playwright().start()
    browser = await pw.chromium.launch(headless=True)
    page = await browser.new_page(viewport={"width": 1280, "height": 800})
    _STATE.update({"pw": pw, "browser": browser, "page": page})
    return page


async def close_browser() -> None:
    if _STATE["browser"] is not None:
        await _STATE["browser"].close()
    if _STATE["pw"] is not None:
        await _STATE["pw"].stop()
    _STATE.update({"pw": None, "browser": None, "page": None})


async def tool_browser_open(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    url = str(args["url"]).strip()
    page = await _ensure_page()
    await page.goto(url, wait_until="domcontentloaded", timeout=20000)
    return {"url": page.url, "title": await page.title()}


async def tool_browser_click(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    selector = str(args["selector"])
    page = await _ensure_page()
    await page.click(selector, timeout=10000)
    return {"clicked": selector, "url": page.url}


async def tool_browser_type(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    selector = str(args["selector"])
    text = str(args["text"])
    page = await _ensure_page()
    await page.fill(selector, text, timeout=10000)
    return {"typed": len(text), "selector": selector}


async def tool_browser_read(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    selector = args.get("selector") or "body"
    page = await _ensure_page()
    text = await page.inner_text(str(selector), timeout=10000)
    return {"url": page.url, "selector": selector, "text": text[:16000]}


async def tool_browser_screenshot(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    page = await _ensure_page()
    out = ctx.cfg.media_path / f"browser_{int(time.time())}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    await page.screenshot(path=str(out), full_page=bool(args.get("full_page", False)))
    return {"path": str(out), "url": page.url, "bytes": out.stat().st_size}


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="browser_open",
            description="Open a URL in local headless Chromium (requires `/browser on`).",
            parameters={"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
            handler=tool_browser_open,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="browser_click",
            description="Click an element by CSS selector in local browser.",
            parameters={"type": "object", "properties": {"selector": {"type": "string"}}, "required": ["selector"]},
            handler=tool_browser_click,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="browser_type",
            description="Fill text into an input selector in local browser.",
            parameters={
                "type": "object",
                "properties": {"selector": {"type": "string"}, "text": {"type": "string"}},
                "required": ["selector", "text"],
            },
            handler=tool_browser_type,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="browser_read",
            description="Read visible text from the current browser page or CSS selector.",
            parameters={"type": "object", "properties": {"selector": {"type": "string"}}},
            handler=tool_browser_read,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="browser_screenshot",
            description="Capture a screenshot of the current local browser page into media/.",
            parameters={"type": "object", "properties": {"full_page": {"type": "boolean", "default": False}}},
            handler=tool_browser_screenshot,
            read_only=False,
            parallel_safe=False,
        )
    )
