"""
Alpha Vantage Agent Tools for LLM Access.

Provides rich markdown outputs with metadata and trend analysis.
All tools use AlphaVantageMarketDataService for market data access.

This module is organized into the following submodules:
- quotes: Stock quotes and symbol search
- fundamentals: Company overview, financial statements, insider activity, ETF holdings
- news: News sentiment analysis
- technical: Market movers, commodities, and technical indicators
"""

import typing
from typing import Any

from src.services.alphavantage_market_data import AlphaVantageMarketDataService
from src.services.alphavantage_response_formatter import AlphaVantageResponseFormatter

from ...valuation_engine import create_valuation_tools
from ..fmp_tools import create_fmp_tools
from ..institutional_tools import create_institutional_tools
from ..sec_edgar.tools import create_sec_edgar_tools
from ..us_market_intelligence import create_us_market_intelligence_tools
from .fundamentals import create_fundamental_tools
from .news import create_news_tools
from .quotes import create_quote_tools
from .technical import create_technical_tools

__all__ = ["create_alpha_vantage_tools"]


def create_alpha_vantage_tools(
    service: AlphaVantageMarketDataService,
    formatter: AlphaVantageResponseFormatter,
    data_manager: Any | None = None,
) -> list[typing.Any]:
    """
    Create Alpha Vantage agent tools with service dependency injection.

    Args:
        service: Initialized AlphaVantageMarketDataService instance
        formatter: AlphaVantageResponseFormatter for consistent markdown output
        data_manager: Optional DataManager. When provided, the quote tool
            routes through the Finnhub → yfinance → AV fallback chain instead
            of always calling AV directly.

    Returns:
        List of LangChain tools for agent access
    """
    # Collect tools from all submodules
    tools = []

    # Quote tools (get_stock_quote, search_ticker)
    tools.extend(create_quote_tools(service, data_manager=data_manager))

    # Fundamental tools (company_overview, financial_statements, insider_activity, etf_holdings)
    tools.extend(create_fundamental_tools(service, formatter))

    # News tools (get_news_sentiment)
    tools.extend(create_news_tools(service, formatter))

    # Technical tools (market_movers, copper_commodity, trend_indicator, momentum_indicator, volume_indicator)
    tools.extend(create_technical_tools(service, formatter))

    # Institutional zero-key comps (with Finnhub dynamic peers when configured)
    tools.extend(create_institutional_tools(data_manager=data_manager))

    # Zero-key SEC EDGAR official filings, XBRL facts, and Form 4 tools
    tools.extend(create_sec_edgar_tools())

    # Optional FMP tools (earnings call transcripts & product/geo segments)
    # Gated by declarative registry: skipped automatically when FMP_API_KEY is unset
    # so LLMs never waste tool turns or schema tokens on unconfigured endpoints.
    tools.extend(create_fmp_tools())

    # Deterministic Python valuation calculator (EV/EBITDA, FCF Yield, 3-scenario matrix)
    tools.extend(create_valuation_tools())

    # Zero-key US consensus/short interest, options positioning, and macro regime
    fred_key = str(
        getattr(getattr(service, "settings", None), "fred_api_key", "") or ""
    )
    redis_cache = getattr(data_manager, "_cache", None) if data_manager else None
    tools.extend(
        create_us_market_intelligence_tools(
            data_manager=data_manager,
            fred_api_key=fred_key,
            redis_cache=redis_cache,
        )
    )

    from ..registry import filter_available_tools

    return filter_available_tools(
        tools, settings=getattr(service, "settings", None)
    )
