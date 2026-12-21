"""Unit tests for consolidated Portfolio Analysis History cards."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.api.portfolio.history_consolidation import (
    build_consolidated_cards,
    enrich_message_for_display,
    parse_group_card_id,
)


def test_build_consolidated_cards_drops_user_only_chats() -> None:
    msgs = [
        {
            "message_id": "msg_u1",
            "role": "user",
            "content": "深度研究 NVDA：评估当前估值...",
            "timestamp": datetime(2026, 12, 17, 9, 41, tzinfo=UTC),
        }
    ]
    cards = build_consolidated_cards("chat_1", "NVDA, AI Analysis", False, msgs)
    assert cards == []


def test_build_consolidated_cards_merges_multi_tool_session_into_one_card() -> None:
    t0 = datetime(2026, 12, 17, 9, 33, tzinfo=UTC)
    msgs = [
        {
            "message_id": "msg_1",
            "role": "assistant",
            "content": "## 📊 Fibonacci Analysis - AAPL\nSupport $195",
            "timestamp": t0,
        },
        {
            "message_id": "msg_2",
            "role": "assistant",
            "content": (
                "---\n**Tool:** Company Overview\n---\n## Company Overview - AAPL"
            ),
            "timestamp": t0 + timedelta(seconds=20),
        },
        {
            "message_id": "msg_3",
            "role": "assistant",
            "content": "---\n**Tool:** Cash Flow Analysis\n---\n## Cash Flow - AAPL",
            "timestamp": t0 + timedelta(seconds=45),
        },
    ]
    cards = build_consolidated_cards(
        "chat_aapl", "AAPL Fibonacci Analysis", False, msgs
    )
    assert len(cards) == 1
    card = cards[0]
    assert card["chat_id"] == "grp_chat_aapl:msg_1:msg_3"
    assert card["message_count"] == 3
    assert card["symbol"] == "AAPL"
    assert "个股分析 · AAPL (3)" in card["title"]
    assert "3 analyses:" in card["preview"]
    assert parse_group_card_id(card["chat_id"]) == ("chat_aapl", "msg_1", "msg_3")


def test_build_consolidated_cards_splits_sessions_far_apart_in_time() -> None:
    t0 = datetime(2026, 12, 17, 9, 0, tzinfo=UTC)
    msgs = [
        {
            "message_id": "msg_a",
            "role": "assistant",
            "content": "Morning analysis for AAPL",
            "timestamp": t0,
        },
        {
            "message_id": "msg_b",
            "role": "assistant",
            "content": "Afternoon analysis for AAPL",
            "timestamp": t0 + timedelta(hours=3),
        },
    ]
    cards = build_consolidated_cards("chat_aapl", "AAPL Analysis", False, msgs)
    assert len(cards) == 2
    assert cards[0]["chat_id"] == "msg_a"
    assert cards[1]["chat_id"] == "msg_b"


def test_enrich_message_hydrates_cancelled_deep_research() -> None:
    msg = {
        "message_id": "msg_cancel",
        "role": "assistant",
        "content": "请求已取消。",
        "metadata": {
            "raw_data": {
                "deep_events": [
                    {
                        "type": "deep_subagent_result",
                        "subagent_name": "technical_analyst",
                        "status": "success",
                        "result_summary": "NVDA 支撑位 $118.25，阻力位 $128.00。",
                    },
                    {
                        "type": "deep_subagent_result",
                        "subagent_name": "financial_analyst",
                        "status": "success",
                        "result_summary": "基本面毛利率 74.9%。",
                    },
                ]
            }
        },
    }
    enriched = enrich_message_for_display(msg)
    assert "已保留部分研究结果" in enriched["content"]
    assert "技术面分析（已完成）" in enriched["content"]
    assert "基本面分析（已完成）" in enriched["content"]
    assert "NVDA 支撑位 $118.25" in enriched["content"]


@pytest.mark.asyncio
async def test_portfolio_chat_history_strictly_excludes_research_workbench_chats() -> (
    None
):
    from unittest.mock import MagicMock

    from src.api.portfolio.chats import get_portfolio_chat_history

    chats = [
        {"chat_id": "chat_workbench", "title": "SNDK Analysis"},
        {"chat_id": "chat_portfolio", "title": "Portfolio Decisions"},
    ]
    messages = [
        {
            "message_id": "msg_workbench",
            "chat_id": "chat_workbench",
            "role": "assistant",
            "content": "闪迪（SNDK）研发、生产和销售基于 NAND 闪存的产品。",
            "timestamp": datetime(2026, 12, 21, 3, 43, tzinfo=UTC),
            "metadata": {"raw_data": {"agent_type": "react_sdk"}},
        },
        {
            "message_id": "msg_portfolio",
            "chat_id": "chat_portfolio",
            "role": "assistant",
            "content": "## 📊 Holdings Deep Research\n\nFull v4-deep report for SNDK.",
            "timestamp": datetime(2026, 12, 21, 5, 30, tzinfo=UTC),
            "metadata": {
                "analysis_id": "run_1",
                "analysis_type": "portfolio",
                "raw_data": {"flow": "holdings", "symbols_analyzed": ["SNDK"]},
            },
        },
    ]

    class _FakeCursor:
        def __init__(self, rows: list[dict]) -> None:
            self._rows = rows

        def sort(self, *_args, **_kwargs):
            return self

        async def to_list(self, length=None):
            return [dict(r) for r in self._rows]

    class _FakeCollection:
        def __init__(self, rows: list[dict]) -> None:
            self._rows = rows

        def find(self, query: dict):
            matched = []
            for row in self._rows:
                if "chat_id" in query and row.get("chat_id") != query["chat_id"]:
                    continue
                if "role" in query and row.get("role") != query["role"]:
                    continue
                if "metadata.analysis_type" in query:
                    cond = query["metadata.analysis_type"]
                    val = (row.get("metadata") or {}).get("analysis_type")
                    if isinstance(cond, dict) and "$in" in cond:
                        if val not in cond["$in"]:
                            continue
                    elif val != cond:
                        continue
                matched.append(row)
            return _FakeCursor(matched)

    mongodb = MagicMock()
    mongodb.get_collection.side_effect = lambda name: (
        _FakeCollection(chats) if name == "chats" else _FakeCollection(messages)
    )

    from starlette.requests import Request

    req = Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/api/portfolio/chat-history",
            "headers": [],
            "query_string": b"",
            "client": ("127.0.0.1", 12345),
            "scheme": "http",
            "server": ("testserver", 80),
        }
    )
    resp = await get_portfolio_chat_history(request=req, mongodb=mongodb)
    assert len(resp["chats"]) == 1
    assert resp["chats"][0]["chat_id"] == "msg_portfolio"
    assert "持仓分析 · SNDK" in resp["chats"][0]["title"]


@pytest.mark.asyncio
async def test_phase1_uses_v4_deep_agent_when_requested_and_falls_back_cleanly() -> (
    None
):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from src.agent.portfolio.phase1_research import Phase1ResearchMixin

    class _Harness(Phase1ResearchMixin):
        pass

    harness = _Harness()
    harness.settings = SimpleNamespace(portfolio_analysis_batch_size=2)
    harness.deep_agent = SimpleNamespace(
        analyze=AsyncMock(
            return_value={
                "research_report": "## Technical + Fundamental + Debate Verdict for SNDK",
                "input_tokens": 1200,
                "output_tokens": 600,
            }
        )
    )
    harness.react_agent = SimpleNamespace(ainvoke=AsyncMock())

    result = await harness._analyze_symbol(
        symbol="SNDK",
        user_id="local",
        analysis_type="holding",
        suppress_chat=True,
        use_deep_research=True,
    )
    assert result is not None
    assert "Debate Verdict for SNDK" in result.analysis_text
    harness.deep_agent.analyze.assert_awaited_once()
    harness.react_agent.ainvoke.assert_not_awaited()

    # Fallback to v3 react_agent when deep_agent fails
    harness.deep_agent.analyze = AsyncMock(side_effect=RuntimeError("deep timeout"))
    harness.react_agent.ainvoke = AsyncMock(
        return_value={"final_answer": "Fallback v3 research report"}
    )
    fallback = await harness._analyze_symbol(
        symbol="SNDK",
        user_id="local",
        analysis_type="holding",
        suppress_chat=True,
        use_deep_research=True,
    )
    assert fallback is not None
    assert fallback.analysis_text == "Fallback v3 research report"
    harness.react_agent.ainvoke.assert_awaited_once()


def test_portfolio_progress_formats_rich_tool_debate_and_verdict_events() -> None:
    from src.services.portfolio_progress import (
        PortfolioProgressHub,
        format_deep_event_for_portfolio,
    )

    hub = PortfolioProgressHub()
    hub.start_run("holdings", "run_123", ["SNDK"])

    tool_start = format_deep_event_for_portfolio(
        "SNDK",
        {
            "type": "deep_tool_start",
            "subagent_name": "technical_analyst",
            "tool_name": "fibonacci_analysis_tool",
            "inputs": {"symbol": "SNDK", "period": "1y"},
        },
    )
    assert tool_start is not None
    assert "斐波那契" in tool_start["label_zh"]
    assert "period=1y" in (tool_start["detail_zh"] or "")

    # Snapshot JSON wrapped in LangChain ToolMessage repr must summarize cleanly
    snap_end = format_deep_event_for_portfolio(
        "SNDK",
        {
            "type": "deep_tool_end",
            "subagent_name": "financial_analyst",
            "tool_name": "get_financial_statements",
            "status": "success",
            "duration_ms": 210,
            "output_preview": (
                'content=\'{"snapshot_id": "snapshot_abc", "symbol": "SNDK", '
                '"coverage": {"quote": "complete", "financials": "complete"}}\' '
                "name='get_financial_statements'"
            ),
        },
    )
    assert snap_end is not None
    assert "snapshot_abc" not in (snap_end["detail_zh"] or "")
    assert "content=" not in (snap_end["detail_zh"] or "")

    # Search / news raw JSON payloads (e.g., Exa / yfinance+rss / Yahoo error)
    # must render clean human summaries, never raw JSON brackets or source keys.
    exa_end = format_deep_event_for_portfolio(
        "NVDA",
        {
            "type": "deep_tool_end",
            "subagent_name": "debater",
            "tool_name": "search_web_exa",
            "status": "success",
            "duration_ms": 510,
            "output_preview": (
                '{"source": "yfinance+rss", "results": [{"title": '
                '"Nvidia: The Market Is Pricing A Peak", "url": "https://example.com"}]}'
            ),
        },
    )
    assert exa_end is not None
    assert not (exa_end["detail_zh"] or "").startswith("{")
    assert "Nvidia: The Market Is Pricing A Peak" in (exa_end["detail_zh"] or "")

    yf_err = format_deep_event_for_portfolio(
        "SNDK",
        {
            "type": "deep_tool_end",
            "subagent_name": "debater",
            "tool_name": "fetch_yfinance_news",
            "status": "success",
            "duration_ms": 220,
            "output_preview": '{"source": "yahoo finance", "error": "YAHOO! FINANCE IS DOWN"}',
        },
    )
    assert yf_err is not None
    assert "数据源暂不可用" in (yf_err["detail_zh"] or "")
    assert "{" not in (yf_err["detail_zh"] or "")

    tool_end = format_deep_event_for_portfolio(
        "SNDK",
        {
            "type": "deep_tool_end",
            "subagent_name": "technical_analyst",
            "tool_name": "fibonacci_analysis_tool",
            "status": "success",
            "duration_ms": 510,
            "output_preview": "Support $84.20 / Resistance $99.50",
        },
    )
    assert tool_end is not None
    assert tool_end["duration_ms"] == 510
    assert "Support $84.20" in (tool_end["detail_zh"] or "")

    debate = format_deep_event_for_portfolio(
        "SNDK",
        {
            "type": "deep_debate_round",
            "round": 1,
            "summary": "Cycle risk remains elevated",
            "concerns": [{"severity": "HIGH", "claim": "NAND pricing cyclicality"}],
        },
    )
    assert debate is not None
    assert debate["highlights"] == ["[HIGH] NAND pricing cyclicality"]

    verdict = format_deep_event_for_portfolio(
        "SNDK",
        {
            "type": "deep_verdict",
            "risk_level": "MODERATE",
            "tool_count": 28,
            "total_duration_ms": 480000,
            "verdict_text": "x" * 12000,
        },
    )
    assert verdict is not None
    assert "12,000" in (verdict["detail_zh"] or "")

    for ev in (tool_start, tool_end, debate, verdict):
        hub.emit("holdings", ev)
    hub.finish_run("holdings", status="done", message="Archived")
    assert len(hub.snapshot("holdings")) == 6
