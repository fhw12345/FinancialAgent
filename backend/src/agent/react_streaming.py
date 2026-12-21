"""True token-streaming runner for LangGraph ReAct agent via ``astream_events``."""

from __future__ import annotations

import asyncio
import time
import typing
from collections.abc import Callable
from datetime import datetime
from typing import Any

import structlog
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig

from ..core.utils import extract_token_usage_from_messages, message_content_to_text

logger = structlog.get_logger()

# Bilingual keywords indicating a query needs real-time financial data tools.
FINANCIAL_TOOL_KEYWORDS: tuple[str, ...] = (
    "stock",
    "price",
    "market",
    "share",
    "ticker",
    "analyze",
    "analysis",
    "earnings",
    "revenue",
    "profit",
    "how is",
    "how's",
    "what's happening",
    "what about",
    "today",
    "performance",
    "chart",
    "trend",
    "outlook",
    "fibonacci",
    "stochastic",
    "technical",
    "fundamental",
    "buy",
    "sell",
    "invest",
    "portfolio",
    "sector",
    "bull",
    "bear",
    "support",
    "resistance",
    "valuation",
    "p/e",
    "dividend",
    "insider",
    "movers",
    "gainers",
    "losers",
    "tesla",
    "tsla",
    "aapl",
    "apple",
    "msft",
    "microsoft",
    "googl",
    "google",
    "amzn",
    "amazon",
    "nvda",
    "nvidia",
    "meta",
    "nflx",
    "netflix",
    "股价",
    "行情",
    "财报",
    "营收",
    "净利润",
    "现金流",
    "估值",
    "市盈率",
    "目标价",
    "期权",
    "看跌",
    "看涨",
    "最大痛点",
    "内部交易",
    "技术分析",
    "基本面",
    "支撑位",
    "阻力位",
    "值得买",
    "能买吗",
    "怎么看",
    "走势",
    "英伟达",
    "苹果",
    "微软",
    "特斯拉",
    "谷歌",
    "亚马逊",
)


def query_likely_needs_tools(query: str) -> bool:
    """Detect if a query likely needs real-time financial data tools."""
    query_lower = query.lower()
    return any(kw in query_lower for kw in FINANCIAL_TOOL_KEYWORDS)


async def run_react_agent_streaming(
    *,
    graph: Any,
    messages: list[BaseMessage],
    user_message: str,
    chat_id: str | None = None,
    additional_callbacks: list[typing.Any] | None = None,
    langfuse_handler: Any | None = None,
    on_token: Callable[[str], Any] | None = None,
    on_stage: Callable[[str], Any] | None = None,
    needs_tools_check: Callable[[str], bool] | None = None,
) -> dict[str, Any]:
    """Execute a compiled LangGraph ReAct graph with real-time token streaming.

    Streams natural-language tokens from non-tool-call LLM chunks to ``on_token``
    while emitting live stage transitions to ``on_stage`` and buffering any
    trailing ``[chat_title: ...]`` tag so internal title directives never leak.
    """
    trace_id = f"trace_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
    agent_start_time = time.perf_counter()

    config: RunnableConfig = {"recursion_limit": 50}
    callbacks: list[Any] = []
    if additional_callbacks:
        callbacks.extend(additional_callbacks)
    if langfuse_handler:
        callbacks.append(langfuse_handler)
    if callbacks:
        config["callbacks"] = callbacks

    logger.info(
        "ReAct agent streaming invocation started",
        trace_id=trace_id,
        chat_id=chat_id,
        user_message_preview=user_message[:100],
    )

    title_tail_buf = ""
    streamed_any_token = False
    final_messages: list[BaseMessage] = []
    streamed_text_parts: list[str] = []
    active_llm_run_id: str | None = None
    has_completed_tools = False
    writing_stage_emitted = False

    def _emit_stage(stage: str) -> None:
        if on_stage is not None:
            on_stage(stage)

    def _emit_token(text: str) -> None:
        nonlocal streamed_any_token, writing_stage_emitted
        if not text:
            return
        if not writing_stage_emitted:
            writing_stage_emitted = True
            _emit_stage("writing")
        streamed_any_token = True
        if on_token is not None:
            on_token(text)

    def _push_live_text(delta: str) -> None:
        nonlocal title_tail_buf
        if not delta:
            return
        combined = title_tail_buf + delta
        bracket_idx = combined.rfind("[")
        if bracket_idx != -1:
            suffix = combined[bracket_idx:]
            lower_suffix = suffix.lower()
            if "[chat_title:".startswith(lower_suffix) or lower_suffix.startswith(
                "[chat_title:"
            ):
                if bracket_idx > 0:
                    _emit_token(combined[:bracket_idx])
                title_tail_buf = suffix
                return
        title_tail_buf = ""
        _emit_token(combined)

    try:
        async for event in graph.astream_events(
            {"messages": messages},
            config=config,
            version="v2",
        ):
            ev_type = event.get("event")
            if ev_type == "on_chat_model_start":
                # Only track the outermost chat model run (ignore any nested
                # delegate runs so tokens can never be double-emitted).
                if active_llm_run_id is None:
                    active_llm_run_id = str(event.get("run_id") or "")
                    _emit_stage("synthesizing" if has_completed_tools else "planning")
            elif ev_type == "on_chat_model_end":
                if (
                    active_llm_run_id
                    and str(event.get("run_id") or "") == active_llm_run_id
                ):
                    active_llm_run_id = None
            elif ev_type == "on_tool_start":
                _emit_stage("fetching_data")
            elif ev_type == "on_tool_end":
                has_completed_tools = True
            elif ev_type == "on_chat_model_stream":
                ev_run_id = str(event.get("run_id") or "")
                if active_llm_run_id and ev_run_id and ev_run_id != active_llm_run_id:
                    continue
                chunk = (event.get("data") or {}).get("chunk")
                if chunk is None:
                    continue
                if getattr(chunk, "tool_call_chunks", None) or getattr(
                    chunk, "tool_calls", None
                ):
                    continue
                text = message_content_to_text(getattr(chunk, "content", ""))
                if text:
                    streamed_text_parts.append(text)
                    _push_live_text(text)
            elif ev_type == "on_chain_end":
                output = (event.get("data") or {}).get("output")
                if isinstance(output, dict) and isinstance(
                    output.get("messages"), list
                ):
                    final_messages = list(output["messages"])

        if title_tail_buf:
            if not title_tail_buf.strip().lower().startswith("[chat_title:"):
                _emit_token(title_tail_buf)
            title_tail_buf = ""

        if final_messages:
            final_message = final_messages[-1]
            final_answer = message_content_to_text(
                final_message.content if hasattr(final_message, "content") else ""
            )
        else:
            final_answer = "".join(streamed_text_parts)

        tool_messages = [
            msg for msg in final_messages if msg.__class__.__name__ == "ToolMessage"
        ]

        if (
            len(tool_messages) == 0
            and not streamed_any_token
            and needs_tools_check is not None
            and needs_tools_check(user_message)
        ):
            nudge = HumanMessage(
                content=(
                    "You have not used any tools yet. This query requires "
                    "real-time financial data. Please call the appropriate "
                    "tools to gather data before answering."
                )
            )
            retry_result = await asyncio.wait_for(
                graph.ainvoke(
                    {"messages": list(final_messages or messages) + [nudge]},
                    config=config,
                ),
                timeout=60.0,
            )
            final_messages = list(retry_result.get("messages") or [])
            if final_messages:
                fm = final_messages[-1]
                final_answer = message_content_to_text(
                    fm.content if hasattr(fm, "content") else ""
                )
            tool_messages = [
                msg for msg in final_messages if msg.__class__.__name__ == "ToolMessage"
            ]

        total_input_tokens, total_output_tokens, _ = extract_token_usage_from_messages(
            final_messages
        )
        agent_duration_ms = int((time.perf_counter() - agent_start_time) * 1000)

        logger.info(
            "ReAct agent streaming invocation completed",
            trace_id=trace_id,
            total_messages=len(final_messages),
            tool_executions=len(tool_messages),
            final_answer_length=len(final_answer),
            streamed_tokens=streamed_any_token,
            input_tokens=total_input_tokens,
            output_tokens=total_output_tokens,
            agent_duration_ms=agent_duration_ms,
        )
        return {
            "trace_id": trace_id,
            "messages": final_messages,
            "final_answer": final_answer,
            "tool_executions": len(tool_messages),
            "input_tokens": total_input_tokens,
            "output_tokens": total_output_tokens,
            "total_tokens": total_input_tokens + total_output_tokens,
            "agent_duration_ms": agent_duration_ms,
            "streamed_tokens": streamed_any_token,
        }
    except Exception as e:
        agent_duration_ms = int((time.perf_counter() - agent_start_time) * 1000)
        logger.error(
            "ReAct agent streaming invocation failed",
            trace_id=trace_id,
            error=str(e),
            error_type=type(e).__name__,
            agent_duration_ms=agent_duration_ms,
        )
        return {
            "trace_id": trace_id,
            "messages": messages,
            "final_answer": f"Agent execution failed: {e!s}",
            "error": str(e),
            "tool_executions": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "agent_duration_ms": agent_duration_ms,
            "streamed_tokens": streamed_any_token,
        }
