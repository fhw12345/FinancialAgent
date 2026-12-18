"""Balanced section-aware report slicing and rebuttal routing for Deep Research.

Replaces naive prefix truncation (``report[:3000]`` / ``report[:6000]``) so
Technical, News & Sentiment, and Fundamental sections each receive a guaranteed
character budget when passed to the Debater and Judge nodes.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .debate_types import Concern

# Canonical section headings produced by Phase 1 in deep_workflow.py
_SECTION_HEADINGS = (
    "Technical Analysis",
    "News & Sentiment Analysis",
    "Fundamental Analysis",
)
_SECTION_SPLIT_RE = re.compile(
    r"(?m)^##\s+(Technical Analysis|News & Sentiment Analysis|Fundamental Analysis)\s*$"
)

# Maps a Concern.category to the specialist subagent best equipped to defend it.
CATEGORY_TO_SUBAGENT: dict[str, str] = {
    "technical": "technical",
    "fundamental": "financial",
    "valuation": "financial",
    "risk": "financial",
}


def _truncate_at_sentence(text: str, budget: int) -> str:
    """Trim ``text`` to ``budget`` characters, preferring a sentence boundary."""
    stripped = text.strip()
    if len(stripped) <= budget:
        return stripped
    head = stripped[:budget]
    for sep in ("\n\n", ". ", "。", "\n"):
        pos = head.rfind(sep)
        if pos >= int(budget * 0.55):
            return head[: pos + len(sep)].rstrip() + "\n[...truncated]"
    return head.rstrip() + "\n[...truncated]"


def build_balanced_report_excerpt(
    report: str,
    *,
    per_section_budget: int = 3500,
    fallback_total_budget: int = 9000,
) -> str:
    """Build a section-balanced excerpt across Technical, News, and Fundamental sections.

    Every present specialist section receives up to ``per_section_budget`` characters
    so a verbose Technical section can never push Fundamental valuation out of the
    Debater or Judge context window. If the report has no canonical section headings,
    falls back cleanly to ``fallback_total_budget``.
    """
    if not report or not report.strip():
        return ""

    # Strip appended Defense rounds when excerpting the base research report
    base_report = report.split("\n\n## Defense (Round")[0].strip()
    matches = list(_SECTION_SPLIT_RE.finditer(base_report))
    if not matches:
        return _truncate_at_sentence(base_report, fallback_total_budget)

    parts: list[str] = []
    for idx, match in enumerate(matches):
        heading = match.group(1)
        body_start = match.end()
        body_end = (
            matches[idx + 1].start() if idx + 1 < len(matches) else len(base_report)
        )
        body = base_report[body_start:body_end].strip()
        if not body:
            continue
        excerpt = _truncate_at_sentence(body, per_section_budget)
        parts.append(f"## {heading}\n{excerpt}")

    return (
        "\n\n".join(parts)
        if parts
        else _truncate_at_sentence(base_report, fallback_total_budget)
    )


def route_concerns_to_subagents(
    concerns: list[Concern],
    *,
    allowed_subagents: set[str],
    default_subagent: str = "financial",
) -> dict[str, list[Concern]]:
    """Group debated concerns by specialist subagent according to concern category.

    Technical concerns route to ``technical`` (when allowed); fundamental,
    valuation, and risk concerns route to ``financial`` (with news-specific
    catalyst/sentiment keywords in ``risk`` concerns routed to ``news`` when
    allowed). Respects user/strategy ``allowed_subagents`` constraints.
    """
    grouped: dict[str, list[Concern]] = defaultdict(list)
    news_keywords = (
        "news",
        "headline",
        "sentiment",
        "catalyst",
        "lawsuit",
        "regulator",
        "regulatory",
        "antitrust",
        "press",
        "rumor",
        "media",
    )

    for concern in concerns:
        target = CATEGORY_TO_SUBAGENT.get(concern.category, default_subagent)
        if concern.category == "risk" and "news" in allowed_subagents:
            combined_text = f"{concern.claim} {concern.challenge}".lower()
            if any(kw in combined_text for kw in news_keywords):
                target = "news"
        if target not in allowed_subagents:
            target = (
                default_subagent
                if default_subagent in allowed_subagents
                else next(iter(sorted(allowed_subagents)))
            )
        grouped[target].append(concern)

    return dict(grouped)
