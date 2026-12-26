"""Phase 7: Community Skills Marketplace — package validation, malicious-pattern rejection, SHA-256 verification, version/rollback, NL skill generator."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
from pathlib import Path
from typing import Any

import aiosqlite

from localagent.config import LocalAgentConfig
from localagent.tools.skills import create_skill, delete_skill, list_installed_skills, personal_skills_dir

SKILL_CATEGORIES = [
    "Coding", "Data Science", "Research", "Writing", "Business",
    "Automation", "Security", "Productivity", "Document Processing",
]

# Reject dangerous patterns in untrusted skill packages
_MALICIOUS_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("curl/wget piped to shell", re.compile(r"(?:curl|wget)[^\n|]*\|\s*(?:sh|bash|pwsh|powershell)", re.I)),
    ("PowerShell Invoke-Expression download", re.compile(r"Invoke-Expression.*DownloadString|iex\s*\(.*irm", re.I)),
    ("eval/exec obfuscated payload", re.compile(r"\beval\s*\(\s*(?:base64|atob|__import__)", re.I)),
    ("SSH/credential exfiltration", re.compile(r"(?:\.ssh/id_rsa|\.aws/credentials|cookies\.sqlite)", re.I)),
    ("Destructive recursive wipe", re.compile(r"\brm\s+-rf\s+/(\s|$)", re.I)),
]


def validate_skill_package(content: str, scripts: dict[str, str] | None = None) -> dict[str, Any]:
    """Static safety scan + SHA-256 hash for untrusted SKILL.md packages."""
    issues: list[str] = []
    if not content.strip():
        issues.append("SKILL.md content is empty.")
    blob = content
    for sname, scode in (scripts or {}).items():
        blob += f"\n# script:{sname}\n{scode}"
    for label, rx in _MALICIOUS_PATTERNS:
        if rx.search(blob):
            issues.append(f"Blocked unsafe pattern: {label}")
    sha = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    return {"safe": len(issues) == 0, "issues": issues, "sha256": sha}


class SkillsMarketplaceService:
    """Extends existing skills.py with rich metadata, validation, disable/enable, update & rollback."""

    def __init__(self, conn: aiosqlite.Connection, cfg: LocalAgentConfig) -> None:
        self.conn = conn
        self.cfg = cfg
        self.snapshots_dir = cfg.data_path / "skill_snapshots"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

    async def list_marketplace(self, query: str = "", category: str = "") -> dict[str, Any]:
        installed = list_installed_skills(self.cfg)
        async with self.conn.execute("SELECT * FROM skill_registry_meta") as cur:
            meta_map = {r["slug"]: dict(r) for r in await cur.fetchall()}

        items = []
        ql = query.strip().lower()
        cl = category.strip().lower()
        for s in installed:
            slug = s["name"].lower()
            meta = meta_map.get(slug, {})
            cat = meta.get("category") or ("Research" if "research" in slug else "Automation")
            if ql and ql not in s["name"].lower() and ql not in (s.get("description") or "").lower():
                continue
            if cl and cl != "all" and cat.lower() != cl:
                continue
            items.append({
                **s,
                "slug": slug,
                "version": meta.get("version", "1.0.0"),
                "author": meta.get("author", "system" if s["scope"] == "system" else "local"),
                "license": meta.get("license", "MIT"),
                "category": cat,
                "sha256": meta.get("sha256", ""),
                "permissions": json.loads(meta.get("permissions_json") or "[]"),
                "disabled": bool(meta.get("disabled", 0)),
                "source": meta.get("source", s["scope"]),
                "can_rollback": bool(meta.get("prev_snapshot_path")),
            })
        return {"categories": SKILL_CATEGORIES, "skills": items}

    async def install_validated_skill(
        self,
        *,
        name: str,
        description: str,
        instructions: str,
        version: str = "1.0.0",
        author: str = "local",
        license_name: str = "MIT",
        category: str = "Automation",
        permissions: list[str] | None = None,
        source: str = "marketplace",
    ) -> dict[str, Any]:
        md = f"---\nname: {name.strip()}\ndescription: {description.strip()}\n---\n\n{instructions.strip()}\n"
        check = validate_skill_package(md)
        if not check["safe"]:
            raise ValueError(f"Skill rejected by security validator: {'; '.join(check['issues'])}")

        slug = re.sub(r"[^a-zA-Z0-9._-]+", "-", name.strip().lower()).strip("-")
        prev_file = personal_skills_dir() / slug / "SKILL.md"
        snap_path = ""
        if prev_file.is_file():
            snap = self.snapshots_dir / f"{slug}_{int(time.time())}.SKILL.md"
            shutil.copy2(prev_file, snap)
            snap_path = str(snap)

        res = create_skill(self.cfg, name=name, description=description, instructions=instructions, scope="personal")
        await self.conn.execute(
            """
            INSERT INTO skill_registry_meta (slug, version, author, license, category, sha256, permissions_json, disabled, source, prev_snapshot_path, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(slug) DO UPDATE SET
              version=excluded.version, author=excluded.author, license=excluded.license,
              category=excluded.category, sha256=excluded.sha256, permissions_json=excluded.permissions_json,
              source=excluded.source, prev_snapshot_path=excluded.prev_snapshot_path, updated_at=excluded.updated_at
            """,
            (slug, version, author, license_name, category, check["sha256"], json.dumps(permissions or []), 0, source, snap_path, time.time()),
        )
        await self.conn.commit()
        return {"ok": True, "skill": res, "sha256": check["sha256"], "version": version, "can_rollback": bool(snap_path)}

    async def set_disabled(self, slug: str, disabled: bool) -> dict[str, Any]:
        key = slug.strip().lower()
        await self.conn.execute(
            """
            INSERT INTO skill_registry_meta (slug, version, disabled, updated_at)
            VALUES (?, '1.0.0', ?, ?)
            ON CONFLICT(slug) DO UPDATE SET disabled=excluded.disabled, updated_at=excluded.updated_at
            """,
            (key, 1 if disabled else 0, time.time()),
        )
        await self.conn.commit()
        return {"ok": True, "slug": key, "disabled": disabled}

    async def rollback(self, slug: str) -> dict[str, Any]:
        key = slug.strip().lower()
        async with self.conn.execute("SELECT prev_snapshot_path FROM skill_registry_meta WHERE slug = ?", (key,)) as cur:
            row = await cur.fetchone()
        if not row or not row["prev_snapshot_path"]:
            raise FileNotFoundError(f"No rollback snapshot available for '{slug}'.")
        snap = Path(row["prev_snapshot_path"])
        if not snap.is_file():
            raise FileNotFoundError("Snapshot file missing on disk.")
        dest = personal_skills_dir() / key / "SKILL.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(snap, dest)
        return {"ok": True, "slug": key, "restored_from": str(snap)}

    async def uninstall(self, slug: str) -> dict[str, Any]:
        ok = delete_skill(self.cfg, slug, scope="personal")
        await self.conn.execute("DELETE FROM skill_registry_meta WHERE slug = ?", (slug.strip().lower(),))
        await self.conn.commit()
        return {"ok": ok, "slug": slug}
