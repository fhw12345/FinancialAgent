"""Optional Financial Modeling Prep (FMP) tools for earnings transcripts & segments.

Unlocks institutional-grade qualitative & segment datasets when ``FMP_API_KEY``
is configured in Settings or Data Sources UI:
- ``get_earnings_call_transcript``: Latest quarterly earnings call transcript
  excerpt (prepared remarks + Q&A) for management guidance & tone verification.
- ``get_revenue_segments``: Product-line and geographic revenue breakdown.

Gracefully degrades with an actionable hint when no FMP API key is set.
"""

from __future__ import annotations

import typing
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog
from langchain_core.tools import tool

logger = structlog.get_logger()

FMP_BASE_URL = "https://financialmodelingprep.com/stable"


def _effective_fmp_key(explicit_key: str = "") -> str:
    if explicit_key.strip():
        return explicit_key.strip()
    from ...core.config import get_settings

    return str(getattr(get_settings(), "fmp_api_key", "") or "").strip()


async def fetch_fmp_transcript(
    symbol: str,
    *,
    api_key: str = "",
    max_chars: int = 6000,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Fetch the latest earnings call transcript from FMP (requires FMP API key)."""
    clean_symbol = symbol.strip().upper()
    key = _effective_fmp_key(api_key)
    if not key:
        return (
            f"Earnings call transcript for {clean_symbol} requires an optional "
            "FMP API key (configure `fmp` in Data Sources settings)."
        )

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    async with httpx.AsyncClient(transport=transport, timeout=15.0) as client:
        # Discover latest available transcript year/quarter
        dates_resp = await client.get(
            f"{FMP_BASE_URL}/earning-call-transcript-dates",
            params={"symbol": clean_symbol, "apikey": key},
        )
        dates_resp.raise_for_status()
        dates_list = dates_resp.json()
        if not isinstance(dates_list, list) or not dates_list:
            return f"No FMP earnings call transcripts found for {clean_symbol}."

        latest = dates_list[0]
        quarter = latest.get("quarter")
        year = latest.get("fiscalYear") or latest.get("year")
        if not quarter or not year:
            return f"No structured FMP transcript period found for {clean_symbol}."

        tr_resp = await client.get(
            f"{FMP_BASE_URL}/earning-call-transcript",
            params={
                "symbol": clean_symbol,
                "quarter": quarter,
                "year": year,
                "apikey": key,
            },
        )
        tr_resp.raise_for_status()
        tr_body = tr_resp.json()
        if not isinstance(tr_body, list) or not tr_body:
            return (
                f"Transcript content unavailable for {clean_symbol} Q{quarter} {year}."
            )

        entry = tr_body[0]
        content = str(entry.get("content") or "").strip()
        call_date = str(entry.get("date") or "")[:10]
        if len(content) > max_chars:
            head_budget = int(max_chars * 0.6)
            tail_budget = max_chars - head_budget
            content = (
                content[:head_budget].rstrip()
                + "\n\n[...middle section omitted...]\n\n"
                + content[-tail_budget:].lstrip()
            )
        return (
            f"## Earnings Call Transcript Excerpt ({clean_symbol} · "
            f"Q{quarter} FY{year})\n"
            f"- **Call Date**: {call_date or 'N/A'}\n\n"
            f"{content}\n\n"
            f"Source: fmp [FMP-TR-{clean_symbol}-{today}] asof {asof}"
        )


def _format_segment_rows(title: str, rows: list[dict[str, Any]]) -> list[str]:
    if not rows:
        return []
    latest = rows[0]
    period_date = str(latest.get("date") or "Latest")
    raw_data = latest.get("data") if isinstance(latest.get("data"), dict) else None
    if raw_data is None:
        raw_data = {
            k: v
            for k, v in latest.items()
            if k not in {"symbol", "date", "fiscalYear", "period"}
            and isinstance(v, int | float)
        }
    items = sorted(
        (
            (str(k), float(v))
            for k, v in raw_data.items()
            if isinstance(v, int | float) and float(v) > 0
        ),
        key=lambda kv: kv[1],
        reverse=True,
    )
    if not items:
        return []
    total = sum(v for _, v in items)
    lines = [
        f"### {title} ({period_date})",
        "| Segment | Revenue | Share |",
        "| --- | ---: | ---: |",
    ]
    for seg, val in items[:10]:
        val_str = f"${val / 1e9:.2f}B" if val >= 1e9 else f"${val / 1e6:.1f}M"
        share_str = f"{(val / total) * 100:.1f}%" if total > 0 else "N/A"
        lines.append(f"| {seg} | {val_str} | {share_str} |")
    lines.append("")
    return lines


async def fetch_fmp_revenue_segments(
    symbol: str,
    *,
    api_key: str = "",
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Fetch product & geographic revenue segmentation from FMP."""
    clean_symbol = symbol.strip().upper()
    key = _effective_fmp_key(api_key)
    if not key:
        return (
            f"Revenue segmentation for {clean_symbol} requires an optional "
            "FMP API key (configure `fmp` in Data Sources settings)."
        )

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
    prod_rows: list[dict[str, Any]] = []
    geo_rows: list[dict[str, Any]] = []
    async with httpx.AsyncClient(transport=transport, timeout=15.0) as client:
        try:
            r_prod = await client.get(
                f"{FMP_BASE_URL}/revenue-product-segmentation",
                params={"symbol": clean_symbol, "apikey": key},
            )
            if r_prod.status_code == 200 and isinstance(r_prod.json(), list):
                prod_rows = r_prod.json()
        except Exception as exc:
            logger.debug("fmp_product_seg_failed", symbol=clean_symbol, error=str(exc))
        try:
            r_geo = await client.get(
                f"{FMP_BASE_URL}/revenue-geographic-segmentation",
                params={"symbol": clean_symbol, "apikey": key},
            )
            if r_geo.status_code == 200 and isinstance(r_geo.json(), list):
                geo_rows = r_geo.json()
        except Exception as exc:
            logger.debug("fmp_geo_seg_failed", symbol=clean_symbol, error=str(exc))

    lines = [f"## Revenue Segmentation ({clean_symbol})", ""]
    lines.extend(_format_segment_rows("Product Segments", prod_rows))
    lines.extend(_format_segment_rows("Geographic Segments", geo_rows))
    if len(lines) <= 2:
        return f"No FMP revenue segmentation available for {clean_symbol}."
    lines.append(f"Source: fmp [FMP-SEG-{clean_symbol}-{today}] asof {asof}")
    return "\n".join(lines)


def create_fmp_tools(api_key: str = "") -> list[typing.Any]:
    """Create optional FMP tools (transcripts & revenue segments)."""

    @tool
    async def get_earnings_call_transcript(symbol: str) -> str:
        """Get the latest quarterly earnings call transcript excerpt (requires FMP key).

        Provides management prepared remarks and Q&A highlights to verify
        forward guidance, demand commentary, and gross margin outlook.

        Args:
            symbol: US stock ticker symbol (e.g., "NVDA", "AAPL")
        """
        try:
            return await fetch_fmp_transcript(symbol, api_key=api_key)
        except Exception as exc:
            logger.warning("fmp_transcript_failed", symbol=symbol, error=str(exc))
            return f"Earnings call transcript unavailable for {symbol.upper()}: {exc}"

    @tool
    async def get_revenue_segments(symbol: str) -> str:
        """Get product-line and geographic revenue breakdown (requires FMP key).

        Useful for quantifying concentration risk (e.g., Data Center vs Gaming
        or China revenue exposure).

        Args:
            symbol: US stock ticker symbol (e.g., "NVDA", "AAPL")
        """
        try:
            return await fetch_fmp_revenue_segments(symbol, api_key=api_key)
        except Exception as exc:
            logger.warning("fmp_segments_failed", symbol=symbol, error=str(exc))
            return f"Revenue segmentation unavailable for {symbol.upper()}: {exc}"

    return [get_earnings_call_transcript, get_revenue_segments]
