"""Local technical analysis and historical OHLCV tools.

Extracted from ``FinancialAnalysisReActAgent`` so the ReAct agent orchestrator
stays focused on graph compilation and invocation rather than inline tool logic.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd
import structlog
from langchain_core.tools import tool

logger = structlog.get_logger()


def create_fibonacci_tool(analyzer: Any) -> Any:
    """Create compressed Fibonacci analysis tool with W1.9 stale-swing sanity gate."""
    if analyzer is None:
        raise RuntimeError("Fibonacci analyzer requires DataManager")

    @tool
    async def fibonacci_analysis_tool(
        symbol: str,
        timeframe: str = "1d",
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> str:
        """
        Analyze stock using Fibonacci retracement with focus on golden ratio zone.

        Detects major trends and calculates the 61.5%-61.8% golden pressure zone,
        which is the most significant Fibonacci level for trading decisions.

        IMPORTANT: Use the current date from system prompt to calculate dates.
        For "past 6 months": end_date = today, start_date = today - 180 days.
        Always use YYYY-MM-DD format for dates.

        Args:
            symbol: Stock ticker symbol (e.g., "AAPL", "TSLA")
            timeframe: Time interval - "1d" (daily), "1w" (weekly), "1M" (monthly)
            start_date: Start date in YYYY-MM-DD format (calculate from current date)
            end_date: End date in YYYY-MM-DD format (usually today's date)

        Returns:
            Actionable Fibonacci analysis with golden zone context
        """
        try:
            result = await analyzer.analyze(
                symbol=symbol,
                timeframe=timeframe,
                start_date=start_date,
                end_date=end_date,
            )

            top_trends = result.raw_data.get("top_trends", [])
            if not top_trends:
                return f"Fibonacci: {symbol} - No significant trends detected"

            trend = top_trends[0]
            trend_type = trend["type"]
            is_uptrend = "Uptrend" in trend_type
            high, low = trend["high"], trend["low"]
            period = trend.get("period", "N/A")

            pz = result.pressure_zone
            current = result.current_price
            if pz is None:
                return f"Fibonacci: {symbol} - No pressure zone available"
            zone_upper = pz["upper_bound"]
            zone_lower = pz["lower_bound"]

            # SANITY GATE (W1.9): swing-range freshness.
            breakout_pct = 0.0
            if current > high:
                breakout_pct = (current - high) / high * 100
                range_position = "above_range"
            elif current < low:
                breakout_pct = (low - current) / low * 100
                range_position = "below_range"
            else:
                range_position = "in_range"

            stale_warning = ""
            if range_position != "in_range" and breakout_pct > 5.0:
                stale_warning = (
                    f"\n⚠️ STALE FIB SWING: current ${current:.2f} is "
                    f"{breakout_pct:.1f}% {range_position.split('_')[0]} the "
                    f"${low:.2f}-${high:.2f} range. The levels below are "
                    f"reference only — DO NOT cite them as support/"
                    f"resistance in the analysis. Re-run with a wider "
                    f"date window or switch to fib extension targets."
                )

            if current > zone_upper:
                if is_uptrend:
                    zone_status = f"above golden zone → ${zone_upper:.2f} is support"
                else:
                    zone_status = (
                        "above golden zone → broke resistance, trend may reverse"
                    )
            elif current < zone_lower:
                if is_uptrend:
                    zone_status = "below golden zone → support broken, trend weakening"
                else:
                    zone_status = f"below golden zone → ${zone_lower:.2f} is resistance"
            else:
                zone_status = "⚠️ IN GOLDEN ZONE - key decision area"

            return (
                f"Fibonacci: {symbol} | {timeframe} | {period}\n"
                f"Trend: {trend_type} ${low:.2f}→${high:.2f}\n"
                f"Golden Zone (61.5%-61.8%): ${zone_lower:.2f}-${zone_upper:.2f}\n"
                f"Current ${current:.2f} → {zone_status}\n"
                f"range_position: {range_position}{stale_warning}"
            )

        except Exception as e:
            logger.error("Fibonacci tool failed", symbol=symbol, error=str(e))
            return f"Fibonacci analysis error for {symbol}: {e!s}"

    return fibonacci_analysis_tool


def create_stochastic_tool(analyzer: Any) -> Any:
    """Create compressed Stochastic oscillator analysis tool."""
    if analyzer is None:
        raise RuntimeError("Stochastic analyzer requires DataManager")

    @tool
    async def stochastic_analysis_tool(
        symbol: str,
        timeframe: str = "1d",
        k_period: int = 14,
        d_period: int = 3,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> str:
        """
        Analyze stock using Stochastic Oscillator.

        Identifies overbought/oversold conditions, bullish/bearish crossovers,
        and divergence patterns using %K and %D lines.

        IMPORTANT: Use the current date from system prompt to calculate dates.
        For recent analysis, use end_date = today. Always use YYYY-MM-DD format.

        Args:
            symbol: Stock ticker symbol (e.g., "AAPL", "TSLA")
            timeframe: Time interval - "1h", "1d", "1w", "1M" (default: "1d")
            k_period: Period for %K calculation (default: 14)
            d_period: Period for %D calculation (default: 3)
            start_date: Start date in YYYY-MM-DD format (calculate from current date)
            end_date: End date in YYYY-MM-DD format (usually today's date)

        Returns:
            Compressed 2-3 line Stochastic analysis summary
        """
        try:
            result = await analyzer.analyze(
                symbol=symbol,
                timeframe=timeframe,
                k_period=k_period,
                d_period=d_period,
                start_date=start_date,
                end_date=end_date,
            )

            return (
                f"Stochastic Analysis: {symbol} @ ${result.current_price:.2f}\n"
                f"Oscillator: %K={result.current_k:.1f}, %D={result.current_d:.1f}, "
                f"Signal: {result.current_signal.upper()}\n"
                f"Summary: {result.analysis_summary}"
            )

        except Exception as e:
            logger.error("Stochastic tool failed", symbol=symbol, error=str(e))
            return f"Stochastic analysis error for {symbol}: {e!s}"

    return stochastic_analysis_tool


def create_historical_prices_tool(
    data_manager: Any | None,
    market_service: Any | None,
) -> Any:
    """Create historical OHLC prices table tool backed by DataManager / market_service."""

    @tool
    async def get_historical_prices(
        symbol: str,
        period: str = "1mo",
        interval: str = "daily",
    ) -> str:
        """
        Get historical OHLC prices with specific dates.

        Use this tool when users ask about specific price history, date ranges,
        or when you need to verify/cite actual historical prices.

        Args:
            symbol: Stock ticker symbol (e.g., "AAPL", "TSLA")
            period: Lookback period - "1wk", "2wk", "1mo", "3mo" (default: "1mo")
            interval: Data interval - "daily", "weekly", "monthly" (default: "daily")

        Returns:
            Table of recent OHLC prices with dates (max 30 data points)
        """
        try:
            period_days = {
                "1wk": 7,
                "2wk": 14,
                "1mo": 30,
                "3mo": 90,
            }
            days = period_days.get(period, 30)
            cutoff_date = datetime.now(UTC) - timedelta(days=days)

            if data_manager:
                granularity_map = {
                    "daily": "daily",
                    "weekly": "weekly",
                    "monthly": "monthly",
                }
                granularity = granularity_map.get(interval, "daily")
                ohlcv_list = await data_manager.get_ohlcv(
                    symbol=symbol,
                    granularity=granularity,
                    outputsize="compact",
                )
                if not ohlcv_list:
                    return f"No historical data available for {symbol}"

                df = pd.DataFrame(
                    [
                        {
                            "Open": d.open,
                            "High": d.high,
                            "Low": d.low,
                            "Close": d.close,
                            "Volume": d.volume,
                        }
                        for d in ohlcv_list
                    ],
                    index=pd.DatetimeIndex([d.date for d in ohlcv_list]),
                )
                df = df.sort_index()
            elif market_service is not None:
                if interval == "weekly":
                    df = await market_service.get_weekly_bars(
                        symbol, outputsize="compact"
                    )
                elif interval == "monthly":
                    df = await market_service.get_monthly_bars(
                        symbol, outputsize="compact"
                    )
                else:
                    df = await market_service.get_daily_bars(
                        symbol, outputsize="compact"
                    )
            else:
                return f"No historical data service available for {symbol}"

            if df.empty:
                return f"No historical data available for {symbol}"

            if df.index.tz is None:
                df.index = df.index.tz_localize("UTC")

            df_filtered = df[df.index >= pd.Timestamp(cutoff_date)]
            df_limited = df_filtered.tail(30)
            if df_limited.empty:
                return f"No data in the requested period for {symbol}"

            lines = [
                f"Historical Prices for {symbol} ({interval}, last {period}):",
                "Date        | Open    | High    | Low     | Close   | Volume",
                "------------|---------|---------|---------|---------|----------",
            ]
            for date, row in df_limited.iterrows():
                date_str = date.strftime("%Y-%m-%d")
                lines.append(
                    f"{date_str} | ${row['Open']:7.2f} | ${row['High']:7.2f} | "
                    f"${row['Low']:7.2f} | ${row['Close']:7.2f} | {int(row['Volume']):,}"
                )

            latest = df_limited.iloc[-1]
            high_in_period = df_limited["High"].max()
            low_in_period = df_limited["Low"].min()
            lines.append("")
            lines.append(f"Period Summary ({len(df_limited)} trading days):")
            lines.append(f"- Period High: ${high_in_period:.2f}")
            lines.append(f"- Period Low: ${low_in_period:.2f}")
            lines.append(
                f"- Latest Close: ${latest['Close']:.2f} ({latest.name.strftime('%Y-%m-%d')})"
            )
            return "\n".join(lines)

        except Exception as e:
            logger.error("Historical prices tool failed", symbol=symbol, error=str(e))
            return f"Historical prices error for {symbol}: {e!s}"

    return get_historical_prices
