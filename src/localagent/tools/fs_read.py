"""Section 9.1 — File reading and discovery tools."""

from __future__ import annotations

import asyncio
import fnmatch
import hashlib
import os
import re
import shutil
import stat
from pathlib import Path
from typing import Any

import aiofiles
import pathspec

from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec

_DEFAULT_IGNORES = {
    ".git",
    "node_modules",
    "__pycache__",
    ".venv",
    "venv",
    ".pytest_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".next",
    ".mypy_cache",
}

_LANG_BY_EXT: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".rs": "rust",
    ".go": "go",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".java": "java",
    ".kt": "kotlin",
    ".swift": "swift",
    ".rb": "ruby",
    ".php": "php",
    ".cs": "csharp",
    ".sh": "bash",
    ".ps1": "powershell",
    ".sql": "sql",
    ".html": "html",
    ".css": "css",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".md": "markdown",
    ".xml": "xml",
}


def _load_gitignore(root: Path) -> pathspec.PathSpec | None:
    gi = root / ".gitignore"
    if not gi.is_file():
        return None
    try:
        lines = gi.read_text(encoding="utf-8", errors="ignore").splitlines()
        return pathspec.PathSpec.from_lines("gitwildmatch", lines)
    except Exception:
        return None


def _is_ignored(rel: str, name: str, spec: pathspec.PathSpec | None, include_hidden: bool = False) -> bool:
    if not include_hidden and name.startswith(".") and name != ".gitignore":
        return True
    if name in _DEFAULT_IGNORES:
        return True
    if spec is not None and spec.match_file(rel):
        return True
    return False


async def tool_list_dir(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args.get("path", "."))
    depth = max(1, min(6, int(args.get("depth", 1))))
    include_hidden = bool(args.get("include_hidden", False))

    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.exists():
        raise FileNotFoundError(f"Directory not found: {raw_path}")
    if not target.is_dir():
        raise NotADirectoryError(f"Not a directory: {raw_path}")

    cache_key = f"dir:{target}:d{depth}:h{int(include_hidden)}"
    cached = ctx.cache.get_file(cache_key, target)
    if cached is not None:
        return cached

    spec = _load_gitignore(ctx.cwd)
    entries: list[dict[str, Any]] = []
    max_entries = 500
    truncated = False

    def _walk(cur: Path, cur_depth: int) -> None:
        nonlocal truncated
        if len(entries) >= max_entries:
            truncated = True
            return
        try:
            children = sorted(cur.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        except PermissionError:
            return
        for child in children:
            if not include_hidden and child.name.startswith("."):
                continue
            try:
                rel_to_root = os.path.relpath(child, target).replace("\\", "/")
            except ValueError:
                rel_to_root = child.name
            if child.name in _DEFAULT_IGNORES and not include_hidden:
                continue
            if spec and spec.match_file(rel_to_root) and not include_hidden:
                continue
            try:
                lst = child.lstat()
                is_link = stat.S_ISLNK(lst.st_mode)
                is_dir = child.is_dir()
                entries.append(
                    {
                        "path": rel_to_root,
                        "name": child.name,
                        "type": "dir" if is_dir else "file",
                        "size": 0 if is_dir else lst.st_size,
                        "mtime": round(lst.st_mtime, 3),
                        "is_symlink": is_link,
                        "target": os.path.realpath(child) if is_link else None,
                    }
                )
            except OSError:
                continue
            if len(entries) >= max_entries:
                truncated = True
                return
            if child.is_dir() and cur_depth < depth:
                _walk(child, cur_depth + 1)

    await asyncio.to_thread(_walk, target, 1)
    result = {"root": str(rp.abs_path), "entries": entries, "truncated": truncated}
    ctx.cache.set_file(cache_key, target, result, size_bytes=len(str(result)))
    return result


async def tool_read_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    start_line = args.get("start_line")
    end_line = args.get("end_line")

    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.exists():
        raise FileNotFoundError(f"File not found: {raw_path}")
    if target.is_dir():
        raise IsADirectoryError(f"Path is a directory, use list_dir: {raw_path}")

    cache_key = f"file:{target}"
    raw_text = ctx.cache.get_file(cache_key, target)
    if raw_text is None:
        # Native offline text extraction for PDF, DOCX, PPTX, and XLSX!
        if target.suffix.lower() in {".pdf", ".docx", ".pptx", ".xlsx"}:
            from localagent.tools.office_docs import extract_document_text

            extracted = await asyncio.to_thread(extract_document_text, target)
            if extracted is not None:
                raw_text = extracted
                truncated_bytes = len(extracted) >= 120_000
                ctx.cache.set_file(cache_key, target, raw_text, size_bytes=len(raw_text.encode("utf-8")))
            else:
                truncated_bytes = False
        else:
            truncated_bytes = False

    if raw_text is None:
        st = target.stat()
        max_bytes = ctx.cfg.cache.max_read_bytes
        if st.st_size > max_bytes:
            async with aiofiles.open(target, "rb") as f:
                chunk = await f.read(max_bytes)
            if b"\x00" in chunk[:4096]:
                return {
                    "path": str(rp.abs_path),
                    "is_binary": True,
                    "size": st.st_size,
                    "is_symlink": rp.is_symlink,
                    "symlink_target": rp.symlink_target,
                    "raw_content": "",
                    "numbered_content": "[binary file]",
                }
            raw_text = chunk.decode("utf-8", errors="replace")
            truncated_bytes = True
        else:
            async with aiofiles.open(target, "rb") as f:
                data = await f.read()
            if b"\x00" in data[:4096]:
                return {
                    "path": str(rp.abs_path),
                    "is_binary": True,
                    "size": len(data),
                    "is_symlink": rp.is_symlink,
                    "symlink_target": rp.symlink_target,
                    "raw_content": "",
                    "numbered_content": "[binary file]",
                }
            raw_text = data.decode("utf-8", errors="replace")
            truncated_bytes = False
            ctx.cache.set_file(cache_key, target, raw_text, size_bytes=len(data))
    else:
        truncated_bytes = False

    lines = raw_text.splitlines()
    total_lines = len(lines)
    s = max(1, int(start_line)) if start_line is not None else 1
    e = min(total_lines, int(end_line)) if end_line is not None else total_lines
    if total_lines == 0:
        selected: list[str] = []
        s, e = 0, 0
    else:
        selected = lines[s - 1 : e]

    numbered = "\n".join(f"{idx:>5} | {line}" for idx, line in enumerate(selected, start=max(1, s)))
    return {
        "path": str(rp.abs_path),
        "real_path": str(target),
        "is_symlink": rp.is_symlink,
        "symlink_target": rp.symlink_target,
        "total_lines": total_lines,
        "start_line": s,
        "end_line": e,
        "raw_content": "\n".join(selected),
        "numbered_content": numbered,
        "truncated": truncated_bytes or (end_line is not None and e < total_lines),
    }


async def tool_file_info(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {raw_path}")

    st = target.stat()
    is_dir = target.is_dir()
    line_count = 0
    sha256 = ""
    is_binary = False

    if not is_dir:
        def _inspect() -> tuple[int, str, bool]:
            h = hashlib.sha256()
            lines = 0
            binary = False
            with target.open("rb") as f:
                first = True
                while chunk := f.read(65536):
                    if first:
                        binary = b"\x00" in chunk[:4096]
                        first = False
                    h.update(chunk)
                    if not binary:
                        lines += chunk.count(b"\n")
            return lines, h.hexdigest(), binary

        line_count, sha256, is_binary = await asyncio.to_thread(_inspect)

    return {
        "path": str(rp.abs_path),
        "real_path": str(target),
        "is_symlink": rp.is_symlink,
        "symlink_target": rp.symlink_target,
        "type": "dir" if is_dir else "file",
        "size": st.st_size,
        "mtime": round(st.st_mtime, 3),
        "permissions": oct(stat.S_IMODE(st.st_mode)),
        "line_count": line_count,
        "language": _LANG_BY_EXT.get(target.suffix.lower(), "unknown") if not is_dir else "directory",
        "sha256": sha256,
        "is_binary": is_binary,
    }


async def tool_find_files(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_pattern = str(args["pattern"]).replace("\\", "/")
    raw_path = str(args.get("path", "."))

    # Normalize mistaken absolute-path patterns emitted by small models (e.g. "C:/*/*" or "C:/Users/.../*.jpg")
    drive_match = re.match(r"^([a-zA-Z]:)/(.*)$", raw_pattern)
    if drive_match:
        rest = drive_match.group(2)
        if rest in ("*/*", "*", "**", "**/*"):
            pattern = "*"
        elif "/" in rest:
            parent_part, tail_part = rest.rsplit("/", 1)
            if "*" not in parent_part and "?" not in parent_part:
                raw_path = f"{drive_match.group(1)}/{parent_part}"
                pattern = tail_part or "*"
            else:
                pattern = tail_part or "*"
        else:
            pattern = rest or "*"
    else:
        pattern = raw_pattern

    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_dir():
        raise NotADirectoryError(f"Not a directory: {raw_path}")

    spec = _load_gitignore(target)
    max_matches = 300
    max_dirs_visited = 2500
    max_depth = 6

    def _scan() -> tuple[list[str], bool]:
        matches: list[str] = []
        truncated = False
        dirs_visited = 0
        is_regex = pattern.startswith("re:")
        rx = re.compile(pattern[3:], re.IGNORECASE) if is_regex else None
        base_depth = len(target.parts)
        for root_dir, dirnames, filenames in os.walk(target):
            dirs_visited += 1
            if dirs_visited > max_dirs_visited:
                truncated = True
                break
            cur_depth = len(Path(root_dir).parts) - base_depth
            if cur_depth >= max_depth:
                dirnames[:] = []
            rel_root = os.path.relpath(root_dir, target).replace("\\", "/")
            dirnames[:] = [
                d
                for d in sorted(dirnames)
                if not _is_ignored(f"{rel_root}/{d}".lstrip("./"), d, spec)
            ]
            for fn in sorted(filenames):
                rel = fn if rel_root == "." else f"{rel_root}/{fn}"
                if _is_ignored(rel, fn, spec):
                    continue
                hit = bool(rx.search(rel)) if rx else (
                    pattern == "*"
                    or fnmatch.fnmatch(fn.lower(), pattern.lower())
                    or fnmatch.fnmatch(rel.lower(), pattern.lower())
                )
                if hit:
                    matches.append(rel)
                    if len(matches) >= max_matches:
                        truncated = True
                        return matches, truncated
        return matches, truncated

    matches, truncated = await asyncio.to_thread(_scan)
    return {
        "root": str(rp.abs_path),
        "pattern": pattern,
        "matches": matches,
        "total": len(matches),
        "truncated": truncated,
    }


async def tool_search_code(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    query = str(args["query"])
    raw_path = str(args.get("path", "."))
    use_regex = bool(args.get("regex", False))
    case_sensitive = bool(args.get("case_sensitive", False))
    max_results = max(1, min(500, int(args.get("max_results", 100))))

    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {raw_path}")

    # Fast path: ripgrep binary if installed
    rg = shutil.which("rg")
    if rg:
        cmd = [rg, "--line-number", "--column", "--no-heading", "--color=never"]
        if not use_regex:
            cmd.append("--fixed-strings")
        if not case_sensitive:
            cmd.append("--ignore-case")
        cmd.extend(["--max-count", str(max_results), query, str(target)])
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate()
        matches: list[dict[str, Any]] = []
        truncated = False
        for line in stdout.decode("utf-8", errors="replace").splitlines():
            parts = line.split(":", 3)
            if len(parts) == 4:
                file_p, line_no, col_no, text = parts
                try:
                    rel = os.path.relpath(file_p, target).replace("\\", "/")
                except ValueError:
                    rel = file_p
                matches.append(
                    {
                        "file": rel if rel != "." else Path(file_p).name,
                        "line": int(line_no) if line_no.isdigit() else 0,
                        "col": int(col_no) if col_no.isdigit() else 0,
                        "text": text[:300],
                    }
                )
                if len(matches) >= max_results:
                    truncated = True
                    break
        return {
            "root": str(rp.abs_path),
            "engine": "rg",
            "matches": matches,
            "total": len(matches),
            "truncated": truncated,
        }

    # Pure-Python fallback
    flags = 0 if case_sensitive else re.IGNORECASE
    rx = re.compile(query if use_regex else re.escape(query), flags)
    spec = _load_gitignore(target if target.is_dir() else ctx.cwd)

    def _py_search() -> tuple[list[dict[str, Any]], bool]:
        found: list[dict[str, Any]] = []
        truncated = False
        files_to_scan: list[Path] = []
        if target.is_file():
            files_to_scan.append(target)
        else:
            for root_dir, dirnames, filenames in os.walk(target):
                rel_root = os.path.relpath(root_dir, target).replace("\\", "/")
                dirnames[:] = [
                    d for d in sorted(dirnames) if not _is_ignored(f"{rel_root}/{d}".lstrip("./"), d, spec)
                ]
                for fn in sorted(filenames):
                    rel = fn if rel_root == "." else f"{rel_root}/{fn}"
                    if _is_ignored(rel, fn, spec):
                        continue
                    files_to_scan.append(Path(root_dir) / fn)

        for fp in files_to_scan:
            try:
                if fp.stat().st_size > 2 * 1024 * 1024:
                    continue
                data = fp.read_bytes()
                if b"\x00" in data[:2048]:
                    continue
                text = data.decode("utf-8", errors="ignore")
            except OSError:
                continue
            rel = (
                fp.name
                if target.is_file()
                else os.path.relpath(fp, target).replace("\\", "/")
            )
            for idx, line in enumerate(text.splitlines(), start=1):
                m = rx.search(line)
                if m:
                    found.append(
                        {"file": rel, "line": idx, "col": m.start() + 1, "text": line[:300]}
                    )
                    if len(found) >= max_results:
                        truncated = True
                        return found, truncated
        return found, truncated

    matches, truncated = await asyncio.to_thread(_py_search)
    return {
        "root": str(rp.abs_path),
        "engine": "py",
        "matches": matches,
        "total": len(matches),
        "truncated": truncated,
    }


async def tool_tree(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args.get("path", "."))
    max_depth = max(1, min(8, int(args.get("max_depth", 3))))
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_dir():
        raise NotADirectoryError(f"Not a directory: {raw_path}")

    cache_key = f"tree:{target}:d{max_depth}"
    cached = ctx.cache.get_file(cache_key, target)
    if cached is not None:
        return cached

    spec = _load_gitignore(target)
    max_lines = 400

    def _build() -> tuple[str, int, int, bool]:
        lines: list[str] = [f"{target.name}/"]
        dir_count = 0
        file_count = 0
        truncated = False

        def _rec(cur: Path, prefix: str, depth: int) -> None:
            nonlocal dir_count, file_count, truncated
            if len(lines) >= max_lines:
                truncated = True
                return
            try:
                children = sorted(cur.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            except PermissionError:
                return
            visible: list[Path] = []
            for ch in children:
                rel = os.path.relpath(ch, target).replace("\\", "/")
                if _is_ignored(rel, ch.name, spec):
                    continue
                visible.append(ch)
            for idx, ch in enumerate(visible):
                if len(lines) >= max_lines:
                    truncated = True
                    return
                is_last = idx == len(visible) - 1
                branch = "└── " if is_last else "├── "
                suffix = "/" if ch.is_dir() else ""
                lines.append(f"{prefix}{branch}{ch.name}{suffix}")
                if ch.is_dir():
                    dir_count += 1
                    if depth < max_depth:
                        ext = "    " if is_last else "│   "
                        _rec(ch, prefix + ext, depth + 1)
                else:
                    file_count += 1

        _rec(target, "", 1)
        return "\n".join(lines), dir_count, file_count, truncated

    tree_text, dir_count, file_count, truncated = await asyncio.to_thread(_build)
    result = {
        "root": str(rp.abs_path),
        "tree_text": tree_text,
        "dir_count": dir_count,
        "file_count": file_count,
        "truncated": truncated,
    }
    ctx.cache.set_file(cache_key, target, result, size_bytes=len(tree_text) + 128)
    return result


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="list_dir",
            description="List files and folders with type, size, and symlink info.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "default": "."},
                    "depth": {"type": "integer", "default": 1},
                    "include_hidden": {"type": "boolean", "default": False},
                },
            },
            handler=tool_list_dir,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="read_file",
            description="Read a file or line range with line numbers.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "start_line": {"type": "integer"},
                    "end_line": {"type": "integer"},
                },
                "required": ["path"],
            },
            handler=tool_read_file,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="file_info",
            description="Get size, mtime, permissions, line count, language, and sha256.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=tool_file_info,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="find_files",
            description="Find files by glob or 're:' regex pattern respecting .gitignore.",
            parameters={
                "type": "object",
                "properties": {
                    "pattern": {"type": "string"},
                    "path": {"type": "string", "default": "."},
                },
                "required": ["pattern"],
            },
            handler=tool_find_files,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="search_code",
            description="Search text or regex across codebase returning file:line:match.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "path": {"type": "string", "default": "."},
                    "regex": {"type": "boolean", "default": False},
                    "case_sensitive": {"type": "boolean", "default": False},
                    "max_results": {"type": "integer", "default": 100},
                },
                "required": ["query"],
            },
            handler=tool_search_code,
            read_only=True,
            parallel_safe=True,
        )
    )
    reg.register(
        ToolSpec(
            name="tree",
            description="Return compact directory tree respecting .gitignore.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "default": "."},
                    "max_depth": {"type": "integer", "default": 3},
                },
            },
            handler=tool_tree,
            read_only=True,
            parallel_safe=True,
        )
    )
