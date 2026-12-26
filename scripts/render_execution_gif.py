"""Render an animated execution-replay GIF directly from docs/demo_run_trace.json (real measured output)."""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO = Path(r"C:\Users\chram\.gemini\antigravity\scratch\localagent")
TRACE_FILE = REPO / "docs" / "demo_run_trace.json"
OUT_GIF = REPO / "assets" / "demo_execution.gif"

W, H = 980, 560
BG = (11, 13, 18)
CARD = (20, 24, 34)
BORDER = (40, 48, 66)
TEXT = (232, 237, 245)
MUTED = (138, 150, 174)
GREEN = (74, 222, 128)
CYAN = (96, 165, 250)
CORAL = (255, 107, 90)
YELLOW = (246, 185, 59)


def _mono(size: int):
    for p in (r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\cour.ttf"):
        if Path(p).is_file():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _sans(size: int, bold: bool = False):
    for p in (r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",):
        if Path(p).is_file():
            return ImageFont.truetype(p, size)
    return _mono(size)


F_TITLE = _sans(18, True)
F_BOLD = _sans(14, True)
F_MONO = _mono(12)
F_SMALL = _mono(11)


def _wrap(text: str, width: int = 92) -> list[str]:
    out = []
    cur = text
    while len(cur) > width:
        out.append(cur[:width])
        cur = cur[width:]
    if cur:
        out.append(cur)
    return out


def make_frame(trace: dict, step_idx: int) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    # Terminal window header
    d.rectangle([0, 0, W, 42], fill=CARD, outline=BORDER)
    for i, col in enumerate(((240, 90, 90), (246, 185, 59), (74, 222, 128))):
        d.ellipse([16 + i * 20, 15, 28 + i * 20, 27], fill=col)
    d.text((88, 12), "thomas-agent — REAL Execution Trace (python scripts/run_autonomous_demo.py)", font=F_BOLD, fill=TEXT)

    d.text((28, 56), f"Live Verified Run · Total: {trace['total_ms']} ms · Status: {'PASS' if trace['ok'] else 'FAIL'}", font=F_TITLE, fill=GREEN if trace["ok"] else CORAL)

    # Stages
    events = trace["events"]
    shown = events[: max(1, min(len(events), step_idx + 1))]
    y = 92
    for ev in shown:
        d.rounded_rectangle([24, y, W - 24, y + 66], radius=8, fill=CARD, outline=GREEN if ev["ok"] else CORAL)
        d.text((40, y + 10), f"[{'PASS' if ev['ok'] else 'FAIL'}] {ev['stage']}  ({ev['elapsed_ms']} ms) — {ev['title']}", font=F_BOLD, fill=GREEN if ev["ok"] else CORAL)
        line = _wrap(ev["detail"], 112)[0]
        d.text((40, y + 36), line, font=F_MONO, fill=MUTED)
        y += 74

    # Multi-agent messages once stage 4 arrives
    if step_idx >= 3:
        d.rounded_rectangle([24, y + 4, W - 24, H - 40], radius=8, fill=(16, 20, 30), outline=BORDER)
        d.text((40, y + 14), "Multi-Agent DAG Real Task Outputs & Messages:", font=F_BOLD, fill=CYAN)
        my = y + 38
        for t in trace["multiagent_tasks"][:6]:
            d.text((44, my), f"✓ [{t['role']:<9}] {t['result'][:88]}", font=F_SMALL, fill=TEXT)
            my += 18

    d.text((28, H - 26), "Source: docs/demo_run_trace.json (zero mocks — recorded from actual execution)", font=F_SMALL, fill=YELLOW)
    return img


def main() -> None:
    trace = json.loads(TRACE_FILE.read_text(encoding="utf-8"))
    frames = []
    # Hold each progressive step so viewer can read real outputs clearly
    for idx in range(5):
        for _ in range(3):
            frames.append(make_frame(trace, idx))
    frames[0].save(OUT_GIF, save_all=True, append_images=frames[1:], duration=900, loop=0, optimize=True)
    print(f"Saved {OUT_GIF} ({OUT_GIF.stat().st_size / 1024:.1f} KB, {len(frames)} frames)")


if __name__ == "__main__":
    main()
