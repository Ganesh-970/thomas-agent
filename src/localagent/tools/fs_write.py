"""Section 9.2 — File writing, editing, atomic patch, and filesystem mutation tools."""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from localagent.tools.diff_utils import apply_exact_replace, build_unified_diff, parse_and_stage_patch
from localagent.tools.paths import resolve_path
from localagent.tools.registry import ToolContext, ToolRegistry, ToolSpec


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".la_tmp_", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _rel_label(path: Path, cwd: Path) -> str:
    try:
        return os.path.relpath(path, cwd).replace("\\", "/")
    except ValueError:
        return str(path)


async def tool_write_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    content = str(args["content"])
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    existed = target.exists()
    old_text = target.read_text(encoding="utf-8", errors="replace") if existed and target.is_file() else ""
    label = _rel_label(rp.abs_path, ctx.cwd)
    preview = build_unified_diff(old_text, content, label) if existed else content

    decision = await ctx.permissions.request_approval(
        tool_name="write_file",
        summary=f"{'Overwrite' if existed else 'Create'} {label} ({len(content.encode('utf-8'))} bytes)",
        preview=preview,
        preview_kind="diff" if existed else "content",
        symlink_notice=rp.symlink_notice,
        outside_root=not rp.within_root,
        arguments={"path": raw_path, "bytes": len(content.encode("utf-8"))},
    )
    if not decision.approved:
        return {"path": str(rp.abs_path), "approved": False, "reason": decision.reason}

    await asyncio.to_thread(_atomic_write_text, target, content)
    ctx.cache.invalidate_path(target)
    return {
        "path": str(rp.abs_path),
        "existed": existed,
        "bytes_written": len(content.encode("utf-8")),
        "diff": build_unified_diff(old_text, content, label),
        "approved": True,
    }


async def tool_create_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    content = str(args["content"])
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if target.exists():
        raise FileExistsError(f"File already exists: {raw_path}. Use write_file or edit_file.")

    label = _rel_label(rp.abs_path, ctx.cwd)
    decision = await ctx.permissions.request_approval(
        tool_name="create_file",
        summary=f"Create new file {label} ({len(content.encode('utf-8'))} bytes)",
        preview=content,
        preview_kind="content",
        symlink_notice=rp.symlink_notice,
        outside_root=not rp.within_root,
        arguments={"path": raw_path},
    )
    if not decision.approved:
        return {"path": str(rp.abs_path), "created": False, "approved": False, "reason": decision.reason}

    await asyncio.to_thread(_atomic_write_text, target, content)
    ctx.cache.invalidate_path(target)
    return {
        "path": str(rp.abs_path),
        "bytes_written": len(content.encode("utf-8")),
        "created": True,
        "approved": True,
    }


async def tool_edit_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    old_string = str(args["old_string"])
    new_string = str(args["new_string"])
    replace_all = bool(args.get("replace_all", False))

    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {raw_path}")

    original = await asyncio.to_thread(target.read_text, encoding="utf-8")
    updated, count = apply_exact_replace(original, old_string, new_string, replace_all=replace_all)
    label = _rel_label(rp.abs_path, ctx.cwd)
    diff = build_unified_diff(original, updated, label)

    decision = await ctx.permissions.request_approval(
        tool_name="edit_file",
        summary=f"Edit {label} ({count} replacement{'s' if count != 1 else ''})",
        preview=diff,
        preview_kind="diff",
        symlink_notice=rp.symlink_notice,
        outside_root=not rp.within_root,
        arguments={"path": raw_path, "replacements": count},
    )
    if not decision.approved:
        return {"path": str(rp.abs_path), "approved": False, "diff": diff, "reason": decision.reason}

    await asyncio.to_thread(_atomic_write_text, target, updated)
    ctx.cache.invalidate_path(target)
    return {
        "path": str(rp.abs_path),
        "replacements": count,
        "diff": diff,
        "approved": True,
    }


async def tool_apply_patch(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    diff_text = str(args["diff"])

    def _read(rel: str) -> str:
        rp = resolve_path(rel, ctx.cwd, ctx.allowed_extra_roots)
        if not rp.real_path.is_file():
            raise FileNotFoundError(f"Patch target not found: {rel}")
        return rp.real_path.read_text(encoding="utf-8")

    planned = await asyncio.to_thread(parse_and_stage_patch, diff_text, _read)
    outside = False
    symlinks: list[str] = []
    targets: list[tuple[Any, Any]] = []
    for ch in planned:
        rp = resolve_path(ch.rel_path, ctx.cwd, ctx.allowed_extra_roots)
        if not rp.within_root:
            outside = True
        if rp.symlink_notice:
            symlinks.append(rp.symlink_notice)
        targets.append((ch, rp))

    file_list = [ch.rel_path for ch in planned]
    decision = await ctx.permissions.request_approval(
        tool_name="apply_patch",
        summary=f"Apply atomic patch across {len(file_list)} file(s): {', '.join(file_list)}",
        preview=diff_text,
        preview_kind="diff",
        symlink_notice="; ".join(symlinks) if symlinks else None,
        outside_root=outside,
        arguments={"files": file_list},
    )
    if not decision.approved:
        return {"files_changed": [], "approved": False, "reason": decision.reason, "rolled_back": False}

    # Backup originals for atomic rollback on any write error
    backups: list[tuple[Path, str | None]] = []

    def _commit() -> None:
        for _ch, rp in targets:
            p: Path = rp.real_path
            if p.is_file():
                backups.append((p, p.read_text(encoding="utf-8")))
            else:
                backups.append((p, None))
        try:
            for ch, rp in targets:
                p = rp.real_path
                if ch.is_delete:
                    if p.exists():
                        p.unlink()
                elif ch.new_content is not None:
                    _atomic_write_text(p, ch.new_content)
        except Exception:
            for p, old_val in reversed(backups):
                if old_val is None:
                    if p.exists():
                        p.unlink()
                else:
                    _atomic_write_text(p, old_val)
            raise

    await asyncio.to_thread(_commit)
    for _, rp in targets:
        ctx.cache.invalidate_path(rp.real_path)

    return {
        "files_changed": file_list,
        "combined_diff": diff_text,
        "atomic": True,
        "rolled_back": False,
        "approved": True,
    }


async def tool_delete_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    target = rp.real_path
    if not target.exists():
        raise FileNotFoundError(f"File not found: {raw_path}")
    if target.is_dir():
        raise IsADirectoryError(f"Refusing to delete directory with delete_file: {raw_path}")

    size = target.stat().st_size
    label = _rel_label(rp.abs_path, ctx.cwd)
    decision = await ctx.permissions.request_approval(
        tool_name="delete_file",
        summary=f"Delete file {label} ({size} bytes)",
        preview=f"DELETE {rp.real_path} ({size} bytes)",
        preview_kind="command",
        destructive=True,
        symlink_notice=rp.symlink_notice,
        outside_root=not rp.within_root,
        arguments={"path": raw_path},
    )
    if not decision.approved:
        return {"path": str(rp.abs_path), "deleted": False, "approved": False, "reason": decision.reason}

    await asyncio.to_thread(target.unlink)
    ctx.cache.invalidate_path(target)
    return {"path": str(rp.abs_path), "deleted": True, "bytes_freed": size, "approved": True}


async def tool_move_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    src_rp = resolve_path(str(args["src"]), ctx.cwd, ctx.allowed_extra_roots)
    dst_rp = resolve_path(str(args["dst"]), ctx.cwd, ctx.allowed_extra_roots)
    if not src_rp.real_path.exists():
        raise FileNotFoundError(f"Source not found: {args['src']}")
    overwriting = dst_rp.real_path.exists()
    symlinks = [s for s in (src_rp.symlink_notice, dst_rp.symlink_notice) if s]

    decision = await ctx.permissions.request_approval(
        tool_name="move_file",
        summary=f"Move {_rel_label(src_rp.abs_path, ctx.cwd)} -> {_rel_label(dst_rp.abs_path, ctx.cwd)}"
        + (" (OVERWRITE)" if overwriting else ""),
        preview=f"MOVE {src_rp.real_path} -> {dst_rp.real_path}",
        preview_kind="command",
        symlink_notice="; ".join(symlinks) if symlinks else None,
        outside_root=not (src_rp.within_root and dst_rp.within_root),
        arguments={"src": str(args["src"]), "dst": str(args["dst"])},
    )
    if not decision.approved:
        return {"src": str(src_rp.abs_path), "dst": str(dst_rp.abs_path), "approved": False, "reason": decision.reason}

    def _move() -> None:
        dst_rp.real_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src_rp.real_path), str(dst_rp.real_path))

    await asyncio.to_thread(_move)
    ctx.cache.invalidate_path(src_rp.real_path)
    ctx.cache.invalidate_path(dst_rp.real_path)
    return {
        "src": str(src_rp.abs_path),
        "dst": str(dst_rp.abs_path),
        "overwritten": overwriting,
        "approved": True,
    }


async def tool_copy_file(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    src_rp = resolve_path(str(args["src"]), ctx.cwd, ctx.allowed_extra_roots)
    dst_rp = resolve_path(str(args["dst"]), ctx.cwd, ctx.allowed_extra_roots)
    if not src_rp.real_path.is_file():
        raise FileNotFoundError(f"Source file not found: {args['src']}")
    overwriting = dst_rp.real_path.exists()
    symlinks = [s for s in (src_rp.symlink_notice, dst_rp.symlink_notice) if s]

    decision = await ctx.permissions.request_approval(
        tool_name="copy_file",
        summary=f"Copy {_rel_label(src_rp.abs_path, ctx.cwd)} -> {_rel_label(dst_rp.abs_path, ctx.cwd)}"
        + (" (OVERWRITE)" if overwriting else ""),
        preview=f"COPY {src_rp.real_path} -> {dst_rp.real_path}",
        preview_kind="command",
        symlink_notice="; ".join(symlinks) if symlinks else None,
        outside_root=not dst_rp.within_root,
        arguments={"src": str(args["src"]), "dst": str(args["dst"])},
    )
    if not decision.approved:
        return {"src": str(src_rp.abs_path), "dst": str(dst_rp.abs_path), "approved": False, "reason": decision.reason}

    def _copy() -> int:
        dst_rp.real_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(src_rp.real_path), str(dst_rp.real_path))
        return dst_rp.real_path.stat().st_size

    size = await asyncio.to_thread(_copy)
    ctx.cache.invalidate_path(dst_rp.real_path)
    return {
        "src": str(src_rp.abs_path),
        "dst": str(dst_rp.abs_path),
        "bytes_copied": size,
        "overwritten": overwriting,
        "approved": True,
    }


async def tool_mkdir(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    raw_path = str(args["path"])
    rp = resolve_path(raw_path, ctx.cwd, ctx.allowed_extra_roots)
    if not rp.within_root:
        decision = await ctx.permissions.request_approval(
            tool_name="mkdir",
            summary=f"Create directory outside root: {rp.real_path}",
            preview=f"MKDIR {rp.real_path}",
            preview_kind="command",
            outside_root=True,
            arguments={"path": raw_path},
        )
        if not decision.approved:
            return {"path": str(rp.abs_path), "created": False, "approved": False, "reason": decision.reason}

    existed = rp.real_path.exists()
    await asyncio.to_thread(rp.real_path.mkdir, parents=True, exist_ok=True)
    ctx.cache.invalidate_path(rp.real_path.parent)
    return {"path": str(rp.abs_path), "created": not existed}


def register_all(reg: ToolRegistry) -> None:
    reg.register(
        ToolSpec(
            name="write_file",
            description="Create or fully overwrite a file with preview and approval.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
            handler=tool_write_file,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="edit_file",
            description="Exact-match string replace returning unified diff for approval.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "old_string": {"type": "string"},
                    "new_string": {"type": "string"},
                    "replace_all": {"type": "boolean", "default": False},
                },
                "required": ["path", "old_string", "new_string"],
            },
            handler=tool_edit_file,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="apply_patch",
            description="Apply a unified diff across one or many files atomically.",
            parameters={
                "type": "object",
                "properties": {"diff": {"type": "string"}},
                "required": ["diff"],
            },
            handler=tool_apply_patch,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="create_file",
            description="Create a new file; fails if the file already exists.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
            handler=tool_create_file,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="delete_file",
            description="Delete a file with mandatory approval.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=tool_delete_file,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="move_file",
            description="Move or rename a file within workspace.",
            parameters={
                "type": "object",
                "properties": {
                    "src": {"type": "string"},
                    "dst": {"type": "string"},
                },
                "required": ["src", "dst"],
            },
            handler=tool_move_file,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="copy_file",
            description="Copy a file within workspace.",
            parameters={
                "type": "object",
                "properties": {
                    "src": {"type": "string"},
                    "dst": {"type": "string"},
                },
                "required": ["src", "dst"],
            },
            handler=tool_copy_file,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="mkdir",
            description="Create a directory recursively.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=tool_mkdir,
            read_only=False,
            parallel_safe=False,
        )
    )
    reg.register(
        ToolSpec(
            name="make_dir",
            description="Alias for mkdir.",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            handler=tool_mkdir,
            read_only=False,
            parallel_safe=False,
        )
    )
