"""Claude Code-style reusable skills system (local SKILL.md + explicit GitHub skill installer)."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from localagent.config import LocalAgentConfig
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


def skills_dir(cfg: LocalAgentConfig) -> Path:
    d = cfg.project_root / "skills"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta: dict[str, str] = {}
    for line in parts[1].splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    return meta, parts[2].strip()


def list_installed_skills(cfg: LocalAgentConfig) -> list[dict[str, Any]]:
    root = skills_dir(cfg)
    out: list[dict[str, Any]] = []
    for skill_md in sorted(root.rglob("SKILL.md")):
        try:
            text = skill_md.read_text(encoding="utf-8", errors="replace")
            meta, _ = _parse_frontmatter(text)
            out.append(
                {
                    "name": meta.get("name") or skill_md.parent.name,
                    "description": meta.get("description", ""),
                    "path": str(skill_md),
                }
            )
        except OSError:
            continue
    return out


def normalize_github_skill_url(url_or_repo: str) -> tuple[str, str]:
    """Convert a GitHub repo/blob/tree URL or `owner/repo` into a raw SKILL.md download URL."""
    s = url_or_repo.strip()
    if s.startswith("https://raw.githubusercontent.com/"):
        slug = Path(urlparse(s).path).parent.name or "imported-skill"
        return s, slug

    if "github.com/" in s:
        parsed = urlparse(s)
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) >= 2:
            owner, repo = parts[0], parts[1].removesuffix(".git")
            if len(parts) >= 4 and parts[2] in {"blob", "tree"}:
                branch = parts[3]
                sub = "/".join(parts[4:])
                if sub.endswith(".md"):
                    return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{sub}", Path(sub).parent.name or repo
                path = f"{sub}/SKILL.md" if sub else "SKILL.md"
                return f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}", Path(sub).name or repo
            return f"https://raw.githubusercontent.com/{owner}/{repo}/main/SKILL.md", repo

    m = re.match(r"^([\w.-]+)/([\w.-]+)$", s)
    if m:
        owner, repo = m.group(1), m.group(2)
        return f"https://raw.githubusercontent.com/{owner}/{repo}/main/SKILL.md", repo

    raise ValueError(f"Unrecognized GitHub skill URL or repo: {url_or_repo}")


async def install_skill_from_github(
    cfg: LocalAgentConfig,
    url_or_repo: str,
    name: str | None = None,
) -> dict[str, Any]:
    """Explicitly fetch a SKILL.md from GitHub and store it locally under skills/<name>/SKILL.md."""
    raw_url, inferred_name = normalize_github_skill_url(url_or_repo)
    skill_name = re.sub(r"[^a-zA-Z0-9._-]+", "-", (name or inferred_name).strip()).strip("-") or "skill"

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(raw_url)
        if resp.status_code == 404 and "/main/" in raw_url:
            resp = await client.get(raw_url.replace("/main/", "/master/", 1))
        if resp.status_code != 200:
            raise RuntimeError(f"Could not fetch skill from {raw_url} (HTTP {resp.status_code})")
        content = resp.text

    dest_dir = skills_dir(cfg) / skill_name
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file = dest_dir / "SKILL.md"
    await asyncio.to_thread(dest_file.write_text, content, encoding="utf-8")
    meta, _ = _parse_frontmatter(content)
    return {
        "name": meta.get("name") or skill_name,
        "description": meta.get("description", ""),
        "path": str(dest_file),
        "source_url": raw_url,
        "bytes": len(content.encode("utf-8")),
    }


async def tool_list_skills(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {"skills": list_installed_skills(ctx.cfg), "skills_dir": str(skills_dir(ctx.cfg))}


async def tool_load_skill(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    target_name = str(args["name"]).strip().lower()
    for s in list_installed_skills(ctx.cfg):
        if s["name"].lower() == target_name or Path(s["path"]).parent.name.lower() == target_name:
            text = Path(s["path"]).read_text(encoding="utf-8", errors="replace")
            meta, body = _parse_frontmatter(text)
            return {
                "name": s["name"],
                "description": meta.get("description", ""),
                "path": s["path"],
                "instructions": body[:16000],
            }
    raise FileNotFoundError(f"Skill '{args['name']}' not found in {skills_dir(ctx.cfg)}.")


async def tool_install_skill(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    url = str(args["url_or_repo"])
    name = args.get("name")
    decision = await ctx.permissions.request_approval(
        tool_name="install_skill_from_github",
        summary=f"Download SKILL.md from GitHub: {url}",
        preview=f"Source: {url}\nDestination: {skills_dir(ctx.cfg)}",
        preview_kind="command",
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}
    res = await install_skill_from_github(ctx.cfg, url, name=name)
    res["approved"] = True
    return res


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="list_skills",
            description="List locally installed SKILL.md skills.",
            parameters={"type": "object", "properties": {}},
            handler=tool_list_skills,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="load_skill",
            description="Load a local skill's SKILL.md instructions.",
            parameters={
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
            handler=tool_load_skill,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="install_skill_from_github",
            description="Explicitly download and adapt a SKILL.md from a GitHub repo or URL.",
            parameters={
                "type": "object",
                "properties": {
                    "url_or_repo": {"type": "string"},
                    "name": {"type": "string"},
                },
                "required": ["url_or_repo"],
            },
            handler=tool_install_skill,
            read_only=False,
            parallel_safe=False,
        )
    )
