"""Approval modal displaying unified diff or shell command preview + typed confirmation."""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Label, Static

from localagent.runtime.permissions import ApprovalDecision, ApprovalRequest


class DiffApprovalModal(ModalScreen[ApprovalDecision]):
    DEFAULT_CSS = """
    DiffApprovalModal {
        align: center middle;
    }
    #approval_dialog {
        width: 90%;
        height: 82%;
        background: $surface;
        border: thick $accent;
        padding: 1 2;
    }
    #approval_dialog.destructive {
        border: thick $error;
    }
    #preview_scroll {
        height: 1fr;
        border: solid $primary-darken-2;
        background: $background;
        margin: 1 0;
        padding: 0 1;
    }
    #approval_buttons {
        height: auto;
        align: right middle;
    }
    #approval_buttons Button {
        margin-left: 1;
    }
    """

    def __init__(self, req: ApprovalRequest) -> None:
        super().__init__()
        self.req = req

    def compose(self) -> ComposeResult:
        cls = "destructive" if self.req.destructive else ""
        with Vertical(id="approval_dialog", classes=cls):
            title = f"Approval Required — {self.req.tool_name}"
            if self.req.destructive:
                title = f"⚠ DESTRUCTIVE ACTION — {self.req.tool_name}"
            yield Label(title, id="approval_title")
            yield Static(self.req.summary)
            if self.req.symlink_notice:
                yield Static(f"[yellow]{self.req.symlink_notice}[/yellow]")
            if self.req.outside_root:
                yield Static("[red]Target path is outside the active project root.[/red]")
            with VerticalScroll(id="preview_scroll"):
                yield Static(self.req.preview[:16000], markup=False)
            if self.req.destructive and self.req.confirm_phrase:
                yield Label(f"Type [bold]{self.req.confirm_phrase}[/bold] to confirm:")
                yield Input(placeholder=self.req.confirm_phrase, id="confirm_input")
            with Horizontal(id="approval_buttons"):
                yield Button("Approve [y]", variant="success" if not self.req.destructive else "error", id="btn_approve")
                yield Button("Deny [n]", variant="default", id="btn_deny")

    def _approve(self) -> None:
        typed = None
        if self.req.destructive:
            typed = self.query_one("#confirm_input", Input).value
        self.dismiss(ApprovalDecision(approved=True, typed_confirmation=typed))

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn_approve":
            self._approve()
        else:
            self.dismiss(ApprovalDecision(approved=False, reason="denied by user"))

    def key_escape(self) -> None:
        self.dismiss(ApprovalDecision(approved=False, reason="cancelled by user"))
