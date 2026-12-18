"""Unit tests for consolidated Portfolio Analysis History cards."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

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
