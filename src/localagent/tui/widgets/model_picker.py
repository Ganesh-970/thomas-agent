"""Interactive hot-swap modal picker for local LLM aliases."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Label, OptionList, Static


class ModelPickerModal(ModalScreen[str | None]):
    DEFAULT_CSS = """
    ModelPickerModal {
        align: center middle;
    }
    #model_picker_dialog {
        width: 68;
        height: auto;
        max-height: 22;
        background: #141822;
        border: round #ff5555;
        padding: 1 2;
    }
    #model_options {
        height: auto;
        max-height: 10;
        margin: 1 0;
        background: #0d1017;
    }
    """

    def __init__(self, aliases: list[str], active: str) -> None:
        super().__init__()
        self.aliases = aliases
        self.active = active

    def compose(self) -> ComposeResult:
        with Vertical(id="model_picker_dialog"):
            yield Label("[bold #ff6b5a]Hot-Swap Local Model[/]")
            yield Static(
                f"Active: [bold]{self.active}[/]  ·  Select an alias (Enter to swap, Esc to cancel)",
                id="picker_hint",
            )
            labels = [f"{'● ' if a == self.active else '  '}{a}" for a in self.aliases]
            yield OptionList(*labels, id="model_options")
            yield Button("Cancel [Esc]", id="btn_cancel_model")

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        idx = event.option_index
        if 0 <= idx < len(self.aliases):
            self.dismiss(self.aliases[idx])

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def key_escape(self) -> None:
        self.dismiss(None)
