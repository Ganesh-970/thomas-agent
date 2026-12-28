"""Unified FastAPI router exposing Thomas Agent OS services (Phases 1–7 + Terminal + Settings)."""

from __future__ import annotations

import asyncio
import re
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from localagent.os.computer_use import ComputerUseService
from localagent.os.hardware_optimizer import compute_model_compatibility, get_full_hardware_report
from localagent.os.knowledge_brain import KnowledgeBrainService
from localagent.os.marketplace import SkillsMarketplaceService, validate_skill_package
from localagent.os.multi_agent import SPECIALIST_AGENTS, MultiAgentCoordinator
from localagent.os.pr_reviewer import (
    PRReviewerService,
    detect_github_remote,
    fetch_github_pr_diff,
    get_local_git_diff,
    list_github_prs,
)
from localagent.os.project_builder import ProjectBuilderService


def _conn(state: Any):
    return state.runtime.store._require()


# ---------------- Request Models ----------------
class BuilderCreateBody(BaseModel):
    name: str
    description: str
    target_dir: str | None = None


class BuilderControlBody(BaseModel):
    action: str  # pause | cancel | resume


class ReviewDiffBody(BaseModel):
    repo: str = "local"
    title: str = "Local Diff Review"
    diff_text: str = ""
    pr_number: int | None = None


class KBCollectionBody(BaseModel):
    name: str
    description: str = ""


class KBSearchBody(BaseModel):
    query: str
    collection_id: str | None = None
    top_k: int = 8


class MARunBody(BaseModel):
    goal: str
    token_budget: int = 64000


class MACustomRunBody(BaseModel):
    goal: str
    nodes: list[dict[str, Any]]  # [{key, role, title, depends_on, owned_files}]
    token_budget: int = 64000


class MemoryCreateBody(BaseModel):
    key: str
    value: str
    project: str | None = None
    tags: list[str] = []
    importance: float = 0.6


class MemoryUpdateBody(BaseModel):
    value: str | None = None
    tags: list[str] | None = None
    importance: float | None = None


class MemoryRetrieveBody(BaseModel):
    prompt: str
    project: str | None = None
    limit: int = 5


class PromptInspectBody(BaseModel):
    text: str


class ScopeCheckBody(BaseModel):
    tool_name: str
    policy: dict[str, str] = {}


class RouterSelectBody(BaseModel):
    task_kind: str = "coding"
    complexity: int = 1


class SettingsImportBody(BaseModel):
    settings: dict[str, Any]


class MAExecuteBody(BaseModel):
    live: bool = False


class CUCreateBody(BaseModel):
    goal: str
    consent_granted: bool = False


class CUConsentBody(BaseModel):
    granted: bool


class CUStatusBody(BaseModel):
    status: str  # active | paused | stopped | completed


class CUActionBody(BaseModel):
    action_type: str
    params: dict[str, Any] = {}
    approved: bool = False


class MarketplaceInstallBody(BaseModel):
    name: str
    description: str
    instructions: str
    version: str = "1.0.0"
    author: str = "local"
    license: str = "MIT"
    category: str = "Automation"
    permissions: list[str] = []


class MarketplaceDisableBody(BaseModel):
    disabled: bool


class TerminalRunBody(BaseModel):
    command: str
    confirm_destructive: bool = False


class SettingsUpdateBody(BaseModel):
    app_name: str | None = None
    default_mode: str | None = None
    auto_approve: bool | None = None
    ctx_size: int | None = None
    gpu_layers: int | None = None
    provider_preset: str | None = None  # llama-swap | ollama | lmstudio
    base_url: str | None = None


def build_router(state: Any) -> APIRouter:
    r = APIRouter(prefix="/api/os", tags=["os"])

    # ---------------- Phase 1: Project Builder ----------------
    def _builder() -> ProjectBuilderService:
        return ProjectBuilderService(_conn(state), state.cfg.data_path / "generated_projects")

    @r.get("/builder/projects")
    async def builder_list() -> dict[str, Any]:
        return {"projects": await _builder().list_projects()}

    @r.post("/builder/projects")
    async def builder_create(body: BuilderCreateBody) -> dict[str, Any]:
        if not body.name.strip() or not body.description.strip():
            raise HTTPException(status_code=400, detail="Project name and description are required.")
        proj = await _builder().create_project(body.name, body.description, body.target_dir)
        return {"ok": True, "project": proj}

    @r.get("/builder/projects/{project_id}")
    async def builder_get(project_id: str) -> dict[str, Any]:
        try:
            return {"project": await _builder().get_project(project_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.post("/builder/projects/{project_id}/run")
    async def builder_run(project_id: str, checkpoint: bool = False) -> dict[str, Any]:
        try:
            proj = await _builder().execute_project(project_id, checkpoint_mode=checkpoint)
            return {"ok": True, "project": proj}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.post("/builder/projects/{project_id}/approve")
    async def builder_approve(project_id: str) -> dict[str, Any]:
        """Approve the awaiting checkpoint and execute the next stage."""
        try:
            proj = await _builder().execute_project(project_id, checkpoint_mode=True)
            return {"ok": True, "project": proj}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.post("/builder/projects/{project_id}/control")
    async def builder_control(project_id: str, body: BuilderControlBody) -> dict[str, Any]:
        svc = _builder()
        svc.set_control(project_id, body.action)
        if body.action == "resume":
            proj = await svc.execute_project(project_id)
            return {"ok": True, "project": proj}
        return {"ok": True, "action": body.action}

    # ---------------- Phase 2: GitHub PR Reviewer ----------------
    def _reviewer() -> PRReviewerService:
        return PRReviewerService(_conn(state), state.cfg.data_path / "pr_backups")

    @r.get("/reviewer/meta")
    async def reviewer_meta() -> dict[str, Any]:
        remote = await detect_github_remote(state.runtime.cwd)
        prs = await list_github_prs(state.runtime.cwd)
        reviews = await _reviewer().list_reviews()
        return {"remote_url": remote, "prs": prs, "reviews": reviews}

    @r.post("/reviewer/analyze")
    async def reviewer_analyze(body: ReviewDiffBody) -> dict[str, Any]:
        diff_text = body.diff_text.strip()
        if not diff_text and body.pr_number:
            try:
                diff_text = await fetch_github_pr_diff(state.runtime.cwd, body.pr_number)
            except Exception as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not diff_text:
            diff_text = await get_local_git_diff(state.runtime.cwd)
        if not diff_text:
            raise HTTPException(status_code=400, detail="No diff provided and local working tree is clean.")
        rev = await _reviewer().review_diff(
            repo=body.repo or "local",
            title=body.title or (f"PR #{body.pr_number}" if body.pr_number else "Local Diff Review"),
            diff_text=diff_text,
            pr_number=body.pr_number,
        )
        return {"ok": True, "review": rev}

    @r.get("/reviewer/reviews/{review_id}")
    async def reviewer_get(review_id: str) -> dict[str, Any]:
        try:
            return {"review": await _reviewer().get_review(review_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.post("/reviewer/findings/{finding_id}/apply")
    async def reviewer_apply(finding_id: str) -> dict[str, Any]:
        try:
            return await _reviewer().apply_finding_patch(finding_id, state.runtime.cwd)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.post("/reviewer/findings/{finding_id}/revert")
    async def reviewer_revert(finding_id: str) -> dict[str, Any]:
        try:
            return await _reviewer().revert_finding_patch(finding_id, state.runtime.cwd)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------------- Phase 3: Personal Knowledge Brain ----------------
    def _brain() -> KnowledgeBrainService:
        return KnowledgeBrainService(_conn(state))

    @r.get("/brain/collections")
    async def brain_collections() -> dict[str, Any]:
        return {"collections": await _brain().list_collections()}

    @r.post("/brain/collections")
    async def brain_create_collection(body: KBCollectionBody) -> dict[str, Any]:
        if not body.name.strip():
            raise HTTPException(status_code=400, detail="Collection name is required.")
        try:
            return {"ok": True, "collection": await _brain().create_collection(body.name, body.description)}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.get("/brain/documents")
    async def brain_docs(collection_id: str = "") -> dict[str, Any]:
        return {"documents": await _brain().list_documents(collection_id or None)}

    @r.post("/brain/upload")
    async def brain_upload(
        file: UploadFile = File(...),
        collection_id: str = Form("personal-docs"),
    ) -> dict[str, Any]:
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Empty file.")
        try:
            res = await _brain().ingest_bytes(collection_id, file.filename or "document.txt", data)
            return {"ok": True, **res}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.delete("/brain/documents/{document_id}")
    async def brain_delete_doc(document_id: str) -> dict[str, Any]:
        ok = await _brain().delete_document(document_id)
        return {"ok": ok}

    @r.post("/brain/search")
    async def brain_search(body: KBSearchBody) -> dict[str, Any]:
        return await _brain().search(body.query, collection_id=body.collection_id, top_k=body.top_k)

    @r.post("/brain/ask")
    async def brain_ask(body: KBSearchBody) -> dict[str, Any]:
        found = await _brain().search(body.query, collection_id=body.collection_id, top_k=min(body.top_k, 6))
        if not found.get("found"):
            return {
                "found": False,
                "answer": found.get("answer_note") or "Could not find relevant information in your Knowledge Brain.",
                "citations": [],
            }
        citations = [
            {"citation": r["citation"], "score": r["score"], "snippet": r["snippet"][:260]}
            for r in found["results"]
        ]
        # Grounded local summary from retrieved passages (zero hallucination)
        lines = [f"Found {len(citations)} relevant passage(s) for \"{body.query}\":"]
        for i, c in enumerate(citations, start=1):
            lines.append(f"{i}. **{c['citation']}** — {c['snippet'].replace(chr(10), ' ')[:220]}")
        return {"found": True, "answer": "\n".join(lines), "citations": citations}

    # ---------------- Phase 4: Hardware & Model Optimizer ----------------
    @r.get("/hardware/report")
    async def hardware_report() -> dict[str, Any]:
        return await asyncio.to_thread(get_full_hardware_report, str(state.cfg.models_path))

    @r.get("/hardware/compatibility")
    async def hardware_compatibility() -> dict[str, Any]:
        from localagent.hardware import probe_hardware
        from localagent.server.config_gen import load_catalog

        hw = await asyncio.to_thread(probe_hardware)
        catalog = load_catalog(state.cfg)
        return {
            "hardware": hw.to_dict(),
            "models": compute_model_compatibility(hw, catalog.get("llm_models", [])),
        }

    # ---------------- Phase 5: Multi-Agent Collaboration ----------------
    def _ma() -> MultiAgentCoordinator:
        return MultiAgentCoordinator(_conn(state))

    @r.get("/multiagent/agents")
    async def ma_agents() -> dict[str, Any]:
        return {"agents": SPECIALIST_AGENTS, "runs": await _ma().list_runs()}

    @r.post("/multiagent/runs")
    async def ma_create(body: MARunBody) -> dict[str, Any]:
        if not body.goal.strip():
            raise HTTPException(status_code=400, detail="Goal is required.")
        run = await _ma().create_run(body.goal, token_budget=body.token_budget)
        return {"ok": True, "run": run}

    @r.post("/multiagent/custom-run")
    async def ma_custom_run(body: MACustomRunBody) -> dict[str, Any]:
        if not body.nodes:
            raise HTTPException(status_code=400, detail="Provide at least one workflow node.")
        run = await _ma().create_run(body.goal or "Custom workflow", token_budget=body.token_budget, custom_tasks=body.nodes)
        done = await _ma().execute_run(run["id"])
        return {"ok": True, "run": done}

    @r.get("/multiagent/runs/{run_id}")
    async def ma_get(run_id: str) -> dict[str, Any]:
        try:
            return {"run": await _ma().get_run(run_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.post("/multiagent/runs/{run_id}/execute")
    async def ma_execute(run_id: str, body: MAExecuteBody | None = None) -> dict[str, Any]:
        use_live = bool(body and body.live)
        exec_fn = None
        if use_live:
            from localagent.runtime.subagents import run_subagent_task

            role_map = {"developer": "coder", "security": "reviewer"}

            async def _live_exec(task: dict[str, Any]) -> dict[str, Any]:
                ctx = state.runtime._make_tool_ctx(state.emit_event)
                return await run_subagent_task(
                    ctx,
                    role=role_map.get(task["agent_role"], task["agent_role"]),
                    task=task["title"],
                )

            exec_fn = _live_exec
        try:
            return {"ok": True, "run": await _ma().execute_run(run_id, executor_fn=exec_fn)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.post("/multiagent/runs/{run_id}/cancel")
    async def ma_cancel(run_id: str) -> dict[str, Any]:
        _ma().cancel_run(run_id)
        return {"ok": True}

    # ---------------- Phase 6: Computer Use ----------------
    def _cu() -> ComputerUseService:
        return ComputerUseService(_conn(state), state.cfg.data_path / "screenshots")

    @r.get("/computer/sessions")
    async def cu_list() -> dict[str, Any]:
        return {"sessions": await _cu().list_sessions()}

    @r.post("/computer/sessions")
    async def cu_create(body: CUCreateBody) -> dict[str, Any]:
        return {"ok": True, "session": await _cu().create_session(body.goal, body.consent_granted)}

    @r.get("/computer/sessions/{session_id}")
    async def cu_get(session_id: str) -> dict[str, Any]:
        try:
            return {"session": await _cu().get_session(session_id)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.post("/computer/sessions/{session_id}/consent")
    async def cu_consent(session_id: str, body: CUConsentBody) -> dict[str, Any]:
        return {"ok": True, "session": await _cu().set_consent(session_id, body.granted)}

    @r.post("/computer/sessions/{session_id}/status")
    async def cu_status(session_id: str, body: CUStatusBody) -> dict[str, Any]:
        try:
            return {"ok": True, "session": await _cu().set_status(session_id, body.status)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.post("/computer/sessions/{session_id}/action")
    async def cu_action(session_id: str, body: CUActionBody) -> dict[str, Any]:
        return await _cu().record_and_execute(session_id, body.action_type, body.params, approved=body.approved)

    # ---------------- Phase 7: Community Skills Marketplace ----------------
    def _mkt() -> SkillsMarketplaceService:
        return SkillsMarketplaceService(_conn(state), state.cfg)

    @r.get("/marketplace/skills")
    async def mkt_list(q: str = "", category: str = "") -> dict[str, Any]:
        return await _mkt().list_marketplace(query=q, category=category)

    @r.get("/marketplace/discover")
    async def mkt_discover() -> dict[str, Any]:
        """Return installed + discoverable skill catalog with version metadata and security scan status."""
        data = await _mkt().list_marketplace()
        installed_names = {s["slug"] for s in data["skills"]}
        featured = [
            {"slug": "pr-reviewer", "name": "PR Reviewer", "category": "Coding", "version": "1.0.0", "description": "Structured pull request bug, security & patch review."},
            {"slug": "csv-analyst", "name": "CSV Analyst", "category": "Data Science", "version": "1.0.0", "description": "Statistical summaries, anomaly detection & reports."},
            {"slug": "pdf-summarizer", "name": "PDF Summarizer", "category": "Research", "version": "1.0.0", "description": "Executive summaries with exact page citations."},
            {"slug": "fastapi-builder", "name": "FastAPI Builder", "category": "Coding", "version": "1.0.0", "description": "Production FastAPI + SQLite + pytest scaffolding."},
            {"slug": "security-reviewer", "name": "Security Reviewer", "category": "Security", "version": "1.0.0", "description": "Local secret, injection & path-traversal audit."},
            {"slug": "deep-research", "name": "Deep Research", "category": "Research", "version": "1.0.0", "description": "Multi-step evidence synthesis with citations."},
        ]
        for f in featured:
            f["installed"] = f["slug"] in installed_names
        return {"categories": data["categories"], "featured": featured, "installed_count": len(data["skills"])}

    @r.post("/marketplace/validate")
    async def mkt_validate(body: MarketplaceInstallBody) -> dict[str, Any]:
        md = f"---\nname: {body.name}\ndescription: {body.description}\n---\n\n{body.instructions}\n"
        return validate_skill_package(md)

    @r.post("/marketplace/install")
    async def mkt_install(body: MarketplaceInstallBody) -> dict[str, Any]:
        try:
            return await _mkt().install_validated_skill(
                name=body.name,
                description=body.description,
                instructions=body.instructions,
                version=body.version,
                author=body.author,
                license_name=body.license,
                category=body.category,
                permissions=body.permissions,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.post("/marketplace/skills/{slug}/disable")
    async def mkt_disable(slug: str, body: MarketplaceDisableBody) -> dict[str, Any]:
        return await _mkt().set_disabled(slug, body.disabled)

    @r.post("/marketplace/skills/{slug}/rollback")
    async def mkt_rollback(slug: str) -> dict[str, Any]:
        try:
            return await _mkt().rollback(slug)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.delete("/marketplace/skills/{slug}")
    async def mkt_uninstall(slug: str) -> dict[str, Any]:
        return await _mkt().uninstall(slug)

    # ---------------- Integrated Terminal ----------------
    @r.post("/terminal/run")
    async def terminal_run(body: TerminalRunBody) -> dict[str, Any]:
        cmd = body.command.strip()
        if not cmd:
            raise HTTPException(status_code=400, detail="Command is empty.")
        # Block destructive commands unless explicitly confirmed
        for pat in state.cfg.permissions.destructive_patterns:
            if re.search(pat, cmd) and not body.confirm_destructive:
                raise HTTPException(
                    status_code=403,
                    detail="Destructive command blocked. Confirm explicitly to proceed.",
                )
        proc = await asyncio.create_subprocess_shell(
            cmd,
            cwd=str(state.runtime.cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(proc.communicate(), timeout=30.0)
        except TimeoutError:
            proc.kill()
            return {"ok": False, "returncode": -1, "stdout": "", "stderr": "Command timed out after 30s."}
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": out.decode("utf-8", errors="replace")[:20000],
            "stderr": err.decode("utf-8", errors="replace")[:20000],
            "cwd": str(state.runtime.cwd),
        }

    # ---------------- Local LLM Provider Presets (llama-swap / Ollama / LM Studio) ----------------
    @r.get("/providers")
    async def list_providers() -> dict[str, Any]:
        import httpx

        presets = [
            {"id": "llama-swap", "name": "llama-swap (default)", "base_url": "http://127.0.0.1:8090/v1", "health_url": "http://127.0.0.1:8090/health"},
            {"id": "ollama", "name": "Ollama", "base_url": "http://127.0.0.1:11434/v1", "health_url": "http://127.0.0.1:11434/api/tags"},
            {"id": "lmstudio", "name": "LM Studio", "base_url": "http://127.0.0.1:1234/v1", "health_url": "http://127.0.0.1:1234/v1/models"},
        ]
        results = []
        async with httpx.AsyncClient(timeout=1.0) as client:
            for p in presets:
                online = False
                try:
                    resp = await client.get(p["health_url"])
                    online = resp.status_code < 500
                except Exception:
                    online = False
                results.append({**p, "online": online, "active": state.cfg.server.base_url.rstrip("/") == p["base_url"].rstrip("/")})
        return {"active_base_url": state.cfg.server.base_url, "providers": results}

    # ---------------- Autonomous Self-Verification Demo ----------------
    @r.get("/demo/trace")
    async def get_demo_trace() -> dict[str, Any]:
        import json

        tf = state.cfg.project_root / "docs" / "demo_run_trace.json"
        if not tf.is_file():
            return {"ok": False, "message": "No recorded demo trace yet. Run POST /api/os/demo/run."}
        return json.loads(tf.read_text(encoding="utf-8"))

    @r.post("/demo/run")
    async def run_demo_now() -> dict[str, Any]:
        import importlib.util

        script = state.cfg.project_root / "scripts" / "run_autonomous_demo.py"
        if not script.is_file():
            raise HTTPException(status_code=404, detail="scripts/run_autonomous_demo.py not found.")
        spec = importlib.util.spec_from_file_location("run_autonomous_demo", str(script))
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        trace = await mod.run_live_demo()
        return trace

    # ---------------- Advanced Persistent Memory v2 ----------------
    def _mem():
        from localagent.memory_v2 import MemoryServiceV2

        return MemoryServiceV2(_conn(state))

    @r.get("/memory")
    async def mem_list(project: str = "", q: str = "") -> dict[str, Any]:
        return {"memories": await _mem().list_memories(project=project or None, query=q)}

    @r.post("/memory")
    async def mem_create(body: MemoryCreateBody) -> dict[str, Any]:
        return {"ok": True, "memory": await _mem().remember(body.key, body.value, project=body.project, tags=body.tags, importance=body.importance)}

    @r.put("/memory/{memory_id}")
    async def mem_update(memory_id: str, body: MemoryUpdateBody) -> dict[str, Any]:
        try:
            return {"ok": True, "memory": await _mem().update(memory_id, value=body.value, tags=body.tags, importance=body.importance)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.delete("/memory/{memory_id}")
    async def mem_delete(memory_id: str) -> dict[str, Any]:
        return {"ok": await _mem().forget(memory_id)}

    @r.delete("/memory/project/{project}")
    async def mem_forget_project(project: str) -> dict[str, Any]:
        try:
            deleted = await _mem().forget_project(project)
            return {"ok": True, "deleted": deleted}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.post("/memory/retrieve")
    async def mem_retrieve(body: MemoryRetrieveBody) -> dict[str, Any]:
        return {"memories": await _mem().retrieve_relevant(body.prompt, project=body.project, limit=body.limit)}

    # ---------------- Evaluation Suite ----------------
    @r.get("/evals/report")
    async def evals_report() -> dict[str, Any]:
        import json

        fp = state.cfg.project_root / "docs" / "eval_results.json"
        if not fp.is_file():
            return {"ok": False, "message": "No evaluation report yet. POST /api/os/evals/run."}
        return json.loads(fp.read_text(encoding="utf-8"))

    @r.post("/evals/run")
    async def evals_run() -> dict[str, Any]:
        from localagent.evals import run_evaluation_suite

        return await run_evaluation_suite()

    # ---------------- Security Hardening & Audit Log ----------------
    @r.get("/security/audit-log")
    async def sec_audit_log(limit: int = 50) -> dict[str, Any]:
        from localagent.security_hardening import AuditLogger

        return {"entries": AuditLogger(state.cfg.data_path / "audit.jsonl").tail(limit=limit)}

    @r.post("/security/inspect-prompt")
    async def sec_inspect_prompt(body: PromptInspectBody) -> dict[str, Any]:
        from localagent.security_hardening import inspect_untrusted_text

        return inspect_untrusted_text(body.text)

    @r.post("/security/scope-check")
    async def sec_scope_check(body: ScopeCheckBody) -> dict[str, Any]:
        from localagent.security_hardening import check_tool_scope

        return check_tool_scope(body.tool_name, body.policy or None)

    # ---------------- Smarter Model Router ----------------
    @r.post("/router/select")
    async def router_select(body: RouterSelectBody) -> dict[str, Any]:
        from localagent.hardware import probe_hardware
        from localagent.smart_router import SmartModelRouter

        hw = await asyncio.to_thread(probe_hardware)
        return SmartModelRouter().select_model(hw, task_kind=body.task_kind, complexity=body.complexity)

    # ---------------- Settings Import / Export & Version Check ----------------
    @r.get("/settings/export")
    async def settings_export() -> dict[str, Any]:
        return {
            "app": state.cfg.app.model_dump(),
            "server": {
                "host": state.cfg.server.host,
                "swap_port": state.cfg.server.swap_port,
                "web_port": state.cfg.server.web_port,
                "base_url": state.cfg.server.base_url,
                "ctx_size": state.cfg.server.ctx_size,
                "gpu_layers": state.cfg.server.gpu_layers,
            },
            "models": state.cfg.models.model_dump(),
        }

    @r.post("/settings/import")
    async def settings_import(body: SettingsImportBody) -> dict[str, Any]:
        s = body.settings
        if isinstance(s.get("app"), dict):
            if s["app"].get("name"):
                state.cfg.app.name = str(s["app"]["name"]).strip()
            if s["app"].get("default_mode") in {"normal", "plan"}:
                state.cfg.app.default_mode = s["app"]["default_mode"]
        if isinstance(s.get("server"), dict):
            bu = str(s["server"].get("base_url") or "")
            if bu:
                if not bu.startswith(("http://127.0.0.1", "http://localhost", "http://[::1]")):
                    raise HTTPException(status_code=400, detail="Imported base_url must be loopback only.")
                state.cfg.server.base_url = bu
            if s["server"].get("ctx_size"):
                state.cfg.server.ctx_size = max(1024, int(s["server"]["ctx_size"]))
            if s["server"].get("gpu_layers") is not None:
                state.cfg.server.gpu_layers = max(0, int(s["server"]["gpu_layers"]))
        state.cfg.save()
        return {"ok": True, "settings": await settings_export()}

    @r.get("/version")
    async def os_version() -> dict[str, Any]:
        return {"version": "0.3.0", "repo": "https://github.com/Ganesh-970/thomas-agent"}

    # ---------------- Settings ----------------
    @r.get("/settings")
    async def get_settings() -> dict[str, Any]:
        return {
            "app": state.cfg.app.model_dump(),
            "server": {
                "host": state.cfg.server.host,
                "swap_port": state.cfg.server.swap_port,
                "web_port": state.cfg.server.web_port,
                "base_url": state.cfg.server.base_url,
                "ctx_size": state.cfg.server.ctx_size,
                "gpu_layers": state.cfg.server.gpu_layers,
            },
            "models": state.cfg.models.model_dump(),
            "cwd": str(state.runtime.cwd),
        }

    @r.post("/settings")
    async def update_settings(body: SettingsUpdateBody) -> dict[str, Any]:
        preset_urls = {
            "llama-swap": "http://127.0.0.1:8090/v1",
            "ollama": "http://127.0.0.1:11434/v1",
            "lmstudio": "http://127.0.0.1:1234/v1",
        }
        if body.app_name:
            state.cfg.app.name = body.app_name.strip()
        if body.default_mode in {"normal", "plan"}:
            state.cfg.app.default_mode = body.default_mode
            state.runtime.set_mode(body.default_mode)
        if body.auto_approve is not None:
            state.cfg.app.auto_approve = body.auto_approve
            state.runtime.permissions.auto_approve = body.auto_approve
        if body.ctx_size and body.ctx_size >= 1024:
            state.cfg.server.ctx_size = int(body.ctx_size)
        if body.gpu_layers is not None and body.gpu_layers >= 0:
            state.cfg.server.gpu_layers = int(body.gpu_layers)
        if body.provider_preset and body.provider_preset in preset_urls:
            state.cfg.server.base_url = preset_urls[body.provider_preset]
        elif body.base_url:
            bu = body.base_url.strip()
            if not bu.startswith(("http://127.0.0.1", "http://localhost", "http://[::1]")):
                raise HTTPException(status_code=400, detail="Only loopback URLs (127.0.0.1 / localhost / ::1) are allowed.")
            state.cfg.server.base_url = bu
        state.cfg.save()
        return await get_settings()

    return r
