"""Compact low-latency status bar showing model, VRAM, mode, cwd, and last speed metrics."""

from __future__ import annotations

from textual.widgets import Static


class StatusBar(Static):
    def __init__(self, **kwargs) -> None:
        super().__init__("", **kwargs)
        self.app_name = "LocalAgent"
        self.model = "coder:fast"
        self.mode = "NORMAL"
        self.auto_approve = False
        self.cwd = "."
        self.gpu_text = "GPU: probing..."
        self.speed_text = ""

    def refresh_text(self) -> None:
        mode_tag = "[bold green]NORMAL[/]" if self.mode == "NORMAL" else "[bold yellow]PLAN[/]"
        aa_tag = " [bold magenta]AUTO[/]" if self.auto_approve else ""
        spd = f" | {self.speed_text}" if self.speed_text else ""
        self.update(
            f"[bold cyan]{self.app_name}[/] | {mode_tag}{aa_tag} | "
            f"model=[bold]{self.model}[/] | {self.gpu_text} | cwd={self.cwd}{spd}"
        )
