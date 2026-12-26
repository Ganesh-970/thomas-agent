"""Async agent loop with Q&A short-circuit, parallel tool dispatch, and live event streaming."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from localagent.config import LocalAgentConfig
from localagent.runtime.cache import SessionCache
from localagent.runtime.context_manager import compact_history
from localagent.runtime.events import AgentEvent
from localagent.runtime.hooks import HookManager
from localagent.runtime.llm_client import LocalLLMClient
from localagent.runtime.modes import AgentMode
from localagent.runtime.permissions import PermissionManager
from localagent.runtime.profiles import get_profile
from localagent.runtime.prompts import build_system_prompt
from localagent.runtime.router import route_request
from localagent.runtime.session import SessionStore
from localagent.tools.registry import ToolContext, ToolRegistry, build_default_registry, serialize_tool_result

EmitFn = Callable[[AgentEvent], Awaitable[None]]


_MEDIA_FOCUSED_TOOLS: frozenset[str] = frozenset(
    {"edit_image", "inpaint_image", "list_dir", "find_files", "copy_file", "move_file", "mkdir"}
)
_OFFICE_FOCUSED_TOOLS: frozenset[str] = frozenset(
    {
        "read_file",
        "find_files",
        "list_dir",
        "create_pdf",
        "create_docx",
        "create_pptx",
        "create_xlsx",
        "read_xlsx",
        "edit_xlsx",
    }
)

_FAKE_ACTION_CLAIM_RE = (
    r"(\[insert\s+[^\]]*link[^\]]*\]|"
    r"\b(?:yes,?\s+)?i\s+(?:just\s+|have\s+|already\s+)?(?:downloaded|saved|edited|created|copied|moved|installed|cloned|connected)\b|"
    r"\bi(?:'m|\s+am)\s+(?:already\s+|now\s+)?connected\b|"
    r"\balready\s+connected\b|"
    r"\bhas\s+been\s+(downloaded|saved|edited|created|copied|moved|installed|cloned|connected)\b|"
    r"\bwas\s+(downloaded|saved|edited|created|copied|moved|installed|cloned|connected)\b|"
    r"\b(?:installed|cloned|connected)\s+successfully\b|"
    r"\bsuccessfully\s+(downloaded|saved|edited|created|installed|cloned|connected)\b|"
    r"\bhave\s+(downloaded|saved|edited|created|installed|cloned|connected|completed\s+the\s+image)\b|"
    r"\bit(?:'s|\s+is)\s+(?:now\s+)?(installed|cloned|saved|downloaded|connected)\b|"
    r"\b(is\s+located\s+at|can\s+be\s+found\s+at|should\s+now\s+be\s+visible|saved\s+to\s+the\s+specified\s+path|"
    r"downloaded\s+to\s+the\s+(specified\s+path|`?downloads`?))\b)"
)
_CONNECT_INTENT_RE = re.compile(
    r"\b(connect|authorize|authorise|authenticate|oauth|sign\s+in|log\s+in|login|link\s+my)\b",
    re.IGNORECASE,
)
_CONNECT_QUESTION_RE = re.compile(r"^\s*(can|could|do|are|will|would)\s+(you|u)\b", re.IGNORECASE)
_GITHUB_URL_RE = re.compile(r"(https?://github\.com/[\w.-]+/[\w.-]+(?:/[^\s]*)?)", re.IGNORECASE)
_INSTALL_INTENT_RE = re.compile(r"\b(install|add|import|clone|download|setup|get)\b", re.IGNORECASE)
_MEDIA_CONTEXT_RE = re.compile(
    r"\b(image|images|photo|photos|pic|pics|picture|pictures|edit|inpaint|generate|draw|media)\b",
    re.IGNORECASE,
)


def extract_inline_tool_calls(text: str, valid_names: set[str]) -> tuple[list[dict[str, Any]], str]:
    """Recover tool calls when small local models emit JSON directly in text content.

    Handles `<tool_call>{...}</tool_call>`, fenced ```json blocks, and bare
    `{"name": "<tool>", "arguments": {...}}` objects.
    """
    if not text or "{" not in text:
        return [], text

    recovered: list[dict[str, Any]] = []
    spans_to_strip: list[tuple[int, int]] = []
    decoder = json.JSONDecoder()

    # 1. Check <tool_call>...</tool_call> XML blocks first
    for m in re.finditer(r"<tool_call>\s*(.*?)\s*</tool_call>", text, re.DOTALL | re.IGNORECASE):
        inner = m.group(1).strip()
        try:
            obj = json.loads(inner)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and obj.get("name") in valid_names and isinstance(obj.get("arguments", {}), dict):
            recovered.append(
                {
                    "id": f"inline_{len(recovered)}",
                    "type": "function",
                    "function": {"name": obj["name"], "arguments": json.dumps(obj.get("arguments", {}))},
                }
            )
            spans_to_strip.append((m.start(), m.end()))

    # 2. Scan bare / fenced JSON objects for {"name": "<tool>", "arguments": {...}}
    if not recovered:
        pos = 0
        while True:
            idx = text.find("{", pos)
            if idx == -1:
                break
            try:
                obj, end = decoder.raw_decode(text, idx)
            except json.JSONDecodeError:
                pos = idx + 1
                continue
            if (
                isinstance(obj, dict)
                and obj.get("name") in valid_names
                and ("arguments" in obj or "parameters" in obj)
            ):
                args_obj = obj.get("arguments") if "arguments" in obj else obj.get("parameters")
                if isinstance(args_obj, dict):
                    recovered.append(
                        {
                            "id": f"inline_{len(recovered)}",
                            "type": "function",
                            "function": {"name": obj["name"], "arguments": json.dumps(args_obj)},
                        }
                    )
                    spans_to_strip.append((idx, end))
                    pos = end
                    continue
            pos = idx + 1

    if not recovered:
        return [], text

    # Remove recovered JSON spans (and any empty ```json ``` fences left behind)
    pieces: list[str] = []
    cursor = 0
    for s, e in sorted(spans_to_strip):
        pieces.append(text[cursor:s])
        cursor = e
    pieces.append(text[cursor:])
    cleaned = "".join(pieces)
    cleaned = re.sub(r"```(?:json)?\s*```", "", cleaned, flags=re.IGNORECASE).strip()
    return recovered, cleaned


class AgentRuntime:
    """Orchestrates the local agent loop across Layer A (LLM), tools, permissions, and Layer C (media)."""

    def __init__(
        self,
        cfg: LocalAgentConfig,
        cwd: Path | None = None,
        *,
        mode: AgentMode | str = AgentMode.NORMAL,
        active_model: str | None = None,
        auto_approve: bool | None = None,
        registry: ToolRegistry | None = None,
        media_orchestrator: Any | None = None,
    ) -> None:
        self.cfg = cfg
        self.cwd: Path = (cwd or Path.cwd()).resolve()
        self.mode: AgentMode = AgentMode(mode)
        self.active_model: str = active_model or cfg.models.default_fast
        self.llm = LocalLLMClient(cfg)
        self.cache = SessionCache(
            max_entries=cfg.cache.max_file_cache_entries,
            max_bytes=cfg.cache.max_file_cache_bytes,
        )
        self.permissions = PermissionManager(
            cfg,
            auto_approve=cfg.app.auto_approve if auto_approve is None else auto_approve,
        )
        self.registry = registry or build_default_registry(include_media=True)
        self.hooks = HookManager.from_raw(cfg.hooks)
        self.store = SessionStore(cfg.data_path / "sessions.sqlite")
        self.media_orchestrator = media_orchestrator
        self.allowed_extra_roots: list[Path] = [Path(r).expanduser().resolve() for r in cfg.permissions.allowed_extra_roots]
        self.session_id: str | None = None
        self.history: list[dict[str, Any]] = []
        self.project_summary: str | None = None
        self.profile_override: str | None = None  # None = auto | default | deep | creative | docs
        self.cancel_event = asyncio.Event()
        self.last_metrics: dict[str, Any] = {}

    async def initialize(self, resume_latest: bool = False) -> None:
        await self.store.open()
        if resume_latest:
            latest = await self.store.get_latest_session()
            if latest:
                self.session_id = latest["id"]
                self.history = await self.store.load_messages(self.session_id)
                cand_cwd = Path(latest["cwd"])
                if cand_cwd.is_dir():
                    self.cwd = cand_cwd
                return
        self.session_id = await self.store.create_session(self.cwd, self.mode.value, self.active_model)

    async def shutdown(self) -> None:
        from localagent.tools.browser import close_browser
        from localagent.tools.lsp import close_all_lsp
        from localagent.tools.mcp_client import get_mcp_manager

        await close_browser()
        await close_all_lsp()
        await get_mcp_manager().close_all()
        await self.llm.aclose()
        await self.store.close()

    async def reset_session(self) -> str:
        self.history.clear()
        self.cache.clear()
        self.project_summary = None
        self.session_id = await self.store.create_session(self.cwd, self.mode.value, self.active_model)
        return self.session_id

    def set_cwd(self, path: Path) -> None:
        self.cwd = path.resolve()
        self.cache.clear()
        self.project_summary = None

    def set_mode(self, mode: AgentMode | str) -> None:
        self.mode = AgentMode(mode)

    def cancel(self) -> None:
        self.cancel_event.set()

    def _make_tool_ctx(self, emit: EmitFn) -> ToolContext:
        return ToolContext(
            cfg=self.cfg,
            cwd=self.cwd,
            mode=self.mode,
            cache=self.cache,
            permissions=self.permissions,
            emit=emit,
            allowed_extra_roots=self.allowed_extra_roots,
            media_orchestrator=self.media_orchestrator,
            cancel_event=self.cancel_event,
        )

    async def _ensure_project_summary(self, ctx: ToolContext) -> str | None:
        if self.project_summary is not None:
            return self.project_summary
        spec = self.registry.get("project_scan")
        if spec is None:
            return None
        try:
            scan = await spec.handler(ctx, {"path": "."})
            langs = ", ".join(scan.get("languages") or ["unknown"])
            git_info = scan.get("git") or {}
            branch = git_info.get("branch", "")
            self.project_summary = f"langs=[{langs}] git={branch or 'no'}"
        except Exception:
            self.project_summary = ""
        return self.project_summary or None

    async def run_turn(
        self,
        user_text: str,
        emit: EmitFn,
        *,
        override_model: str | None = None,
        attached_images: list[str] | None = None,
        override_profile: str | None = None,
    ) -> dict[str, Any]:
        """Execute one full user turn with immediate <50ms preparing event and streaming."""
        self.cancel_event.clear()
        turn_t0 = time.perf_counter()

        # Immediate visual feedback within <50ms
        route = route_request(
            user_text,
            self.cfg,
            override_model=override_model or self.active_model,
            has_attached_images=bool(attached_images),
        )
        await emit(
            AgentEvent(
                "preparing",
                {
                    "cwd": str(self.cwd),
                    "mode": self.mode.value,
                    "task_kind": route.task_kind,
                    "is_complex": route.is_complex,
                },
            )
        )
        chosen_model = override_model or route.model
        await emit(
            AgentEvent(
                "model_route",
                {
                    "model": chosen_model,
                    "task_kind": route.task_kind,
                    "qa_short_circuit": route.qa_short_circuit,
                    "is_complex": route.is_complex,
                    "reason": route.reason,
                },
            )
        )

        # Record user message
        user_msg: dict[str, Any] = {"role": "user", "content": user_text}
        if attached_images:
            user_msg["content"] = f"{user_text}\n[Attached local images: {', '.join(attached_images)}]"
        self.history.append(user_msg)
        if self.session_id:
            await self.store.append_message(self.session_id, "user", str(user_msg["content"]))

        await self.hooks.run("pre_prompt", cwd=self.cwd, payload={"text": user_text})

        # Capability checks: answer directly with REAL installed status (never guess!)
        if route.task_kind in {"image_edit_check", "image_gen_check"} and self.media_orchestrator is not None:
            task_key = "edit" if route.task_kind == "image_edit_check" else "t2i"
            if hasattr(self.media_orchestrator, "readiness"):
                ready_info = self.media_orchestrator.readiness(task_key)
                if ready_info.get("ready") and hasattr(self.media_orchestrator, "format_ready_message"):
                    msg = self.media_orchestrator.format_ready_message(task_key)
                else:
                    msg = self.media_orchestrator.format_unavailable_message(task_key)
                self.history.append({"role": "assistant", "content": msg})
                if self.session_id:
                    await self.store.append_message(self.session_id, "assistant", msg)
                await emit(AgentEvent("token", {"text": msg}))
                total_ms = round((time.perf_counter() - turn_t0) * 1000.0, 1)
                self.last_metrics = {
                    "model": chosen_model,
                    "task_kind": route.task_kind,
                    "ttft_ms": total_ms,
                    "tokens_per_sec": 0.0,
                    "total_ms": total_ms,
                    "tool_calls": 0,
                }
                await self.hooks.run("post_turn", cwd=self.cwd, payload=self.last_metrics)
                await emit(AgentEvent("done", self.last_metrics))
                return {"ok": bool(ready_info.get("ready")), "text": msg, **self.last_metrics}

        # Honesty guard: never let a small LLM hallucinate fake image edits/downloads
        # when the local Layer C backend or diffusion weights are not installed!
        if route.task_kind in {"image_gen", "image_edit"} and self.media_orchestrator is not None:
            task_key = "edit" if route.task_kind == "image_edit" else "t2i"
            if hasattr(self.media_orchestrator, "readiness"):
                ready_info = self.media_orchestrator.readiness(task_key)
                if not ready_info.get("ready"):
                    msg = self.media_orchestrator.format_unavailable_message(task_key)
                    self.history.append({"role": "assistant", "content": msg})
                    if self.session_id:
                        await self.store.append_message(
                            self.session_id,
                            "assistant",
                            msg,
                            meta={"media_ready": False, "task_kind": route.task_kind},
                        )
                    await emit(AgentEvent("token", {"text": msg}))
                    total_ms = round((time.perf_counter() - turn_t0) * 1000.0, 1)
                    self.last_metrics = {
                        "model": chosen_model,
                        "task_kind": route.task_kind,
                        "ttft_ms": total_ms,
                        "tokens_per_sec": 0.0,
                        "total_ms": total_ms,
                        "tool_calls": 0,
                    }
                    await self.hooks.run("post_turn", cwd=self.cwd, payload=self.last_metrics)
                    await emit(AgentEvent("done", self.last_metrics))
                    return {"ok": False, "error": "media_backend_unavailable", "text": msg, **self.last_metrics}

        # Deterministic Plugin Connect / OAuth Browser Auth handler: NEVER fake "I'm already connected"!
        if _CONNECT_INTENT_RE.search(user_text):
            from localagent.auth_flows import get_real_auth_status, start_browser_auth_flow
            from localagent.plugins import find_plugin_id_in_text, get_plugin_def

            pid = find_plugin_id_in_text(user_text)
            # Support follow-ups like "then connect" / "yes connect" referencing the prior turn
            if not pid:
                for prev in reversed(self.history[:-1][-6:]):
                    cand = find_plugin_id_in_text(str(prev.get("content") or ""))
                    if cand:
                        pid = cand
                        break

            pdef = get_plugin_def(pid) if pid else None
            if pdef is not None and pdef.kind != "builtin":
                ps = self.cfg.plugins.get(pdef.id)
                env_map = dict(ps.env) if ps else {}
                auth = get_real_auth_status(pdef.id, env_map)
                is_question = bool(_CONNECT_QUESTION_RE.search(user_text))

                if auth.get("authenticated"):
                    msg = (
                        f"{pdef.name} IS verified as connected (method: `{auth['method']}`).\n"
                        f"Detail: {auth['detail']}"
                    )
                elif is_question:
                    action_hint = (
                        f"Reply `connect {pdef.id}` or run `/connect {pdef.id}` to open the browser authorization flow."
                    )
                    if auth.get("cli_auth_available"):
                        action_hint += " (Uses your installed CLI web login!)"
                    elif not auth.get("client_id_configured") and auth.get("console_url"):
                        action_hint += (
                            f"\nSetup needed first: create an OAuth Client ID at {auth['console_url']} "
                            f"(redirect URI: `http://127.0.0.1:8765/callback`), or open WebUI `Plugins · Skills · MCPs`."
                        )
                    msg = f"{pdef.name} is **NOT connected** right now.\n{action_hint}"
                else:
                    flow = await start_browser_auth_flow(
                        pdef.id,
                        env_overrides=env_map,
                        open_browser=True,
                    )
                    if flow.get("ok"):
                        msg = (
                            f"Starting real {pdef.name} authorization in your browser…\n"
                            f"{flow.get('message', '')}"
                        )
                    else:
                        msg = (
                            f"{pdef.name} is **NOT connected yet** — browser authorization could not start automatically.\n\n"
                            f"{flow.get('message', '')}"
                        )

                self.history.append({"role": "assistant", "content": msg})
                if self.session_id:
                    await self.store.append_message(self.session_id, "assistant", msg)
                await emit(AgentEvent("token", {"text": msg}))
                total_ms = round((time.perf_counter() - turn_t0) * 1000.0, 1)
                self.last_metrics = {
                    "model": chosen_model,
                    "task_kind": "plugin_connect",
                    "ttft_ms": total_ms,
                    "tokens_per_sec": 0.0,
                    "total_ms": total_ms,
                    "tool_calls": 1,
                }
                await self.hooks.run("post_turn", cwd=self.cwd, payload=self.last_metrics)
                await emit(AgentEvent("done", self.last_metrics))
                return {"ok": bool(auth.get("authenticated")), "text": msg, **self.last_metrics}

        # Deterministic GitHub install/clone handler: never let a 3B model fake an install!
        gh_match = _GITHUB_URL_RE.search(user_text)
        if gh_match and _INSTALL_INTENT_RE.search(user_text):
            from localagent.tools.skills import inspect_github_repo_for_skill

            gh_url = gh_match.group(1).rstrip(").,;!?\"'")
            ctx = self._make_tool_ctx(emit)
            wants_clone_only = bool(re.search(r"\bclone\b", user_text, re.IGNORECASE)) and "skill" not in user_text.lower()
            is_direct_md = gh_url.lower().endswith(".md")

            if wants_clone_only:
                res = await self.registry.execute_one(ctx, "clone_github_repo", {"url_or_repo": gh_url})
                if res.get("ok") and isinstance(res.get("result"), dict) and res["result"].get("path"):
                    dest = res["result"]["path"]
                    exists = Path(dest).is_dir()
                    msg = (
                        f"Cloned `{res['result'].get('repo', gh_url)}` (verified on disk: {exists}).\nPath: `{dest}`"
                    )
                else:
                    msg = f"Could not clone `{gh_url}`.\nReason: {res.get('error', 'unknown error')}\nNothing was installed."
            elif is_direct_md:
                res = await self.registry.execute_one(ctx, "install_skill_from_github", {"url_or_repo": gh_url})
                r_inner = res.get("result") if isinstance(res.get("result"), dict) else {}
                if res.get("ok") and r_inner.get("path") and Path(r_inner["path"]).is_file():
                    msg = (
                        f"Installed personal skill `{r_inner.get('name')}` (verified on disk).\n"
                        f"Path: `{r_inner['path']}` ({r_inner.get('bytes', 0)} bytes)"
                    )
                else:
                    msg = f"Could not install skill from `{gh_url}`.\nReason: {res.get('error', 'unknown error')}\nNothing was installed."
            else:
                info = await inspect_github_repo_for_skill(gh_url)
                if not info.get("exists"):
                    msg = (
                        f"Could not access GitHub repository `{gh_url}` (HTTP {info.get('status', 'error')}).\n"
                        "Nothing was installed on disk."
                    )
                elif info.get("has_skill"):
                    res = await self.registry.execute_one(ctx, "install_skill_from_github", {"url_or_repo": gh_url})
                    r_inner = res.get("result") if isinstance(res.get("result"), dict) else {}
                    if res.get("ok") and r_inner.get("path") and Path(r_inner["path"]).is_file():
                        msg = (
                            f"Installed personal skill `{r_inner.get('name')}` (verified on disk).\n"
                            f"Path: `{r_inner['path']}` ({r_inner.get('bytes', 0)} bytes)"
                        )
                    else:
                        msg = (
                            f"Could not install skill from `{gh_url}`.\n"
                            f"Reason: {res.get('error', 'unknown error')}\nNothing was installed."
                        )
                else:
                    full = info.get("full_name", gh_url)
                    desc = info.get("description") or "no description"
                    lang = info.get("language") or "unknown"
                    msg = (
                        f"Checked `{full}` on GitHub — **NOT installed** (no `SKILL.md` found).\n"
                        f"This looks like a full repository/app ({lang}): {desc}\n\n"
                        f"Options:\n"
                        f"  • Clone the full repo to disk:  `/clone {gh_url}`\n"
                        f"  • Create a personal skill for it: `/skill create {info.get('repo', 'my-skill')} {desc[:80]}`\n"
                        f"  • Or pass a direct URL ending in `SKILL.md`."
                    )

            self.history.append({"role": "assistant", "content": msg})
            if self.session_id:
                await self.store.append_message(self.session_id, "assistant", msg)
            await emit(AgentEvent("token", {"text": msg}))
            total_ms = round((time.perf_counter() - turn_t0) * 1000.0, 1)
            self.last_metrics = {
                "model": chosen_model,
                "task_kind": "github_install",
                "ttft_ms": total_ms,
                "tokens_per_sec": 0.0,
                "total_ms": total_ms,
                "tool_calls": 1,
            }
            await self.hooks.run("post_turn", cwd=self.cwd, payload=self.last_metrics)
            await emit(AgentEvent("done", self.last_metrics))
            return {"ok": True, "text": msg, **self.last_metrics}

        ctx = self._make_tool_ctx(emit)
        proj_summary = None if route.qa_short_circuit else await self._ensure_project_summary(ctx)
        media_status = None
        if self.media_orchestrator is not None and hasattr(self.media_orchestrator, "readiness"):
            t2i_ok = self.media_orchestrator.readiness("t2i")["ready"]
            edit_ok = self.media_orchestrator.readiness("edit")["ready"]
            media_status = f"t2i={'ready' if t2i_ok else 'NOT installed'}, edit={'ready' if edit_ok else 'NOT installed'}"
        profile = get_profile(override_profile or self.profile_override or route.profile)
        sys_prompt = build_system_prompt(
            app_name=self.cfg.app.name,
            cwd=str(self.cwd),
            mode=self.mode,
            project_summary=proj_summary,
            qa_mode=route.qa_short_circuit,
            media_status=media_status,
            profile_addon=profile.system_addon if profile.name != "default" else None,
        )

        if route.task_kind in {"image_edit", "image_gen"}:
            focused = _MEDIA_FOCUSED_TOOLS
        elif route.task_kind == "office":
            focused = _OFFICE_FOCUSED_TOOLS
        else:
            focused = None
        tools_schema = (
            None
            if route.qa_short_circuit
            else self.registry.openai_schemas(self.mode, compact=True, allow_names=focused)
        )
        final_text = ""
        last_ttft = 0.0
        last_tps = 0.0
        total_tool_calls = 0
        succeeded_tools = 0
        failed_tools: list[dict[str, str]] = []
        blocked_repeat_keys: set[tuple[str, str]] = set()
        failed_attempt_counts: dict[tuple[str, str], int] = {}

        async def _on_token(tok: str) -> None:
            await emit(AgentEvent("token", {"text": tok}))

        async def _on_thinking(tok: str) -> None:
            await emit(AgentEvent("thinking_token", {"text": tok}))

        max_turns = 1 if route.qa_short_circuit else self.cfg.app.max_agent_turns
        for step in range(max_turns):
            if self.cancel_event.is_set():
                await emit(AgentEvent("status", {"message": "Cancelled by user."}))
                break

            effective_history, was_compacted = compact_history(
                self.history,
                ctx_size=self.cfg.server.ctx_size,
                reserve_output_tokens=min(profile.max_tokens, 4096),
                keep_recent=8,
            )
            if was_compacted and step == 0:
                await emit(
                    AgentEvent(
                        "status",
                        {"message": f"Long context compacted to stay within {self.cfg.server.ctx_size} tokens."},
                    )
                )
            messages = [{"role": "system", "content": sys_prompt}, *effective_history]
            try:
                completed = await self.llm.complete_streaming(
                    model=chosen_model,
                    messages=messages,
                    tools=tools_schema,
                    on_token=_on_token,
                    on_thinking=_on_thinking,
                    temperature=profile.temperature,
                    top_p=profile.top_p,
                    repeat_penalty=profile.repeat_penalty,
                    max_tokens=profile.max_tokens,
                )
            except asyncio.CancelledError:
                await emit(AgentEvent("status", {"message": "Cancelled."}))
                break
            except Exception as exc:
                await emit(AgentEvent("error", {"error": str(exc), "model": chosen_model}))
                return {"ok": False, "error": str(exc), "model": chosen_model}

            last_ttft = completed.ttft_ms
            last_tps = completed.tokens_per_sec

            # Recover inline JSON tool calls emitted in text by small 3B models!
            if not completed.tool_calls and completed.content and not route.qa_short_circuit:
                valid_tool_names = set(self.registry.names())
                inline_calls, cleaned_text = extract_inline_tool_calls(completed.content, valid_tool_names)
                if inline_calls:
                    completed.tool_calls = inline_calls
                    completed.content = cleaned_text
                    await emit(
                        AgentEvent(
                            "tool_call_recovered",
                            {"count": len(inline_calls), "clean_text": cleaned_text},
                        )
                    )

            if completed.content:
                final_text = completed.content

            assistant_msg: dict[str, Any] = {"role": "assistant", "content": completed.content}
            if completed.tool_calls:
                assistant_msg["tool_calls"] = completed.tool_calls
            self.history.append(assistant_msg)
            if self.session_id:
                await self.store.append_message(
                    self.session_id,
                    "assistant",
                    completed.content,
                    tool_calls=completed.tool_calls or None,
                    meta={"model": chosen_model, "ttft_ms": last_ttft, "tok_s": last_tps},
                )

            if not completed.tool_calls:
                break

            # Parse tool calls; surface malformed JSON verbatim rather than swallowing!
            parsed_calls: list[tuple[str, str, dict[str, Any]]] = []
            parse_errors: list[tuple[str, str, str]] = []
            for tc in completed.tool_calls:
                cid = tc.get("id") or f"call_{step}_{len(parsed_calls)}"
                fn = tc.get("function") or {}
                name = fn.get("name", "")
                raw_args = fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                    parsed_calls.append((cid, name, args))
                    await emit(
                        AgentEvent("tool_call_preview", {"call_id": cid, "tool": name, "arguments": args})
                    )
                except json.JSONDecodeError as exc:
                    parse_errors.append((cid, name, f"Malformed tool JSON: {exc}. Raw output: {raw_args}"))

            for cid, name, err_msg in parse_errors:
                err_payload = {"ok": False, "tool": name, "error": err_msg}
                await emit(AgentEvent("error", {"error": err_msg, "tool": name, "call_id": cid}))
                tool_msg = {
                    "role": "tool",
                    "tool_call_id": cid,
                    "name": name,
                    "content": json.dumps(err_payload),
                }
                self.history.append(tool_msg)
                if self.session_id:
                    await self.store.append_message(
                        self.session_id, "tool", tool_msg["content"], tool_call_id=cid, name=name
                    )

            if parsed_calls:
                # Run pre_tool hooks + block repeated identical failed/non-retryable calls
                allowed_calls: list[tuple[str, str, dict[str, Any]]] = []
                for cid, name, args in parsed_calls:
                    call_key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
                    if call_key in blocked_repeat_keys:
                        err_msg = (
                            f"Stopped repeated failing call to `{name}` with identical arguments. "
                            "Report the previous error directly to the user instead of retrying."
                        )
                        await emit(AgentEvent("error", {"error": err_msg, "tool": name, "call_id": cid}))
                        tm = {
                            "role": "tool",
                            "tool_call_id": cid,
                            "name": name,
                            "content": json.dumps({"ok": False, "retryable": False, "error": err_msg}),
                        }
                        self.history.append(tm)
                        continue
                    h_res = await self.hooks.run("pre_tool", cwd=self.cwd, tool_name=name, payload=args)
                    blocker = next((r for r in h_res if r.blocked), None)
                    if blocker:
                        err_msg = f"Blocked by pre_tool hook `{blocker.command}`: {blocker.stderr or blocker.stdout}"
                        await emit(AgentEvent("error", {"error": err_msg, "tool": name, "call_id": cid}))
                        tm = {"role": "tool", "tool_call_id": cid, "name": name, "content": json.dumps({"ok": False, "error": err_msg})}
                        self.history.append(tm)
                        continue
                    allowed_calls.append((cid, name, args))

                audit_before = len(self.permissions.audit_log)
                results = await self.registry.execute_batch(ctx, allowed_calls) if allowed_calls else []
                total_tool_calls += len(results)

                for (_cid, name, args), res in zip(allowed_calls, results):
                    await self.hooks.run("post_tool", cwd=self.cwd, tool_name=name, payload={"ok": res.get("ok"), "args": args})
                    if res.get("ok"):
                        succeeded_tools += 1
                    else:
                        err_str = str(res.get("error") or "Tool failed")
                        failed_tools.append({"tool": name, "error": err_str})
                        call_key = (name, json.dumps(args, sort_keys=True, ensure_ascii=False))
                        failed_attempt_counts[call_key] = failed_attempt_counts.get(call_key, 0) + 1
                        inner_res = res.get("result")
                        non_retryable = isinstance(inner_res, dict) and inner_res.get("retryable") is False
                        if non_retryable or failed_attempt_counts[call_key] >= 2:
                            blocked_repeat_keys.add(call_key)
                        await self.hooks.run("on_error", cwd=self.cwd, tool_name=name, payload={"error": err_str})

                # Sync cwd back in case `set_cwd` ran
                if ctx.cwd != self.cwd:
                    self.cwd = ctx.cwd
                    if self.session_id:
                        await self.store.update_session(self.session_id, cwd=self.cwd)

                for (cid, name, args), res in zip(allowed_calls, results):
                    serialized = serialize_tool_result(res)
                    tool_msg = {
                        "role": "tool",
                        "tool_call_id": cid,
                        "name": name,
                        "content": serialized,
                    }
                    self.history.append(tool_msg)
                    if self.session_id:
                        await self.store.append_message(
                            self.session_id, "tool", serialized, tool_call_id=cid, name=name
                        )
                        await self.store.log_tool_call(
                            self.session_id, name, args, res, bool(res.get("ok")), float(res.get("dispatch_ms", 0))
                        )

                if self.session_id:
                    for entry in self.permissions.audit_log[audit_before:]:
                        await self.store.log_approval(self.session_id, entry)

        import re as _re

        # Strict factual guard: catch fabricated file/image/skill/download claims when NO tool succeeded
        app_label = self.cfg.app.name
        if succeeded_tools == 0 and _re.search(_FAKE_ACTION_CLAIM_RE, final_text, _re.IGNORECASE):
            if failed_tools:
                lines = [
                    f"\n\n[{app_label} Verification — TOOL FAILED]",
                    "The action did NOT succeed. Real tool error(s):",
                ]
                for ft in failed_tools[-3:]:
                    lines.append(f"  ✗ {ft['tool']}: {ft['error']}")
                warning = "\n".join(lines)
                err_note = "Blocked false success claim after tool failure."
            elif route.task_kind in {"image_edit", "image_gen"} or _MEDIA_CONTEXT_RE.search(user_text):
                saved_count = (
                    len(self.media_orchestrator.gallery())
                    if self.media_orchestrator and hasattr(self.media_orchestrator, "gallery")
                    else 0
                )
                media_dir = str(self.cfg.media_path) if hasattr(self.cfg, "media_path") else "media/"
                warning = (
                    f"\n\n[{app_label} Verification — ACTION NOT EXECUTED]\n"
                    "No tool actually ran in this turn, so NO file or image was edited, created, or downloaded.\n"
                    f"Real saved images in {media_dir}: {saved_count}\n"
                    "To actually edit a photo locally and save it to a specific file or folder, run:\n"
                    '  /edit <instruction> --img "C:\\full\\path\\to\\photo.jpg" --out "C:\\Users\\you\\Downloads\\edited_1.png"\n'
                    "Type /media to verify real saved files on disk."
                )
                err_note = "Blocked unverified file/image claim (0 tools ran)."
            else:
                warning = (
                    f"\n\n[{app_label} Verification — ACTION NOT EXECUTED]\n"
                    "No tool actually ran in this turn, so NO file, skill, or MCP config was modified or installed.\n"
                    "Use `/skills` to verify installed skills, `/mcp` to check MCP servers, or `/files` to inspect disk."
                )
                err_note = "Blocked unverified action claim (0 tools ran)."

            final_text = warning.lstrip()
            # Overwrite last assistant message in history so follow-up turns never build on a hallucination
            if self.history and self.history[-1].get("role") == "assistant":
                self.history[-1]["content"] = final_text
            await emit(AgentEvent("error", {"error": err_note}))
            await emit(AgentEvent("token", {"text": warning}))

        total_ms = round((time.perf_counter() - turn_t0) * 1000.0, 1)
        self.last_metrics = {
            "model": chosen_model,
            "task_kind": route.task_kind,
            "ttft_ms": last_ttft,
            "tokens_per_sec": last_tps,
            "total_ms": total_ms,
            "tool_calls": total_tool_calls,
        }
        await self.hooks.run("post_turn", cwd=self.cwd, payload=self.last_metrics)
        await emit(AgentEvent("done", self.last_metrics))
        return {"ok": True, "text": final_text, **self.last_metrics}
