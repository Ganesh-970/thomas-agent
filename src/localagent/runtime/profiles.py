"""Specialist writing & reasoning profiles (default, deep, creative, docs)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TaskProfile:
    name: str
    description: str
    temperature: float
    top_p: float
    repeat_penalty: float
    max_tokens: int
    system_addon: str


PROFILES: dict[str, TaskProfile] = {
    "default": TaskProfile(
        name="default",
        description="Fast coding, tool use, and concise accurate Q&A.",
        temperature=0.2,
        top_p=0.9,
        repeat_penalty=1.02,
        max_tokens=4096,
        system_addon="Answer directly, accurately, and concisely.",
    ),
    "deep": TaskProfile(
        name="deep",
        description="Long-form analysis, nuanced language understanding, and multi-angle reasoning.",
        temperature=0.3,
        top_p=0.92,
        repeat_penalty=1.04,
        max_tokens=6144,
        system_addon=(
            "Analyze the question carefully, picking up subtle nuance, assumptions, and context. "
            "Provide a thorough, well-structured explanation with clear trade-offs and concrete examples. "
            "When summarizing or analyzing long text, ground every point in the provided content."
        ),
    ),
    "creative": TaskProfile(
        name="creative",
        description="Creative writing — stories, poems, essays, scripts, and vivid prose.",
        temperature=0.8,
        top_p=0.93,
        repeat_penalty=1.08,
        max_tokens=6144,
        system_addon=(
            "Write with strong voice, vivid sensory detail, emotional resonance, and varied rhythm. "
            "Match the requested genre, tone, and structure (story, poem, essay, script). "
            "Avoid clichés and repetitive phrasing; show rather than tell."
        ),
    ),
    "docs": TaskProfile(
        name="docs",
        description="Detailed technical documentation for software, science, and engineering.",
        temperature=0.25,
        top_p=0.9,
        repeat_penalty=1.03,
        max_tokens=6144,
        system_addon=(
            "Produce clear, publication-grade technical documentation using structured Markdown. "
            "Include where relevant: Purpose/Overview, Architecture or Concepts, Parameters/API Signatures, "
            "Working Examples, Configuration, Error Handling, Edge Cases, and Limitations. "
            "Be precise with terminology, units, and types; never invent undocumented APIs."
        ),
    ),
}


def get_profile(name: str | None) -> TaskProfile:
    if not name:
        return PROFILES["default"]
    return PROFILES.get(name.lower().strip(), PROFILES["default"])
