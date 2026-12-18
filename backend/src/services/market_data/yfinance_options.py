"""Zero-key US equity options chain fetcher via yfinance.

Provides a free fallback for ``DataManager.get_options`` when Alpha Vantage
``HISTORICAL_OPTIONS`` (paid tier) is unavailable or returns empty data.
Also computes high-signal options positioning summaries (ATM IV, Max Pain,
near-term implied move, Put/Call OI & dollar-weighted PCR).
"""

from __future__ import annotations

import asyncio
import math
from datetime import datetime
from typing import Any

import structlog
import yfinance as yf

from ..data_manager.types import OptionContract

logger = structlog.get_logger()


def _safe_float(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    try:
        parsed = float(val)
        return parsed if math.isfinite(parsed) else default
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        parsed = float(val)
        return int(parsed) if math.isfinite(parsed) else default
    except (TypeError, ValueError):
        return default


def fetch_yfinance_options_sync(
    symbol: str,
    *,
    max_expirations: int = 4,
) -> list[OptionContract]:
    """Fetch near-term options contracts from Yahoo Finance (zero-key)."""
    clean_symbol = symbol.strip().upper()
    ticker = yf.Ticker(clean_symbol)
    expirations = list(getattr(ticker, "options", None) or ())[:max_expirations]
    if not expirations:
        return []

    contracts: list[OptionContract] = []
    for exp_str in expirations:
        try:
            exp_dt = datetime.strptime(exp_str, "%Y-%m-%d")
        except ValueError:
            continue
        try:
            chain = ticker.option_chain(exp_str)
        except Exception as exc:
            logger.debug(
                "yfinance_option_chain_failed",
                symbol=clean_symbol,
                expiration=exp_str,
                error=str(exc),
            )
            continue

        for option_type, df in (("call", chain.calls), ("put", chain.puts)):
            if df is None or getattr(df, "empty", True):
                continue
            for _, row in df.iterrows():
                strike = _safe_float(row.get("strike"))
                if strike <= 0:
                    continue
                last_price = _safe_float(row.get("lastPrice"))
                bid = _safe_float(row.get("bid"))
                ask = _safe_float(row.get("ask"))
                # Use mid-price when lastPrice is stale/zero
                if last_price <= 0 and bid > 0 and ask > 0:
                    last_price = round((bid + ask) / 2.0, 4)
                contracts.append(
                    OptionContract(
                        contract_id=str(row.get("contractSymbol") or ""),
                        symbol=clean_symbol,
                        expiration=exp_dt,
                        strike=strike,
                        option_type=option_type,
                        last_price=last_price,
                        bid=bid,
                        ask=ask,
                        volume=_safe_int(row.get("volume")),
                        open_interest=_safe_int(row.get("openInterest")),
                        implied_volatility=_safe_float(row.get("impliedVolatility")),
                        delta=None,
                    )
                )
    return contracts


async def fetch_yfinance_options(
    symbol: str,
    *,
    max_expirations: int = 4,
) -> list[OptionContract]:
    """Async wrapper for zero-key Yahoo Finance options chain."""
    return await asyncio.to_thread(
        fetch_yfinance_options_sync,
        symbol,
        max_expirations=max_expirations,
    )


def summarize_options_positioning(
    contracts: list[OptionContract],
    current_price: float,
) -> dict[str, Any]:
    """Compute ATM IV, near-term straddle implied move, and Max Pain."""
    if not contracts or current_price <= 0:
        return {}

    nearest_exp = min(c.expiration for c in contracts)
    near_contracts = [c for c in contracts if c.expiration == nearest_exp]
    strikes = sorted({c.strike for c in near_contracts})
    if not strikes:
        return {}

    atm_strike = min(strikes, key=lambda s: abs(s - current_price))
    atm_calls = [
        c for c in near_contracts if c.strike == atm_strike and c.option_type == "call"
    ]
    atm_puts = [
        c for c in near_contracts if c.strike == atm_strike and c.option_type == "put"
    ]

    atm_ivs = [
        c.implied_volatility
        for c in (atm_calls + atm_puts)
        if c.implied_volatility and 0.01 <= c.implied_volatility <= 5.0
    ]
    atm_iv = (sum(atm_ivs) / len(atm_ivs)) if atm_ivs else None

    implied_move_pct: float | None = None
    if atm_calls and atm_puts:
        call_px = atm_calls[0].last_price or (
            (atm_calls[0].bid + atm_calls[0].ask) / 2.0
        )
        put_px = atm_puts[0].last_price or ((atm_puts[0].bid + atm_puts[0].ask) / 2.0)
        if call_px > 0 and put_px > 0:
            implied_move_pct = ((call_px + put_px) / current_price) * 100.0

    # Max Pain on nearest expiration (strike minimizing total option payout at expiry)
    max_pain_strike: float | None = None
    min_pain = float("inf")
    for candidate in strikes:
        pain = 0.0
        for c in near_contracts:
            if c.open_interest <= 0:
                continue
            if c.option_type == "call" and candidate > c.strike:
                pain += (candidate - c.strike) * c.open_interest * 100
            elif c.option_type == "put" and candidate < c.strike:
                pain += (c.strike - candidate) * c.open_interest * 100
        if pain < min_pain:
            min_pain = pain
            max_pain_strike = candidate

    total_put_oi = sum(c.open_interest for c in contracts if c.option_type == "put")
    total_call_oi = sum(c.open_interest for c in contracts if c.option_type == "call")
    oi_pcr = (total_put_oi / total_call_oi) if total_call_oi > 0 else None

    return {
        "nearest_expiration": nearest_exp.strftime("%Y-%m-%d"),
        "atm_strike": atm_strike,
        "atm_iv_pct": round(atm_iv * 100.0, 1) if atm_iv is not None else None,
        "implied_move_pct": (
            round(implied_move_pct, 2) if implied_move_pct is not None else None
        ),
        "max_pain_strike": max_pain_strike,
        "oi_pcr": round(oi_pcr, 2) if oi_pcr is not None else None,
        "total_call_oi": total_call_oi,
        "total_put_oi": total_put_oi,
    }
