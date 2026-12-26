"""Main Textual TUI app — original coral-red jumping mascot, live / command palette & task loader."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from textual.app import App, ComposeResult
from textual.containers import VerticalScroll
from textual.events import Key
from textual.widgets import Input, Static

from localagent.config import LocalAgentConfig
from localagent.hardware import probe_hardware
from localagent.media.edit_pipeline import MediaOrchestrator
from localagent.runtime.events import AgentEvent
from localagent.runtime.loop import AgentRuntime
from localagent.runtime.permissions import ApprovalDecision, ApprovalRequest
from localagent.server.manager import ModelServerManager
from localagent.tui.commands import handle_slash_command
from localagent.tui.widgets.activity_bar import ActivityBar
from localagent.tui.widgets.diff_modal import DiffApprovalModal
from localagent.tui.widgets.mascot import MascotHeader
from localagent.tui.widgets.model_picker import ModelPickerModal
from localagent.tui.widgets.slash_menu import SlashMenu
from localagent.tui.widgets.tool_card import ToolCard


class LocalAgentTUI(App[None]):
    CSS_PATH = "styles.tcss"
    BINDINGS = [
        ("escape", "cancel_or_close", "Cancel / Close menu"),
        ("ctrl+c", "quit", "Quit"),
    ]

    def __init__(
        self,
        cfg: LocalAgentConfig,
        cwd: Path,
        mode: str = "normal",
        model: str | None = None,
        auto_approve: bool = False,
    ) -> None:
        super().__init__()
        self.cfg = cfg
        self.server_mgr = ModelServerManager(cfg)
        self.media = MediaOrchestrator(cfg, swap_client=self.server_mgr.swap)
        self.runtime = AgentRuntime(
            cfg=cfg,
            cwd=cwd,
            mode=mode,
            active_model=model or cfg.models.default_fast,
            auto_approve=auto_approve,
            media_orchestrator=self.media,
        )
        self.runtime.permissions.set_handler(self._handle_approval)
        self._active_stream: Static | None = None
        self._stream_buf: str = ""
        self._tool_cards: dict[str, ToolCard] = {}
        self._active_task: asyncio.Task[Any] | None = None
        self._token_count_est = 0

    def compose(self) -> ComposeResult:
        yield MascotHeader(id="mascot_header")
        yield VerticalScroll(id="chat_scroll")
        yield ActivityBar(id="activity_bar")
        yield SlashMenu(id="slash_menu")
        yield Input(placeholder="Ask anything, edit code, or press / for commands…", id="prompt_input")

    async def on_mount(self) -> None:
        self.sync_status()
        await self.runtime.initialize(resume_latest=False)
        self.set_interval(0.14, self._on_anim_tick)
        self.log_system(
            f"{self.cfg.app.name} ready · cwd={self.runtime.cwd} · endpoint={self.cfg.server.base_url}\n"
            "Press `/` to browse all commands · click the red mascot (or /pet) for a wave · Esc cancels."
        )
        asyncio.create_task(self._boot_background())
        self.query_one("#prompt_input", Input).focus()

    def _on_anim_tick(self) -> None:
        from textual.css.query import NoMatches

        try:
            self.query_one("#mascot_header", MascotHeader).advance_frame()
            self.query_one("#activity_bar", ActivityBar).advance()
        except NoMatches:
            return

    def pet_mascot(self) -> None:
        header = self.query_one("#mascot_header", MascotHeader)
        header.wave()
        self.log_system("✦ Mascot hopped and waved hello!")

    async def open_model_picker(self) -> None:
        from localagent.server.backend import list_local_ggufs

        live = await self.server_mgr.swap.list_models()
        aliases = [m.get("id", "") for m in live if m.get("id")]
        if not aliases:
            aliases = ["coder:fast", "coder", "architect:fast", "architect"]
        ggufs = list_local_ggufs(self.cfg)
        self.log_system(
            "Notice: Local open-weight model quality depends on size and quantization. Review commands before approving.\n"
            f"Local GGUFs ({len(ggufs)}): " + (", ".join(f"{g['name']} ({g['size_gb']}GB)" for g in ggufs) or "none")
        )

        def _picked(choice: str | None) -> None:
            if choice:
                async def _swap() -> None:
                    self.log_system(f"Hot-swapping model to '{choice}'...")
                    res = await self.server_mgr.swap.hot_swap(choice)
                    if res["ok"]:
                        self.runtime.active_model = choice
                        self.sync_status()
                        self.log_system(f"Switched to '{choice}' in {res['elapsed_ms']:.0f} ms.")
                    else:
                        self.log_system(f"Swap failed ({res['elapsed_ms']:.0f} ms): {res['error']}")

                asyncio.create_task(_swap())

        self.push_screen(ModelPickerModal(aliases, self.runtime.active_model), callback=_picked)

    async def _boot_background(self) -> None:
        hw = await asyncio.to_thread(probe_hardware)
        t2i_ready = await asyncio.to_thread(lambda: self.media.readiness("t2i")["ready"])
        edit_ready = await asyncio.to_thread(lambda: self.media.readiness("edit")["ready"])
        header = self.query_one("#mascot_header", MascotHeader)
        if hw.unified_memory:
            header.gpu_text = f"{hw.gpu_name} {hw.ram_available_gb:.1f}/{hw.ram_total_gb:.0f}GB"
        elif hw.backend != "cpu":
            header.gpu_text = f"{hw.backend.upper()} {hw.vram_free_gb:.1f}/{hw.vram_total_gb:.1f}GB"
        else:
            header.gpu_text = "CPU"
        if edit_ready and t2i_ready:
            header.media_badge = "img:ready"
        elif edit_ready:
            header.media_badge = "edit:ready"
        elif t2i_ready:
            header.media_badge = "gen:ready"
        else:
            header.media_badge = "img:off"
        header.render_frame()

        if self.cfg.server.auto_start:
            header.set_state("thinking")
            ok = await self.server_mgr.start(preload=True)
            header.set_state("idle" if ok else "error")
            if not ok:
                self.log_system(f"Model server notice: {self.server_mgr.status_message}")

    async def on_unmount(self) -> None:
        await self.runtime.shutdown()
        await self.server_mgr.stop()

    def sync_status(self) -> None:
        header = self.query_one("#mascot_header", MascotHeader)
        header.app_name = self.cfg.app.name
        header.model = self.runtime.active_model
        header.mode = self.runtime.mode.value.upper()
        header.auto_approve = self.runtime.permissions.auto_approve
        header.cwd = str(self.runtime.cwd)
        if self.runtime.last_metrics:
            ttft = self.runtime.last_metrics.get("ttft_ms", 0)
            tps = self.runtime.last_metrics.get("tokens_per_sec", 0)
            if tps > 0:
                header.speed_text = f"TTFT {ttft:.0f}ms · {tps:.1f}tok/s"
        header.render_frame()

    def _scroll_bottom(self) -> None:
        self.query_one("#chat_scroll", VerticalScroll).scroll_end(animate=False)

    def clear_chat(self) -> None:
        self.query_one("#chat_scroll", VerticalScroll).remove_children()
        self._active_stream = None
        self._stream_buf = ""
        self._tool_cards.clear()

    def log_system(self, text: str) -> None:
        scroll = self.query_one("#chat_scroll", VerticalScroll)
        scroll.mount(Static(text, classes="msg_system", markup=False))
        self._scroll_bottom()

    def log_error(self, text: str) -> None:
        scroll = self.query_one("#chat_scroll", VerticalScroll)
        scroll.mount(Static(f"Error: {text}", classes="msg_error", markup=False))
        self._scroll_bottom()

    async def _handle_approval(self, req: ApprovalRequest) -> ApprovalDecision:
        fut: asyncio.Future[ApprovalDecision] = asyncio.get_running_loop().create_future()

        def _done(decision: ApprovalDecision | None) -> None:
            if not fut.done():
                fut.set_result(decision or ApprovalDecision(approved=False, reason="dismissed"))

        self.push_screen(DiffApprovalModal(req), callback=_done)
        return await fut

    async def _emit_event(self, event: AgentEvent) -> None:
        scroll = self.query_one("#chat_scroll", VerticalScroll)
        header = self.query_one("#mascot_header", MascotHeader)
        activity = self.query_one("#activity_bar", ActivityBar)
        k = event.kind
        d = event.data

        if k == "preparing":
            self._stream_buf = ""
            self._token_count_est = 0
            is_complex = bool(d.get("is_complex"))
            header.set_state("thinking")
            activity.start(
                phase="thinking",
                model=self.runtime.active_model,
                is_complex=is_complex,
                detail="Preparing context & checking tools…" if is_complex else "Sending to local model…",
            )
            self._active_stream = Static("…", classes="msg_assistant", markup=False)
            scroll.mount(self._active_stream)
            self._scroll_bottom()
        elif k == "model_route":
            chosen = d.get("model", self.runtime.active_model)
            header.model = chosen
            header.render_frame()
            activity.model = chosen
            activity.update_phase(
                "thinking",
                detail=d.get("reason", ""),
                is_complex=bool(d.get("is_complex")),
            )
        elif k == "tool_call_recovered":
            # Raw JSON tool call was emitted in text — remove it from the visible stream bubble!
            if self._active_stream is not None:
                cleaned = str(d.get("clean_text", "")).strip()
                if cleaned:
                    self._active_stream.update(cleaned)
                else:
                    self._active_stream.remove()
                    self._active_stream = None
            self._stream_buf = ""
            header.set_state("tool")
        elif k == "token":
            chunk = d.get("text", "")
            self._stream_buf += chunk
            self._token_count_est += max(1, len(chunk) // 4)
            header.set_state("working")
            activity.update_phase("streaming", detail=f"Writing response… (~{self._token_count_est} tok)")
            if self._active_stream is None:
                self._active_stream = Static(self._stream_buf, classes="msg_assistant", markup=False)
                scroll.mount(self._active_stream)
            else:
                self._active_stream.update(self._stream_buf)
            self._scroll_bottom()
        elif k == "thinking_token":
            header.set_state("thinking")
            activity.update_phase("thinking", detail="Model reasoning…", is_complex=True)
        elif k == "tool_start":
            cid = d.get("call_id", d.get("tool", ""))
            tname = d.get("tool", "tool")
            header.set_state("tool")
            activity.update_phase("tool", detail=f"Running {tname}…", tool_inc=True)
            card = ToolCard(tname, str(d.get("arguments", ""))[:120])
            self._tool_cards[cid] = card
            scroll.mount(card)
            self._scroll_bottom()
        elif k == "tool_output_chunk":
            if self._tool_cards:
                last_card = next(reversed(self._tool_cards.values()))
                last_card.append_chunk(d.get("chunk", ""))
                self._scroll_bottom()
        elif k == "tool_result":
            cid = d.get("call_id", d.get("tool", ""))
            card = self._tool_cards.get(cid)
            if card:
                note = "" if d.get("ok") else str(d.get("error", ""))[:260]
                card.mark_done(bool(d.get("ok")), float(d.get("dispatch_ms", 0)), note)
        elif k == "gpu_swap_status":
            activity.update_phase("gpu_swap", detail=f"{d.get('phase')}: {d.get('reason') or d.get('alias') or ''}")
            self.log_system(f"[GPU Swap] {d.get('phase')}: {d.get('reason') or d.get('alias') or ''}")
        elif k == "image_done":
            paths = list(d.get("paths", []))
            saved_to = list(d.get("saved_to", []))
            verified = [p for p in paths if Path(p).exists()]
            msg = f"[Image Saved — Verified on disk]\n  media: {', '.join(verified)}"
            if saved_to:
                ver_extra = [p for p in saved_to if Path(p).exists()]
                msg += f"\n  copied to: {', '.join(ver_extra)}"
            msg += f"\n  seed={d.get('seed')} · {d.get('width')}x{d.get('height')} · {d.get('elapsed_s')}s"
            self.log_system(msg)
        elif k == "error":
            header.set_state("error")
            activity.stop()
            self.log_error(str(d.get("error", "unknown error")))
        elif k == "done":
            self._active_stream = None
            activity.stop()
            header.set_state("done")
            self.sync_status()

    def run_media_job(self, kind: str, kwargs: dict[str, Any]) -> None:
        header = self.query_one("#mascot_header", MascotHeader)
        activity = self.query_one("#activity_bar", ActivityBar)

        async def _go() -> None:
            task_key = "edit" if kind == "edit" else "t2i"
            if not self.media.readiness(task_key)["ready"]:
                self.log_system(self.media.format_unavailable_message(task_key))
                header.set_state("error")
                return

            header.set_state("working")
            activity.start(phase="gpu_swap", model=kind, is_complex=True, detail=f"Running local image {kind}…")
            try:
                async def _status(p: dict[str, Any]) -> None:
                    await self._emit_event(AgentEvent("gpu_swap_status", p))

                if kind == "generate":
                    res = await self.media.generate(
                        **kwargs, active_llm_alias=self.runtime.active_model, on_status=_status
                    )
                else:
                    res = await self.media.edit(
                        **kwargs, active_llm_alias=self.runtime.active_model, on_status=_status
                    )
                await self._emit_event(AgentEvent("image_done", res))
                header.set_state("done")
            except Exception as exc:
                header.set_state("error")
                self.log_error(str(exc))
            finally:
                activity.stop()

        self._active_task = asyncio.create_task(_go())

    def on_input_changed(self, event: Input.Changed) -> None:
        menu = self.query_one("#slash_menu", SlashMenu)
        menu.refresh_for_input(event.value)
        header = self.query_one("#mascot_header", MascotHeader)
        if header.state in {"idle", "typing"} and event.value:
            header.set_state("typing", hold_ticks=8)

    def on_key(self, event: Key) -> None:
        menu = self.query_one("#slash_menu", SlashMenu)
        if not menu.is_open:
            return
        inp = self.query_one("#prompt_input", Input)
        if event.key == "down":
            menu.move(1)
            event.stop()
            event.prevent_default()
        elif event.key == "up":
            menu.move(-1)
            event.stop()
            event.prevent_default()
        elif event.key == "tab":
            chosen = menu.selected_command()
            if chosen:
                needs_arg = ("<" in chosen.usage) or ("[" in chosen.usage)
                inp.value = f"{chosen.name} " if needs_arg else chosen.name
                inp.cursor_position = len(inp.value)
                menu.close()
                event.stop()
                event.prevent_default()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        menu = self.query_one("#slash_menu", SlashMenu)
        raw = event.value.strip()

        # If slash menu is open and user hits Enter on partial command, pick highlighted command
        if menu.is_open and raw.startswith("/") and " " not in raw:
            chosen = menu.selected_command()
            if chosen:
                needs_arg = "<" in chosen.usage
                if needs_arg and raw != chosen.name:
                    event.input.value = f"{chosen.name} "
                    event.input.cursor_position = len(event.input.value)
                    menu.close()
                    return
                raw = chosen.name
        menu.close()

        event.input.value = ""
        if not raw:
            return

        if raw.startswith("/"):
            await handle_slash_command(self, raw)
            return

        scroll = self.query_one("#chat_scroll", VerticalScroll)
        scroll.mount(Static(f"You › {raw}", classes="msg_user", markup=False))
        self._scroll_bottom()

        if self._active_task and not self._active_task.done():
            self.runtime.cancel()

        self._active_task = asyncio.create_task(self.runtime.run_turn(raw, self._emit_event))

    def action_cancel_or_close(self) -> None:
        menu = self.query_one("#slash_menu", SlashMenu)
        if menu.is_open:
            menu.close()
            return
        self.runtime.cancel()
        self.query_one("#activity_bar", ActivityBar).stop()
        self.query_one("#mascot_header", MascotHeader).set_state("idle")
        self.log_system("Cancelled.")


def run_tui(
    cfg: LocalAgentConfig,
    cwd: Path,
    mode: str = "normal",
    model: str | None = None,
    auto_approve: bool = False,
) -> int:
    app = LocalAgentTUI(cfg=cfg, cwd=cwd, mode=mode, model=model, auto_approve=auto_approve)
    app.run()
    return 0
