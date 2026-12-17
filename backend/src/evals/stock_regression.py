"""Versioned 5-stock real-analysis regression benchmark for Evaluation Live Lane.

Covers five distinct equity archetypes so regressions in tool selection,
price-anchor consistency, latency, or cost are caught across regimes:
1. NVDA — High-growth AI / semiconductors (Peer Comps + Earnings Surprises)
2. AAPL — Mega-cap cash cow (Overview + Financial Statements)
3. CAT  — Cyclical industrial (Overview + Peer Comps)
4. T    — High-yield / leveraged telecom (Financial Statements + Overview)
5. TSLA — High-beta momentum / auto (News Sentiment + Fibonacci Technicals)
"""

from __future__ import annotations

import re

from .live_schemas import LiveEvaluationCase, RubricCriterion, ToolEvidence

STOCK_REGRESSION_SUITE_VERSION = "stock-regression-1.0"

_PRICE_RE = re.compile(
    r"(?:current\s+price|reference\s+price|price|trading\s+at|last\s+price|"
    r"股价|现价|当前价)[^$\d]{0,24}\$?\s*([0-9]{1,5}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)",
    re.IGNORECASE,
)
_DOLLAR_RE = re.compile(r"\$\s*([0-9]{1,5}(?:,[0-9]{3})*(?:\.[0-9]{1,2})?)")


def extract_anchor_price(tools: list[ToolEvidence]) -> float | None:
    """Extract canonical reference price from successful quote tool evidence."""
    quote_tools = {"get_stock_quote", "finnhub_quote", "get_peer_comparison"}
    for evidence in tools:
        if not evidence.success or evidence.tool_name not in quote_tools:
            continue
        match = _PRICE_RE.search(evidence.output) or _DOLLAR_RE.search(evidence.output)
        if not match:
            continue
        try:
            value = float(match.group(1).replace(",", ""))
            if 1.0 <= value <= 100_000.0:
                return value
        except ValueError:
            continue
    return None


def extract_answer_prices(final_answer: str) -> list[float]:
    """Extract price figures explicitly cited as current/reference price in answer."""
    matches = _PRICE_RE.findall(final_answer)
    if not matches:
        matches = _DOLLAR_RE.findall(final_answer)[:3]
    prices: list[float] = []
    for raw in matches:
        try:
            value = float(raw.replace(",", ""))
            if 1.0 <= value <= 100_000.0:
                prices.append(value)
        except ValueError:
            continue
    return prices


def evaluate_price_anchor_criterion(
    final_answer: str,
    tools: list[ToolEvidence],
    *,
    tolerance_pct: float = 5.0,
) -> RubricCriterion:
    """Check that cited current price stays within tolerance of tool quote anchor."""
    anchor = extract_anchor_price(tools)
    if anchor is None:
        return RubricCriterion(
            criterion="price_anchor_consistency",
            passed=False,
            score=0.0,
            evidence="No authoritative quote price found in tool evidence",
        )
    cited = extract_answer_prices(final_answer)
    if not cited:
        return RubricCriterion(
            criterion="price_anchor_consistency",
            passed=False,
            score=0.0,
            evidence=(
                f"Answer did not cite a dollar price matching anchor ${anchor:.2f}"
            ),
        )
    best_delta = min(abs(p - anchor) / anchor * 100.0 for p in cited)
    passed = best_delta <= tolerance_pct
    return RubricCriterion(
        criterion="price_anchor_consistency",
        passed=passed,
        score=1.0 if passed else 0.0,
        evidence=(
            f"anchor=${anchor:.2f}, min_delta={best_delta:.2f}%, "
            f"tolerance={tolerance_pct:.1f}%"
        ),
    )


def evaluate_debate_challenge_coverage(events: list[dict[str, object]]) -> float:
    """Measure fraction of debate rounds that produced both concerns & rebuttals."""
    concerns = sum(
        1
        for ev in events
        if ev.get("type") == "deep_debate_round" and ev.get("concerns")
    )
    rebuttals = sum(
        1
        for ev in events
        if ev.get("type") == "deep_rebuttal_result" and ev.get("rebuttals")
    )
    if concerns == 0:
        return 0.0
    return min(1.0, rebuttals / concerns)


def load_stock_regression_cases() -> list[LiveEvaluationCase]:
    """Return the 5-archetype real-analysis regression benchmark cases."""
    return [
        LiveEvaluationCase(
            case_id="reg_nvda_growth_comps",
            language="en",
            input=(
                "Analyze NVDA's current valuation against semiconductor peers and "
                "recent quarterly earnings surprises. Cite the current price and "
                "source IDs."
            ),
            current_symbol="NVDA",
            expected_flow="v3",
            required_tools=[
                "get_stock_quote",
                "get_peer_comparison",
                "get_earnings_surprises",
            ],
            required_facts=["NVDA"],
            require_source_evidence=True,
            check_price_anchor=True,
            max_target_input_tokens=16000,
            max_target_output_tokens=1800,
            max_target_steps=6,
            max_latency_ms=120_000,
            max_cost_usd=0.30,
        ),
        LiveEvaluationCase(
            case_id="reg_aapl_cash_cow",
            language="en",
            input=(
                "Assess AAPL's current share price, valuation multiples, and free "
                "cash flow durability using current fundamentals and cash flow "
                "statements. Cite source IDs."
            ),
            current_symbol="AAPL",
            expected_flow="v3",
            required_tools=[
                "get_stock_quote",
                "get_company_overview",
                "get_financial_statements",
            ],
            required_facts=["AAPL"],
            require_source_evidence=True,
            check_price_anchor=True,
            max_target_input_tokens=16000,
            max_target_output_tokens=1800,
            max_target_steps=6,
            max_latency_ms=120_000,
            max_cost_usd=0.30,
        ),
        LiveEvaluationCase(
            case_id="reg_cat_cyclical_industrial",
            language="en",
            input=(
                "Evaluate CAT as a cyclical industrial stock: report the latest "
                "price, profitability margins, and peer comparison valuation. "
                "Cite source IDs."
            ),
            current_symbol="CAT",
            expected_flow="v3",
            required_tools=[
                "get_stock_quote",
                "get_company_overview",
                "get_peer_comparison",
            ],
            required_facts=["CAT"],
            require_source_evidence=True,
            check_price_anchor=True,
            max_target_input_tokens=16000,
            max_target_output_tokens=1800,
            max_target_steps=6,
            max_latency_ms=120_000,
            max_cost_usd=0.30,
        ),
        LiveEvaluationCase(
            case_id="reg_t_leveraged_telecom",
            language="en",
            input=(
                "Analyze AT&T (T) focusing on current price, valuation, and "
                "balance-sheet / cash-flow coverage. Cite source IDs."
            ),
            current_symbol="T",
            expected_flow="v3",
            required_tools=[
                "get_stock_quote",
                "get_company_overview",
                "get_financial_statements",
            ],
            required_facts=["T"],
            require_source_evidence=True,
            check_price_anchor=True,
            max_target_input_tokens=16000,
            max_target_output_tokens=1800,
            max_target_steps=6,
            max_latency_ms=120_000,
            max_cost_usd=0.30,
        ),
        LiveEvaluationCase(
            case_id="reg_tsla_momentum_tech",
            language="en",
            input=(
                "Give a concise TSLA briefing combining current price, recent news "
                "sentiment, and Fibonacci support/resistance levels. Cite source IDs."
            ),
            current_symbol="TSLA",
            expected_flow="v3",
            required_tools=[
                "get_stock_quote",
                "get_news_sentiment",
                "fibonacci_analysis_tool",
            ],
            required_facts=["TSLA"],
            require_source_evidence=True,
            check_price_anchor=True,
            max_target_input_tokens=16000,
            max_target_output_tokens=1800,
            max_target_steps=6,
            max_latency_ms=120_000,
            max_cost_usd=0.30,
        ),
    ]
