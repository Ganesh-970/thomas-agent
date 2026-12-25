"""Interactive live slash-command autocomplete popup shown whenever the user types '/'."""

from __future__ import annotations

from textual.widgets import Static

from localagent.tui.commands import SlashCommand, filter_slash_commands


class SlashMenu(Static):
    """Keyboard-navigable dropdown listing available slash commands with descriptions."""

    DEFAULT_CSS = """
    SlashMenu {
        display: none;
        background: #141822;
        border: round #ff5555;
        padding: 0 2;
        margin: 0 1;
        height: auto;
        max-height: 12;
        overflow-y: auto;
    }
    SlashMenu.open {
        display: block;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__("", **kwargs)
        self.matches: list[SlashCommand] = []
        self.selected_idx: int = 0
        self.is_open: bool = False

    def refresh_for_input(self, value: str) -> None:
        # Show popup while typing command name (hide once user finishes command and types args after space)
        if not value.startswith("/") or (" " in value and value.strip().split(" ", 1)[0] in {c.name for c in self.matches}):
            if not value.startswith("/"):
                self.close()
                return
            # Keep closed once user moved on to arguments after a complete command
            if " " in value:
                self.close()
                return

        self.matches = filter_slash_commands(value)
        if not self.matches:
            self.close()
            return
        self.selected_idx = min(self.selected_idx, len(self.matches) - 1)
        self.is_open = True
        self.add_class("open")
        self._render_list()

    def move(self, delta: int) -> None:
        if not self.is_open or not self.matches:
            return
        self.selected_idx = (self.selected_idx + delta) % len(self.matches)
        self._render_list()

    def selected_command(self) -> SlashCommand | None:
        if not self.is_open or not self.matches:
            return None
        return self.matches[self.selected_idx]

    def close(self) -> None:
        self.is_open = False
        self.matches = []
        self.selected_idx = 0
        self.remove_class("open")
        self.update("")

    def _render_list(self) -> None:
        lines: list[str] = ["[#94a3b8]Slash commands  ↑/↓ select · Tab fill · Enter run · Esc close[/]"]
        # Show sliding window of up to 10 entries
        max_vis = 10
        start = max(0, min(self.selected_idx - max_vis + 1, len(self.matches) - max_vis))
        for idx in range(start, min(len(self.matches), start + max_vis)):
            c = self.matches[idx]
            if idx == self.selected_idx:
                lines.append(f"[bold #ff6b5a]▸ {c.name:<10}[/] [bold #f8fafc]{c.usage:<38}[/] [#cbd5e1]{c.description}[/]")
            else:
                lines.append(f"  [#e2e8f0]{c.name:<10}[/] [#64748b]{c.usage:<38}[/] [#64748b]{c.description}[/]")
        self.update("\n".join(lines))
