"""Lightweight, token-frugal ReAct screen graph & tool-trace callback for v3 flows.

Solves two problems observed in Today's Picks traces:
1. Binding all 32 tools (~14k fixed schema tokens/turn) + verbose tool payloads
   inflated a 200-word screen card to ~150k input tokens ($0.72/run).
   ``build_concise_screen_agent`` binds only the 4 essential screening tools
   (`get_stock_quote`, `get_company_overview`, `get_news_sentiment`,
   `get_historical_prices`) with a compact 3,500-char payload cap per tool.
2. ``RunTraceToolCallback`` records every LangChain v3 tool execution (name,
   latency, output_chars, est_output_tokens, status) into ``active_run_trace()``
   so tool calls appear in the Traces & Cost waterfall alongside v4-deep runs.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from functools import wraps
from typing import Any
from uuid import UUID

from langchain_core.callbacks.base import AsyncCallbackHandler
from langchain_core.messages import BaseMessage, SystemMessage
from langchain_core.tools import StructuredTool

CONCISE_SCREEN_TOOL_NAMES: frozenset[str] = frozenset(
    {
        "get_stock_quote",
        "get_company_overview",
        "get_news_sentiment",
        "get_historical_prices",
    }
)
MAX_CONCISE_TOOL_CHARS = 3500


class RunTraceToolCallback(AsyncCallbackHandler):
    """Records v3 ReAct tool calls & payload sizes into ``active_run_trace()``."""

    def __init__(self) -> None:
        super().__init__()
        self._starts: dict[UUID, float] = {}
        self._names: dict[UUID, str] = {}

    async def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        self._starts[run_id] = time.perf_counter()
        self._names[run_id] = str(serialized.get("name") or "tool")

    async def on_tool_end(
        self,
        output: Any,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        from ..services.run_trace import active_run_trace

        t0 = self._starts.pop(run_id, None)
        name = self._names.pop(run_id, "tool")
        dur_ms = int((time.perf_counter() - t0) * 1000) if t0 is not None else 0
        raw = getattr(output, "content", output)
        out_chars = len(str(raw)) if raw is not None else 0
        trace = active_run_trace()
        if trace is not None:
            trace.record_tool_span(
                tool_name=name,
                duration_ms=dur_ms,
                status="ok",
                cache_hit=False,
                output_chars=out_chars,
            )

    async def on_tool_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        **kwargs: Any,
    ) -> None:
        from ..services.run_trace import active_run_trace

        t0 = self._starts.pop(run_id, None)
        name = self._names.pop(run_id, "tool")
        dur_ms = int((time.perf_counter() - t0) * 1000) if t0 is not None else 0
        trace = active_run_trace()
        if trace is not None:
            trace.record_tool_span(
                tool_name=name,
                duration_ms=dur_ms,
                status="error",
                cache_hit=False,
                output_chars=0,
                error=f"{type(error).__name__}: {error}",
            )


def _wrap_truncated_tool(tool: Any, max_chars: int = MAX_CONCISE_TOOL_CHARS) -> Any:
    """Wrap a StructuredTool to cap verbose outputs while keeping Source lines."""
    original_fn: Callable[..., Any] = tool.coroutine or tool.func
    is_async = asyncio.iscoroutinefunction(original_fn)

    @wraps(original_fn)
    async def _bounded(**kwargs: Any) -> str:
        res = await original_fn(**kwargs) if is_async else original_fn(**kwargs)
        text = str(res)
        if len(text) <= max_chars:
            return text
        # Preserve trailing Source: provenance line if present
        tail_lines = [
            ln for ln in text.splitlines()[-4:] if ln.strip().startswith("Source:")
        ]
        keep_head = max_chars - 240
        truncated = (
            text[:keep_head].rstrip()
            + f"\n...[truncated {len(text) - keep_head} chars for fast screen]"
        )
        if tail_lines:
            truncated += "\n" + "\n".join(tail_lines)
        return truncated

    return StructuredTool(
        name=tool.name,
        description=tool.description,
        args_schema=tool.args_schema,
        coroutine=_bounded,
        func=lambda **kwargs: None,
    )


def build_concise_screen_agent(llm: Any, all_tools: list[Any]) -> Any | None:
    """Build a compact 4-tool ReAct agent dedicated to fast Today's Picks screening."""
    from langgraph.prebuilt import create_react_agent

    selected = [
        _wrap_truncated_tool(t)
        for t in all_tools
        if getattr(t, "name", "") in CONCISE_SCREEN_TOOL_NAMES
    ]
    if not selected:
        return None

    def _concise_prompt(state: dict[str, Any]) -> list[BaseMessage]:
        existing = list(state.get("messages") or [])
        sys_text = (
            "You are a fast, disciplined US equity screening analyst. "
            "Use the provided market tools once to gather quote, valuation, and "
            "key recent catalysts, then immediately output the requested 5-bullet "
            "screen card with concrete price levels. Never repeat tool calls."
        )
        return [SystemMessage(content=sys_text), *existing]

    return create_react_agent(llm, selected, prompt=_concise_prompt)
