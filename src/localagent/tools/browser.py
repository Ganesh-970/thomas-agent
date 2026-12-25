"""Hardened opt-in local browser automation via Playwright (OFF by default; `/browser on|show|off`).

Fixes:
- URL scheme normalization (adds https:// when omitted) & blocks unsafe schemes.
- Crash/closed-page auto-recovery (`page.is_closed()`).
- Added `browser_press`, `browser_scroll`, `browser_wait`, `browser_eval`, `browser_close`.
- Headless vs visible (`/browser show`) toggle for interactive debugging.
- Clean teardown hook called on app shutdown (no orphaned Chromium processes).
"""

from __future__ import annotations

import time
from typing import Any

from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

_BROWSER_ENABLED = False
_BROWSER_HEADLESS = True
_STATE: dict[str, Any] = {"pw": None, "browser": None, "context": None, "page": None}


def set_browser_enabled(enabled: bool, *, headless: bool = True) -> bool:
    global _BROWSER_ENABLED, _BROWSER_HEADLESS
    _BROWSER_ENABLED = bool(enabled)
    _BROWSER_HEADLESS = bool(headless)
    return _BROWSER_ENABLED


def is_browser_enabled() -> bool:
    return _BROWSER_ENABLED


def normalize_browser_url(raw_url: str) -> str:
    url = raw_url.strip()
    if not url:
        raise ValueError("URL must not be empty.")
    if url.startswith(("http://", "https://", "about:")):
        return url
    if "://" in url:
        raise ValueError(f"Unsupported URL scheme in '{url}'. Only http:// and https:// are allowed.")
    return f"https://{url}"


async def _ensure_page() -> Any:
    if not _BROWSER_ENABLED:
        raise PermissionError(
            "Browser automation is OFF (offline mode). Enable explicitly with `/browser on` (headless) or `/browser show` (visible)."
        )
    page = _STATE.get("page")
    if page is not None:
        try:
            if not page.is_closed():
                return page
        except Exception:
            pass
        await close_browser()

    try:
        from playwright.async_api import async_playwright  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed. Run: uv pip install -e '.[browser]' && playwright install chromium"
        ) from exc

    pw = await async_playwright().start()
    browser = await pw.chromium.launch(headless=_BROWSER_HEADLESS)
    context = await browser.new_context(viewport={"width": 1280, "height": 800})
    page = await context.new_page()
    _STATE.update({"pw": pw, "browser": browser, "context": context, "page": page})
    return page


async def close_browser() -> None:
    for key in ("page", "context", "browser"):
        obj = _STATE.get(key)
        if obj is not None:
            try:
                await obj.close()
            except Exception:
                pass
    pw = _STATE.get("pw")
    if pw is not None:
        try:
            await pw.stop()
        except Exception:
            pass
    _STATE.update({"pw": None, "browser": None, "context": None, "page": None})


async def tool_browser_open(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    url = normalize_browser_url(str(args["url"]))
    page = await _ensure_page()
    resp = await page.goto(url, wait_until="domcontentloaded", timeout=25000)
    return {"url": page.url, "status": resp.status if resp else None, "title": await page.title()}


async def tool_browser_click(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    selector = str(args["selector"])
    page = await _ensure_page()
    await page.wait_for_selector(selector, timeout=10000)
    await page.click(selector, timeout=10000)
    return {"clicked": selector, "url": page.url}


async def tool_browser_type(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    selector = str(args["selector"])
    text = str(args["text"])
    page = await _ensure_page()
    await page.wait_for_selector(selector, timeout=10000)
    await page.fill(selector, text, timeout=10000)
    if args.get("press_enter"):
        await page.press(selector, "Enter")
    return {"typed": len(text), "selector": selector, "pressed_enter": bool(args.get("press_enter"))}


async def tool_browser_press(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    key = str(args["key"])
    page = await _ensure_page()
    await page.keyboard.press(key)
    return {"pressed": key, "url": page.url}


async def tool_browser_scroll(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    amount = int(args.get("amount", 600))
    direction = str(args.get("direction", "down")).lower()
    delta = amount if direction == "down" else -amount
    page = await _ensure_page()
    await page.mouse.wheel(0, delta)
    return {"scrolled": direction, "amount": amount}


async def tool_browser_wait(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    selector = str(args["selector"])
    timeout_ms = max(500, min(30000, int(args.get("timeout_ms", 10000))))
    page = await _ensure_page()
    await page.wait_for_selector(selector, timeout=timeout_ms)
    return {"visible": selector}


async def tool_browser_read(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    selector = args.get("selector") or "body"
    page = await _ensure_page()
    text = await page.inner_text(str(selector), timeout=10000)
    return {"url": page.url, "title": await page.title(), "selector": selector, "text": text[:16000]}


async def tool_browser_eval(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    script = str(args["script"])
    page = await _ensure_page()
    res = await page.evaluate(script)
    return {"url": page.url, "result": res}


async def tool_browser_screenshot(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    page = await _ensure_page()
    out = ctx.cfg.media_path / f"browser_{int(time.time() * 1000)}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    await page.screenshot(path=str(out), full_page=bool(args.get("full_page", False)))
    return {"path": str(out), "url": page.url, "bytes": out.stat().st_size}


async def tool_browser_close(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    await close_browser()
    return {"closed": True}


def register_all(reg: ToolRegistry) -> None:
    reg.register(ToolSpec(name="browser_open", description="Open a URL in local Chromium (requires `/browser on`).", parameters={"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]}, handler=tool_browser_open, read_only=False, parallel_safe=False))
    reg.register(ToolSpec(name="browser_click", description="Wait for and click a CSS selector in local browser.", parameters={"type": "object", "properties": {"selector": {"type": "string"}}, "required": ["selector"]}, handler=tool_browser_click, read_only=False, parallel_safe=False))
    reg.register(ToolSpec(name="browser_type", description="Fill text into an input selector (optional press_enter).", parameters={"type": "object", "properties": {"selector": {"type": "string"}, "text": {"type": "string"}, "press_enter": {"type": "boolean", "default": False}}, "required": ["selector", "text"]}, handler=tool_browser_type, read_only=False, parallel_safe=False))
    reg.register(ToolSpec(name="browser_press", description="Press a keyboard key (e.g. Enter, Tab, Escape).", parameters={"type": "object", "properties": {"key": {"type": "string"}}, "required": ["key"]}, handler=tool_browser_press, read_only=False, parallel_safe=False))
    reg.register(ToolSpec(name="browser_scroll", description="Scroll the active browser page up or down.", parameters={"type": "object", "properties": {"direction": {"type": "string", "enum": ["down", "up"], "default": "down"}, "amount": {"type": "integer", "default": 600}}}, handler=tool_browser_scroll, read_only=False, parallel_safe=False))
    reg.register(ToolSpec(name="browser_wait", description="Wait for a CSS selector to appear.", parameters={"type": "object", "properties": {"selector": {"type": "string"}, "timeout_ms": {"type": "integer", "default": 10000}}, "required": ["selector"]}, handler=tool_browser_wait, read_only=True, parallel_safe=False))
    reg.register(ToolSpec(name="browser_read", description="Read visible text from current page or selector.", parameters={"type": "object", "properties": {"selector": {"type": "string"}}}, handler=tool_browser_read, read_only=True, parallel_safe=True))
    reg.register(ToolSpec(name="browser_eval", description="Evaluate a JS expression in the active page.", parameters={"type": "object", "properties": {"script": {"type": "string"}}, "required": ["script"]}, handler=tool_browser_eval, read_only=False, parallel_safe=False))
    reg.register(ToolSpec(name="browser_screenshot", description="Capture screenshot of active page into media/.", parameters={"type": "object", "properties": {"full_page": {"type": "boolean", "default": False}}}, handler=tool_browser_screenshot, read_only=False, parallel_safe=False))
    reg.register(ToolSpec(name="browser_close", description="Close the active local Playwright browser session.", parameters={"type": "object", "properties": {}}, handler=tool_browser_close, read_only=False, parallel_safe=False))
