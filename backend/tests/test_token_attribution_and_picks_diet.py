"""Unit tests for 4D token attribution, context anatomy, and Today's Picks diet."""

from __future__ import annotations

from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool

from src.agent.concise_screen_agent import (
    CONCISE_SCREEN_TOOL_NAMES,
    RunTraceToolCallback,
    _wrap_truncated_tool,
)
from src.services.run_trace import (
    RunTraceRecorder,
    run_trace_scope,
    trace_node_scope,
)
from src.services.token_attribution import (
    build_trace_attribution,
    estimate_input_anatomy,
    estimate_text_tokens,
)


def test_estimate_input_anatomy_sums_to_actual_input_tokens() -> None:
    messages = [
        SystemMessage(content="S" * 1000),
        HumanMessage(content="Analyze NVDA" * 20),
        AIMessage(content="Calling quote and news."),
        ToolMessage(content="N" * 8000, name="get_news_sentiment", tool_call_id="1"),
        ToolMessage(content="P" * 2000, name="get_stock_quote", tool_call_id="2"),
    ]
    anat = estimate_input_anatomy(messages, actual_input_tokens=12000, bound_tool_count=4)
    total = (
        anat["system_and_tools_tokens"]
        + anat["tool_output_tokens"]
        + anat["history_and_prompt_tokens"]
    )
    assert total == 12000
    assert anat["tool_output_tokens"] > anat["system_and_tools_tokens"]
    assert anat["tool_message_count"] == 2
    assert anat["bound_tool_count"] == 4
    assert anat["top_tools_in_context"][0]["tool"] == "get_news_sentiment"
    assert anat["top_tools_in_context"][1]["tool"] == "get_stock_quote"


def test_estimate_input_anatomy_zero_usage_returns_zeros() -> None:
    anat = estimate_input_anatomy([], actual_input_tokens=0, bound_tool_count=0)
    assert anat["system_and_tools_tokens"] == 0
    assert anat["tool_output_tokens"] == 0
    assert anat["history_and_prompt_tokens"] == 0
    assert anat["top_tools_in_context"] == []


def test_run_trace_attribution_groups_by_symbol_node_model_and_diagnostics() -> None:
    rec = RunTraceRecorder(
        run_id="run_test_attr",
        entry_point="portfolio_picks",
        symbols=["AVGO", "ARM"],
    )
    with run_trace_scope(rec):
        with trace_node_scope(node="picks_screen", symbol="AVGO"):
            rec.record_llm_span(
                role="portfolio_research",
                provider="dashscope",
                model="qwen3.5-plus",
                duration_ms=1200,
                input_tokens=4000,
                output_tokens=300,
                input_anatomy={
                    "system_and_tools_tokens": 3000,
                    "tool_output_tokens": 0,
                    "history_and_prompt_tokens": 1000,
                    "tool_message_count": 0,
                    "bound_tool_count": 4,
                    "top_tools_in_context": [],
                },
            )
            rec.record_tool_span(
                tool_name="get_news_sentiment",
                duration_ms=420,
                output_chars=7000,
                cache_hit=False,
            )
            rec.record_llm_span(
                role="portfolio_research",
                provider="dashscope",
                model="qwen3.5-plus",
                duration_ms=1800,
                input_tokens=16000,
                output_tokens=600,
                reasoning_tokens=200,
                input_anatomy={
                    "system_and_tools_tokens": 3000,
                    "tool_output_tokens": 12000,
                    "history_and_prompt_tokens": 1000,
                    "tool_message_count": 2,
                    "bound_tool_count": 4,
                    "top_tools_in_context": [
                        {"tool": "get_news_sentiment", "est_tokens": 2000}
                    ],
                },
            )
        with trace_node_scope(node="picks_screen", symbol="ARM"):
            rec.record_llm_span(
                role="portfolio_research",
                provider="dashscope",
                model="qwen3.5-plus",
                duration_ms=1500,
                input_tokens=8000,
                output_tokens=400,
                input_anatomy={
                    "system_and_tools_tokens": 2000,
                    "tool_output_tokens": 5000,
                    "history_and_prompt_tokens": 1000,
                    "tool_message_count": 1,
                    "bound_tool_count": 4,
                    "top_tools_in_context": [],
                },
            )

    doc = rec.to_document(status="done")
    # Turn indices increment independently per (symbol, node)
    assert [sp["turn_index"] for sp in doc["spans"]] == [1, 2, 1]
    assert doc["tool_spans"][0]["est_output_tokens"] == estimate_text_tokens("x" * 7000)

    attr = doc["attribution"]
    assert attr["anatomy"]["tool_output_tokens"] == 17000
    assert attr["anatomy"]["system_and_tools_tokens"] == 8000
    assert attr["anatomy"]["reasoning_tokens"] == 200
    assert attr["anatomy"]["visible_output_tokens"] == 1100

    assert [row["key"] for row in attr["by_symbol"]] == ["AVGO", "ARM"]
    assert attr["by_symbol"][0]["calls"] == 2
    assert attr["by_node"][0]["key"] == "picks_screen"
    assert attr["by_model"][0]["key"] == "dashscope/qwen3.5-plus"
    assert attr["top_heavy_tools"][0]["tool_name"] == "get_news_sentiment"
    # Tool output is >50% of grand tokens -> diagnostic warning emitted
    assert any(d["severity"] == "warn" for d in attr["diagnostics"])


def test_build_trace_attribution_backfills_legacy_spans_without_anatomy() -> None:
    legacy_spans = [
        {
            "node": "portfolio_research",
            "symbol": "",
            "provider": "dashscope",
            "model": "qwen3.5-plus",
            "input_tokens": 10000,
            "output_tokens": 500,
            "reasoning_tokens": 0,
            "duration_ms": 1000,
            "estimated_cost_usd": 0.0046,
        }
    ]
    attr = build_trace_attribution(legacy_spans, [])
    assert attr["anatomy"]["history_and_prompt_tokens"] == 10000
    assert attr["by_symbol"][0]["key"] == "PORTFOLIO"


@pytest.mark.asyncio
async def test_wrap_truncated_tool_caps_payload_and_preserves_source() -> None:
    async def _big_tool(symbol: str) -> str:
        body = f"News for {symbol}: " + ("headline detail " * 500)
        return body + "\nSource: AlphaVantage News API"

    tool = StructuredTool.from_function(
        coroutine=_big_tool,
        name="get_news_sentiment",
        description="Get news",
    )
    wrapped = _wrap_truncated_tool(tool, max_chars=1000)
    out = await wrapped.ainvoke({"symbol": "NVDA"})
    assert len(out) < 1200
    assert "truncated" in out
    assert "Source: AlphaVantage News API" in out


@pytest.mark.asyncio
async def test_run_trace_tool_callback_records_spans() -> None:
    rec = RunTraceRecorder(run_id="run_cb", entry_point="portfolio_picks")
    cb = RunTraceToolCallback()
    rid = uuid4()
    with run_trace_scope(rec), trace_node_scope(node="picks_screen", symbol="MSFT"):
        await cb.on_tool_start({"name": "get_stock_quote"}, "MSFT", run_id=rid)
        await cb.on_tool_end("Price: $420.50\nSource: yfinance", run_id=rid)

    assert len(rec.tool_spans) == 1
    sp = rec.tool_spans[0]
    assert sp["tool_name"] == "get_stock_quote"
    assert sp["symbol"] == "MSFT"
    assert sp["node"] == "picks_screen"
    assert sp["output_chars"] == len("Price: $420.50\nSource: yfinance")
    assert sp["est_output_tokens"] > 0
    assert len(CONCISE_SCREEN_TOOL_NAMES) == 4
