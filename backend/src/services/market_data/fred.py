"""
FRED API integration for liquidity metrics.

Provides access to Federal Reserve Economic Data (FRED) for market liquidity
indicators that are not available through Alpha Vantage:
- SOFR (Secured Overnight Financing Rate)
- EFFR (Effective Federal Funds Rate)
- RRP Balance (Fed Reverse Repo Operations)

These metrics are used by the AI Sector Risk category to assess actual market
liquidity conditions, which is critical for bubble risk assessment.

Theory: "When capital is abundant, asset prices easily rise and bubbles can form.
When capital is tight, even with high market sentiment, bubbles cannot easily form."
"""

from datetime import UTC, datetime, timedelta
from io import StringIO
from typing import Any

import httpx
import pandas as pd
import structlog

logger = structlog.get_logger()

FRED_BASE_URL = "https://api.stlouisfed.org/fred/series/observations"
FRED_PUBLIC_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"

# Cache TTL for FRED data (1 hour - daily data doesn't change frequently)
FRED_CACHE_TTL_SECONDS = 3600


class FREDService:
    """
    FRED (Federal Reserve Economic Data) client.

    Supports both:
    - Authenticated JSON API when ``api_key`` is configured, and
    - Zero-key public ``fredgraph.csv`` fallback when ``api_key`` is omitted.

    Provides access to macro, yield curve, credit spread, and liquidity series:
    - SOFR, EFFR, RRPONTSYD (liquidity)
    - DGS2, DGS10, T10Y2Y, T10Y3M (Treasury rates & curve)
    - BAMLH0A0HYM2 (High-Yield OAS credit spread), T10YIE (10Y breakeven inflation)

    All methods return pandas DataFrames with date index and value column.
    Values with "." (missing data marker) are filtered out.
    """

    def __init__(
        self,
        api_key: str = "",
        client: httpx.AsyncClient | None = None,
        redis_cache: Any | None = None,
    ):
        """Initialize FRED service (api_key optional; falls back to public CSV)."""
        self.api_key = (api_key or "").strip()
        self._client = client
        self._owns_client = client is None
        self._redis_cache = redis_cache

    async def _get_client(self) -> httpx.AsyncClient:
        """Get or create HTTP client."""
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=30.0)
        return self._client

    async def close(self) -> None:
        """Close HTTP client if we own it."""
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def _parse_csv_series(csv_text: str, start_date: str) -> pd.DataFrame:
        """Parse FRED public CSV (`DATE,SERIES_ID`) into a filtered DataFrame."""
        if not csv_text or "," not in csv_text:
            return pd.DataFrame(columns=["value"])
        raw_df = pd.read_csv(StringIO(csv_text))
        if raw_df.shape[1] < 2:
            return pd.DataFrame(columns=["value"])
        date_col = raw_df.columns[0]
        val_col = raw_df.columns[1]
        rows: list[dict[str, Any]] = []
        for _, r in raw_df.iterrows():
            d_str = str(r[date_col]).strip()
            v_str = str(r[val_col]).strip()
            if not d_str or v_str in {"", ".", "nan", "NaN", "None"}:
                continue
            if d_str < start_date:
                continue
            try:
                rows.append({"date": pd.to_datetime(d_str), "value": float(v_str)})
            except (ValueError, TypeError):
                continue
        if not rows:
            return pd.DataFrame(columns=["value"])
        df = pd.DataFrame(rows)
        df.set_index("date", inplace=True)
        df.sort_index(inplace=True)
        return df

    async def _fetch_public_csv(self, series_id: str, start_date: str) -> pd.DataFrame:
        """Fetch a FRED series via the zero-key public fredgraph.csv endpoint."""
        client = await self._get_client()
        response = await client.get(
            FRED_PUBLIC_CSV_URL,
            params={"id": series_id, "cosd": start_date},
            headers={
                "User-Agent": "Mozilla/5.0 (compatible; FinancialAgent/1.0)",
                "Accept": "text/csv,*/*",
            },
            timeout=5.0,
        )
        response.raise_for_status()
        df = self._parse_csv_series(response.text, start_date=start_date)
        if not df.empty:
            logger.info(
                "FRED public CSV data fetched",
                series_id=series_id,
                data_points=len(df),
            )
        return df

    async def get_series(
        self,
        series_id: str,
        days: int = 60,
    ) -> pd.DataFrame:
        """Fetch FRED time series data (Redis cached; JSON API or zero-key CSV)."""
        cache_key = f"fred:series:{series_id.upper()}:{days}"
        if self._redis_cache is not None:
            try:
                cached = await self._redis_cache.get(cache_key)
                if isinstance(cached, list) and cached:
                    df_cached = pd.DataFrame(cached)
                    df_cached["date"] = pd.to_datetime(df_cached["date"])
                    df_cached.set_index("date", inplace=True)
                    df_cached.sort_index(inplace=True)
                    return df_cached
            except Exception as exc:
                logger.debug(
                    "fred_cache_read_failed", series_id=series_id, error=str(exc)
                )

        # Calculate date range
        end_date = datetime.now(UTC).strftime("%Y-%m-%d")
        start_date = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%d")

        df: pd.DataFrame | None = None
        if self.api_key:
            client = await self._get_client()
            params = {
                "series_id": series_id,
                "api_key": self.api_key,
                "file_type": "json",
                "observation_start": start_date,
                "observation_end": end_date,
                "sort_order": "asc",
            }
            try:
                response = await client.get(FRED_BASE_URL, params=params)
                response.raise_for_status()
                data = response.json()

                if "observations" not in data:
                    logger.warning(
                        "No observations in FRED response",
                        series_id=series_id,
                        response_keys=list(data.keys()),
                    )
                    return pd.DataFrame(columns=["value"])

                observations = data["observations"]
                df_data = []
                for obs in observations:
                    value = obs.get("value", ".")
                    if value != ".":
                        try:
                            df_data.append(
                                {
                                    "date": pd.to_datetime(obs["date"]),
                                    "value": float(value),
                                }
                            )
                        except (ValueError, TypeError):
                            continue

                if not df_data:
                    logger.warning(
                        "No valid data points in FRED response",
                        series_id=series_id,
                        total_observations=len(observations),
                    )
                    return pd.DataFrame(columns=["value"])

                df = pd.DataFrame(df_data)
                df.set_index("date", inplace=True)
                df.sort_index(inplace=True)
                logger.info(
                    "FRED data fetched",
                    series_id=series_id,
                    data_points=len(df),
                    date_range=f"{df.index[0]} to {df.index[-1]}",
                )
            except httpx.HTTPStatusError as e:
                logger.error(
                    "FRED API HTTP error",
                    series_id=series_id,
                    status_code=e.response.status_code,
                    error=str(e),
                )
                raise ValueError(f"FRED API error: {e.response.status_code}") from e
            except httpx.RequestError as e:
                logger.error(
                    "FRED API request error",
                    series_id=series_id,
                    error=str(e),
                )
                raise ValueError(f"FRED API request failed: {e}") from e
            except Exception as e:
                logger.error(
                    "Unexpected error fetching FRED data",
                    series_id=series_id,
                    error=str(e),
                )
                raise
        else:
            # Skip repeated public-CSV retries for 10m if FRED is currently blocking/down
            neg_key = f"fred:unavailable:{series_id.upper()}"
            if self._redis_cache is not None:
                try:
                    if await self._redis_cache.get(neg_key):
                        return pd.DataFrame(columns=["value"])
                except Exception:
                    pass
            try:
                df = await self._fetch_public_csv(series_id, start_date=start_date)
            except Exception as exc:
                logger.warning(
                    "FRED public CSV fetch failed",
                    series_id=series_id,
                    error=str(exc),
                )
                if self._redis_cache is not None:
                    try:
                        await self._redis_cache.set(neg_key, "1", ttl_seconds=600)
                    except Exception:
                        pass
                return pd.DataFrame(columns=["value"])

        if df is not None and not df.empty and self._redis_cache is not None:
            try:
                payload = [
                    {"date": idx.strftime("%Y-%m-%d"), "value": float(row["value"])}
                    for idx, row in df.iterrows()
                ]
                await self._redis_cache.set(
                    cache_key, payload, ttl_seconds=FRED_CACHE_TTL_SECONDS
                )
            except Exception as exc:
                logger.debug(
                    "fred_cache_write_failed", series_id=series_id, error=str(exc)
                )

        return df if df is not None else pd.DataFrame(columns=["value"])

    async def get_sofr(self, days: int = 60) -> pd.DataFrame:
        """
        Get Secured Overnight Financing Rate (SOFR).

        SOFR is a broad measure of the cost of borrowing cash overnight
        collateralized by Treasury securities. It's the benchmark rate
        for overnight funding in US markets.

        Args:
            days: Number of days of history (default: 60)

        Returns:
            DataFrame with date index and value (rate in percent) column
        """
        return await self.get_series("SOFR", days)

    async def get_effr(self, days: int = 60) -> pd.DataFrame:
        """
        Get Effective Federal Funds Rate (EFFR).

        EFFR is the interest rate at which depository institutions lend
        reserve balances to other depository institutions overnight.
        This is the Fed's primary policy rate target.

        Args:
            days: Number of days of history (default: 60)

        Returns:
            DataFrame with date index and value (rate in percent) column
        """
        return await self.get_series("EFFR", days)

    async def get_rrp_balance(self, days: int = 60) -> pd.DataFrame:
        """
        Get Fed Reverse Repo (RRP) balance.

        The RRP facility allows eligible counterparties to deposit excess
        cash with the Fed overnight. High RRP balance indicates abundant
        liquidity in the financial system seeking safe parking.

        Series: RRPONTSYD (Overnight Reverse Repurchase Agreements:
        Treasury Securities Sold by the Federal Reserve)

        Args:
            days: Number of days of history (default: 60)

        Returns:
            DataFrame with date index and value (balance in billions USD) column

        Historical Context:
        - Peak: ~$2,500B (Dec 2022) - extreme liquidity
        - Current (Dec 2025): ~$10-20B - near zero
        - Low (<$300B) historically coincides with market stress
        """
        return await self.get_series("RRPONTSYD", days)


# Export for module
__all__ = ["FREDService", "FRED_CACHE_TTL_SECONDS"]
