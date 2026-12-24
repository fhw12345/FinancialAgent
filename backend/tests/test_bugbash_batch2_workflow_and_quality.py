"""Regression tests for Bug Bash Batch 2:
- #04: Short-ticker news entity verification (SA vs Banco Santander S.A. / Embraer S.A.)
- #11: Chinese company-name alias search ("苹果" -> AAPL, "特斯拉" -> TSLA)
- #12: Clean markdown news summaries without raw <details>/<summary> HTML tags
- #14: Live evaluation pricing catalog includes gpt-6.2-sol & gemini-4-neon
"""

from __future__ import annotations

from src.evals.pricing import resolve_pricing
from src.services.formatters.market import MarketFormatter, filter_relevant_news_feed
from src.services.symbol_search_service import (
    resolve_chinese_alias,
    search_local_symbols,
)


def test_short_ticker_sa_drops_unrelated_sa_corporations() -> None:
    feed = [
        {
            "title": "Banco Santander, S.A. Reports Higher European Loan Growth",
            "summary": "Banco Santander S.A. posted strong Q4 retail banking earnings.",
            "overall_sentiment_score": 0.45,
            "source": "Reuters",
            "url": "https://example.com/san",
            "ticker_sentiment": [{"ticker": "SAN", "relevance_score": "0.9"}],
        },
        {
            "title": "Embraer S.A. Wins Regional Jet Order in South America",
            "summary": "Embraer S.A. signed a delivery contract for 20 aircraft.",
            "overall_sentiment_score": 0.35,
            "source": "Bloomberg",
            "url": "https://example.com/erj",
        },
        {
            "title": "Seabridge Gold (NYSE: SA) Advances KSM Project Milestones",
            "summary": "Seabridge Gold reported updated reserves for its BC gold asset.",
            "overall_sentiment_score": 0.40,
            "source": "Mining.com",
            "url": "https://example.com/sa",
            "ticker_sentiment": [{"ticker": "SA", "relevance_score": "0.85"}],
        },
    ]

    kept, dropped = filter_relevant_news_feed(
        feed, "SA", company_name="Seabridge Gold Inc."
    )
    assert dropped == 2
    assert len(kept) == 1
    assert "Seabridge Gold" in kept[0]["title"]

    md = MarketFormatter.format_news_sentiment(
        raw_data={"feed": feed},
        symbol="SA",
        invoked_at="2026-12-24T12:00:00Z",
        company_name="Seabridge Gold Inc.",
    )
    assert "Seabridge Gold" in md
    assert "Santander" not in md
    assert "Embraer" not in md
    assert "2 unrelated articles filtered out" in md
    # Bug #12: no raw HTML tags leaked in markdown
    assert "<details>" not in md
    assert "<summary>" not in md


def test_chinese_company_aliases_resolve_local_symbols() -> None:
    assert resolve_chinese_alias("苹果") == "AAPL"
    assert resolve_chinese_alias("特斯拉") == "TSLA"
    assert resolve_chinese_alias("英伟达") == "NVDA"

    apple_results = search_local_symbols("苹果", limit=5)
    tesla_results = search_local_symbols("特斯拉", limit=5)
    assert any(r.symbol == "AAPL" for r in apple_results)
    assert any(r.symbol == "TSLA" for r in tesla_results)


def test_eval_pricing_catalog_covers_modern_models() -> None:
    p1, src1 = resolve_pricing("gpt-6.2-sol", {})
    assert src1 == "catalog_estimate"
    assert p1.input_per_million_usd > 0

    p2, src2 = resolve_pricing("gemini-4-neon", {})
    assert src2 == "catalog_estimate"
    assert p2.output_per_million_usd > 0
