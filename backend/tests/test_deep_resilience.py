"""Unit tests for Deep Research market snapshot and partial report preservation."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.agent.deep_market_snapshot import (
    AuthoritativeMarketSnapshot,
    build_authoritative_snapshot,
)
from src.api.chat.streaming.deep_agent import _compile_partial_deep_report


@pytest.mark.asyncio
async def test_build_authoritative_snapshot_renders_single_price_anchor() -> None:
    fake_quote = SimpleNamespace(
        price=123.28,
        previous_close=119.22,
        ext_hours_price=124.5,
        ext_hours_session="pre",
        session="closed",
        latest_trading_day="2026-12-16",
        source="yfinance",
    )
    fake_overview = {
        "MarketCapitalization": "3010000000000",
        "EPS": "4.12",
        "PERatio": "29.92",
        "ForwardPE": "24.5",
        "Sector": "Technology",
        "Industry": "Semiconductors",
    }
    fake_dm = SimpleNamespace(
        get_quote=AsyncMock(return_value=fake_quote),
        _av_service=SimpleNamespace(
            get_company_overview=AsyncMock(return_value=fake_overview)
        ),
    )

    snap = await build_authoritative_snapshot("nvda", data_manager=fake_dm)
    assert isinstance(snap, AuthoritativeMarketSnapshot)
    assert snap.symbol == "NVDA"
    assert snap.regular_price == 123.28
    assert snap.ext_hours_price == 124.5
    block = snap.render_prompt_block()
    assert "Authoritative Market Snapshot (NVDA" in block
    assert "$123.28" in block
    assert "$124.50" in block
    assert "$3,010.0B" in block
    assert "29.92x" in block
    assert "do NOT use raw LaTeX delimiters" in block


def test_compile_partial_deep_report_preserves_completed_specialist_sections() -> None:
    events = [
        {"type": "deep_start", "symbol": "NVDA"},
        {
            "type": "deep_subagent_result",
            "subagent_name": "technical_analyst",
            "status": "success",
            "result_summary": "Support at $118.25, resistance at $128.00.",
        },
        {
            "type": "deep_subagent_result",
            "subagent_name": "financial_analyst",
            "status": "success",
            "result_summary": "Base case fair value $131.0 based on 20x FCF.",
        },
        {
            "type": "deep_subagent_result",
            "subagent_name": "debater",
            "status": "error",
            "result_summary": "timeout",
        },
    ]
    report = _compile_partial_deep_report(
        events, reason_banner="Run timed out during debate."
    )
    assert "Partial Research Preserved" in report
    assert "Technical Analysis (Completed)" in report
    assert "Fundamental Analysis (Completed)" in report
    assert "$118.25" in report
    assert "$131.0" in report
    assert "timeout" not in report


def test_compile_partial_deep_report_supports_chinese_locale() -> None:
    events = [
        {
            "type": "deep_subagent_result",
            "subagent_name": "technical_analyst",
            "status": "success",
            "result_summary": "支撑位 $118.25。",
        },
    ]
    report = _compile_partial_deep_report(
        events,
        reason_banner="深度分析超时（10 分钟限制）。",
        language="zh-CN",
    )
    assert "已保留部分研究结果" in report
    assert "技术面分析（已完成）" in report
    assert "支撑位 $118.25" in report


def test_compile_partial_deep_report_returns_empty_when_no_specialist_finished() -> (
    None
):
    assert (
        _compile_partial_deep_report(
            [{"type": "deep_start"}], reason_banner="Cancelled early."
        )
        == ""
    )
