"""Unified diff generation, exact-match replacement, and atomic multi-file patch application."""

from __future__ import annotations

import difflib
from dataclasses import dataclass
from typing import Any

from unidiff import PatchSet


def build_unified_diff(
    old_text: str,
    new_text: str,
    path_label: str,
    context_lines: int = 3,
) -> str:
    old_lines = old_text.splitlines(keepends=True)
    new_lines = new_text.splitlines(keepends=True)
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"
    diff = difflib.unified_diff(
        old_lines,
        new_lines,
        fromfile=f"a/{path_label}",
        tofile=f"b/{path_label}",
        n=context_lines,
    )
    return "".join(diff)


def apply_exact_replace(
    content: str,
    old_string: str,
    new_string: str,
    replace_all: bool = False,
) -> tuple[str, int]:
    """Replace old_string with new_string; refuses non-unique matches unless replace_all=True."""
    if not old_string:
        raise ValueError("old_string must not be empty.")
    count = content.count(old_string)
    if count == 0:
        raise ValueError("old_string was not found in the file.")
    if count > 1 and not replace_all:
        raise ValueError(
            f"old_string matched {count} locations. Provide more surrounding context "
            "to make it unique, or set replace_all=true."
        )
    if replace_all:
        return content.replace(old_string, new_string), count
    return content.replace(old_string, new_string, 1), 1


@dataclass
class PlannedFileChange:
    rel_path: str
    is_new: bool
    is_delete: bool
    new_content: str | None


def parse_and_stage_patch(
    diff_text: str,
    read_file_fn: Any,
) -> list[PlannedFileChange]:
    """Parse a multi-file unified diff and compute resulting file contents in memory."""
    patch_set = PatchSet.from_string(diff_text)
    if not patch_set:
        raise ValueError("Patch contained no valid unified diff hunks.")

    planned: list[PlannedFileChange] = []
    for patched_file in patch_set:
        rel_path = patched_file.path
        if rel_path.startswith(("a/", "b/")):
            rel_path = rel_path[2:]
        is_new = patched_file.is_added_file
        is_delete = patched_file.is_removed_file

        if is_delete:
            planned.append(
                PlannedFileChange(rel_path=rel_path, is_new=False, is_delete=True, new_content=None)
            )
            continue

        orig = "" if is_new else read_file_fn(rel_path)
        orig_lines = orig.splitlines(keepends=True)
        result_lines: list[str] = []
        cursor = 0

        for hunk in patched_file:
            target_start = max(0, hunk.source_start - 1)
            # Handle new file where source_start == 0
            if is_new:
                target_start = cursor
            if target_start < cursor:
                raise ValueError(f"Overlapping hunk in {rel_path} at line {hunk.source_start}.")
            result_lines.extend(orig_lines[cursor:target_start])
            cursor = target_start

            for line in hunk:
                expected = line.value
                if line.is_context:
                    if cursor >= len(orig_lines):
                        raise ValueError(f"Context line past EOF in {rel_path}: {expected!r}")
                    if orig_lines[cursor].rstrip("\r\n") != expected.rstrip("\r\n"):
                        raise ValueError(
                            f"Context mismatch in {rel_path} at line {cursor + 1}: "
                            f"expected {expected.rstrip()!r}, got {orig_lines[cursor].rstrip()!r}"
                        )
                    result_lines.append(orig_lines[cursor])
                    cursor += 1
                elif line.is_removed:
                    if cursor >= len(orig_lines):
                        raise ValueError(f"Removal line past EOF in {rel_path}: {expected!r}")
                    if orig_lines[cursor].rstrip("\r\n") != expected.rstrip("\r\n"):
                        raise ValueError(
                            f"Removal mismatch in {rel_path} at line {cursor + 1}: "
                            f"expected {expected.rstrip()!r}, got {orig_lines[cursor].rstrip()!r}"
                        )
                    cursor += 1
                elif line.is_added:
                    result_lines.append(expected)

        result_lines.extend(orig_lines[cursor:])
        planned.append(
            PlannedFileChange(
                rel_path=rel_path,
                is_new=is_new,
                is_delete=False,
                new_content="".join(result_lines),
            )
        )

    return planned
