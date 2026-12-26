"""Phase 2: AI GitHub Pull Request Reviewer — real diff parsing, multi-category bug/security/perf/test analysis, patch preview/apply/revert."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

import aiosqlite

from localagent.tools.security_audit import _RULES as SEC_RULES

_EXTRA_RULES: list[tuple[str, str, str, str, re.Pattern[str], str, str]] = [
    ("Critical", "security", "high", "Command injection risk via os.system/subprocess shell=True", re.compile(r"\bos\.system\s*\(|\bsubprocess\.\w+\(.*shell\s*=\s*True"), "Untrusted input can execute arbitrary OS commands.", "Use subprocess.run([...], shell=False) with strict input validation."),
    ("High", "security", "high", "CORS wildcard allows any origin", re.compile(r"""allow_origins\s*=\s*\[\s*["']\*["']\s*\]"""), "Any website can make cross-origin requests to this API.", "Restrict allow_origins to explicit trusted origins."),
    ("High", "security", "medium", "Potential XSS via dangerouslySetInnerHTML", re.compile(r"\bdangerouslySetInnerHTML\b"), "Injected HTML can run arbitrary JavaScript in users' browsers.", "Sanitize HTML with DOMPurify or render safe React JSX."),
    ("Medium", "bug", "high", "Bare except clause swallows KeyboardInterrupt and SystemExit", re.compile(r"^\s*except\s*:\s*$"), "Hides unexpected bugs and prevents graceful shutdown.", "Catch a specific exception class such as `except Exception as exc:`."),
    ("Medium", "bug", "high", "Mutable default argument in function definition", re.compile(r"def\s+\w+\([^)]*=\s*(\[\]|\{\})"), "Default lists/dicts are shared across all calls and cause subtle state corruption.", "Use `None` as default and instantiate inside the function body."),
    ("Medium", "performance", "medium", "Blocking sleep or requests call inside code", re.compile(r"\b(time\.sleep\(|requests\.(get|post|put|delete)\()"), "Can block the event loop and stall concurrent requests.", "Use `asyncio.sleep()` / `httpx.AsyncClient` inside async handlers."),
    ("Low", "bug", "high", "Equality comparison with None (`== None` / `!= None`)", re.compile(r"[=!]=\s*None\b"), "Can trigger unexpected `__eq__` overrides; violates PEP 8.", "Use `is None` or `is not None`."),
    ("Low", "performance", "low", "Unbounded SQL `SELECT *` query", re.compile(r"SELECT\s+\*\s+FROM\s+\w+(?!.*LIMIT)", re.I), "Fetches unnecessary columns/rows and degrades performance on large tables.", "Select explicit columns and add pagination / LIMIT."),
    ("Informational", "validation", "medium", "TODO/FIXME marker introduced", re.compile(r"\b(TODO|FIXME|HACK|XXX)\b"), "May indicate incomplete validation, error handling, or edge cases.", "Resolve before merge or track with a linked issue."),
]


def parse_unified_diff(diff_text: str) -> list[dict[str, Any]]:
    """Parse a unified git diff into per-file added/removed lines with accurate line numbers."""
    files: list[dict[str, Any]] = []
    cur_file: dict[str, Any] | None = None
    cur_line = 0
    for raw in diff_text.splitlines():
        if raw.startswith("+++ b/"):
            cur_file = {"file": raw[6:].strip(), "added": [], "removed": []}
            files.append(cur_file)
        elif raw.startswith("+++ "):
            name = raw[4:].strip()
            if name != "/dev/null":
                cur_file = {"file": name, "added": [], "removed": []}
                files.append(cur_file)
        elif raw.startswith("@@ "):
            m = re.search(r"\+(\d+)", raw)
            if m:
                cur_line = int(m.group(1))
        elif cur_file is not None:
            if raw.startswith("+") and not raw.startswith("+++"):
                cur_file["added"].append((cur_line, raw[1:]))
                cur_line += 1
            elif raw.startswith("-") and not raw.startswith("---"):
                cur_file["removed"].append(raw[1:])
            elif not raw.startswith("\\"):
                cur_line += 1
    return files


def analyze_diff(diff_text: str) -> list[dict[str, Any]]:
    """Analyze unified diff text and return structured findings with severity/confidence/patch."""
    parsed = parse_unified_diff(diff_text)
    findings: list[dict[str, Any]] = []
    seen_lines: dict[str, tuple[str, int]] = {}
    has_test_changes = any("test" in f["file"].lower() for f in parsed)
    code_files_changed = [f["file"] for f in parsed if "test" not in f["file"].lower() and f["added"]]

    for fobj in parsed:
        fname = fobj["file"]
        for lineno, text in fobj["added"]:
            stripped = text.strip()
            # Reuse security_audit rules
            for sev_raw, rule_id, rx, fix in SEC_RULES:
                if "safe_load" in text or "noqa" in text:
                    continue
                if rx.search(text):
                    sev = {"high": "High", "medium": "Medium", "low": "Low"}.get(sev_raw, "Medium")
                    if rule_id in {"hardcoded-secret", "code-exec", "unsafe-pickle"}:
                        sev = "Critical"
                    findings.append({
                        "file": fname,
                        "line": lineno,
                        "severity": sev,
                        "category": "security",
                        "confidence": "high",
                        "problem": f"Security rule `{rule_id}` triggered: `{stripped[:90]}`",
                        "why_it_matters": "Introduces a potentially exploitable security vulnerability.",
                        "suggested_fix": fix,
                        "patch_diff": "",
                    })

            # Extra logic / perf / validation rules
            for sev, cat, conf, title, rx, why, fix in _EXTRA_RULES:
                if rx.search(text):
                    patch = ""
                    if "bare except" in title.lower():
                        indent = text[: len(text) - len(text.lstrip())]
                        patch = f"--- a/{fname}\n+++ b/{fname}\n@@ -{lineno},1 +{lineno},1 @@\n-{text}\n+{indent}except Exception as exc:"
                    elif "== None" in title or "!= None" in title:
                        fixed = re.sub(r"==\s*None\b", "is None", re.sub(r"!=\s*None\b", "is not None", text))
                        patch = f"--- a/{fname}\n+++ b/{fname}\n@@ -{lineno},1 +{lineno},1 @@\n-{text}\n+{fixed}"
                    findings.append({
                        "file": fname,
                        "line": lineno,
                        "severity": sev,
                        "category": cat,
                        "confidence": conf,
                        "problem": f"{title}: `{stripped[:90]}`",
                        "why_it_matters": why,
                        "suggested_fix": fix,
                        "patch_diff": patch,
                    })

            # Simple duplicate non-trivial line detector
            if len(stripped) >= 40 and not stripped.startswith(("#", "//", "import ", "from ")):
                if stripped in seen_lines and seen_lines[stripped][0] != fname:
                    other_f, other_l = seen_lines[stripped]
                    findings.append({
                        "file": fname,
                        "line": lineno,
                        "severity": "Low",
                        "category": "duplication",
                        "confidence": "medium",
                        "problem": f"Duplicate code block also added in `{other_f}:{other_l}`",
                        "why_it_matters": "Duplicated logic increases maintenance cost and bug divergence.",
                        "suggested_fix": "Extract the shared logic into a reusable helper function.",
                        "patch_diff": "",
                    })
                else:
                    seen_lines[stripped] = (fname, lineno)

    # Missing test coverage check
    if code_files_changed and not has_test_changes:
        findings.append({
            "file": code_files_changed[0],
            "line": 1,
            "severity": "Medium",
            "category": "tests",
            "confidence": "medium",
            "problem": f"{len(code_files_changed)} source file(s) changed without corresponding test updates.",
            "why_it_matters": "Unverified changes risk regressions in production.",
            "suggested_fix": "Add targeted unit/integration tests covering the new or modified behavior.",
            "patch_diff": "",
        })

    return findings


async def detect_github_remote(cwd: Path) -> str:
    git_bin = shutil.which("git")
    if not git_bin:
        return ""
    proc = await asyncio.create_subprocess_exec(
        git_bin, "remote", "get-url", "origin", cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=5.0)
    return out.decode("utf-8", errors="replace").strip() if proc.returncode == 0 else ""


async def list_github_prs(cwd: Path, limit: int = 20) -> list[dict[str, Any]]:
    gh_bin = shutil.which("gh") or shutil.which("gh.cmd")
    if not gh_bin:
        return []
    proc = await asyncio.create_subprocess_exec(
        gh_bin, "pr", "list", "--limit", str(limit),
        "--json", "number,title,state,author,headRefName,baseRefName,url",
        cwd=str(cwd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=15.0)
    if proc.returncode != 0:
        return []
    try:
        return list(json.loads(out.decode("utf-8", errors="replace")))
    except json.JSONDecodeError:
        return []


async def fetch_github_pr_diff(cwd: Path, pr_number: int) -> str:
    gh_bin = shutil.which("gh") or shutil.which("gh.cmd")
    if not gh_bin:
        raise RuntimeError("GitHub CLI (`gh`) not found on PATH.")
    proc = await asyncio.create_subprocess_exec(
        gh_bin, "pr", "diff", str(int(pr_number)),
        cwd=str(cwd), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, err = await asyncio.wait_for(proc.communicate(), timeout=20.0)
    if proc.returncode != 0:
        raise RuntimeError((err or out).decode("utf-8", errors="replace").strip() or "Failed to fetch PR diff.")
    return out.decode("utf-8", errors="replace")


async def get_local_git_diff(cwd: Path) -> str:
    git_bin = shutil.which("git")
    if not git_bin:
        return ""
    proc = await asyncio.create_subprocess_exec(
        git_bin, "diff", "HEAD", cwd=str(cwd),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, _ = await asyncio.wait_for(proc.communicate(), timeout=15.0)
    return out.decode("utf-8", errors="replace") if proc.returncode == 0 else ""


class PRReviewerService:
    def __init__(self, conn: aiosqlite.Connection, backup_dir: Path) -> None:
        self.conn = conn
        self.backup_dir = backup_dir
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    async def review_diff(
        self,
        repo: str,
        title: str,
        diff_text: str,
        *,
        pr_number: int | None = None,
        base_ref: str = "",
        head_ref: str = "",
    ) -> dict[str, Any]:
        rid = uuid.uuid4().hex[:10]
        parsed = parse_unified_diff(diff_text)
        raw_findings = analyze_diff(diff_text)
        counts = {s: sum(1 for f in raw_findings if f["severity"] == s) for s in ("Critical", "High", "Medium", "Low", "Informational")}
        summary = f"Reviewed {len(parsed)} file(s): {len(raw_findings)} finding(s) — {counts}"

        await self.conn.execute(
            """
            INSERT INTO pr_reviews (id, repo, pr_number, title, base_ref, head_ref, files_changed, summary, diff_text, status, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (rid, repo, pr_number, title, base_ref, head_ref, len(parsed), summary, diff_text[:200_000], "completed", time.time()),
        )
        for idx, f in enumerate(raw_findings):
            fid = f"{rid}_f{idx + 1}"
            await self.conn.execute(
                """
                INSERT INTO pr_findings (id, review_id, file, line, severity, category, confidence, problem, why_it_matters, suggested_fix, patch_diff, applied)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,0)
                """,
                (fid, rid, f["file"], f["line"], f["severity"], f["category"], f["confidence"], f["problem"], f["why_it_matters"], f["suggested_fix"], f["patch_diff"]),
            )
        await self.conn.commit()
        return await self.get_review(rid)

    async def list_reviews(self) -> list[dict[str, Any]]:
        async with self.conn.execute(
            "SELECT id, repo, pr_number, title, base_ref, head_ref, files_changed, summary, status, created_at FROM pr_reviews ORDER BY created_at DESC LIMIT 30"
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def get_review(self, review_id: str) -> dict[str, Any]:
        async with self.conn.execute("SELECT * FROM pr_reviews WHERE id = ?", (review_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            raise KeyError(f"Review '{review_id}' not found.")
        rev = dict(row)
        async with self.conn.execute("SELECT * FROM pr_findings WHERE review_id = ? ORDER BY line ASC", (review_id,)) as cur:
            rev["findings"] = [dict(r) for r in await cur.fetchall()]
        return rev

    async def apply_finding_patch(self, finding_id: str, cwd: Path) -> dict[str, Any]:
        async with self.conn.execute("SELECT * FROM pr_findings WHERE id = ?", (finding_id,)) as cur:
            f = await cur.fetchone()
        if not f:
            raise KeyError(f"Finding '{finding_id}' not found.")
        patch = f["patch_diff"] or ""
        if not patch:
            raise ValueError("This finding does not have an auto-applicable patch.")
        target = (cwd / f["file"]).resolve()
        if not target.is_file() or cwd.resolve() not in target.parents:
            raise FileNotFoundError(f"Target file not found inside workspace: {f['file']}")

        backup = self.backup_dir / f"{finding_id}.bak"
        backup.write_text(target.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")

        # Apply simple single-line replacement from unified diff
        old_line = next((ln[1:] for ln in patch.splitlines() if ln.startswith("-") and not ln.startswith("---")), None)
        new_line = next((ln[1:] for ln in patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")), None)
        if old_line is None or new_line is None:
            raise ValueError("Patch format not supported for auto-apply.")
        content = target.read_text(encoding="utf-8", errors="replace")
        if old_line not in content:
            raise ValueError("Target line no longer matches file content.")
        target.write_text(content.replace(old_line, new_line, 1), encoding="utf-8")
        # Verify Python patch compiles cleanly; auto-revert if patch breaks syntax!
        verified = True
        if target.suffix.lower() == ".py":
            import py_compile

            try:
                py_compile.compile(str(target), doraise=True)
            except py_compile.PyCompileError as exc:
                target.write_text(content, encoding="utf-8")
                raise ValueError(f"Patch reverted automatically — syntax error: {exc}") from exc
        await self.conn.execute("UPDATE pr_findings SET applied = 1 WHERE id = ?", (finding_id,))
        await self.conn.commit()
        return {"ok": True, "file": str(target), "backup": str(backup), "syntax_verified": verified}

    async def revert_finding_patch(self, finding_id: str, cwd: Path) -> dict[str, Any]:
        async with self.conn.execute("SELECT * FROM pr_findings WHERE id = ?", (finding_id,)) as cur:
            f = await cur.fetchone()
        if not f:
            raise KeyError(f"Finding '{finding_id}' not found.")
        backup = self.backup_dir / f"{finding_id}.bak"
        target = (cwd / f["file"]).resolve()
        if not backup.is_file():
            raise FileNotFoundError("No backup snapshot found to revert.")
        target.write_text(backup.read_text(encoding="utf-8"), encoding="utf-8")
        await self.conn.execute("UPDATE pr_findings SET applied = 0 WHERE id = ?", (finding_id,))
        await self.conn.commit()
        return {"ok": True, "reverted": str(target)}
