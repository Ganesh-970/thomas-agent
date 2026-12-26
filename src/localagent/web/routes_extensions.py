"""REST routes for Plugins, Skills (System/Personal, GitHub/Local/ZIP), and MCPs (STDIO/Streamable HTTP)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from localagent.config import MCPServerConfig
from localagent.plugins import connect_plugin, disconnect_plugin, get_plugin_def, list_plugins
from localagent.tools.mcp_client import get_mcp_manager
from localagent.tools.skills import (
    create_skill,
    delete_skill,
    get_skill,
    install_skill_from_github,
    install_skill_from_local,
    install_skill_from_zip_bytes,
    list_installed_skills,
    personal_skills_dir,
    system_skills_dir,
)


class MCPAddBody(BaseModel):
    name: str
    transport: str = "stdio"  # stdio | http
    command: str = ""
    args: list[str] = []
    env: dict[str, str] = {}
    env_passthrough: list[str] = []
    cwd: str = ""
    url: str = ""
    headers: dict[str, str] = {}


class MCPJsonBody(BaseModel):
    raw_json: dict[str, Any]


class SkillGithubBody(BaseModel):
    url_or_repo: str
    name: str | None = None
    scope: str = "personal"


class SkillLocalBody(BaseModel):
    path: str
    name: str | None = None
    scope: str = "personal"


class SkillCreateBody(BaseModel):
    name: str
    description: str = ""
    instructions: str
    scope: str = "personal"


class PluginConnectBody(BaseModel):
    env: dict[str, str] = {}
    register_mcp: bool = True


class PluginOAuthStartBody(BaseModel):
    client_id: str = ""
    client_secret: str = ""
    open_browser: bool = True


def _save_and_register_mcp(state: Any, name: str, sc: MCPServerConfig) -> dict[str, Any]:
    clean_name = name.strip()
    if not clean_name:
        raise HTTPException(status_code=400, detail="MCP server name is required.")
    if sc.transport in {"http", "streamable_http", "streamable-http", "sse"}:
        if not sc.url.strip():
            raise HTTPException(status_code=400, detail="URL is required for Streamable HTTP transport.")
        sc.transport = "http"
    else:
        if not sc.command.strip():
            raise HTTPException(status_code=400, detail="Command is required for STDIO transport.")
        sc.transport = "stdio"

    state.cfg.mcp_servers[clean_name] = sc
    state.cfg.save()
    mgr = get_mcp_manager()
    cli = mgr.register_server(
        name=clean_name,
        command=sc.command,
        args=sc.args,
        env=sc.env,
        transport=sc.transport,
        env_passthrough=sc.env_passthrough,
        cwd=sc.cwd,
        url=sc.url,
        headers=sc.headers,
    )
    return cli.to_status()


def build_router(state: Any) -> APIRouter:
    r = APIRouter(tags=["extensions"])

    # ---------------- Plugins ----------------
    @r.get("/api/plugins")
    async def api_list_plugins(q: str = "") -> dict[str, Any]:
        return {"plugins": list_plugins(state.cfg, query=q)}

    @r.post("/api/plugins/{plugin_id}/connect")
    async def api_connect_plugin(plugin_id: str, body: PluginConnectBody) -> dict[str, Any]:
        p = get_plugin_def(plugin_id)
        if p is None:
            raise HTTPException(status_code=404, detail=f"Unknown plugin: {plugin_id}")
        res = connect_plugin(state.cfg, plugin_id, env=body.env, register_mcp=body.register_mcp)

        # Activate built-in runtime toggles immediately for seamless UX
        if p.id == "fetch":
            from localagent.tools.agent_utils import set_web_enabled

            set_web_enabled(True)
        elif p.id == "playwright":
            from localagent.tools.browser import set_browser_enabled

            set_browser_enabled(True, headless=True)

        mcp_error = ""
        mounted_tools: list[str] = []
        if res.get("mcp_name") and res["mcp_name"] in state.cfg.mcp_servers:
            sc = state.cfg.mcp_servers[res["mcp_name"]]
            mgr = get_mcp_manager()
            mgr.register_server(
                name=res["mcp_name"],
                command=sc.command,
                args=sc.args,
                env=sc.env,
                transport=sc.transport,
                env_passthrough=sc.env_passthrough,
                cwd=sc.cwd,
                url=sc.url,
                headers=sc.headers,
            )
            # If no required token is missing and CLI is present, try connecting right away!
            if res.get("ready"):
                try:
                    mounted_tools = await mgr.connect_and_mount(res["mcp_name"], state.runtime.registry)
                except Exception as exc:
                    mcp_error = str(exc)

        return {
            "ok": True,
            **res,
            "mounted_tools": mounted_tools,
            "mcp_error": mcp_error,
            "plugins": list_plugins(state.cfg),
        }

    @r.post("/api/plugins/{plugin_id}/test")
    async def api_test_plugin(plugin_id: str) -> dict[str, Any]:
        p = get_plugin_def(plugin_id)
        if p is None:
            raise HTTPException(status_code=404, detail=f"Unknown plugin: {plugin_id}")
        item = next((x for x in list_plugins(state.cfg) if x["id"] == p.id), None)
        if p.kind == "builtin":
            ok = bool(item and item.get("ready"))
            return {
                "ok": ok,
                "plugin": p.id,
                "message": (
                    f"Built-in tools ready: {', '.join(p.builtin_tools)}"
                    if ok
                    else (item.get("readiness_note") if item else "Not ready")
                ),
            }
        mgr = get_mcp_manager()
        mgr.sync_from_config(state.cfg.mcp_servers)
        if p.mcp_name and p.mcp_name in mgr.clients:
            try:
                mounted = await mgr.connect_and_mount(p.mcp_name, state.runtime.registry)
                return {
                    "ok": True,
                    "plugin": p.id,
                    "mounted_tools": mounted,
                    "message": f"Connected MCP '{p.mcp_name}' ({len(mounted)} tool(s)).",
                }
            except Exception as exc:
                return {"ok": False, "plugin": p.id, "message": str(exc)}
        return {"ok": False, "plugin": p.id, "message": f"Plugin '{p.name}' is not connected yet."}

    @r.post("/api/plugins/{plugin_id}/oauth/start")
    async def api_plugin_oauth_start(plugin_id: str, body: PluginOAuthStartBody) -> dict[str, Any]:
        from localagent.auth_flows import OAUTH_SPECS, start_browser_auth_flow

        p = get_plugin_def(plugin_id)
        if p is None:
            raise HTTPException(status_code=404, detail=f"Unknown plugin: {plugin_id}")
        spec = OAUTH_SPECS.get(p.id)
        if spec and (body.client_id.strip() or body.client_secret.strip()):
            extra_env: dict[str, str] = {}
            if body.client_id.strip():
                extra_env[spec.client_id_env] = body.client_id.strip()
            if body.client_secret.strip() and spec.client_secret_env:
                extra_env[spec.client_secret_env] = body.client_secret.strip()
            connect_plugin(state.cfg, p.id, env=extra_env, register_mcp=True)

        ps = state.cfg.plugins.get(p.id)
        flow = await start_browser_auth_flow(
            p.id,
            client_id=body.client_id.strip(),
            client_secret=body.client_secret.strip(),
            env_overrides=dict(ps.env) if ps else {},
            open_browser=body.open_browser,
        )
        return {**flow, "plugins": list_plugins(state.cfg)}

    @r.get("/api/plugins/{plugin_id}/oauth/status")
    async def api_plugin_oauth_status(plugin_id: str) -> dict[str, Any]:
        from localagent.auth_flows import get_oauth_flow_state, get_real_auth_status

        p = get_plugin_def(plugin_id)
        if p is None:
            raise HTTPException(status_code=404, detail=f"Unknown plugin: {plugin_id}")
        ps = state.cfg.plugins.get(p.id)
        flow = get_oauth_flow_state(p.id)
        auth = get_real_auth_status(p.id, dict(ps.env) if ps else {})
        if auth.get("authenticated") and flow.get("status") != "connected":
            flow = {"status": "connected", "message": auth.get("detail", "Connected")}
        return {"flow": flow, "auth": auth, "plugins": list_plugins(state.cfg)}

    @r.post("/api/plugins/{plugin_id}/disconnect")
    async def api_disconnect_plugin(plugin_id: str) -> dict[str, Any]:
        try:
            res = disconnect_plugin(state.cfg, plugin_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        if plugin_id == "fetch":
            from localagent.tools.agent_utils import set_web_enabled

            set_web_enabled(False)
        elif plugin_id == "playwright":
            from localagent.tools.browser import set_browser_enabled

            set_browser_enabled(False)
        if res.get("mcp_name"):
            await get_mcp_manager().disconnect(res["mcp_name"])
        return {"ok": True, **res, "plugins": list_plugins(state.cfg)}

    # ---------------- Skills ----------------
    @r.get("/api/skills")
    async def api_list_skills(q: str = "", scope: str = "all") -> dict[str, Any]:
        items = list_installed_skills(state.cfg, scope=scope)
        ql = q.strip().lower()
        if ql:
            items = [
                s
                for s in items
                if ql in s["name"].lower() or ql in (s.get("description") or "").lower()
            ]
        return {
            "skills": items,
            "system_dir": str(system_skills_dir(state.cfg)),
            "personal_dir": str(personal_skills_dir()),
        }

    @r.get("/api/skills/{name}")
    async def api_get_skill(name: str) -> dict[str, Any]:
        try:
            return get_skill(state.cfg, name)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @r.post("/api/skills/import/github")
    async def api_import_skill_github(body: SkillGithubBody) -> dict[str, Any]:
        if not body.url_or_repo.strip():
            raise HTTPException(status_code=400, detail="GitHub SKILL.md URL or owner/repo is required.")
        try:
            res = await install_skill_from_github(
                state.cfg,
                body.url_or_repo.strip(),
                name=body.name,
                scope=body.scope,
            )
            return {"ok": True, "skill": res}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.post("/api/skills/import/local")
    async def api_import_skill_local(body: SkillLocalBody) -> dict[str, Any]:
        if not body.path.strip():
            raise HTTPException(status_code=400, detail="Local path is required.")
        try:
            res = install_skill_from_local(
                state.cfg,
                body.path.strip(),
                name=body.name,
                scope=body.scope,
            )
            return {"ok": True, "skill": res}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.post("/api/skills/import/upload")
    async def api_import_skill_upload(
        file: UploadFile = File(...),
        name: str = Form(""),
        scope: str = Form("personal"),
    ) -> dict[str, Any]:
        data = await file.read()
        if not data:
            raise HTTPException(status_code=400, detail="Uploaded file is empty.")
        try:
            res = install_skill_from_zip_bytes(
                state.cfg,
                data,
                filename=file.filename or "skill.zip",
                name=name.strip() or None,
                scope=scope,
            )
            return {"ok": True, "skill": res}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.post("/api/skills/create")
    async def api_create_skill(body: SkillCreateBody) -> dict[str, Any]:
        if not body.name.strip():
            raise HTTPException(status_code=400, detail="Skill name is required.")
        try:
            res = create_skill(
                state.cfg,
                name=body.name,
                description=body.description,
                instructions=body.instructions,
                scope=body.scope,
            )
            return {"ok": True, "skill": res}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @r.delete("/api/skills/{name}")
    async def api_delete_skill(name: str, scope: str = "personal") -> dict[str, Any]:
        try:
            ok = delete_skill(state.cfg, name, scope=scope)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not ok:
            raise HTTPException(status_code=404, detail=f"Personal skill '{name}' not found.")
        return {"ok": True}

    # ---------------- MCPs ----------------
    @r.get("/api/mcps")
    async def api_list_mcps() -> dict[str, Any]:
        mgr = get_mcp_manager()
        mgr.sync_from_config(state.cfg.mcp_servers)
        return {"servers": mgr.status()}

    @r.post("/api/mcps")
    async def api_add_mcp(body: MCPAddBody) -> dict[str, Any]:
        sc = MCPServerConfig(
            transport=body.transport,
            command=body.command.strip(),
            args=[a for a in body.args if str(a).strip()],
            env={k.strip(): str(v) for k, v in body.env.items() if k.strip()},
            env_passthrough=[v.strip() for v in body.env_passthrough if v.strip()],
            cwd=body.cwd.strip(),
            url=body.url.strip(),
            headers={k.strip(): str(v) for k, v in body.headers.items() if k.strip()},
        )
        server = _save_and_register_mcp(state, body.name, sc)
        return {"ok": True, "server": server}

    @r.post("/api/mcps/json")
    async def api_add_mcp_json(body: MCPJsonBody) -> dict[str, Any]:
        raw = body.raw_json
        servers_map = raw.get("mcpServers") if isinstance(raw.get("mcpServers"), dict) else raw
        if not isinstance(servers_map, dict) or not servers_map:
            raise HTTPException(status_code=400, detail="Provide a JSON object with server definitions or mcpServers.")
        added: list[dict[str, Any]] = []
        for sname, cfg_obj in servers_map.items():
            if not isinstance(cfg_obj, dict):
                continue
            transport = str(cfg_obj.get("transport") or ("http" if cfg_obj.get("url") else "stdio"))
            sc = MCPServerConfig(
                transport=transport,
                command=str(cfg_obj.get("command") or ""),
                args=[str(x) for x in (cfg_obj.get("args") or [])],
                env={str(k): str(v) for k, v in (cfg_obj.get("env") or {}).items()},
                env_passthrough=[str(x) for x in (cfg_obj.get("env_passthrough") or cfg_obj.get("envPassthrough") or [])],
                cwd=str(cfg_obj.get("cwd") or ""),
                url=str(cfg_obj.get("url") or ""),
                headers={str(k): str(v) for k, v in (cfg_obj.get("headers") or {}).items()},
            )
            added.append(_save_and_register_mcp(state, str(sname), sc))
        if not added:
            raise HTTPException(status_code=400, detail="No valid MCP server entries found in JSON.")
        return {"ok": True, "servers": added}

    @r.post("/api/mcps/{name}/connect")
    async def api_connect_mcp(name: str) -> dict[str, Any]:
        mgr = get_mcp_manager()
        mgr.sync_from_config(state.cfg.mcp_servers)
        if name not in mgr.clients:
            raise HTTPException(status_code=404, detail=f"MCP server '{name}' not found.")
        try:
            mounted = await mgr.connect_and_mount(name, state.runtime.registry)
            return {"ok": True, "name": name, "mounted_tools": mounted, "servers": mgr.status()}
        except Exception as exc:
            return {"ok": False, "name": name, "error": str(exc), "servers": mgr.status()}

    @r.post("/api/mcps/{name}/disconnect")
    async def api_disconnect_mcp(name: str) -> dict[str, Any]:
        ok = await get_mcp_manager().disconnect(name)
        if not ok:
            raise HTTPException(status_code=404, detail=f"MCP server '{name}' not found.")
        return {"ok": True, "name": name, "servers": get_mcp_manager().status()}

    @r.delete("/api/mcps/{name}")
    async def api_delete_mcp(name: str) -> dict[str, Any]:
        await get_mcp_manager().unregister_server(name, state.runtime.registry)
        if name in state.cfg.mcp_servers:
            del state.cfg.mcp_servers[name]
            state.cfg.save()
        return {"ok": True, "servers": get_mcp_manager().status()}

    return r
