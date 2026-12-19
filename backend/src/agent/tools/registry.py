"""Declarative registry for financial agent tools.

Centralizes tool metadata (domain category, sealed-evidence mode, optional
API-key gates) in one place so adding or gating a tool no longer requires
keeping three separate registries (`TOOL_CATEGORIES`, `PASSTHROUGH_TOOLS`,
and ad-hoc factories) manually in sync.
"""

from __future__ import annotations

import typing
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from ...core.config import Settings, get_settings

ToolCategory = Literal[
    "technical",
    "news",
    "financial",
    "insights",
    "options",
    "commodities",
    "independent",
    "other",
]
EvidenceMode = Literal["sealed", "live"]


@dataclass(frozen=True)
class ToolSpec:
    """Declarative metadata for one registered agent tool."""

    name: str
    category: ToolCategory
    evidence_mode: EvidenceMode = "live"
    requires_settings_key: str | None = None

    def is_available(self, settings: Settings | None = None) -> bool:
        """Return True when this tool's optional credential prerequisites are met."""
        if not self.requires_settings_key:
            return True
        active_settings = settings or get_settings()
        return bool(
            str(getattr(active_settings, self.requires_settings_key, "") or "").strip()
        )


# Single source of truth for all agent tool metadata.
TOOL_SPECS: dict[str, ToolSpec] = {
    # Technical Analysis Tools
    "fibonacci_analysis_tool": ToolSpec("fibonacci_analysis_tool", "technical", "live"),
    "stochastic_analysis_tool": ToolSpec(
        "stochastic_analysis_tool", "technical", "live"
    ),
    "get_historical_prices": ToolSpec("get_historical_prices", "technical", "sealed"),
    # News / Sentiment Tools
    "get_news_sentiment": ToolSpec("get_news_sentiment", "news", "sealed"),
    "get_market_movers": ToolSpec("get_market_movers", "news", "live"),
    "finnhub_news": ToolSpec("finnhub_news", "news", "sealed"),
    # Financial / Fundamental Tools
    "get_company_overview": ToolSpec("get_company_overview", "financial", "sealed"),
    "get_financial_statements": ToolSpec(
        "get_financial_statements", "financial", "sealed"
    ),
    "get_company_earnings": ToolSpec("get_company_earnings", "financial", "live"),
    "get_insider_activity": ToolSpec("get_insider_activity", "financial", "sealed"),
    "get_etf_holdings": ToolSpec("get_etf_holdings", "financial", "live"),
    "search_ticker": ToolSpec("search_ticker", "financial", "live"),
    "finnhub_quote": ToolSpec("finnhub_quote", "financial", "sealed"),
    "finnhub_insider_trades": ToolSpec(
        "finnhub_insider_trades", "financial", "sealed"
    ),
    "get_stock_quote": ToolSpec("get_stock_quote", "financial", "sealed"),
    "get_peer_comparison": ToolSpec("get_peer_comparison", "financial", "live"),
    "get_earnings_surprises": ToolSpec("get_earnings_surprises", "financial", "live"),
    "get_sec_filings_and_facts": ToolSpec(
        "get_sec_filings_and_facts", "financial", "live"
    ),
    "get_sec_insider_form4": ToolSpec("get_sec_insider_form4", "financial", "live"),
    "get_analyst_consensus_and_positioning": ToolSpec(
        "get_analyst_consensus_and_positioning", "financial", "live"
    ),
    "compute_valuation_model": ToolSpec("compute_valuation_model", "financial", "live"),
    # Optional FMP tools — only exposed to LLMs when FMP_API_KEY is configured
    "get_earnings_call_transcript": ToolSpec(
        "get_earnings_call_transcript",
        "financial",
        "live",
        requires_settings_key="fmp_api_key",
    ),
    "get_revenue_segments": ToolSpec(
        "get_revenue_segments",
        "financial",
        "live",
        requires_settings_key="fmp_api_key",
    ),
    # Market Insights & Macro Regime Tools
    "list_insight_categories": ToolSpec("list_insight_categories", "insights", "live"),
    "get_insight_category": ToolSpec("get_insight_category", "insights", "live"),
    "get_insight_metric": ToolSpec("get_insight_metric", "insights", "live"),
    "get_insight_trend": ToolSpec("get_insight_trend", "insights", "live"),
    "get_macro_regime": ToolSpec("get_macro_regime", "insights", "live"),
    # Options Tools
    "get_put_call_ratio": ToolSpec("get_put_call_ratio", "options", "live"),
    "get_options_positioning": ToolSpec("get_options_positioning", "options", "live"),
    # Commodities Tools
    "get_copper_commodity": ToolSpec("get_copper_commodity", "commodities", "live"),
    # Independent Verification Tools (debater only)
    "fetch_yfinance_news": ToolSpec("fetch_yfinance_news", "independent", "live"),
    "search_web_exa": ToolSpec("search_web_exa", "independent", "live"),
}


def get_tool_spec(tool_name: str) -> ToolSpec | None:
    """Look up declarative metadata for a tool by name."""
    return TOOL_SPECS.get(tool_name)


def get_live_passthrough_tool_names() -> frozenset[str]:
    """Return registered tool names permitted to run live inside sealed scopes."""
    return frozenset(
        name for name, spec in TOOL_SPECS.items() if spec.evidence_mode == "live"
    )


def filter_available_tools(
    tools: list[Any],
    *,
    settings: Settings | None = None,
) -> list[Any]:
    """Filter out tools whose optional credential prerequisites are not configured.

    Prevents LLMs from wasting tool turns and schema tokens on unconfigured
    optional providers (such as FMP when ``FMP_API_KEY`` is unset).
    """
    active_settings = settings or get_settings()
    available: list[Any] = []
    for tool_obj in tools:
        name = str(getattr(tool_obj, "name", tool_obj))
        spec = TOOL_SPECS.get(name)
        if spec is None or spec.is_available(active_settings):
            available.append(tool_obj)
    return available


def build_category_map() -> dict[str, str]:
    """Derive legacy ``tool_name -> category`` mapping from ``TOOL_SPECS``."""
    return {name: spec.category for name, spec in TOOL_SPECS.items()}


def collect_local_analysis_tools(
    *,
    fibonacci_analyzer: Any | None = None,
    stochastic_analyzer: Any | None = None,
    data_manager: Any | None = None,
    market_service: Any | None = None,
) -> list[Callable[..., typing.Any]]:
    """Build local technical/OHLCV tools (Fibonacci, Stochastic, Historical Prices)."""
    from .local_technical import (
        create_fibonacci_tool,
        create_historical_prices_tool,
        create_stochastic_tool,
    )

    tools: list[Callable[..., typing.Any]] = []
    if fibonacci_analyzer is not None:
        tools.append(create_fibonacci_tool(fibonacci_analyzer))
    if stochastic_analyzer is not None:
        tools.append(create_stochastic_tool(stochastic_analyzer))
    tools.append(create_historical_prices_tool(data_manager, market_service))
    return tools
