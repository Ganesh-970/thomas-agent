"""Workspace path resolution, boundary checking, and symlink inspection."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ResolvedPath:
    input_path: str
    abs_path: Path
    real_path: Path
    is_symlink: bool
    symlink_target: str | None
    within_root: bool

    @property
    def symlink_notice(self) -> str | None:
        if not self.is_symlink:
            return None
        return f"Symlink: {self.abs_path} -> {self.real_path}"


def _is_within(child: Path, root: Path) -> bool:
    try:
        c = Path(os.path.normcase(str(child)))
        r = Path(os.path.normcase(str(root)))
        c.relative_to(r)
        return True
    except ValueError:
        return False


def resolve_path(
    raw_path: str,
    cwd: Path,
    allowed_extra_roots: list[Path] | None = None,
) -> ResolvedPath:
    """Resolve raw_path to both lexical absolute path and real symlink-resolved path."""
    expanded = Path(raw_path).expanduser()
    if expanded.is_absolute():
        abs_path = Path(os.path.abspath(str(expanded)))
    else:
        abs_path = Path(os.path.abspath(str(cwd / expanded)))

    real_path = Path(os.path.realpath(str(abs_path)))
    is_symlink = abs_path.is_symlink() or (
        os.path.normcase(str(abs_path)) != os.path.normcase(str(real_path))
    )
    symlink_target = str(real_path) if is_symlink else None

    real_cwd = Path(os.path.realpath(str(cwd)))
    within = _is_within(real_path, real_cwd)
    if not within and allowed_extra_roots:
        for extra in allowed_extra_roots:
            if _is_within(real_path, Path(os.path.realpath(str(extra)))):
                within = True
                break

    return ResolvedPath(
        input_path=raw_path,
        abs_path=abs_path,
        real_path=real_path,
        is_symlink=is_symlink,
        symlink_target=symlink_target,
        within_root=within,
    )


def ensure_writable_path(
    raw_path: str,
    cwd: Path,
    allowed_extra_roots: list[Path] | None = None,
    allow_outside: bool = False,
) -> ResolvedPath:
    """Resolve a path for writing; raises PermissionError if outside allowed roots."""
    rp = resolve_path(raw_path, cwd, allowed_extra_roots)
    if not rp.within_root and not allow_outside:
        raise PermissionError(
            f"Path '{raw_path}' resolves outside the current project root ({cwd}): {rp.real_path}"
        )
    return rp
