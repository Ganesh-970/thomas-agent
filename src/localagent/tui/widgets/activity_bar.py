"""Animated Claude Code-style loading / thinking / complex-task activity bar."""

from __future__ import annotations

import time

from textual.widgets import Static

_SPINNER = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
_THINK_VERBS = [
    "Thinking…",
    "Reasoning…",
    "Analyzing request…",
    "Checking context…",
]
_COMPLEX_VERBS = [
    "Analyzing complex task…",
    "Planning steps…",
    "Inspecting workspace…",
    "Working through details…",
    "Completing response…",
]


class ActivityBar(Static):
    """Shows live spinner, sliding red progress bar, phase verb, elapsed time, and Esc hint."""

    DEFAULT_CSS = """
    ActivityBar {
        height: 2;
        background: #1a1518;
        border-top: solid #3a2326;
        padding: 0 2;
        color: #f8fafc;
        display: block;
    }
    ActivityBar.idle {
        height: 1;
        background: #0f1117;
        border-top: solid #1f2533;
        color: #64748b;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__("", **kwargs)
        self.active = False
        self.is_complex = False
        self.phase = "idle"
        self.model = "coder:fast"
        self.detail = ""
        self.tool_count = 0
        self.start_ts = 0.0
        self._tick = 0
        self.add_class("idle")
        self.render_bar()

    def start(self, *, phase: str = "thinking", model: str = "coder:fast", is_complex: bool = False, detail: str = "") -> None:
        self.active = True
        self.phase = phase
        self.model = model
        self.is_complex = is_complex
        self.detail = detail
        self.tool_count = 0
        self.start_ts = time.perf_counter()
        self.remove_class("idle")
        self.render_bar()

    def update_phase(self, phase: str, detail: str = "", *, tool_inc: bool = False, is_complex: bool | None = None) -> None:
        self.phase = phase
        if detail:
            self.detail = detail
        if tool_inc:
            self.tool_count += 1
        if is_complex is not None:
            self.is_complex = is_complex
        self.render_bar()

    def stop(self) -> None:
        self.active = False
        self.phase = "idle"
        self.detail = ""
        self.add_class("idle")
        self.render_bar()

    def advance(self) -> None:
        if not self.active:
            return
        self._tick += 1
        self.render_bar()

    def _progress_bar(self, width: int = 18) -> str:
        seg = 5 if self.is_complex else 4
        pos = self._tick % (width + seg)
        chars = []
        for i in range(width):
            if pos - seg <= i < pos:
                chars.append("[bold #ff5555]▰[/]")
            else:
                chars.append("[#3b2b2e]▱[/]")
        return "".join(chars)

    def render_bar(self) -> None:
        if not self.active:
            self.update("Ready · Enter to send · /help · /media · /models · /bench · Ctrl+C quit")
            return

        elapsed = time.perf_counter() - self.start_ts
        spin = _SPINNER[self._tick % len(_SPINNER)]
        if self.phase == "tool":
            verb = self.detail or "Running tool…"
        elif self.phase == "gpu_swap":
            verb = self.detail or "Swapping GPU memory…"
        elif self.phase == "streaming":
            verb = self.detail or "Completing response…"
        elif self.is_complex:
            verb = _COMPLEX_VERBS[(self._tick // 7) % len(_COMPLEX_VERBS)]
        else:
            verb = _THINK_VERBS[(self._tick // 6) % len(_THINK_VERBS)]

        tools_txt = f" · {self.tool_count} tool{'s' if self.tool_count != 1 else ''}" if self.tool_count else ""
        kind_badge = "[bold #ff8a7a]COMPLEX[/] " if self.is_complex else ""
        bar = self._progress_bar()
        self.update(
            f"[bold #ff5555]{spin}[/] {kind_badge}[bold #f8fafc]{verb}[/]  "
            f"[#94a3b8]({elapsed:.1f}s · {self.model}{tools_txt})[/]  "
            f"[#64748b]Esc to cancel[/]\n"
            f"{bar}  [#cbd5e1]{self.detail}[/]"
        )
