"""
Options data methods for Alpha Vantage service.

Provides access to HISTORICAL_OPTIONS endpoint for options chain data.
"""

from typing import Any

import structlog

from .base import AlphaVantageBase

from .yfinance_options import fetch_yfinance_options

logger = structlog.get_logger()


class OptionsMixin(AlphaVantageBase):
    """Methods for options chain data (Alpha Vantage with zero-key yfinance fallback)."""

    async def get_historical_options(
        self, symbol: str, date: str | None = None
    ) -> dict[str, Any]:
        """Get options chain (AV HISTORICAL_OPTIONS when key configured, else yfinance)."""
        clean_symbol = symbol.upper()
        if self.api_key:
            try:
                params: dict[str, str] = {
                    "function": "HISTORICAL_OPTIONS",
                    "symbol": clean_symbol,
                    "apikey": self.api_key,
                }
                if date:
                    params["date"] = date

                response = await self.client.get(self.base_url, params=params)
                if response.status_code == 200:
                    data: dict[str, Any] = response.json()
                    if (
                        "Error Message" not in data
                        and "Information" not in data
                        and data.get("data")
                    ):
                        logger.info(
                            "Options chain fetched",
                            symbol=clean_symbol,
                            date=date or "previous_trading_day",
                            contracts=len(data.get("data", [])),
                            source="alpha_vantage",
                        )
                        return data
                    logger.warning(
                        "options_av_unavailable_falling_back",
                        symbol=clean_symbol,
                    )
            except Exception as exc:
                logger.warning(
                    "options_av_failed_falling_back",
                    symbol=clean_symbol,
                    error=str(exc),
                )

        # Zero-key fallback via yfinance option_chain()
        contracts = await fetch_yfinance_options(clean_symbol)
        rows = [
            {
                "contractID": c.contract_id,
                "symbol": c.symbol,
                "expiration": c.expiration.strftime("%Y-%m-%d"),
                "strike": str(c.strike),
                "type": c.option_type,
                "last": str(c.last_price),
                "bid": str(c.bid),
                "ask": str(c.ask),
                "volume": str(c.volume),
                "open_interest": str(c.open_interest),
                "implied_volatility": str(c.implied_volatility),
                "delta": str(c.delta) if c.delta is not None else "",
            }
            for c in contracts
        ]
        logger.info(
            "Options chain fetched",
            symbol=clean_symbol,
            contracts=len(rows),
            source="yfinance",
        )
        return {"data": rows, "_source": "yfinance"}
