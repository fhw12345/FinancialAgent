"""Institutional-grade fundamental tools (zero-key via yfinance).

Provides:
- ``get_peer_comparison``: Side-by-side peer valuation and profitability table
  (Price, Market Cap, Trailing/Forward P/E, Revenue Growth, Gross & Operating
  Margins, FCF Yield) with automatic sector peer mapping or custom tickers.
- ``get_earnings_surprises``: Historical quarterly EPS actual vs estimate,
  beat/miss surprise percentage, streak summary, and next earnings date.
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

logger = structlog.get_logger()

# Curated peer groups for major liquid US equities so analysts immediately get
# apples-to-apples comps without requiring an extra paid data provider.
CURATED_PEERS: dict[str, list[str]] = {
    "NVDA": ["AMD", "AVGO", "TSM", "INTC"],
    "AMD": ["NVDA", "INTC", "AVGO", "QCOM"],
    "INTC": ["AMD", "NVDA", "TXN", "QCOM"],
    "AVGO": ["NVDA", "MRVL", "QCOM", "TXN"],
    "TSM": ["NVDA", "ASML", "INTC", "UMC"],
    "AAPL": ["MSFT", "GOOGL", "AMZN", "META"],
    "MSFT": ["AAPL", "GOOGL", "AMZN", "ORCL"],
    "GOOGL": ["META", "MSFT", "AMZN", "AAPL"],
    "GOOG": ["META", "MSFT", "AMZN", "AAPL"],
    "AMZN": ["MSFT", "WMT", "GOOGL", "MELI"],
    "META": ["GOOGL", "SNAP", "PINS", "NFLX"],
    "TSLA": ["GM", "F", "TM", "RIVN"],
    "NFLX": ["DIS", "WBD", "SPOT", "ROKU"],
    "JPM": ["BAC", "WFC", "C", "GS"],
    "BAC": ["JPM", "WFC", "C", "USB"],
    "GS": ["MS", "JPM", "BAC", "BLK"],
    "V": ["MA", "AXP", "PYPL", "SQ"],
    "MA": ["V", "AXP", "PYPL", "FI"],
    "XOM": ["CVX", "COP", "SLB", "EOG"],
    "CVX": ["XOM", "COP", "BP", "SHEL"],
    "LLY": ["NVO", "JNJ", "ABBV", "MRK"],
    "JNJ": ["PFE", "MRK", "ABBV", "UNH"],
    "UNH": ["ELV", "CVS", "CI", "HUM"],
    "CAT": ["DE", "CMI", "URI", "HON"],
    "BA": ["LMT", "RTX", "GD", "GE"],
    "T": ["VZ", "TMUS", "CMCSA", "CHTR"],
    "VZ": ["T", "TMUS", "CMCSA", "CHTR"],
    "COST": ["WMT", "TGT", "KR", "BJ"],
    "WMT": ["COST", "TGT", "AMZN", "KR"],
    "CRM": ["NOW", "ORCL", "SAP", "WDAY"],
    "ORCL": ["MSFT", "SAP", "CRM", "IBM"],
}

SECTOR_FALLBACK_PEERS: dict[str, list[str]] = {
    "Technology": ["MSFT", "AAPL", "NVDA", "AVGO"],
    "Communication Services": ["GOOGL", "META", "NFLX", "TMUS"],
    "Consumer Cyclical": ["AMZN", "TSLA", "HD", "MCD"],
    "Consumer Defensive": ["WMT", "COST", "PG", "KO"],
    "Financial Services": ["JPM", "BAC", "V", "GS"],
    "Healthcare": ["LLY", "UNH", "JNJ", "ABBV"],
    "Industrials": ["CAT", "GE", "HON", "UNP"],
    "Energy": ["XOM", "CVX", "COP", "SLB"],
    "Utilities": ["NEE", "SO", "DUK", "CEG"],
    "Real Estate": ["PLD", "AMT", "EQIX", "O"],
    "Basic Materials": ["LIN", "FCX", "NEM", "APD"],
}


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


def _fmt_cap(val: float | None) -> str:
    if val is None or val <= 0:
        return "N/A"
    if val >= 1e12:
        return f"${val / 1e12:.2f}T"
    if val >= 1e9:
        return f"${val / 1e9:.1f}B"
    return f"${val / 1e6:.0f}M"


def _fmt_mult(val: float | None) -> str:
    return f"{val:.1f}x" if val is not None and val > 0 else "N/A"


def _fmt_pct(val: float | None) -> str:
    return f"{val * 100:.1f}%" if val is not None else "N/A"


def resolve_peer_symbols(
    symbol: str,
    *,
    peers: str = "",
    sector: str | None = None,
    dynamic_peers: list[str] | None = None,
) -> list[str]:
    """Resolve up to 4 comparable tickers excluding the primary symbol."""
    primary = symbol.strip().upper()
    if peers.strip():
        custom = [
            tok.strip().upper()
            for tok in peers.replace(";", ",").split(",")
            if tok.strip()
        ]
        deduped = [t for t in dict.fromkeys(custom) if t != primary]
        return deduped[:5]
    if dynamic_peers:
        cleaned = [
            t.strip().upper()
            for t in dynamic_peers
            if t and t.strip().upper() != primary and "." not in t
        ]
        if cleaned:
            return list(dict.fromkeys(cleaned))[:4]
    if primary in CURATED_PEERS:
        return list(CURATED_PEERS[primary])[:4]
    if sector and sector in SECTOR_FALLBACK_PEERS:
        return [t for t in SECTOR_FALLBACK_PEERS[sector] if t != primary][:4]
    return ["SPY", "QQQ"]


def _extract_peer_row(symbol: str, info: dict[str, Any]) -> dict[str, Any]:
    price = _safe_float(info.get("currentPrice") or info.get("regularMarketPrice"))
    mcap = _safe_float(info.get("marketCap"))
    fcf = _safe_float(info.get("freeCashflow"))
    currency = str(info.get("currency") or "USD").upper()
    fin_currency = str(info.get("financialCurrency") or currency).upper()
    # Guard ADR/foreign-reporter currency mismatch (e.g. TSM reports FCF in TWD
    # while marketCap is in USD, which would otherwise distort FCF yield).
    fcf_yield = (
        (fcf / mcap)
        if (fcf is not None and mcap and mcap > 0 and currency == fin_currency)
        else None
    )
    return {
        "symbol": symbol.upper(),
        "price": price,
        "market_cap": mcap,
        "trailing_pe": _safe_float(info.get("trailingPE")),
        "forward_pe": _safe_float(info.get("forwardPE")),
        "revenue_growth": _safe_float(info.get("revenueGrowth")),
        "gross_margin": _safe_float(info.get("grossMargins")),
        "operating_margin": _safe_float(info.get("operatingMargins")),
        "fcf_yield": fcf_yield,
        "sector": str(info.get("sector") or ""),
    }


def format_peer_comparison_markdown(
    primary_symbol: str,
    rows: list[dict[str, Any]],
) -> str:
    """Format peer metrics into a clean institutional comps Markdown table."""
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    header = (
        "| Ticker | Price | Market Cap | Trailing P/E | Forward P/E "
        "| Rev Growth | Gross Margin | Op Margin | FCF Yield |"
    )
    lines = [
        f"## Peer Comps Valuation & Profitability ({primary_symbol.upper()})",
        "",
        header,
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    peer_fwd_pes: list[float] = []
    primary_fwd_pe: float | None = None

    for row in rows:
        sym = str(row["symbol"])
        marker = f"**{sym}**" if sym == primary_symbol.upper() else sym
        fwd = _safe_float(row.get("forward_pe"))
        if sym == primary_symbol.upper():
            primary_fwd_pe = fwd
        elif fwd is not None and fwd > 0:
            peer_fwd_pes.append(fwd)
        lines.append(
            f"| {marker} | {_fmt_price(_safe_float(row.get('price')))} "
            f"| {_fmt_cap(_safe_float(row.get('market_cap')))} "
            f"| {_fmt_mult(_safe_float(row.get('trailing_pe')))} "
            f"| {_fmt_mult(fwd)} "
            f"| {_fmt_pct(_safe_float(row.get('revenue_growth')))} "
            f"| {_fmt_pct(_safe_float(row.get('gross_margin')))} "
            f"| {_fmt_pct(_safe_float(row.get('operating_margin')))} "
            f"| {_fmt_pct(_safe_float(row.get('fcf_yield')))} |"
        )

    if peer_fwd_pes:
        sorted_pe = sorted(peer_fwd_pes)
        mid = len(sorted_pe) // 2
        median_pe = (
            sorted_pe[mid]
            if len(sorted_pe) % 2 == 1
            else (sorted_pe[mid - 1] + sorted_pe[mid]) / 2
        )
        summary = f"Peer median Forward P/E: {median_pe:.1f}x"
        if primary_fwd_pe is not None and median_pe > 0:
            rel_pct = ((primary_fwd_pe / median_pe) - 1.0) * 100.0
            direction = "premium" if rel_pct >= 0 else "discount"
            summary += (
                f" ({primary_symbol.upper()} trades at {abs(rel_pct):.1f}% "
                f"{direction} vs peer median)."
            )
        lines.extend(["", f"**Relative Valuation Takeaway**: {summary}"])

    sid = f"YF-PEERS-{primary_symbol.upper()}-{today}"
    lines.append(f"\nSource: yfinance [{sid}] asof {asof}")
    return "\n".join(lines)


def format_earnings_surprises_markdown(
    symbol: str,
    quarters: list[dict[str, Any]],
    next_earnings_date: str | None = None,
) -> str:
    """Format quarterly EPS surprises and upcoming earnings date into Markdown."""
    sym = symbol.upper()
    today = datetime.now(UTC).strftime("%Y-%m-%d")
    asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    lines = [f"## Quarterly Earnings Surprises & Cadence ({sym})", ""]
    if next_earnings_date:
        lines.append(f"- **Next Expected Earnings Date**: {next_earnings_date}")
    if not quarters:
        lines.append(
            "No historical quarterly EPS surprise records were returned by yfinance."
        )
        sid = f"YF-SURP-{sym}-{today}"
        lines.append(f"\nSource: yfinance [{sid}] asof {asof}")
        return "\n".join(lines)

    beats = sum(1 for q in quarters if (q.get("surprise_pct") or 0) > 0)
    misses = sum(1 for q in quarters if (q.get("surprise_pct") or 0) < 0)
    lines.append(
        f"- **Recent Track Record ({len(quarters)} quarters)**: "
        f"{beats} beat(s), {misses} miss(es)"
    )
    table_header = (
        "| Quarter / Report Date | EPS Estimate | EPS Actual "
        "| Surprise ($) | Surprise (%) |"
    )
    lines.extend(
        [
            "",
            table_header,
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for q in quarters:
        est = _safe_float(q.get("eps_estimate"))
        act = _safe_float(q.get("eps_actual"))
        diff = (act - est) if (act is not None and est is not None) else None
        pct = _safe_float(q.get("surprise_pct"))
        est_s = f"${est:.2f}" if est is not None else "N/A"
        act_s = f"${act:.2f}" if act is not None else "N/A"
        diff_s = f"{diff:+.2f}" if diff is not None else "N/A"
        pct_s = f"{pct:+.2f}%" if pct is not None else "N/A"
        lines.append(
            f"| {q.get('date', 'N/A')} | {est_s} | {act_s} | {diff_s} | {pct_s} |"
        )

    sid = f"YF-SURP-{sym}-{today}"
    lines.append(f"\nSource: yfinance [{sid}] asof {asof}")
    return "\n".join(lines)


def _fetch_peer_comparison_sync(
    symbol: str,
    peers: str = "",
    dynamic_peers: list[str] | None = None,
) -> str:
    clean_symbol = symbol.strip().upper()
    primary_info: dict[str, Any] = {}
    try:
        primary_info = yf.Ticker(clean_symbol).info or {}
    except Exception as exc:
        logger.warning("peer_primary_info_failed", symbol=clean_symbol, error=str(exc))

    sector = str(primary_info.get("sector") or "") or None
    peer_tickers = resolve_peer_symbols(
        clean_symbol,
        peers=peers,
        sector=sector,
        dynamic_peers=dynamic_peers,
    )
    rows: list[dict[str, Any]] = [_extract_peer_row(clean_symbol, primary_info)]

    for peer in peer_tickers:
        try:
            info = yf.Ticker(peer).info or {}
            rows.append(_extract_peer_row(peer, info))
        except Exception as exc:
            logger.debug("peer_info_failed", peer=peer, error=str(exc))
            rows.append(_extract_peer_row(peer, {}))

    return format_peer_comparison_markdown(clean_symbol, rows)


def _fetch_earnings_surprises_sync(symbol: str) -> str:
    clean_symbol = symbol.strip().upper()
    ticker = yf.Ticker(clean_symbol)
    quarters: list[dict[str, Any]] = []
    next_date: str | None = None

    try:
        df = ticker.earnings_dates
        if df is not None and not df.empty:
            now_utc = datetime.now(UTC)
            for idx, row in df.iterrows():
                dt = idx.to_pydatetime() if hasattr(idx, "to_pydatetime") else None
                date_str = dt.strftime("%Y-%m-%d") if dt else str(idx)[:10]
                est = _safe_float(row.get("EPS Estimate"))
                act = _safe_float(row.get("Reported EPS"))
                surp = _safe_float(row.get("Surprise(%)"))
                if act is None:
                    if dt is not None:
                        dt_utc = (
                            dt.replace(tzinfo=UTC)
                            if dt.tzinfo is None
                            else dt.astimezone(UTC)
                        )
                        if dt_utc >= now_utc and (
                            next_date is None or date_str < next_date
                        ):
                            next_date = date_str
                    continue
                if surp is None and est not in (None, 0):
                    surp = ((act - est) / abs(est)) * 100.0
                quarters.append(
                    {
                        "date": date_str,
                        "eps_estimate": est,
                        "eps_actual": act,
                        "surprise_pct": surp,
                    }
                )
                if len(quarters) >= 6:
                    break
    except Exception as exc:
        logger.debug("earnings_dates_failed", symbol=clean_symbol, error=str(exc))

    if not quarters:
        try:
            hist = ticker.earnings_history
            if hist is not None and not hist.empty:
                for idx, row in hist.tail(6).iloc[::-1].iterrows():
                    est = _safe_float(row.get("epsEstimate"))
                    act = _safe_float(row.get("epsActual"))
                    surp = _safe_float(row.get("surprisePercent"))
                    if surp is not None and abs(surp) <= 2.0:
                        surp = surp * 100.0
                    quarters.append(
                        {
                            "date": str(idx)[:10],
                            "eps_estimate": est,
                            "eps_actual": act,
                            "surprise_pct": surp,
                        }
                    )
        except Exception as exc:
            logger.debug("earnings_history_failed", symbol=clean_symbol, error=str(exc))

    if next_date is None:
        try:
            cal = ticker.calendar
            if isinstance(cal, dict):
                dates = cal.get("Earnings Date")
                if isinstance(dates, list) and dates:
                    next_date = str(dates[0])[:10]
                elif dates is not None:
                    next_date = str(dates)[:10]
        except Exception as exc:
            logger.debug("calendar_failed", symbol=clean_symbol, error=str(exc))

    return format_earnings_surprises_markdown(
        clean_symbol,
        quarters,
        next_earnings_date=next_date,
    )


def create_institutional_tools(
    data_manager: Any | None = None,
) -> list[typing.Any]:
    """Create zero-key institutional analysis tools for ReAct & Deep Research."""

    @tool
    async def get_peer_comparison(symbol: str, peers: str = "") -> str:
        """Compare a stock's valuation and profitability against sector peers.

        Returns a side-by-side Markdown comps table (Price, Market Cap, Trailing P/E,
        Forward P/E, Revenue Growth, Gross Margin, Operating Margin, FCF Yield) plus
        relative valuation vs peer median. Uses Finnhub dynamic peers when configured,
        otherwise curated/sector peers automatically if ``peers`` is omitted.

        Args:
            symbol: Target stock ticker (e.g., "NVDA", "AAPL", "CAT")
            peers: Optional comma-separated peer tickers (e.g., "AMD,AVGO,TSM")
        """
        try:
            dynamic_peers: list[str] | None = None
            if not peers.strip() and data_manager is not None:
                fh_svc = getattr(data_manager, "_finnhub_service", None)
                if fh_svc is not None and hasattr(fh_svc, "fetch_peers"):
                    try:
                        dynamic_peers = await fh_svc.fetch_peers(symbol)
                    except Exception as exc:
                        logger.debug(
                            "finnhub_dynamic_peers_failed",
                            symbol=symbol,
                            error=str(exc),
                        )
            return await asyncio.to_thread(
                _fetch_peer_comparison_sync,
                symbol,
                peers,
                dynamic_peers,
            )
        except Exception as exc:
            logger.warning("get_peer_comparison_failed", symbol=symbol, error=str(exc))
            return f"Peer comparison unavailable for {symbol.upper()}: {exc}"

    @tool
    async def get_earnings_surprises(symbol: str) -> str:
        """Get recent quarterly EPS surprises and upcoming earnings date.

        Useful for assessing earnings execution consistency, beat/miss streaks,
        and upcoming catalyst timing before sizing or recommending a position.

        Args:
            symbol: Stock ticker symbol (e.g., "NVDA", "AAPL", "MSFT")
        """
        try:
            return await asyncio.to_thread(_fetch_earnings_surprises_sync, symbol)
        except Exception as exc:
            logger.warning(
                "get_earnings_surprises_failed", symbol=symbol, error=str(exc)
            )
            return f"Earnings surprise history unavailable for {symbol.upper()}: {exc}"

    return [get_peer_comparison, get_earnings_surprises]
