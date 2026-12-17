"""Unit tests for institutional Peer Comps and Earnings Surprise tools."""

from __future__ import annotations

from src.agent.tools.categorization import TOOL_CATEGORIES
from src.agent.tools.institutional_tools import (
    _extract_peer_row,
    create_institutional_tools,
    format_earnings_surprises_markdown,
    format_peer_comparison_markdown,
    resolve_peer_symbols,
)


def test_extract_peer_row_guards_adr_currency_mismatch() -> None:
    row = _extract_peer_row(
        "TSM",
        {
            "currentPrice": 333.4,
            "marketCap": 1.73e12,
            "freeCashflow": 1.04e12,
            "currency": "USD",
            "financialCurrency": "TWD",
        },
    )
    assert row["fcf_yield"] is None


def test_resolve_peer_symbols_supports_curated_custom_and_sector() -> None:
    assert resolve_peer_symbols("nvda") == ["AMD", "AVGO", "TSM", "INTC"]
    assert resolve_peer_symbols("AAPL", peers="msft, aapl, googl") == ["MSFT", "GOOGL"]
    fallback = resolve_peer_symbols("XYZ", sector="Energy")
    assert "XOM" in fallback
    assert "XYZ" not in fallback


def test_format_peer_comparison_markdown_computes_relative_premium() -> None:
    rows = [
        {
            "symbol": "NVDA",
            "price": 130.0,
            "market_cap": 3.2e12,
            "trailing_pe": 35.0,
            "forward_pe": 30.0,
            "revenue_growth": 0.72,
            "gross_margin": 0.75,
            "operating_margin": 0.62,
            "fcf_yield": 0.025,
        },
        {
            "symbol": "AMD",
            "price": 150.0,
            "market_cap": 2.4e11,
            "trailing_pe": 40.0,
            "forward_pe": 25.0,
            "revenue_growth": 0.25,
            "gross_margin": 0.53,
            "operating_margin": 0.22,
            "fcf_yield": 0.015,
        },
        {
            "symbol": "AVGO",
            "price": 170.0,
            "market_cap": 8.0e11,
            "trailing_pe": 30.0,
            "forward_pe": 25.0,
            "revenue_growth": 0.40,
            "gross_margin": 0.68,
            "operating_margin": 0.42,
            "fcf_yield": 0.028,
        },
    ]
    md = format_peer_comparison_markdown("NVDA", rows)
    assert "| **NVDA** | $130.00 | $3.20T |" in md
    assert "Peer median Forward P/E: 25.0x (NVDA trades at 20.0% premium" in md
    assert "Source: yfinance [YF-PEERS-NVDA-" in md


def test_format_earnings_surprises_markdown_summarizes_beats_and_next_date() -> None:
    quarters = [
        {
            "date": "2026-11-19",
            "eps_estimate": 0.85,
            "eps_actual": 0.92,
            "surprise_pct": 8.24,
        },
        {
            "date": "2026-08-20",
            "eps_estimate": 0.78,
            "eps_actual": 0.75,
            "surprise_pct": -3.85,
        },
    ]
    md = format_earnings_surprises_markdown(
        "NVDA", quarters, next_earnings_date="2027-02-24"
    )
    assert "Next Expected Earnings Date**: 2027-02-24" in md
    assert "1 beat(s), 1 miss(es)" in md
    assert "| 2026-11-19 | $0.85 | $0.92 | +0.07 | +8.24% |" in md
    assert "Source: yfinance [YF-SURP-NVDA-" in md


def test_institutional_tools_registered_in_financial_category() -> None:
    tools = create_institutional_tools()
    names = [getattr(t, "name", "") for t in tools]
    assert "get_peer_comparison" in names
    assert "get_earnings_surprises" in names
    assert TOOL_CATEGORIES["get_peer_comparison"] == "financial"
    assert TOOL_CATEGORIES["get_earnings_surprises"] == "financial"
