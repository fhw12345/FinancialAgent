"""Structured synthesis helpers for Deep Research debate and rebuttal stages.

Eliminates brittle prose-repair subagent loops by converting non-JSON or
malformed debater/rebuttal outputs directly into strict Pydantic contracts
via a single tool-free ``with_structured_output()`` call.
"""

from __future__ import annotations

from typing import Any

import structlog
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from .debate_types import (
    Concern,
    DebaterOutput,
    DebaterOutputValidationError,
    RebuttalOutput,
    RebuttalOutputValidationError,
    _DebaterPayload,
    _RebuttalPayload,
    parse_debater_output_tolerant,
    parse_rebuttal_output_tolerant,
)

logger = structlog.get_logger()


async def parse_or_synthesize_debater_output(
    raw_text: str,
    *,
    llm: Any | None,
    termination_signal: str,
    config: RunnableConfig | None = None,
) -> DebaterOutput:
    """Parse debater JSON or fall back to a tool-free structured synthesis call."""
    try:
        return parse_debater_output_tolerant(raw_text)
    except DebaterOutputValidationError:
        if llm is None or not hasattr(llm, "with_structured_output"):
            raise
        logger.info("debater_structured_synthesis_fallback")
        synthesis_prompt = (
            "Extract the debater's analytical challenges from the draft below "
            "into the required structured schema. Preserve exact data points, "
            "citations, and severities from the draft. Do NOT invent new facts.\n"
            f"Note: only return an empty/terminated result if the draft explicitly "
            f"says '{termination_signal}'.\n\n"
            f"Draft debater response:\n{raw_text[:8000]}"
        )
        structured_llm = llm.with_structured_output(_DebaterPayload)
        payload = await structured_llm.ainvoke(
            [HumanMessage(content=synthesis_prompt)],
            config=config,
        )
        validated = (
            payload
            if isinstance(payload, _DebaterPayload)
            else _DebaterPayload.model_validate(payload, strict=True)
        )
        return DebaterOutput(
            concerns=validated.concerns,
            terminated=False,
            raw_text=validated.model_dump_json(),
        )


async def parse_or_synthesize_rebuttal_output(
    raw_text: str,
    *,
    concerns: list[Concern],
    llm: Any | None,
    config: RunnableConfig | None = None,
) -> RebuttalOutput:
    """Parse rebuttal JSON or fall back to a tool-free structured synthesis call."""
    try:
        return parse_rebuttal_output_tolerant(raw_text)
    except RebuttalOutputValidationError:
        if llm is None or not hasattr(llm, "with_structured_output"):
            raise
        expected_ids = ", ".join(c.id for c in concerns)
        logger.info(
            "rebuttal_structured_synthesis_fallback",
            expected_ids=expected_ids,
        )
        synthesis_prompt = (
            "Convert the specialist's rebuttal draft below into the required "
            "structured schema. Emit EXACTLY ONE rebuttal entry for each "
            f"concern ID ({expected_ids}) using the exact IDs, with status in "
            "{REFUTED, PARTIALLY_VALID, CONCEDED} and grounded defense/evidence "
            "from the draft. Do NOT invent new data.\n\n"
            f"Draft rebuttal response:\n{raw_text[:8000]}"
        )
        structured_llm = llm.with_structured_output(_RebuttalPayload)
        payload = await structured_llm.ainvoke(
            [HumanMessage(content=synthesis_prompt)],
            config=config,
        )
        validated = (
            payload
            if isinstance(payload, _RebuttalPayload)
            else _RebuttalPayload.model_validate(payload, strict=True)
        )
        return RebuttalOutput(
            rebuttals=validated.rebuttals,
            raw_text=validated.model_dump_json(),
        )
