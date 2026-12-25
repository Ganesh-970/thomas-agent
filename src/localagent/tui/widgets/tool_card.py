"""Expandable live-streaming tool call card for the TUI."""

from __future__ import annotations

from textual.widgets import Static


class ToolCard(Static):
    def __init__(self, tool_name: str, summary: str, **kwargs) -> None:
        super().__init__(f"[cyan]▶ {tool_name}[/] {summary}", **kwargs)
        self.tool_name = tool_name
        self._buffer = ""

    def append_chunk(self, chunk: str) -> None:
        self._buffer = (self._buffer + chunk)[-1500:]
        self.update(f"[cyan]▶ {self.tool_name}[/]\n{self._buffer}")

    def mark_done(self, ok: bool, dispatch_ms: float, summary: str = "") -> None:
        badge = "[green]✓[/]" if ok else "[red]✗[/]"
        tail = f" {summary}" if summary else ""
        self.update(f"{badge} [bold]{self.tool_name}[/] ({dispatch_ms:.1f} ms){tail}")
