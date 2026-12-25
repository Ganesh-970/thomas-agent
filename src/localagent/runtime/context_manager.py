"""Smart context-budget manager & rolling compaction for longer conversations and documents."""

from __future__ import annotations

from typing import Any


def estimate_tokens(text: str) -> int:
    """Fast local token estimate (~4 chars/token without needing a tokenizer call)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def estimate_messages_tokens(messages: list[dict[str, Any]]) -> int:
    total = 0
    for m in messages:
        total += 4  # per-message framing overhead
        content = m.get("content")
        if isinstance(content, str):
            total += estimate_tokens(content)
        if m.get("tool_calls"):
            total += estimate_tokens(str(m["tool_calls"]))
    return total


def compact_history(
    history: list[dict[str, Any]],
    *,
    ctx_size: int = 16384,
    reserve_output_tokens: int = 4096,
    keep_recent: int = 8,
) -> tuple[list[dict[str, Any]], bool]:
    """Keep full prompt within the context budget by summarizing older turns into one compact note.

    Returns (possibly_compacted_history, was_compacted).
    """
    budget = max(2048, ctx_size - reserve_output_tokens - 512)
    if estimate_messages_tokens(history) <= budget or len(history) <= keep_recent:
        return history, False

    older = history[:-keep_recent]
    recent = history[-keep_recent:]

    # Build a deterministic, zero-LLM-latency extractive digest of older turns
    digest_lines: list[str] = ["[Earlier conversation digest — compacted to fit longer context:]"]
    for msg in older:
        role = msg.get("role", "user")
        content = str(msg.get("content") or "").strip().replace("\n", " ")
        if role == "tool":
            # Keep only tool outcome status briefly
            name = msg.get("name", "tool")
            digest_lines.append(f"- tool({name}): {content[:120]}")
        elif content:
            digest_lines.append(f"- {role}: {content[:240]}")

    summary_text = "\n".join(digest_lines)
    # Trim digest itself if extraordinarily long
    max_digest_chars = max(1200, (budget // 3) * 4)
    if len(summary_text) > max_digest_chars:
        summary_text = summary_text[:max_digest_chars] + "\n- ... [older turns truncated]"

    compacted = [{"role": "system", "content": summary_text}, *recent]
    return compacted, True


def read_text_for_context(text: str, max_chars: int = 36000) -> tuple[str, bool, int]:
    """Safely prepare a large document for context injection with token estimate."""
    if len(text) <= max_chars:
        return text, False, estimate_tokens(text)
    head = int(max_chars * 0.72)
    tail = max_chars - head
    snippet = (
        text[:head]
        + f"\n\n... [{len(text) - max_chars} chars omitted to preserve context budget] ...\n\n"
        + text[-tail:]
    )
    return snippet, True, estimate_tokens(snippet)
