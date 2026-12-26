"""Fast (<1ms) rule-based auto-router for Q&A short-circuit, model aliases, and image tasks."""

from __future__ import annotations

import re
from dataclasses import dataclass

from localagent.config import LocalAgentConfig

_IMAGE_EXT_RE = re.compile(r"\.(png|jpe?g|webp|bmp|gif)\b", re.IGNORECASE)
_IMAGE_NOUN_RE = re.compile(
    r"\b(image|images|pic|pics|photo|photos|picture|pictures|portrait|art|illustration|drawing|mask|background)\b",
    re.IGNORECASE,
)
_IMAGE_EDIT_RE = re.compile(
    r"\b(edit|remove|replace|inpaint|outpaint|retouch|recolor|upscale|crop|resize|blend|compose|"
    r"merge|style\s*transfer|swap|add\s+to\s+the\s+image|change\s+the\s+background)\b",
    re.IGNORECASE,
)
_IMAGE_GEN_RE = re.compile(
    r"\b(gen[ea][rt]at[ea]|create|draw|render|paint|make|produce)\b.{0,30}\b(image|images|pic|pics|photo|picture|illustration|portrait|art)\b"
    r"|\bcan\s+you\s+gen[ea][rt]at[ea]\s+(images?|pics?|photos?|pictures?)\b",
    re.IGNORECASE,
)
_IMAGE_FOLLOWUP_RE = re.compile(
    r"\b(where\s+did\s+(?:you|u)\s+downl[ao]{1,2}d|image\s+link|pic\s+link|insert\s+.*link|"
    r"edited\s+(pic|image|photo)|cannot\s+see\s+(the\s+)?(pic|image|link)|"
    r"did\s+(?:you|u)\s+complete|download\s+the\s+edited)\b",
    re.IGNORECASE,
)
_WIN_OR_UNIX_PATH_RE = re.compile(r"([a-zA-Z]?:(?:\\|/)?|\b(?:downloads|documents|desktop|pictures|onedrive)\b|/(?:home|Users|tmp|var)/[^\s]+)", re.IGNORECASE)
_COMPLEX_CODE_RE = re.compile(
    r"\b(refactor|architect|redesign|migrate|multi-file|across the codebase|entire repo|"
    r"root cause|deep dive|implement .* system|build a full|debug|investigate|optimize|"
    r"plan\s+out|step\s+by\s+step)\b",
    re.IGNORECASE,
)
_ACTION_CODE_RE = re.compile(
    r"\b(read|write|edit|patch|create|delete|move|copy|mkdir|run|execute|test|build|"
    r"pytest|npm|cargo|git|commit|branch|diff|status|search|grep|find|list|tree|scan|"
    r"fix|debug|update|modify|add a|remove|install|check file|open|codebase|repo|project|"
    r"file|folder|directory|path|download|link|saved?|output)\b"
    r"|[\w/\\.-]+\.(py|ts|tsx|js|jsx|rs|go|java|cpp|c|h|json|yaml|yml|toml|md|css|html|sh|ps1)\b",
    re.IGNORECASE,
)
_OFFICE_RE = re.compile(
    r"\b(pdf|docx|word\s+doc|pptx?|powerpoint|presentation|slides?|animated\s+ppt|"
    r"xlsx?|excel|spreadsheet|workbook|sheet|chart)\b|\.(pdf|docx|pptx|xlsx)\b",
    re.IGNORECASE,
)
_SKILL_OR_UTIL_RE = re.compile(
    r"\b(skill|skills|mcp|mcps|plugin|plugins|github\.com/|remember\s+that|recall|memory|todo|checklist|tasks?|https?://)\b",
    re.IGNORECASE,
)
_CREATIVE_RE = re.compile(
    r"\b(story|stories|poem|poems|poetry|haiku|sonnet|essay|essays|fiction|novel|chapter|"
    r"screenplay|script|dialogue|lyrics|song|monologue|creative\s+writing|write\s+a\s+tale)\b",
    re.IGNORECASE,
)
_DOCS_RE = re.compile(
    r"\b(technical\s+doc(?:ument(?:ation|s)?)?|api\s+doc(?:s|umentation)?|write\s+(?:a\s+)?readme|"
    r"architecture\s+doc|design\s+doc|spec(?:ification)?|rfc|whitepaper|docstrings?|"
    r"document\s+(?:this|the)\s+(?:code|api|module|project|file)|engineering\s+guide|reference\s+manual)\b",
    re.IGNORECASE,
)
_DEEP_RE = re.compile(
    r"\b(in\s+depth|detailed\s+explanation|long[- ]form|nuance|trade[- ]?offs?|compare\s+and\s+contrast|"
    r"critically\s+analyze|comprehensive\s+(?:guide|overview|analysis)|summarize\s+(?:this|the)\s+long)\b",
    re.IGNORECASE,
)
_THINKING_RE = re.compile(r"\b(think step by step|deeply analyze|reason carefully|prove|explain in detail)\b", re.IGNORECASE)


@dataclass
class RouteDecision:
    model: str
    qa_short_circuit: bool
    task_kind: str  # qa | coding | architect | image_gen | image_edit | creative | docs | deep
    reason: str
    is_complex: bool = False
    profile: str = "default"  # default | deep | creative | docs


def route_request(
    user_text: str,
    cfg: LocalAgentConfig,
    override_model: str | None = None,
    has_attached_images: bool = False,
) -> RouteDecision:
    text = user_text.strip()
    if override_model and not cfg.models.auto_route:
        return RouteDecision(
            model=override_model,
            qa_short_circuit=False,
            task_kind="coding",
            reason="manual model selection",
            is_complex=bool(_COMPLEX_CODE_RE.search(text) or len(text) > 500),
        )

    has_image_ref = has_attached_images or bool(_IMAGE_EXT_RE.search(text))
    mentions_image = bool(_IMAGE_NOUN_RE.search(text))

    # Capability question ("can u edit image?", "can you edit photos?")
    if re.search(r"^\s*can\s+(you|u)\s+edit\s+(an?\s+)?(image|images|pic|pics|photo|photos|picture|pictures)\b", text, re.IGNORECASE):
        return RouteDecision(
            model=cfg.models.default_fast,
            qa_short_circuit=False,
            task_kind="image_edit_check",
            reason="checking local photo-editing readiness",
            is_complex=False,
        )

    if re.search(r"^\s*can\s+(you|u)\s+gen[ea][rt]at[ea]\s+(an?\s+)?(image|images|pic|pics|photo|photos|picture|pictures)\b", text, re.IGNORECASE):
        return RouteDecision(
            model=cfg.models.default_fast,
            qa_short_circuit=False,
            task_kind="image_gen_check",
            reason="checking local image-generation readiness",
            is_complex=False,
        )

    # Explicit image edit intent (including attached image, image filename/ext, or edit verb + image noun)
    if has_image_ref or (mentions_image and _IMAGE_EDIT_RE.search(text)):
        return RouteDecision(
            model=cfg.models.default_fast,
            qa_short_circuit=False,
            task_kind="image_edit",
            reason="image editing intent detected",
            is_complex=True,
        )

    # Explicit text-to-image generation intent (also catches common typo "genetate")
    if _IMAGE_GEN_RE.search(text):
        return RouteDecision(
            model=cfg.models.default_fast,
            qa_short_circuit=False,
            task_kind="image_gen",
            reason="image generation intent detected",
            is_complex=True,
        )

    # Follow-up about a previous image task — keep tools enabled & prevent hallucinated links
    if _IMAGE_FOLLOWUP_RE.search(text):
        return RouteDecision(
            model=override_model or cfg.models.default_fast,
            qa_short_circuit=False,
            task_kind="coding",
            reason="image/file follow-up -> tools enabled (no short-circuit)",
            is_complex=False,
        )

    if _OFFICE_RE.search(text):
        return RouteDecision(
            model=override_model or cfg.models.default_fast,
            qa_short_circuit=False,
            task_kind="office",
            reason="document/PPT/Excel tool task",
            is_complex=True,
            profile="docs",
        )

    if _SKILL_OR_UTIL_RE.search(text):
        return RouteDecision(
            model=override_model or cfg.models.default_fast,
            qa_short_circuit=False,
            task_kind="coding",
            reason="skills/memory/todo/url tool task",
            is_complex=False,
        )

    if _CREATIVE_RE.search(text):
        return RouteDecision(
            model=override_model or cfg.models.default_fast,
            qa_short_circuit=True,
            task_kind="creative",
            reason="creative writing profile (higher temp & vivid prose)",
            is_complex=len(text) > 200,
            profile="creative",
        )

    if _DOCS_RE.search(text):
        return RouteDecision(
            model=override_model or cfg.models.default_fast,
            qa_short_circuit=not bool(_ACTION_CODE_RE.search(text) or _WIN_OR_UNIX_PATH_RE.search(text)),
            task_kind="docs",
            reason="technical documentation profile (structured Markdown)",
            is_complex=True,
            profile="docs",
        )

    if _DEEP_RE.search(text):
        return RouteDecision(
            model=cfg.models.default_architect if override_model == cfg.models.default_architect else (override_model or cfg.models.default_fast),
            qa_short_circuit=False,
            task_kind="deep",
            reason="deep analysis profile (nuanced long-form reasoning)",
            is_complex=True,
            profile="deep",
        )

    if _COMPLEX_CODE_RE.search(text) or len(text) > 900:
        return RouteDecision(
            model=override_model if override_model == cfg.models.default_architect else cfg.models.default_architect,
            qa_short_circuit=False,
            task_kind="architect",
            reason="complex/multi-file task -> architect",
            is_complex=True,
            profile="deep",
        )

    if _THINKING_RE.search(text):
        return RouteDecision(
            model=cfg.models.default_coder,
            qa_short_circuit=False,
            task_kind="coding",
            reason="explicit reasoning requested -> coder (thinking on)",
            is_complex=True,
            profile="deep",
        )

    if _ACTION_CODE_RE.search(text) or _WIN_OR_UNIX_PATH_RE.search(text):
        return RouteDecision(
            model=override_model or cfg.models.default_fast,
            qa_short_circuit=False,
            task_kind="coding",
            reason="coding/tool/path task -> coder:fast",
            is_complex=False,
        )

    # Pure short Q&A: skip tool schemas completely for sub-second TTFT!
    return RouteDecision(
        model=cfg.models.default_fast,
        qa_short_circuit=True,
        task_kind="qa",
        reason="short Q&A short-circuit -> coder:fast (no tool schema overhead)",
        is_complex=False,
    )
