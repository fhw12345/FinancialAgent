"""Zero-key US equity consensus, positioning, options & macro regime tools.

Supplements ``institutional_tools.py`` with high-signal institutional datasets
available with zero API keys (Yahoo Finance + public FRED CSV):

- ``get_analyst_consensus_and_positioning``: Sell-side Buy/Hold/Sell breakdown,
  price targets (low/mean/median/high + implied upside), recent upgrades &
  downgrades, forward EPS/revenue estimates, EPS revision trend, and short
  interest (short % of float, days to cover).
- ``get_options_positioning``: ATM implied volatility, near-term straddle
  implied move, Max Pain strike, and dollar-weighted + OI Put/Call ratios.
- ``get_macro_regime``: Live US market & macro regime snapshot (VIX, SPY/QQQ/IWM,
  sector ETF rotation, Treasury curve 2s10s, High-Yield OAS credit spread, 10Y
  breakeven inflation, and Fed RRP liquidity).
"""

from __future__ import annotations

import asyncio
import math
import typing
from datetime import UTC, datetime
from typing import Any

import structlog
import yfinance as yf
from langchain_core.tools import tool

from ...services.market_data.fred import FREDService
from ...services.market_data.yfinance_options import (
    fetch_yfinance_options,
    summarize_options_positioning,
)

logger = structlog.get_logger()


def _safe_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        parsed = float(val)
        return parsed if math.isfinite(parsed) else None
    except (TypeError, ValueError):
        return None


def _fmt_price(val: float | None) -> str:
    return f"${val:,.2f}" if val is not None else "N/A"


def _fmt_pct(val: float | None, *, already_pct: bool = False) -> str:
    if val is None:
        return "N/A"
    pct = val if already_pct else val * 100.0
    return f"{pct:+.2f}%" if abs(pct) < 1000 else f"{pct:,.1f}%"


def format_analyst_positioning_markdown(
    symbol: str,
    *,
    current_price: float | None,
    targets: dict[str, float | None],
    recommendations: dict[str, int],
    upgrades: list[dict[str, str]],
    eps_revisions: list[dict[str, Any]],
    short_interest: dict[str, float | None],
) -> str:
    """Format analyst consensus, revisions, and short positioning as Markdown."""
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    lines = [
        f"## Analyst Consensus, Revisions & Short Positioning ({symbol.upper()})",
        "",
    ]

    # Price targets
    t_mean = targets.get("mean")
    t_low = targets.get("low")
    t_high = targets.get("high")
    t_median = targets.get("median")
    upside = (
        ((t_mean - current_price) / current_price)
        if (t_mean is not None and current_price and current_price > 0)
        else None
    )
    lines.append("### Sell-Side Consensus & Price Targets")
    lines.append(
        f"- **Current Price**: {_fmt_price(current_price)} | "
        f"**Mean Target**: {_fmt_price(t_mean)} "
        f"(Implied Upside: {_fmt_pct(upside)})"
    )
    lines.append(
        f"- **Target Range**: Low {_fmt_price(t_low)} · "
        f"Median {_fmt_price(t_median)} · High {_fmt_price(t_high)}"
    )
    if recommendations:
        rec_parts = [f"{k}: {v}" for k, v in recommendations.items() if v]
        if rec_parts:
            lines.append(f"- **Ratings Mix (Current Month)**: {' | '.join(rec_parts)}")
    lines.append("")

    # Short interest
    si_pct = short_interest.get("short_pct_float")
    si_ratio = short_interest.get("short_ratio")
    si_shares = short_interest.get("shares_short")
    lines.append("### Short Interest & Positioning")
    lines.append(
        f"- **Short % of Float**: "
        f"{f'{si_pct * 100:.2f}%' if si_pct is not None else 'N/A'} | "
        f"**Days to Cover (Short Ratio)**: "
        f"{f'{si_ratio:.2f}d' if si_ratio is not None else 'N/A'} | "
        f"**Shares Short**: "
        f"{f'{si_shares / 1e6:.2f}M' if si_shares is not None else 'N/A'}"
    )
    lines.append("")

    # EPS revisions
    if eps_revisions:
        lines.append("### Forward EPS Revision Momentum")
        lines.append("| Period | Up 7d | Up 30d | Down 7d | Down 30d |")
        lines.append("| --- | ---: | ---: | ---: | ---: |")
        for row in eps_revisions[:4]:
            lines.append(
                f"| {row['period']} | {row.get('up_7d', 0)} | {row.get('up_30d', 0)} "
                f"| {row.get('down_7d', 0)} | {row.get('down_30d', 0)} |"
            )
        lines.append("")

    # Recent upgrades/downgrades
    if upgrades:
        lines.append("### Recent Analyst Actions (Upgrades / Downgrades)")
        lines.append("| Date | Firm | Action | From -> To |")
        lines.append("| --- | --- | --- | --- |")
        for u in upgrades[:6]:
            grade_pair = (
                f"{u['from_grade']} -> {u['to_grade']}"
                if u.get("from_grade")
                else u.get("to_grade", "—")
            )
            row_line = f"| {u['date']} | {u['firm']} | {u['action']} | {grade_pair} |"
            lines.append(row_line)
        lines.append("")

    sym_u = symbol.upper()
    lines.append(f"Source: yfinance [YF-CONSENSUS-{sym_u}-{today}] asof {asof}")
    return "\n".join(lines)


def _fetch_analyst_positioning_sync(symbol: str) -> str:
    clean_symbol = symbol.strip().upper()
    ticker = yf.Ticker(clean_symbol)
    info = ticker.info or {}

    current_price = _safe_float(
        info.get("currentPrice") or info.get("regularMarketPrice")
    )
    targets: dict[str, float | None] = {
        "mean": _safe_float(info.get("targetMeanPrice")),
        "median": _safe_float(info.get("targetMedianPrice")),
        "low": _safe_float(info.get("targetLowPrice")),
        "high": _safe_float(info.get("targetHighPrice")),
    }
    try:
        apt = getattr(ticker, "analyst_price_targets", None)
        if isinstance(apt, dict):
            for key in ("mean", "median", "low", "high"):
                if targets.get(key) is None:
                    targets[key] = _safe_float(apt.get(key))
    except Exception:
        pass

    recommendations: dict[str, int] = {}
    try:
        rec_df = getattr(ticker, "recommendations_summary", None)
        if rec_df is not None and not getattr(rec_df, "empty", True):
            first = rec_df.iloc[0]
            for label, col in (
                ("Strong Buy", "strongBuy"),
                ("Buy", "buy"),
                ("Hold", "hold"),
                ("Sell", "sell"),
                ("Strong Sell", "strongSell"),
            ):
                val = _safe_float(first.get(col))
                if val is not None:
                    recommendations[label] = int(val)
    except Exception:
        pass

    upgrades: list[dict[str, str]] = []
    try:
        ud_df = getattr(ticker, "upgrades_downgrades", None)
        if ud_df is not None and not getattr(ud_df, "empty", True):
            for idx, row in ud_df.head(6).iterrows():
                upgrades.append(
                    {
                        "date": str(idx)[:10],
                        "firm": str(row.get("Firm") or "Unknown"),
                        "action": str(row.get("Action") or ""),
                        "from_grade": str(row.get("FromGrade") or ""),
                        "to_grade": str(row.get("ToGrade") or ""),
                    }
                )
    except Exception:
        pass

    eps_revisions: list[dict[str, Any]] = []
    try:
        rev_df = getattr(ticker, "eps_revisions", None)
        if rev_df is not None and not getattr(rev_df, "empty", True):
            for idx, row in rev_df.iterrows():
                eps_revisions.append(
                    {
                        "period": str(idx),
                        "up_7d": int(_safe_float(row.get("upLast7days")) or 0),
                        "up_30d": int(_safe_float(row.get("upLast30days")) or 0),
                        "down_7d": int(_safe_float(row.get("downLast7days")) or 0),
                        "down_30d": int(_safe_float(row.get("downLast30days")) or 0),
                    }
                )
    except Exception:
        pass

    short_interest: dict[str, float | None] = {
        "short_pct_float": _safe_float(info.get("shortPercentOfFloat")),
        "short_ratio": _safe_float(info.get("shortRatio")),
        "shares_short": _safe_float(info.get("sharesShort")),
    }

    return format_analyst_positioning_markdown(
        clean_symbol,
        current_price=current_price,
        targets=targets,
        recommendations=recommendations,
        upgrades=upgrades,
        eps_revisions=eps_revisions,
        short_interest=short_interest,
    )


def _fetch_yfinance_macro_proxies_sync() -> dict[str, Any]:
    """Fetch live US market indices, VIX, 10Y yield, USD, and sector ETFs in parallel."""
    from concurrent.futures import ThreadPoolExecutor

    index_specs = (
        ("VIX", "^VIX"),
        ("S&P 500 (SPY)", "SPY"),
        ("Nasdaq 100 (QQQ)", "QQQ"),
        ("Russell 2000 (IWM)", "IWM"),
        ("US 10Y Yield (^TNX)", "^TNX"),
        ("US Dollar Index (DXY)", "DX-Y.NYB"),
    )
    sector_specs = (
        ("Technology (XLK)", "XLK"),
        ("Financials (XLF)", "XLF"),
        ("Energy (XLE)", "XLE"),
        ("Healthcare (XLV)", "XLV"),
        ("Industrials (XLI)", "XLI"),
    )

    def _quote_change(sym: str) -> tuple[str, float | None, float | None]:
        try:
            hist = yf.Ticker(sym).history(period="5d")
            if hist is None or hist.empty:
                return sym, None, None
            closes = hist["Close"].dropna()
            if closes.empty:
                return sym, None, None
            last = float(closes.iloc[-1])
            if len(closes) >= 2 and float(closes.iloc[-2]) > 0:
                prev = float(closes.iloc[-2])
                return sym, last, ((last - prev) / prev) * 100.0
            return sym, last, 0.0
        except Exception:
            return sym, None, None

    all_tickers = [t for _, t in index_specs] + [t for _, t in sector_specs]
    with ThreadPoolExecutor(max_workers=len(all_tickers)) as pool:
        fetched = {
            sym: (val, chg) for sym, val, chg in pool.map(_quote_change, all_tickers)
        }

    indices = {}
    for label, ticker in index_specs:
        val, chg = fetched.get(ticker, (None, None))
        if val is not None:
            indices[label] = {"level": val, "chg_1d_pct": chg}

    sectors = {}
    for label, ticker in sector_specs:
        _, chg = fetched.get(ticker, (None, None))
        if chg is not None:
            sectors[label] = chg

    return {"indices": indices, "sectors": sectors}


_MACRO_CACHE_KEY = "market:macro_regime_md:v1"
_MACRO_CACHE_TTL_SECONDS = 600


async def fetch_macro_regime_markdown(
    *,
    fred_api_key: str = "",
    redis_cache: Any | None = None,
) -> str:
    """Build a zero-key US macro & liquidity regime brief (Redis cached 10m)."""
    if redis_cache is not None:
        try:
            cached = await redis_cache.get(_MACRO_CACHE_KEY)
            if isinstance(cached, str) and cached.strip():
                return cached
        except Exception:
            pass

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    fred = FREDService(api_key=fred_api_key, redis_cache=redis_cache)

    async def _latest_fred(series_id: str) -> tuple[float | None, str | None]:
        try:
            df = await asyncio.wait_for(
                fred.get_series(series_id, days=45), timeout=4.0
            )
            if df is not None and not df.empty:
                return float(df["value"].iloc[-1]), df.index[-1].strftime("%Y-%m-%d")
        except Exception as exc:
            logger.debug(
                "macro_fred_series_failed", series_id=series_id, error=str(exc)
            )
        return None, None

    try:
        proxies_task = asyncio.to_thread(_fetch_yfinance_macro_proxies_sync)
        fred_tasks = {
            "2s10s Yield Curve (T10Y2Y)": _latest_fred("T10Y2Y"),
            "High-Yield Credit Spread (BAMLH0A0HYM2)": _latest_fred("BAMLH0A0HYM2"),
            "10Y Breakeven Inflation (T10YIE)": _latest_fred("T10YIE"),
            "Fed Overnight RRP ($B, RRPONTSYD)": _latest_fred("RRPONTSYD"),
        }
        proxies, *fred_vals = await asyncio.gather(proxies_task, *fred_tasks.values())
        fred_map = dict(zip(fred_tasks.keys(), fred_vals, strict=True))
    finally:
        await fred.close()

    lines = [
        "## US Macro & Market Regime Snapshot",
        "",
        "### Market Benchmarks & Volatility",
        "| Benchmark | Level | 1D Change |",
        "| --- | ---: | ---: |",
    ]
    for label, entry in proxies.get("indices", {}).items():
        chg = entry.get("chg_1d_pct")
        lines.append(
            f"| {label} | {entry['level']:,.2f} | "
            f"{f'{chg:+.2f}%' if chg is not None else 'N/A'} |"
        )

    fred_rows = [(k, v) for k, v in fred_map.items() if v[0] is not None]
    if fred_rows:
        lines.extend(
            [
                "",
                "### Rates, Credit & Liquidity (FRED)",
                "| Indicator | Latest Value | As Of |",
                "| --- | ---: | --- |",
            ]
        )
        for label, (val, obs_date) in fred_rows:
            unit = "B" if "RRPONTSYD" in label else "%"
            val_str = f"${val:,.1f}B" if unit == "B" else f"{val:.2f}%"
            lines.append(f"| {label} | {val_str} | {obs_date or '—'} |")

    sectors = proxies.get("sectors", {})
    if sectors:
        ordered = sorted(sectors.items(), key=lambda kv: kv[1], reverse=True)
        rot_str = " | ".join(f"{name}: {chg:+.2f}%" for name, chg in ordered)
        lines.extend(["", f"### Sector Rotation (1D): {rot_str}"])

    lines.append("")
    lines.append(f"Source: yfinance+fred [MACRO-US-{today}] asof {asof}")
    markdown = "\n".join(lines)
    if redis_cache is not None:
        try:
            await redis_cache.set(
                _MACRO_CACHE_KEY, markdown, ttl_seconds=_MACRO_CACHE_TTL_SECONDS
            )
        except Exception:
            pass
    return markdown


def create_us_market_intelligence_tools(
    *,
    data_manager: Any | None = None,
    fred_api_key: str = "",
    redis_cache: Any | None = None,
) -> list[typing.Any]:
    """Create zero-key US market intelligence tools for Deep & ReAct agents."""

    @tool
    async def get_analyst_consensus_and_positioning(symbol: str) -> str:
        """Get Wall Street consensus targets, rating mix, EPS revisions & short interest.

        Zero-key US equity positioning snapshot: mean/median/high/low analyst
        price targets, Buy/Hold/Sell distribution, recent upgrades/downgrades,
        7d/30d EPS estimate revision momentum, and short % of float / days to cover.

        Args:
            symbol: US stock ticker symbol (e.g., "NVDA", "AAPL", "TSLA")
        """
        try:
            return await asyncio.to_thread(_fetch_analyst_positioning_sync, symbol)
        except Exception as exc:
            logger.warning(
                "get_analyst_consensus_failed", symbol=symbol, error=str(exc)
            )
            return (
                f"Analyst consensus & positioning unavailable for {symbol.upper()}: "
                f"{exc}"
            )

    @tool
    async def get_options_positioning(symbol: str) -> str:
        """Get options market positioning: ATM IV, implied move, Max Pain & PCR.

        Uses DataManager options chain (Alpha Vantage or zero-key yfinance fallback)
        to compute near-term at-the-money implied volatility, straddle-implied move,
        Max Pain strike, and Open Interest Put/Call Ratio.

        Args:
            symbol: US stock ticker symbol (e.g., "NVDA", "AAPL", "SPY")
        """
        clean_symbol = symbol.strip().upper()
        try:
            current_price: float | None = None
            contracts = []
            if data_manager is not None:
                try:
                    q = await data_manager.get_quote(clean_symbol)
                    current_price = float(getattr(q, "price", 0) or 0) or None
                except Exception:
                    current_price = None
                try:
                    contracts = await data_manager.get_options(clean_symbol)
                except Exception:
                    contracts = []
            if not contracts:
                contracts = await fetch_yfinance_options(clean_symbol)
            if current_price is None:
                info = await asyncio.to_thread(
                    lambda: yf.Ticker(clean_symbol).info or {}
                )
                current_price = _safe_float(
                    info.get("currentPrice") or info.get("regularMarketPrice")
                )
            if not contracts or not current_price:
                return f"Options positioning unavailable for {clean_symbol}."

            stats = summarize_options_positioning(contracts, current_price)
            today = datetime.now(UTC).strftime("%Y-%m-%d")
            asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
            atm_iv_str = (
                f"{stats['atm_iv_pct']:.1f}%"
                if stats.get("atm_iv_pct") is not None
                else "N/A"
            )
            move_str = (
                f"±{stats['implied_move_pct']:.2f}%"
                if stats.get("implied_move_pct") is not None
                else "N/A"
            )
            pcr_str = (
                f"{stats['oi_pcr']:.2f}" if stats.get("oi_pcr") is not None else "N/A"
            )
            lines = [
                f"## Options Market Positioning ({clean_symbol})",
                f"- **Spot Reference**: ${current_price:,.2f} | "
                f"**Nearest Expiry**: {stats.get('nearest_expiration', 'N/A')} | "
                f"**ATM Strike**: {_fmt_price(_safe_float(stats.get('atm_strike')))}",
                f"- **ATM Implied Volatility**: {atm_iv_str} | "
                f"**Near-Term Implied Move (Straddle)**: {move_str}",
                f"- **Max Pain Strike**: "
                f"{_fmt_price(_safe_float(stats.get('max_pain_strike')))} | "
                f"**OI Put/Call Ratio**: {pcr_str} "
                f"(Put OI: {stats.get('total_put_oi', 0):,} / "
                f"Call OI: {stats.get('total_call_oi', 0):,})",
                "",
                f"Source: yfinance_options [OPT-{clean_symbol}-{today}] asof {asof}",
            ]
            return "\n".join(lines)
        except Exception as exc:
            logger.warning(
                "get_options_positioning_failed", symbol=clean_symbol, error=str(exc)
            )
            return f"Options positioning unavailable for {clean_symbol}: {exc}"

    @tool
    async def get_macro_regime() -> str:
        """Get current US macro & market regime (VIX, indices, yield curve, credit spreads, RRP).

        Zero-key snapshot combining Yahoo Finance market benchmarks + sector ETF
        rotation with public FRED Treasury curve (2s10s), High-Yield OAS credit
        spread, 10Y breakeven inflation, and Fed Reverse Repo liquidity.
        """
        try:
            return await fetch_macro_regime_markdown(
                fred_api_key=fred_api_key,
                redis_cache=redis_cache,
            )
        except Exception as exc:
            logger.warning("get_macro_regime_failed", error=str(exc))
            return f"US macro regime snapshot unavailable: {exc}"

    return [
        get_analyst_consensus_and_positioning,
        get_options_positioning,
        get_macro_regime,
    ]
