"""Unit tests for Phase 4: Prompt Caching, Dynamic Planner, and Proactive Alerts."""

from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from src.agent.deep_market_snapshot import AuthoritativeMarketSnapshot
from src.agent.dynamic_planner import build_execution_plan
from src.agent.routed_chat_model import RoutedChatModel
from src.services.llm.context import ResolvedTarget
from src.services.portfolio_alerts import evaluate_holding_alerts
from src.services.run_trace import extract_cache_read_tokens
from src.services.thesis_ledger import ThesisEntry


def test_dynamic_planner_prunes_specialists_and_escalates_debate() -> None:
    calm_snap = AuthoritativeMarketSnapshot(
        symbol="MSFT",
        as_of="2026-12-24",
        regular_price=430.0,
        previous_close=428.0,
        trailing_pe=34.0,
        forward_pe=29.0,
    )
    calm_plan = build_execution_plan(
        symbol="MSFT",
        user_message="Analyze MSFT",
        snapshot=calm_snap,
        max_debate_rounds=2,
    )
    assert calm_plan.active_specialists == ("technical", "news", "financial")
    assert calm_plan.debate_rounds == 1
    assert len(calm_plan.focus_hypotheses) >= 2

    volatile_snap = AuthoritativeMarketSnapshot(
        symbol="SNDK",
        as_of="2026-12-24",
        regular_price=80.0,
        previous_close=90.0,  # -11.1% drop
        trailing_pe=85.0,
    )
    hot_plan = build_execution_plan(
        symbol="SNDK",
        user_message="SNDK 暴跌风险大吗",
        constraints=("exclude_news",),
        snapshot=volatile_snap,
        max_debate_rounds=2,
    )
    assert "news" not in hot_plan.active_specialists
    assert hot_plan.debate_rounds == 2
    assert len(hot_plan.escalation_reasons) >= 2
    assert "Dynamic Research Execution Plan" in hot_plan.render_prompt_block()


def test_anthropic_prompt_cache_control_and_usage_extraction() -> None:
    target = ResolvedTarget(
        provider="anthropic",
        model="claude-sonnet-5",
        role="verdict",
        api="anthropic-messages",
        generation="g1",
        routing_revision=1,
    )
    long_sys = SystemMessage(content="S" * 1500)
    msgs = [long_sys, HumanMessage(content="Analyze NVDA")]
    cached = RoutedChatModel._apply_anthropic_prompt_cache(target, msgs)
    assert isinstance(cached[0].content, list)
    assert cached[0].content[0]["cache_control"] == {"type": "ephemeral"}

    ai = AIMessage(
        content="ok",
        usage_metadata={
            "input_tokens": 2000,
            "output_tokens": 400,
            "total_tokens": 2400,
            "input_token_details": {"cache_read": 1500},
        },
    )
    assert extract_cache_read_tokens(ai) == 1500


def test_proactive_portfolio_alerts_detect_move_cap_and_targets() -> None:
    thesis_nvda = ThesisEntry(
        thesis_id="t_nvda",
        symbol="NVDA",
        run_id="r1",
        action="BUY",
        conviction="HIGH",
        risk_level="MODERATE",
        anchor_price=120.0,
        bear_target=100.0,
        base_target=145.0,
        bull_target=160.0,
        key_insight="AI demand",
    )
    thesis_sndk = ThesisEntry(
        thesis_id="t_sndk",
        symbol="SNDK",
        run_id="r2",
        action="SELL",
        conviction="MEDIUM",
        risk_level="HIGH",
        anchor_price=90.0,
        bear_target=75.0,
        base_target=88.0,
        bull_target=105.0,
        key_insight="NAND cycle",
    )
    alerts = evaluate_holding_alerts(
        holdings=[
            {
                "symbol": "NVDA",
                "current_price": 165.0,
                "previous_close": 150.0,  # +10%
                "market_value": 60000.0,  # 60% > 25% cap
            },
            {
                "symbol": "SNDK",
                "current_price": 72.0,  # below bear_target 75
                "previous_close": 73.0,
                "market_value": 10000.0,
            },
        ],
        total_equity=100000.0,
        max_position_pct=25.0,
        latest_thesis_by_symbol={"NVDA": thesis_nvda, "SNDK": thesis_sndk},
        now_iso="2026-12-24T06:30:00+00:00",
    )
    kinds = {a.kind for a in alerts}
    assert "price_spike" in kinds
    assert "cap_breach" in kinds
    assert "bull_target_hit" in kinds
    assert "bear_target_breached" in kinds
