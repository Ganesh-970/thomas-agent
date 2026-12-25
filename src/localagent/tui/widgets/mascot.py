"""Animated original coral-red jumping creature mascot header with interactive actions."""

from __future__ import annotations

from textual.widgets import Static

# Original cute red terminal critter with playful antennae, blinking eyes & active actions!
_IDLE_FRAMES = [
    [
        "  ▄███▄  ",
        " ▐▛███▜▌ ",
        "  ▘▘ ▝▝  ",
    ],
    [
        "  ▄███▄  ",
        " ▐▛─█─▜▌ ",
        "  ▘▘ ▝▝  ",
    ],
    [
        " ▄█████▄ ",
        " ▐▛███▜▌ ",
        "  ▘▘ ▝▝  ",
    ],
]

_TYPING_FRAMES = [
    [
        " ▀▄███▄▀ ",
        " ▐▛███▜▌ ",
        "  ▘▘ ▝▝  ",
    ],
    [
        "  ▄███▄  ",
        " ▐▛●█●▜▌ ",
        "  ▝▝ ▘▘  ",
    ],
]

_JUMP_FRAMES = [
    [
        "  ▄███▄  ",
        " ▐▛███▜▌ ",
        " ▘▘   ▝▝ ",
    ],
    [
        " ▀▄███▄▀ ",
        " ▐▛█●█▜▌ ",
        "   ▘ ▝   ",
    ],
    [
        "  ▀███▀  ",
        " ▐█████▌ ",
        " ▝▘   ▘▝ ",
    ],
    [
        "  ▄███▄  ",
        " ▐▛███▜▌ ",
        "  ▘▘ ▝▝  ",
    ],
]

_TOOL_FRAMES = [
    [
        "  ▄███▄ ✦",
        " ▐▛███▜▌ ",
        "  ▘▘ ▝▝  ",
    ],
    [
        "✦ ▄███▄  ",
        " ▐▛███▜▌ ",
        " ▘▘   ▝▝ ",
    ],
]

_WAVE_FRAMES = [
    [
        " ▄███▄  /",
        " ▐▛███▜▌ ",
        "  ▘▘ ▝▝  ",
    ],
    [
        " ▄███▄  \\",
        " ▐▛^█^▜▌ ",
        " ▘▘   ▝▝ ",
    ],
    [
        " ▄███▄  /",
        " ▐▛^█^▜▌ ",
        "  ▘▘ ▝▝  ",
    ],
    [
        "  ▄███▄ ✦",
        " ▐▛███▜▌ ",
        "  ▝▝ ▘▘  ",
    ],
]

_ERROR_FRAME = [
    "  ▄███▄ !",
    " ▐▛×█×▜▌ ",
    "  ▘▘ ▝▝  ",
]

_RED = "#ff5555"
_CORAL = "#ff7262"
_DIM = "#8b95ad"


class MascotHeader(Static):
    """Top banner with clickable, animated coral-red creature + live model/GPU/mode pills."""

    DEFAULT_CSS = """
    MascotHeader {
        height: 4;
        background: #141720;
        border-bottom: solid #ff5555;
        padding: 0 2;
        content-align: left middle;
    }
    """

    def __init__(self, **kwargs) -> None:
        super().__init__("", **kwargs)
        self.app_name = "LocalAgent"
        self.model = "coder:fast"
        self.mode = "NORMAL"
        self.auto_approve = False
        self.cwd = "."
        self.gpu_text = "GPU: probing…"
        self.speed_text = ""
        self.media_badge = "img:off"
        self.state = "idle"  # idle | typing | thinking | working | tool | wave | done | error
        self._tick_idx = 0
        self._temp_ticks = 0

    def set_state(self, state: str, *, hold_ticks: int = 0) -> None:
        self.state = state
        if state == "done":
            self._temp_ticks = 10
        elif state in {"wave", "typing"}:
            self._temp_ticks = hold_ticks or (12 if state == "wave" else 8)
        else:
            self._temp_ticks = 0
        self.render_frame()

    def wave(self) -> None:
        """Play a cheerful jump-and-wave animation (called on click or /pet)."""
        self.set_state("wave", hold_ticks=14)

    def on_click(self) -> None:
        self.wave()

    def advance_frame(self) -> None:
        self._tick_idx += 1
        if self._temp_ticks > 0:
            self._temp_ticks -= 1
            if self._temp_ticks == 0 and self.state in {"done", "wave", "typing"}:
                self.state = "idle"
        self.render_frame()

    def _creature_lines(self) -> tuple[list[str], str]:
        if self.state == "error":
            return _ERROR_FRAME, "#ff3b30"
        if self.state == "wave":
            return _WAVE_FRAMES[self._tick_idx % len(_WAVE_FRAMES)], _CORAL
        if self.state == "tool":
            return _TOOL_FRAMES[self._tick_idx % len(_TOOL_FRAMES)], _CORAL
        if self.state == "typing":
            return _TYPING_FRAMES[self._tick_idx % len(_TYPING_FRAMES)], _RED
        if self.state in {"thinking", "working", "done"}:
            frame = _JUMP_FRAMES[self._tick_idx % len(_JUMP_FRAMES)]
            color = _CORAL if (self._tick_idx % 2 == 0) else _RED
            return frame, color
        # Calm idle blink & subtle antenna wiggle
        idx = self._tick_idx % 22
        if idx == 20:
            return _IDLE_FRAMES[1], _RED
        if idx in (10, 11):
            return _IDLE_FRAMES[2], _RED
        return _IDLE_FRAMES[0], _RED

    def render_frame(self) -> None:
        art, color = self._creature_lines()
        mode_pill = "[bold #38c172]● NORMAL[/]" if self.mode == "NORMAL" else "[bold #f6b93b]● PLAN[/]"
        aa_pill = " [bold #c084fc]AUTO[/]" if self.auto_approve else ""
        spd_pill = f"  [bold #7dd3fc]{self.speed_text}[/]" if self.speed_text else ""
        img_color = "#38c172" if self.media_badge.endswith(":ready") else "#8b95ad"

        state_tag = {
            "idle": f"[{_DIM}]ready · click mascot or /pet[/]",
            "typing": f"[{_CORAL}]listening…[/]",
            "thinking": f"[bold {_CORAL}]jumping · thinking…[/]",
            "working": f"[bold {_CORAL}]jumping · working…[/]",
            "tool": "[bold #fbbf24]✦ running tool…[/]",
            "wave": f"[bold {_CORAL}]hi! ready to help ✦[/]",
            "done": "[bold #38c172]✦ done![/]",
            "error": "[bold #ff3b30]! check output[/]",
        }.get(self.state, "")

        line1 = f"[bold {color}]{art[0]}[/]  [bold #ff6b5a]{self.app_name}[/]  {mode_pill}{aa_pill}  {state_tag}"
        line2 = (
            f"[bold {color}]{art[1]}[/]  "
            f"[{_DIM}]model[/] [bold #f1f5f9]{self.model}[/]  "
            f"[{_DIM}]gpu[/] [bold #f1f5f9]{self.gpu_text}[/]  "
            f"[{img_color}]{self.media_badge}[/]{spd_pill}"
        )
        line3 = f"[bold {color}]{art[2]}[/]  [{_DIM}]cwd[/] [#cbd5e1]{self.cwd}[/]"
        self.update(f"{line1}\n{line2}\n{line3}")
