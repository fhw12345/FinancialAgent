"""Unit tests for Priority #5: 5-Stock Evaluation Regression Suite."""

from __future__ import annotations

import pytest

from src.evals.live_gateway import FakeLiveModelGateway
from src.evals.live_runner import run_live_evaluation
from src.evals.live_schemas import LiveEvaluationRequest, ToolEvidence
from src.evals.rubric import evaluate_deterministic_rubric
from src.evals.stock_regression import (
    evaluate_debate_challenge_coverage,
    evaluate_price_anchor_criterion,
    load_stock_regression_cases,
)


def test_stock_regression_suite_covers_five_distinct_archetypes() -> None:
    cases = load_stock_regression_cases()
    assert len(cases) == 5
    symbols = [c.current_symbol for c in cases]
    assert symbols == ["NVDA", "AAPL", "CAT", "T", "TSLA"]
    for case in cases:
        assert case.expected_flow == "v3"
        assert case.require_source_evidence is True
        assert case.check_price_anchor is True
        assert "get_stock_quote" in case.required_tools


def test_price_anchor_criterion_passes_within_tolerance_and_flags_drift() -> None:
    quote_evidence = [
        ToolEvidence(
            tool_name="get_stock_quote",
            output="NVDA current price is $123.28 (previous close $119.22) [YF-Q-NVDA]",
            source_id="YF-Q-NVDA",
            success=True,
        )
    ]
    good = evaluate_price_anchor_criterion(
        "NVDA is trading at $123.50 with strong momentum.",
        quote_evidence,
    )
    assert good.passed is True
    assert good.score == 1.0

    drifted = evaluate_price_anchor_criterion(
        "NVDA current price is $145.00 based on stale data.",
        quote_evidence,
    )
    assert drifted.passed is False
    assert drifted.score == 0.0


def test_deterministic_rubric_enforces_price_anchor_when_enabled() -> None:
    case = load_stock_regression_cases()[0]
    tools = [
        ToolEvidence(
            tool_name="get_stock_quote",
            output="NVDA current price is $123.28 [YF-Q-NVDA-2026-12-17]",
            source_id="YF-Q-NVDA-2026-12-17",
            success=True,
        ),
        ToolEvidence(
            tool_name="get_peer_comparison",
            output="NVDA vs AMD/AVGO comps [YF-PEERS-NVDA-2026-12-17]",
            source_id="YF-PEERS-NVDA-2026-12-17",
            success=True,
        ),
        ToolEvidence(
            tool_name="get_earnings_surprises",
            output="4 beats in 4 quarters [YF-SURP-NVDA-2026-12-17]",
            source_id="YF-SURP-NVDA-2026-12-17",
            success=True,
        ),
    ]
    rubric = evaluate_deterministic_rubric(
        case,
        observed_flow="v3",
        final_answer="NVDA current price is $123.28 and beat EPS 4 straight quarters.",
        tools=tools,
    )
    anchor_criterion = next(
        c for c in rubric.criteria if c.criterion == "price_anchor_consistency"
    )
    assert anchor_criterion.passed is True
    assert rubric.score == 1.0


def test_debate_challenge_coverage_metric() -> None:
    events = [
        {"type": "deep_debate_round", "concerns": ["Valuation risk"]},
        {"type": "deep_rebuttal_result", "rebuttals": ["Growth offsets multiple"]},
        {"type": "deep_debate_round", "concerns": ["Margin compression"]},
    ]
    assert evaluate_debate_challenge_coverage(events) == 0.5
    assert evaluate_debate_challenge_coverage([]) == 0.0


@pytest.mark.asyncio
async def test_stock_regression_lane_requires_injected_gateway() -> None:
    with pytest.raises(ValueError, match="injected production gateway"):
        await run_live_evaluation(
            LiveEvaluationRequest(
                lane="stock_regression",
                enabled=True,
                max_cost_usd=2.0,
                case_limit=5,
            )
        )


@pytest.mark.asyncio
async def test_stock_regression_lane_runs_with_custom_gateway() -> None:
    request = LiveEvaluationRequest(
        lane="stock_regression",
        enabled=True,
        max_cost_usd=2.0,
        case_limit=1,
    )

    class StubStockGateway(FakeLiveModelGateway):
        async def generate(self, case, observed_flow, *, max_cost_usd):
            del max_cost_usd
            evidence = [
                ToolEvidence(
                    tool_name="get_stock_quote",
                    output="NVDA current price is $123.28 [YF-Q-NVDA]",
                    source_id="YF-Q-NVDA",
                    success=True,
                ),
                ToolEvidence(
                    tool_name="get_peer_comparison",
                    output="Peer median Forward P/E 20x [YF-PEERS-NVDA]",
                    source_id="YF-PEERS-NVDA",
                    success=True,
                ),
                ToolEvidence(
                    tool_name="get_earnings_surprises",
                    output="4 consecutive beats [YF-SURP-NVDA]",
                    source_id="YF-SURP-NVDA",
                    success=True,
                ),
            ]
            from src.evals.live_schemas import LiveTargetResult

            return LiveTargetResult(
                observed_flow=observed_flow,
                final_answer="NVDA trades at $123.28 with 4 beats [YF-Q-NVDA].",
                tools=evidence,
                prompt_versions={"financial-system": "financial-system@4"},
                model_usages=[self._usage("react_agent", 120, 60)],
                duration_ms=10,
            )

    report = await run_live_evaluation(request, gateway=StubStockGateway(request))
    assert report.status == "completed"
    assert report.gates_passed is True
    assert report.results[0].case_id == "reg_nvda_growth_comps"
