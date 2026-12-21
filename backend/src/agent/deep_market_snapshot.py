"""Single authoritative market snapshot for Deep Research runs.

Fetches one canonical quote + company overview snapshot at the start of a Deep
Research session so every specialist subagent, debater, and verdict judge
anchors its valuation multiples and upside/downside calculations to identical
prices, market cap, and trailing EPS.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import structlog

from .valuation_engine import (
    DeterministicValuationSnapshot,
    compute_deterministic_valuation,
)

logger = structlog.get_logger()


@dataclass(frozen=True)
class AuthoritativeMarketSnapshot:
    symbol: str
    as_of: str
    regular_price: float | None = None
    previous_close: float | None = None
    ext_hours_price: float | None = None
    ext_hours_session: str | None = None
    session: str | None = None
    latest_trading_day: str | None = None
    market_cap: float | None = None
    trailing_pe: float | None = None
    forward_pe: float | None = None
    eps_ttm: float | None = None
    sector: str | None = None
    industry: str | None = None
    source: str = "yfinance"
    valuation: DeterministicValuationSnapshot | None = None

    def render_prompt_block(self) -> str:
        """Render a concise, authoritative valuation anchor block for all nodes."""
        lines = [
            f"### Authoritative Market Snapshot ({self.symbol} · as of {self.as_of})",
            "Use these exact reference figures as the single baseline for valuation, "
            "multiples, and upside/downside calculations. Do NOT mix unverified or "
            "stale prices from other sources without explicitly explaining any delta.",
        ]
        if self.regular_price is not None:
            day_tag = (
                f" (session: {self.session}, trading day: {self.latest_trading_day})"
                if self.session or self.latest_trading_day
                else ""
            )
            lines.append(f"- Reference Price: ${self.regular_price:,.2f}{day_tag}")
        if self.previous_close is not None:
            lines.append(f"- Previous Close: ${self.previous_close:,.2f}")
        if self.ext_hours_price is not None:
            ext_lbl_map = {
                "pre": "pre-market",
                "post": "after-hours",
                "overnight": "overnight (24h)",
            }
            ext_lbl = ext_lbl_map.get(
                self.ext_hours_session or "", self.ext_hours_session or "extended"
            )
            lines.append(
                f"- Extended-Hours Print ({ext_lbl}): ${self.ext_hours_price:,.2f} "
                "(indicative only; anchor multiples to Reference Price unless noted)"
            )
        if self.market_cap is not None and self.market_cap > 0:
            cap_b = self.market_cap / 1e9
            lines.append(f"- Market Cap: ${cap_b:,.1f}B")
        if self.eps_ttm is not None:
            lines.append(f"- Trailing EPS (TTM): ${self.eps_ttm:,.2f}")
        if self.trailing_pe is not None:
            lines.append(f"- Trailing P/E: {self.trailing_pe:.2f}x")
        if self.forward_pe is not None:
            lines.append(f"- Forward P/E: {self.forward_pe:.2f}x")
        if self.sector or self.industry:
            sec = self.sector or "N/A"
            ind = self.industry or "N/A"
            lines.append(f"- Sector / Industry: {sec} / {ind}")
        lines.append(f"- Snapshot Source: {self.source}")
        lines.append(
            "- Formatting rule: Write formulas in plain readable text or Markdown "
            "tables (e.g. `Fair Value = EPS * FCF_Ratio * 20x`); do NOT use raw "
            "LaTeX delimiters like `\\[` or `\\]`."
        )
        if self.valuation is not None:
            lines.append("")
            lines.append(self.valuation.render_prompt_block())
        return "\n".join(lines)


def _to_float(val: Any) -> float | None:
    if val is None or val == "" or val == "None":
        return None
    try:
        parsed = float(val)
        return parsed if parsed == parsed else None  # guard NaN
    except (TypeError, ValueError):
        return None


async def build_authoritative_snapshot(
    symbol: str,
    data_manager: Any | None = None,
) -> AuthoritativeMarketSnapshot | None:
    """Best-effort build of one canonical snapshot for a Deep Research run."""
    clean_symbol = symbol.strip().upper()
    if not clean_symbol:
        return None

    now_iso = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    quote_obj: Any = None
    overview: dict[str, Any] = {}

    if data_manager is not None:
        try:
            quote_obj = await data_manager.get_quote(clean_symbol)
            from ..services.data_manager.extended_quotes import (
                enrich_quote_with_24h_sessions,
            )

            await enrich_quote_with_24h_sessions(quote_obj)
        except Exception as exc:
            logger.debug(
                "deep_snapshot_quote_failed",
                symbol=clean_symbol,
                error=str(exc),
            )
        av_svc = getattr(data_manager, "_av_service", None)
        if av_svc is not None and hasattr(av_svc, "get_company_overview"):
            try:
                raw_ov = await av_svc.get_company_overview(clean_symbol)
                if isinstance(raw_ov, dict):
                    overview = raw_ov
            except Exception as exc:
                logger.debug(
                    "deep_snapshot_overview_failed",
                    symbol=clean_symbol,
                    error=str(exc),
                )

    if quote_obj is None and not overview:
        return None

    regular_price = _to_float(getattr(quote_obj, "price", None))
    previous_close = _to_float(getattr(quote_obj, "previous_close", None))
    ext_price = _to_float(getattr(quote_obj, "ext_hours_price", None))
    ext_session = getattr(quote_obj, "ext_hours_session", None)
    session = getattr(quote_obj, "session", None)
    trading_day = getattr(quote_obj, "latest_trading_day", None)
    source = str(
        getattr(quote_obj, "source", None) or overview.get("_source") or "yfinance"
    )

    eps_ttm = _to_float(overview.get("EPS"))
    trailing_pe = _to_float(overview.get("PERatio"))
    if trailing_pe is None and regular_price and eps_ttm and eps_ttm > 0:
        trailing_pe = regular_price / eps_ttm

    valuation = compute_deterministic_valuation(
        clean_symbol,
        price=regular_price,
        info=overview,
    )

    return AuthoritativeMarketSnapshot(
        symbol=clean_symbol,
        as_of=now_iso,
        regular_price=regular_price,
        previous_close=previous_close,
        ext_hours_price=ext_price,
        ext_hours_session=str(ext_session) if ext_session else None,
        session=str(session) if session else None,
        latest_trading_day=str(trading_day) if trading_day else None,
        market_cap=_to_float(overview.get("MarketCapitalization")),
        trailing_pe=trailing_pe,
        forward_pe=_to_float(overview.get("ForwardPE")),
        eps_ttm=eps_ttm,
        sector=str(overview.get("Sector")) if overview.get("Sector") else None,
        industry=str(overview.get("Industry")) if overview.get("Industry") else None,
        source=source,
        valuation=valuation,
    )
