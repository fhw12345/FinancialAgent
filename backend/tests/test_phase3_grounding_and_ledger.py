"""Unit tests for Phase 3: Groundedness Verifier, Follow-up Grounding, Thesis Evaluation."""

from __future__ import annotations

import pytest

from src.agent.deep_market_snapshot import AuthoritativeMarketSnapshot
from src.agent.groundedness_verifier import (
    build_deep_context_summary,
    render_followup_grounding_block,
    verify_report_groundedness,
)
from src.api.portfolio.thesis_ledger import (
    _compute_target_progress,
    _evaluate_direction_hit,
)
from src.services.thesis_ledger import ThesisEntry


def _sample_snapshot() -> AuthoritativeMarketSnapshot:
    return AuthoritativeMarketSnapshot(
        symbol="NVDA",
        as_of="2026-12-24 06:00 UTC",
        regular_price=140.0,
        market_cap=3_400_000_000_000.0,
        trailing_pe=52.0,
        forward_pe=33.0,
        eps_ttm=2.69,
    )


def test_groundedness_verifier_passes_aligned_report() -> None:
    snap = _sample_snapshot()
    md = (
        "## NVDA 深度研报\n"
        "- 当前价：$141.00\n"
        "- 总市值：$3.45T\n"
        "- 市盈率 (TTM)：53.5x\n"
        "- 预期市盈率：34.0x\n"
    )
    report = verify_report_groundedness(md, snap)
    assert len(report.checks) == 4
    assert report.all_passed is True
    assert report.discrepancy_count == 0
    footer = report.render_markdown_footer(is_zh=True)
    assert "数据锚点核对摘要" in footer
    assert "✅" in footer


def test_groundedness_verifier_flags_numeric_drift() -> None:
    snap = _sample_snapshot()
    md = "## NVDA 深度研报\n- 当前价：$110.00\n- Trailing P/E: 80.0x\n"
    report = verify_report_groundedness(md, snap)
    assert len(report.checks) == 2
    assert report.all_passed is False
    assert report.discrepancy_count == 2
    footer = report.render_markdown_footer(is_zh=True)
    assert "⚠️" in footer
    assert "$140.00" in footer


def test_followup_grounding_summary_and_render() -> None:
    snap = _sample_snapshot()
    summary = build_deep_context_summary(
        symbol="NVDA",
        snapshot=snap,
        verdict={
            "action": "BUY",
            "conviction": "HIGH",
            "risk_level": "MODERATE",
            "key_insight": "Data center demand remains supply-constrained.",
        },
        concerns=[{"claim": "Hyperscaler capex digestion risk"}],
    )
    block = render_followup_grounding_block(summary)
    assert "PRIOR DEEP RESEARCH GROUNDING" in block
    assert "NVDA" in block
    assert "$140.00" in block
    assert "BUY" in block
    assert "Hyperscaler capex digestion risk" in block


def test_thesis_direction_hit_and_target_progress() -> None:
    assert _evaluate_direction_hit("BUY", 5.2) is True
    assert _evaluate_direction_hit("BUY", -2.0) is False
    assert _evaluate_direction_hit("SELL", -4.5) is True
    assert _evaluate_direction_hit("HOLD", 2.0) is True
    assert _evaluate_direction_hit("HOLD", 12.0) is False

    entry = ThesisEntry(
        thesis_id="t1",
        symbol="NVDA",
        run_id="r1",
        action="BUY",
        conviction="HIGH",
        risk_level="MODERATE",
        anchor_price=100.0,
        bear_target=85.0,
        base_target=120.0,
        bull_target=140.0,
        key_insight="Test",
    )
    assert _compute_target_progress(entry, 110.0) == pytest.approx(50.0)
    assert _compute_target_progress(entry, 120.0) == pytest.approx(100.0)
