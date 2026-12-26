"""Reusable skills system (System + Personal SKILL.md, GitHub/local/ZIP import, create/delete)."""

from __future__ import annotations

import asyncio
import io
import re
import shutil
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from localagent.config import LocalAgentConfig
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


def system_skills_dir(cfg: LocalAgentConfig) -> Path:
    d = cfg.project_root / "skills"
    d.mkdir(parents=True, exist_ok=True)
    return d


def personal_skills_dir() -> Path:
    d = Path.home() / ".thomas-agent" / "skills"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def skills_dir(cfg: LocalAgentConfig) -> Path:
    """Default system skills dir (kept for backward compatibility)."""
    return system_skills_dir(cfg)


def _slugify(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip()).strip("-") or "skill"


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


def _scan_dir(root: Path, scope: str) -> list[dict[str, Any]]:
    if not root.exists():
        return []
    out: list[dict[str, Any]] = []
    for skill_md in sorted(root.rglob("SKILL.md")):
        try:
            text = skill_md.read_text(encoding="utf-8", errors="replace")
            meta, body = _parse_frontmatter(text)
            out.append(
                {
                    "name": meta.get("name") or skill_md.parent.name,
                    "description": meta.get("description", ""),
                    "scope": scope,
                    "path": str(skill_md),
                    "bytes": len(text.encode("utf-8")),
                    "instructions": body[:16000],
                }
            )
        except OSError:
            continue
    return out


def list_installed_skills(cfg: LocalAgentConfig, scope: str | None = None) -> list[dict[str, Any]]:
    """List installed skills across system (<project_root>/skills) and personal (~/.thomas-agent/skills)."""
    s = (scope or "all").lower().strip()
    out: list[dict[str, Any]] = []
    if s in {"all", "system"}:
        out.extend(_scan_dir(system_skills_dir(cfg), "system"))
    if s in {"all", "personal"}:
        out.extend(_scan_dir(personal_skills_dir(), "personal"))
    return out


def _target_root(cfg: LocalAgentConfig, scope: str) -> Path:
    return system_skills_dir(cfg) if scope.lower() == "system" else personal_skills_dir()


def get_skill(cfg: LocalAgentConfig, name: str) -> dict[str, Any]:
    target = name.strip().lower()
    for s in list_installed_skills(cfg):
        if s["name"].lower() == target or Path(s["path"]).parent.name.lower() == target:
            text = Path(s["path"]).read_text(encoding="utf-8", errors="replace")
            meta, body = _parse_frontmatter(text)
            return {
                "name": s["name"],
                "description": meta.get("description", ""),
                "scope": s["scope"],
                "path": s["path"],
                "raw": text,
                "instructions": body[:16000],
            }
    raise FileNotFoundError(f"Skill '{name}' not found.")


def delete_skill(cfg: LocalAgentConfig, name: str, scope: str = "personal") -> bool:
    if scope.lower() != "personal":
        raise ValueError("Only personal skills can be deleted.")
    target = name.strip().lower()
    root = personal_skills_dir()
    for s in _scan_dir(root, "personal"):
        folder = Path(s["path"]).parent
        if s["name"].lower() == target or folder.name.lower() == target:
            if folder.resolve() != root.resolve() and root.resolve() in folder.resolve().parents:
                shutil.rmtree(folder)
                return True
    return False


def create_skill(
    cfg: LocalAgentConfig,
    name: str,
    description: str,
    instructions: str,
    scope: str = "personal",
) -> dict[str, Any]:
    slug = _slugify(name)
    root = _target_root(cfg, scope)
    dest_dir = root / slug
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file = dest_dir / "SKILL.md"
    content = f"---\nname: {name.strip()}\ndescription: {description.strip()}\n---\n\n{instructions.strip()}\n"
    dest_file.write_text(content, encoding="utf-8")
    return {
        "name": name.strip(),
        "description": description.strip(),
        "scope": "system" if scope.lower() == "system" else "personal",
        "path": str(dest_file),
        "bytes": len(content.encode("utf-8")),
    }


def _safe_extract_zip(zf: zipfile.ZipFile, dest_dir: Path) -> None:
    dest_resolved = dest_dir.resolve()
    for member in zf.infolist():
        target = (dest_dir / member.filename).resolve()
        if target != dest_resolved and dest_resolved not in target.parents:
            raise ValueError(f"Unsafe path in ZIP archive: {member.filename}")
    zf.extractall(dest_dir)


def install_skill_from_zip_bytes(
    cfg: LocalAgentConfig,
    data: bytes,
    filename: str = "skill.zip",
    name: str | None = None,
    scope: str = "personal",
) -> dict[str, Any]:
    root = _target_root(cfg, scope)
    if filename.lower().endswith(".md"):
        content = data.decode("utf-8", errors="replace")
        meta, _ = _parse_frontmatter(content)
        skill_name = _slugify(name or meta.get("name") or Path(filename).stem)
        dest_dir = root / skill_name
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file = dest_dir / "SKILL.md"
        dest_file.write_text(content, encoding="utf-8")
        return {
            "name": meta.get("name") or skill_name,
            "description": meta.get("description", ""),
            "scope": "system" if scope.lower() == "system" else "personal",
            "path": str(dest_file),
            "bytes": len(data),
        }

    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        skill_entries = [m for m in zf.namelist() if Path(m).name.upper() == "SKILL.MD"]
        if not skill_entries:
            raise ValueError("ZIP archive does not contain a SKILL.md file.")
        first = skill_entries[0]
        inferred = Path(first).parent.name or Path(filename).stem
        skill_name = _slugify(name or inferred)
        dest_dir = root / skill_name
        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        dest_dir.mkdir(parents=True, exist_ok=True)
        _safe_extract_zip(zf, dest_dir)
        found = list(dest_dir.rglob("SKILL.md"))
        if not found:
            raise ValueError("Could not locate extracted SKILL.md.")
        text = found[0].read_text(encoding="utf-8", errors="replace")
        meta, _ = _parse_frontmatter(text)
        return {
            "name": meta.get("name") or skill_name,
            "description": meta.get("description", ""),
            "scope": "system" if scope.lower() == "system" else "personal",
            "path": str(found[0]),
            "bytes": len(text.encode("utf-8")),
        }


def install_skill_from_local(
    cfg: LocalAgentConfig,
    source_path: str,
    name: str | None = None,
    scope: str = "personal",
) -> dict[str, Any]:
    src = Path(source_path).expanduser().resolve()
    if not src.exists():
        raise FileNotFoundError(f"Path not found: {src}")
    root = _target_root(cfg, scope)

    if src.is_file() and src.suffix.lower() == ".zip":
        return install_skill_from_zip_bytes(cfg, src.read_bytes(), src.name, name=name, scope=scope)

    if src.is_file() and src.suffix.lower() == ".md":
        content = src.read_text(encoding="utf-8", errors="replace")
        meta, _ = _parse_frontmatter(content)
        skill_name = _slugify(name or meta.get("name") or src.parent.name or src.stem)
        dest_dir = root / skill_name
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_file = dest_dir / "SKILL.md"
        dest_file.write_text(content, encoding="utf-8")
        return {
            "name": meta.get("name") or skill_name,
            "description": meta.get("description", ""),
            "scope": "system" if scope.lower() == "system" else "personal",
            "path": str(dest_file),
            "bytes": len(content.encode("utf-8")),
        }

    if src.is_dir():
        skill_md = src / "SKILL.md"
        if not skill_md.exists():
            matches = list(src.rglob("SKILL.md"))
            if not matches:
                raise ValueError(f"No SKILL.md found in directory: {src}")
            src = matches[0].parent
            skill_md = matches[0]
        content = skill_md.read_text(encoding="utf-8", errors="replace")
        meta, _ = _parse_frontmatter(content)
        skill_name = _slugify(name or meta.get("name") or src.name)
        dest_dir = root / skill_name
        if dest_dir.resolve() != src.resolve():
            if dest_dir.exists():
                shutil.rmtree(dest_dir)
            shutil.copytree(src, dest_dir)
        dest_file = dest_dir / "SKILL.md"
        return {
            "name": meta.get("name") or skill_name,
            "description": meta.get("description", ""),
            "scope": "system" if scope.lower() == "system" else "personal",
            "path": str(dest_file),
            "bytes": len(content.encode("utf-8")),
        }

    raise ValueError(f"Unsupported local skill path: {src}")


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
                    return (
                        f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{sub}",
                        Path(sub).parent.name or repo,
                    )
                path = f"{sub}/SKILL.md" if sub else "SKILL.md"
                return (
                    f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{path}",
                    Path(sub).name or repo,
                )
            return f"https://raw.githubusercontent.com/{owner}/{repo}/main/SKILL.md", repo

    m = re.match(r"^([\w.-]+)/([\w.-]+)$", s)
    if m:
        owner, repo = m.group(1), m.group(2)
        return f"https://raw.githubusercontent.com/{owner}/{repo}/main/SKILL.md", repo

    raise ValueError(f"Unrecognized GitHub skill URL or repo: {url_or_repo}")


def _parse_owner_repo(url_or_repo: str) -> tuple[str, str] | None:
    s = url_or_repo.strip()
    if "github.com/" in s:
        parsed = urlparse(s)
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) >= 2:
            return parts[0], parts[1].removesuffix(".git")
    m = re.match(r"^([\w.-]+)/([\w.-]+)$", s)
    if m:
        return m.group(1), m.group(2)
    return None


async def _find_skill_md_in_repo(client: httpx.AsyncClient, owner: str, repo: str) -> tuple[str, str] | None:
    """Use the GitHub API to locate a SKILL.md anywhere inside a repository."""
    try:
        api_url = f"https://api.github.com/repos/{owner}/{repo}/git/trees/HEAD?recursive=1"
        r = await client.get(api_url, headers={"Accept": "application/vnd.github+json"})
        if r.status_code != 200:
            return None
        tree = r.json().get("tree", [])
        candidates = [
            str(item.get("path", ""))
            for item in tree
            if item.get("type") == "blob" and Path(str(item.get("path", ""))).name.upper() == "SKILL.MD"
        ]
        if not candidates:
            return None
        # Prefer shortest path (closest to repo root)
        chosen = sorted(candidates, key=lambda p: (p.count("/"), len(p)))[0]
        raw = f"https://raw.githubusercontent.com/{owner}/{repo}/HEAD/{chosen}"
        inferred = Path(chosen).parent.name or repo
        return raw, inferred
    except Exception:
        return None


async def install_skill_from_github(
    cfg: LocalAgentConfig,
    url_or_repo: str,
    name: str | None = None,
    scope: str = "personal",
) -> dict[str, Any]:
    """Explicitly fetch a SKILL.md from GitHub and store it locally (personal by default)."""
    raw_url, inferred_name = normalize_github_skill_url(url_or_repo)
    skill_name = _slugify(name or inferred_name)
    content: str | None = None
    resolved_url = raw_url

    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        resp = await client.get(raw_url)
        if resp.status_code == 404 and "/main/" in raw_url:
            alt_url = raw_url.replace("/main/", "/master/", 1)
            alt_resp = await client.get(alt_url)
            if alt_resp.status_code == 200:
                resp = alt_resp
                resolved_url = alt_url

        if resp.status_code == 200:
            content = resp.text
        elif resp.status_code == 404:
            # Fallback: search the GitHub repo tree for any SKILL.md file
            parsed = _parse_owner_repo(url_or_repo)
            if parsed:
                found = await _find_skill_md_in_repo(client, parsed[0], parsed[1])
                if found:
                    found_url, found_name = found
                    r2 = await client.get(found_url)
                    if r2.status_code == 200:
                        content = r2.text
                        resolved_url = found_url
                        if not name:
                            skill_name = _slugify(found_name)

        if content is None:
            parsed = _parse_owner_repo(url_or_repo)
            if parsed and resp.status_code == 404:
                owner, repo = parsed
                raise FileNotFoundError(
                    f"Repository '{owner}/{repo}' does not contain a SKILL.md file (HTTP 404). "
                    "Provide a direct URL to a SKILL.md file, import a local folder/ZIP, "
                    "or create one with: /skill create <name> <description>"
                )
            raise RuntimeError(f"Could not fetch skill from {raw_url} (HTTP {resp.status_code})")

    dest_dir = _target_root(cfg, scope) / skill_name
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_file = dest_dir / "SKILL.md"
    await asyncio.to_thread(dest_file.write_text, content, encoding="utf-8")
    meta, _ = _parse_frontmatter(content)
    return {
        "name": meta.get("name") or skill_name,
        "description": meta.get("description", ""),
        "scope": "system" if scope.lower() == "system" else "personal",
        "path": str(dest_file),
        "source_url": resolved_url,
        "bytes": len(content.encode("utf-8")),
    }


async def inspect_github_repo_for_skill(url_or_repo: str) -> dict[str, Any]:
    """Check whether a GitHub repo exists and contains a SKILL.md without lying."""
    parsed = _parse_owner_repo(url_or_repo)
    if not parsed:
        return {"exists": False, "has_skill": False, "error": f"Unrecognized GitHub URL: {url_or_repo}"}
    owner, repo = parsed
    async with httpx.AsyncClient(timeout=12.0, follow_redirects=True) as client:
        info_resp = await client.get(
            f"https://api.github.com/repos/{owner}/{repo}",
            headers={"Accept": "application/vnd.github+json"},
        )
        if info_resp.status_code != 200:
            return {
                "exists": False,
                "owner": owner,
                "repo": repo,
                "has_skill": False,
                "status": info_resp.status_code,
            }
        info = info_resp.json()
        found = await _find_skill_md_in_repo(client, owner, repo)
        return {
            "exists": True,
            "owner": owner,
            "repo": repo,
            "full_name": info.get("full_name", f"{owner}/{repo}"),
            "description": info.get("description") or "",
            "language": info.get("language") or "",
            "clone_url": info.get("clone_url") or f"https://github.com/{owner}/{repo}.git",
            "default_branch": info.get("default_branch") or "main",
            "has_skill": found is not None,
            "skill_url": found[0] if found else None,
            "skill_name": found[1] if found else None,
        }


async def clone_github_repo(ctx: ToolContext, url_or_repo: str, dest_dir: str | None = None) -> dict[str, Any]:
    """Explicitly git-clone a GitHub repository into a real folder on disk with approval."""
    parsed = _parse_owner_repo(url_or_repo)
    if not parsed:
        return {"ok": False, "retryable": False, "error": f"Invalid GitHub URL or owner/repo: {url_or_repo}"}
    owner, repo = parsed
    clone_url = f"https://github.com/{owner}/{repo}.git"
    target = Path(dest_dir).expanduser().resolve() if dest_dir else (ctx.cwd / repo).resolve()
    if target.exists() and any(target.iterdir()):
        return {
            "ok": False,
            "retryable": False,
            "error": f"Destination folder already exists and is not empty: {target}",
        }
    git_bin = shutil.which("git")
    if not git_bin:
        return {"ok": False, "retryable": False, "error": "`git` is not installed or not on PATH."}
    decision = await ctx.permissions.request_approval(
        tool_name="clone_github_repo",
        summary=f"Clone GitHub repository {owner}/{repo} to {target}",
        preview=f"git clone --depth 1 {clone_url} \"{target}\"",
        preview_kind="command",
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}
    proc = await asyncio.create_subprocess_exec(
        git_bin, "clone", "--depth", "1", clone_url, str(target),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await asyncio.wait_for(proc.communicate(), timeout=120.0)
    if proc.returncode != 0:
        msg = (err or out).decode("utf-8", errors="replace").strip()
        return {"ok": False, "retryable": False, "error": f"git clone failed: {msg}"}
    if not target.is_dir():
        return {"ok": False, "retryable": False, "error": f"Clone finished but folder missing: {target}"}
    return {"ok": True, "approved": True, "repo": f"{owner}/{repo}", "path": str(target)}


async def tool_clone_github_repo(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return await clone_github_repo(ctx, str(args["url_or_repo"]), args.get("dest_dir"))


async def tool_list_skills(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "skills": list_installed_skills(ctx.cfg),
        "system_dir": str(system_skills_dir(ctx.cfg)),
        "personal_dir": str(personal_skills_dir()),
    }


async def tool_load_skill(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    info = get_skill(ctx.cfg, str(args["name"]))
    return {
        "name": info["name"],
        "description": info["description"],
        "scope": info["scope"],
        "path": info["path"],
        "instructions": info["instructions"],
    }


async def tool_install_skill(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    url = str(args["url_or_repo"]).strip()
    name = args.get("name")
    decision = await ctx.permissions.request_approval(
        tool_name="install_skill_from_github",
        summary=f"Download SKILL.md from GitHub: {url}",
        preview=f"Source: {url}\nDestination: {personal_skills_dir()}",
        preview_kind="command",
    )
    if not decision.approved:
        return {"approved": False, "reason": decision.reason}
    try:
        res = await install_skill_from_github(ctx.cfg, url, name=name, scope="personal")
        res["approved"] = True
        res["ok"] = True
        return res
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        return {
            "ok": False,
            "approved": True,
            "retryable": False,
            "error": str(exc),
            "hint": "Do NOT retry this same URL. Tell the user the exact error and suggest a direct SKILL.md URL, local folder/ZIP import, or creating a skill with /skill create.",
        }


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="list_skills",
            description="List locally installed SKILL.md skills (system and personal).",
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
    reg.register(
        ToolSpec(
            name="clone_github_repo",
            description="Clone a full GitHub repository to disk when it is an app/repo rather than a SKILL.md.",
            parameters={
                "type": "object",
                "properties": {
                    "url_or_repo": {"type": "string"},
                    "dest_dir": {"type": "string"},
                },
                "required": ["url_or_repo"],
            },
            handler=tool_clone_github_repo,
            read_only=False,
            parallel_safe=False,
        )
    )
