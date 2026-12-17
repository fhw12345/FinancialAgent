"""
Macro market sentiment analysis engine.
Analyzes economic indicators from AlphaVantage for market sentiment assessment.
"""

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

import pandas as pd
import structlog

from ...api.models import MacroSentimentResponse

if TYPE_CHECKING:
    from ...services.alphavantage_market_data import AlphaVantageMarketDataService

logger = structlog.get_logger()


class MacroAnalyzer:
    """Macro market sentiment analyzer using AlphaVantage economic indicators."""

    def __init__(self, market_service: "AlphaVantageMarketDataService") -> None:
        self.market_service = market_service
        self.commodity_data: pd.DataFrame | None = None
        self.economic_indicators: dict[str, pd.DataFrame] = {}

    async def analyze(
        self, include_sectors: bool = True, include_indices: bool = True
    ) -> MacroSentimentResponse:
        """
        Analyze macro market sentiment using live market proxies (yfinance ^VIX /
        indices / sector ETFs) and optional Alpha Vantage economic indicators.
        """
        try:
            logger.info("Starting macro sentiment analysis")

            # 1. Primary zero-key live market snapshot via yfinance (^VIX, indices, sectors)
            live_snapshot = await self._fetch_yfinance_macro_snapshot(
                include_sectors=include_sectors,
                include_indices=include_indices,
            )

            # 2. Optional Alpha Vantage economic indicators (only when API key is configured)
            has_av_key = bool(getattr(self.market_service, "api_key", None))
            economic_indicators: dict[str, float] = {}
            if include_indices and has_av_key:
                economic_indicators = await self._analyze_economic_indicators()

            vix_level = float(live_snapshot["vix_level"])
            vix_interpretation = str(live_snapshot["vix_interpretation"])
            fear_greed_score = int(live_snapshot["fear_greed_score"])
            major_indices: dict[str, float] = {
                **live_snapshot["major_indices"],
                **economic_indicators,
            }
            sector_performance: dict[str, float] = dict(
                live_snapshot["sector_performance"]
            )
            data_available = bool(live_snapshot["data_available"]) or bool(
                economic_indicators
            )

            # Fallback to Alpha Vantage commodity proxy only if yfinance failed AND AV key exists
            if not data_available and has_av_key:
                (
                    vix_level,
                    vix_interpretation,
                    fear_greed_score,
                ) = await self._analyze_commodity_prices()
                data_available = True

            market_sentiment = self._assess_overall_sentiment(
                fear_greed_score, major_indices
            )
            confidence_level = (
                self._calculate_confidence(vix_level, major_indices, sector_performance)
                if data_available
                else 0.1
            )

            sentiment_summary, market_outlook, key_factors = (
                self._generate_macro_insights(
                    vix_level,
                    vix_interpretation,
                    major_indices,
                    sector_performance,
                    data_available=data_available,
                    source_label=str(live_snapshot["source_label"]),
                )
            )

            response = MacroSentimentResponse(
                analysis_date=datetime.now(UTC).isoformat(),
                vix_level=round(vix_level, 2),
                vix_interpretation=vix_interpretation,
                fear_greed_score=fear_greed_score,
                major_indices=major_indices,
                sector_performance=sector_performance,
                market_sentiment=market_sentiment,
                confidence_level=round(confidence_level, 2),
                sentiment_summary=sentiment_summary,
                market_outlook=market_outlook,
                key_factors=key_factors,
            )

            logger.info(
                "Macro sentiment analysis completed",
                sentiment=market_sentiment,
                vix_level=response.vix_level,
                indices_count=len(major_indices),
                sectors_count=len(sector_performance),
            )
            return response

        except Exception as e:
            logger.error("Macro sentiment analysis failed", error=str(e))
            raise

    @staticmethod
    async def _fetch_yfinance_macro_snapshot(
        *,
        include_sectors: bool = True,
        include_indices: bool = True,
    ) -> dict[str, Any]:
        """Fetch real VIX, US major indices, 10Y yield, and sector ETFs via yfinance (zero-key)."""
        import asyncio

        import yfinance as yf

        def _pct_5d(ticker_symbol: str) -> tuple[float | None, float | None]:
            try:
                hist = yf.Ticker(ticker_symbol).history(period="5d")
                if hist is None or hist.empty:
                    return None, None
                closes = hist["Close"].dropna()
                if closes.empty:
                    return None, None
                latest = float(closes.iloc[-1])
                if len(closes) >= 2 and float(closes.iloc[-2]) > 0:
                    prev = float(closes.iloc[-2])
                    return latest, round(((latest - prev) / prev) * 100, 2)
                return latest, 0.0
            except Exception:
                return None, None

        def _sync() -> dict[str, Any]:
            vix_val, _ = _pct_5d("^VIX")
            major_indices: dict[str, float] = {}
            sector_perf: dict[str, float] = {}

            if include_indices:
                for label, sym in (
                    ("S&P 500 (SPY)", "SPY"),
                    ("Nasdaq 100 (QQQ)", "QQQ"),
                    ("Dow Jones (DIA)", "DIA"),
                    ("Russell 2000 (IWM)", "IWM"),
                ):
                    _, chg = _pct_5d(sym)
                    if chg is not None:
                        major_indices[label] = chg
                tnx_val, _ = _pct_5d("^TNX")
                if tnx_val is not None:
                    major_indices["US 10Y Treasury Yield (%)"] = round(tnx_val, 2)

            if include_sectors:
                for label, sym in (
                    ("Technology (XLK)", "XLK"),
                    ("Financials (XLF)", "XLF"),
                    ("Energy (XLE)", "XLE"),
                    ("Healthcare (XLV)", "XLV"),
                    ("Industrials (XLI)", "XLI"),
                ):
                    _, chg = _pct_5d(sym)
                    if chg is not None:
                        sector_perf[label] = chg

            if vix_val is None:
                source_lbl = (
                    "yfinance (partial)"
                    if (major_indices or sector_perf)
                    else "unavailable"
                )
                return {
                    "data_available": bool(major_indices or sector_perf),
                    "vix_level": 0.0,
                    "vix_interpretation": "unavailable",
                    "fear_greed_score": 50,
                    "major_indices": major_indices,
                    "sector_performance": sector_perf,
                    "source_label": source_lbl,
                }

            if vix_val < 15:
                interp, fg = "low_volatility_complacent", 72
            elif vix_val < 20:
                interp, fg = "normal_calm", 58
            elif vix_val < 25:
                interp, fg = "elevated_caution", 42
            elif vix_val < 30:
                interp, fg = "high_fear", 28
            else:
                interp, fg = "extreme_fear", 15

            return {
                "data_available": True,
                "vix_level": vix_val,
                "vix_interpretation": interp,
                "fear_greed_score": fg,
                "major_indices": major_indices,
                "sector_performance": sector_perf,
                "source_label": "yfinance live market proxies",
            }

        return await asyncio.to_thread(_sync)

    async def _analyze_commodity_prices(self) -> tuple[float, str, int]:
        """Analyze commodity prices (WTI) as a market sentiment proxy."""
        try:
            # Fetch WTI commodity prices
            commodity_df = await self.market_service.get_commodity_prices(
                interval="monthly"
            )
            self.commodity_data = commodity_df

            if commodity_df.empty:
                logger.warning("No commodity data available, using default values")
                return 70.0, "neutral", 50

            # Get recent price changes (last 3 months vs previous 3 months)
            latest_values = commodity_df["value"].iloc[-3:].mean()
            previous_values = commodity_df["value"].iloc[-6:-3].mean()

            # Calculate percentage change
            pct_change = ((latest_values - previous_values) / previous_values) * 100

            # Map to sentiment score (inverted: rising commodities = fear, falling = greed)
            if pct_change > 10:
                interpretation = "rising_fast"
                fear_greed_score = 30  # More fear
            elif pct_change > 5:
                interpretation = "rising"
                fear_greed_score = 40
            elif pct_change > -5:
                interpretation = "neutral"
                fear_greed_score = 50
            elif pct_change > -10:
                interpretation = "falling"
                fear_greed_score = 60
            else:
                interpretation = "falling_fast"
                fear_greed_score = 70  # More greed

            logger.info(
                "Commodity price analysis completed",
                level=latest_values,
                interpretation=interpretation,
                pct_change=pct_change,
            )

            return float(latest_values), interpretation, fear_greed_score

        except Exception as e:
            logger.error("Commodity price analysis failed", error=str(e))
            # Return neutral default values
            return 70.0, "neutral", 50

    async def _analyze_economic_indicators(self) -> dict[str, float]:
        """Analyze economic indicators (GDP, CPI, Inflation, Unemployment)."""
        try:
            indicators = {}

            # Fetch all economic indicators
            try:
                gdp_df = await self.market_service.get_real_gdp(interval="quarterly")
                if not gdp_df.empty:
                    # Calculate YoY growth
                    latest_gdp = gdp_df["value"].iloc[-1]
                    year_ago_gdp = (
                        gdp_df["value"].iloc[-4] if len(gdp_df) >= 4 else latest_gdp
                    )
                    gdp_growth = ((latest_gdp - year_ago_gdp) / year_ago_gdp) * 100
                    indicators["Real GDP Growth (YoY)"] = round(gdp_growth, 2)
                    self.economic_indicators["GDP"] = gdp_df
            except Exception as e:
                logger.warning("Failed to fetch GDP data", error=str(e))

            try:
                cpi_df = await self.market_service.get_cpi(interval="monthly")
                if not cpi_df.empty:
                    # Calculate MoM change
                    latest_cpi = cpi_df["value"].iloc[-1]
                    prev_cpi = (
                        cpi_df["value"].iloc[-2] if len(cpi_df) >= 2 else latest_cpi
                    )
                    cpi_change = ((latest_cpi - prev_cpi) / prev_cpi) * 100
                    indicators["CPI (MoM)"] = round(cpi_change, 2)
                    self.economic_indicators["CPI"] = cpi_df
            except Exception as e:
                logger.warning("Failed to fetch CPI data", error=str(e))

            try:
                inflation_df = await self.market_service.get_inflation()
                if not inflation_df.empty:
                    latest_inflation = inflation_df["value"].iloc[-1]
                    indicators["Inflation Rate"] = round(latest_inflation, 2)
                    self.economic_indicators["Inflation"] = inflation_df
            except Exception as e:
                logger.warning("Failed to fetch inflation data", error=str(e))

            try:
                unemployment_df = await self.market_service.get_unemployment()
                if not unemployment_df.empty:
                    latest_unemployment = unemployment_df["value"].iloc[-1]
                    indicators["Unemployment Rate"] = round(latest_unemployment, 2)
                    self.economic_indicators["Unemployment"] = unemployment_df
            except Exception as e:
                logger.warning("Failed to fetch unemployment data", error=str(e))

            logger.info(
                "Economic indicators analysis completed",
                indicators_count=len(indicators),
            )

            return indicators

        except Exception as e:
            logger.error("Economic indicators analysis failed", error=str(e))
            return {}

    def _assess_overall_sentiment(
        self, fear_greed_score: int, major_indices: dict[str, float]
    ) -> Literal["fearful", "neutral", "greedy"]:
        """Assess overall market sentiment."""
        # Weight fear/greed score and market performance
        if major_indices:
            avg_performance = sum(major_indices.values()) / len(major_indices)
            if avg_performance > 1.0 and fear_greed_score > 60:
                return "greedy"
            elif avg_performance < -1.0 and fear_greed_score < 40:
                return "fearful"
            else:
                return "neutral"
        else:
            # Fallback to VIX-only assessment
            if fear_greed_score > 60:
                return "greedy"
            elif fear_greed_score < 40:
                return "fearful"
            else:
                return "neutral"

    def _calculate_confidence(
        self,
        vix_level: float,
        major_indices: dict[str, float],
        sector_performance: dict[str, float],
    ) -> float:
        """Calculate confidence in sentiment analysis."""
        data_quality = 0.7  # Base confidence

        # Boost confidence if we have good data coverage
        if major_indices and len(major_indices) > 3:
            data_quality += 0.1
        if sector_performance and len(sector_performance) > 5:
            data_quality += 0.1

        # Reduce confidence for extreme VIX readings (potential data issues)
        if vix_level > 50 or vix_level < 10:
            data_quality -= 0.2

        return min(1.0, max(0.0, data_quality))

    def _generate_macro_insights(
        self,
        vix_level: float,
        vix_interpretation: str,
        major_indices: dict[str, float],
        sector_performance: dict[str, float],
        *,
        data_available: bool = True,
        source_label: str = "live market data",
    ) -> tuple[str, str, list[str]]:
        """Generate human-readable macro insights without fabricated defaults."""
        if not data_available:
            return (
                "Macro data temporarily unavailable (no live VIX or economic API feeds reachable).",
                "Data degraded — configure FRED/Alpha Vantage keys in Data Sources or retry later.",
                ["Data status: Degraded (0 live macro indicators available)"],
            )

        if vix_interpretation == "unavailable":
            sentiment_summary = (
                f"Partial macro snapshot from {source_label} (VIX unavailable). "
            )
            outlook = (
                "Broad index/sector performance available, "
                "but volatility gauge (VIX) could not be fetched."
            )
            key_factors: list[str] = ["VIX: Unavailable"]
        else:
            interp_label = vix_interpretation.replace("_", " ")
            sentiment_summary = (
                f"Live volatility gauge VIX is at {vix_level:.2f} "
                f"({interp_label}) via {source_label}. "
            )
            if vix_level >= 30:
                outlook = (
                    "Elevated volatility (VIX >= 30) reflects defensive risk-off "
                    "stress and wide intraday swings."
                )
            elif vix_level >= 20:
                outlook = (
                    "Moderately elevated VIX (20-30) warrants disciplined sizing "
                    "and attention to macro catalysts."
                )
            elif vix_level >= 15:
                outlook = (
                    "Normal VIX regime (15-20) indicates balanced market risk appetite."
                )
            else:
                outlook = (
                    "Low volatility regime (VIX < 15) signals risk-on positioning "
                    "with potential complacency risk."
                )
            key_factors = [f"VIX Volatility Index: {vix_level:.2f} ({interp_label})"]

        if major_indices:
            sentiment_summary += f"Tracked {len(major_indices)} index/macro metrics. "
            for indicator, value in sorted(major_indices.items()):
                if "Yield" in indicator or "Rate" in indicator:
                    key_factors.append(f"{indicator}: {value:.2f}%")
                else:
                    key_factors.append(f"{indicator}: {value:+.2f}%")

        if sector_performance:
            top_sector = max(sector_performance.items(), key=lambda kv: kv[1])
            bot_sector = min(sector_performance.items(), key=lambda kv: kv[1])
            key_factors.append(
                f"Sector leader: {top_sector[0]} ({top_sector[1]:+.2f}%) | "
                f"Laggard: {bot_sector[0]} ({bot_sector[1]:+.2f}%)"
            )

        return sentiment_summary, outlook, key_factors
