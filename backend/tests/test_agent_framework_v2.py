"""Tests for the refactored Agent Framework v2 components.

Covers:
- Declarative ToolRegistry (category mapping, sealed vs live passthrough, optional key gating)
- Shared transient retry helper (`retry_transient_async`)
- Bilingual (EN + zh-CN) zero-tool guard on FinancialAnalysisReActAgent
- Native LangGraph subagent creation without extraneous filesystem tool schemas
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.agent.langgraph_react_agent import FinancialAnalysisReActAgent
from src.agent.retry import is_retryable_llm_error, retry_transient_async
from src.agent.tools.categorization import TOOL_CATEGORIES
from src.agent.tools.registry import (
    TOOL_SPECS,
    filter_available_tools,
    get_live_passthrough_tool_names,
)
from src.services.evidence.context import PASSTHROUGH_TOOLS


class TestDeclarativeToolRegistry:
    def test_categories_and_passthrough_derived_from_single_source(self) -> None:
        assert set(TOOL_CATEGORIES.keys()) == set(TOOL_SPECS.keys())
        assert PASSTHROUGH_TOOLS == get_live_passthrough_tool_names()
        # Core sealed statement tools must stay sealed (not live passthrough)
        assert "get_company_overview" not in PASSTHROUGH_TOOLS
        assert "get_financial_statements" not in PASSTHROUGH_TOOLS
        # Supplementary research tools must stay live passthrough
        assert "get_sec_filings_and_facts" in PASSTHROUGH_TOOLS
        assert "compute_valuation_model" in PASSTHROUGH_TOOLS
        assert "get_options_positioning" in PASSTHROUGH_TOOLS

    def test_filters_optional_fmp_tools_when_key_missing(self) -> None:
        tools = [
            SimpleNamespace(name="get_sec_filings_and_facts"),
            SimpleNamespace(name="get_earnings_call_transcript"),
            SimpleNamespace(name="get_revenue_segments"),
            SimpleNamespace(name="compute_valuation_model"),
        ]
        no_key = filter_available_tools(tools, settings=SimpleNamespace(fmp_api_key=""))
        assert [t.name for t in no_key] == [
            "get_sec_filings_and_facts",
            "compute_valuation_model",
        ]

        with_key = filter_available_tools(
            tools, settings=SimpleNamespace(fmp_api_key="demo-fmp-key")
        )
        assert [t.name for t in with_key] == [
            "get_sec_filings_and_facts",
            "get_earnings_call_transcript",
            "get_revenue_segments",
            "compute_valuation_model",
        ]


class TestSharedTransientRetry:
    def test_classifies_transient_vs_fatal_errors(self) -> None:
        assert is_retryable_llm_error(TimeoutError("timed out")) is True
        assert (
            is_retryable_llm_error(RuntimeError("HTTP 503 Service Unavailable")) is True
        )
        assert is_retryable_llm_error(RuntimeError("429 Too Many Requests")) is True
        assert is_retryable_llm_error(ValueError("invalid tool schema")) is False

    @pytest.mark.asyncio
    async def test_retries_transient_error_then_succeeds(self) -> None:
        calls = 0

        async def flaky() -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("502 Bad Gateway")
            return "ok"

        result = await retry_transient_async(
            flaky,
            operation_name="unit_test",
            max_retries=3,
            base_delay=0.001,
            max_delay=0.01,
        )
        assert result == "ok"
        assert calls == 2

    @pytest.mark.asyncio
    async def test_does_not_retry_non_retryable_error(self) -> None:
        calls = 0

        async def fatal() -> str:
            nonlocal calls
            calls += 1
            raise ValueError("bad request")

        with pytest.raises(ValueError, match="bad request"):
            await retry_transient_async(
                fatal,
                operation_name="unit_test",
                max_retries=3,
                base_delay=0.001,
            )
        assert calls == 1


class TestBilingualZeroToolGuard:
    def test_detects_chinese_and_english_financial_queries(self) -> None:
        agent = FinancialAnalysisReActAgent.__new__(FinancialAnalysisReActAgent)
        assert agent._query_likely_needs_tools("英伟达现在值得买吗？") is True
        assert agent._query_likely_needs_tools("帮我查一下苹果最新财报和估值") is True
        assert agent._query_likely_needs_tools("What is NVDA's current P/E?") is True
        assert agent._query_likely_needs_tools("你好") is False


class TestNativeSubagentPrompts:
    def test_no_contradictory_read_file_skill_instruction(self) -> None:
        from src.agent.subagents.debater import create_debater_subagent
        from src.agent.subagents.financial import create_financial_subagent
        from src.agent.subagents.news import create_news_subagent
        from src.agent.subagents.technical import create_technical_subagent

        fake_model = MagicMock()
        fake_model.bind_tools = MagicMock(return_value=fake_model)
        for factory in (
            lambda: create_financial_subagent({}, fake_model),
            lambda: create_technical_subagent({}, fake_model),
            lambda: create_news_subagent({}, fake_model),
            lambda: create_debater_subagent(fake_model, exa_api_key=""),
        ):
            sub = factory()
            assert "Use `read_file`" not in sub.config.system_prompt
            assert AsyncMock is not None
