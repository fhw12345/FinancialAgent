"""Deterministic Python valuation & financial-ratios engine.

Eliminates LLM arithmetic errors and ADR currency-mismatch distortions by
computing standardized valuation multiples, leverage metrics, and a 3-scenario
(Bear / Base / Bull) target-price matrix directly in Python.
"""

from __future__ import annotations

import asyncio
import math
import typing
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import structlog
import yfinance as yf
from langchain_core.tools import tool

logger = structlog.get_logger()


def _safe_float(val: Any) -> float | None:
    if val is None or val == "" or val == "None":
        return None
    try:
        parsed = float(val)
        return parsed if math.isfinite(parsed) else None
    except (TypeError, ValueError):
        return None


def _fmt_compact(val: float | None) -> str:
    if val is None:
        return "N/A"
    sign = "-" if val < 0 else ""
    a = abs(val)
    if a >= 1e12:
        return f"{sign}${a / 1e12:.2f}T"
    if a >= 1e9:
        return f"{sign}${a / 1e9:.2f}B"
    if a >= 1e6:
        return f"{sign}${a / 1e6:.1f}M"
    return f"{sign}${a:,.2f}"


def _fmt_mult(val: float | None) -> str:
    return f"{val:.2f}x" if val is not None else "N/A"


def _fmt_pct(val: float | None, *, ratio: bool = True) -> str:
    if val is None:
        return "N/A"
    pct = val * 100.0 if ratio else val
    return f"{pct:+.1f}%"


@dataclass(frozen=True)
class ValuationScenario:
    name: str
    eps_basis: float
    multiple: float
    implied_price: float
    upside_pct: float


@dataclass(frozen=True)
class DeterministicValuationSnapshot:
    symbol: str
    price: float
    currency: str
    financial_currency: str
    currency_mismatch: bool
    market_cap: float | None = None
    enterprise_value: float | None = None
    total_debt: float | None = None
    total_cash: float | None = None
    net_debt: float | None = None
    ebitda: float | None = None
    revenue_ttm: float | None = None
    free_cash_flow: float | None = None
    eps_ttm: float | None = None
    eps_forward: float | None = None
    trailing_pe: float | None = None
    forward_pe: float | None = None
    ev_to_ebitda: float | None = None
    ev_to_revenue: float | None = None
    fcf_yield: float | None = None
    net_debt_to_ebitda: float | None = None
    revenue_growth: float | None = None
    earnings_growth: float | None = None
    gross_margin: float | None = None
    operating_margin: float | None = None
    recent_split_note: str | None = None
    eps_basis_source: str = ""
    eps_sanity_note: str | None = None
    scenarios: tuple[ValuationScenario, ...] = ()

    @property
    def bear_target(self) -> float | None:
        for s in self.scenarios:
            if s.name == "Bear":
                return s.implied_price
        return None

    @property
    def base_target(self) -> float | None:
        for s in self.scenarios:
            if s.name == "Base":
                return s.implied_price
        return None

    @property
    def bull_target(self) -> float | None:
        for s in self.scenarios:
            if s.name == "Bull":
                return s.implied_price
        return None

    def render_prompt_block(self) -> str:
        """Render concise deterministic multiples & scenario table for prompts."""
        lines = [
            f"### Deterministic Valuation Baseline ({self.symbol} · Python-computed)",
            "Use these exact pre-computed ratios instead of doing mental arithmetic:",
        ]
        if self.currency_mismatch:
            lines.append(
                f"- **Currency Guard**: Quote is in {self.currency} while "
                f"financials report in {self.financial_currency}; cross-currency "
                "EV/FCF ratios are suppressed to prevent ADR distortion."
            )
        if self.recent_split_note:
            lines.append(f"- **Stock Split Guard**: {self.recent_split_note}")
        metrics_parts: list[str] = []
        if self.enterprise_value is not None:
            metrics_parts.append(f"EV: {_fmt_compact(self.enterprise_value)}")
        if self.ev_to_ebitda is not None:
            metrics_parts.append(f"EV/EBITDA: {_fmt_mult(self.ev_to_ebitda)}")
        if self.ev_to_revenue is not None:
            metrics_parts.append(f"EV/Rev: {_fmt_mult(self.ev_to_revenue)}")
        if self.fcf_yield is not None:
            metrics_parts.append(f"FCF Yield: {self.fcf_yield * 100:.2f}%")
        if self.net_debt_to_ebitda is not None:
            metrics_parts.append(f"Net Debt/EBITDA: {self.net_debt_to_ebitda:.2f}x")
        if metrics_parts:
            lines.append("- " + " | ".join(metrics_parts))

        growth_parts: list[str] = []
        if self.revenue_growth is not None:
            growth_parts.append(f"Rev YoY: {_fmt_pct(self.revenue_growth)}")
        if self.earnings_growth is not None:
            growth_parts.append(f"EPS YoY: {_fmt_pct(self.earnings_growth)}")
        if self.gross_margin is not None:
            growth_parts.append(f"Gross Margin: {self.gross_margin * 100:.1f}%")
        if self.operating_margin is not None:
            growth_parts.append(f"Op Margin: {self.operating_margin * 100:.1f}%")
        if growth_parts:
            lines.append("- " + " | ".join(growth_parts))

        eps_parts: list[str] = []
        if self.eps_ttm is not None:
            eps_parts.append(f"TTM EPS: ${self.eps_ttm:,.2f}")
        if self.eps_forward is not None:
            eps_parts.append(f"Forward EPS (Yahoo): ${self.eps_forward:,.2f}")
        if self.trailing_pe is not None:
            eps_parts.append(f"Trailing P/E: {self.trailing_pe:.1f}x")
        if self.forward_pe is not None:
            eps_parts.append(f"Forward P/E: {self.forward_pe:.1f}x")
        if eps_parts:
            lines.append("- " + " | ".join(eps_parts))
        if self.eps_sanity_note:
            lines.append(f"- **EPS Basis Guard**: {self.eps_sanity_note}")

        if self.scenarios:
            basis_label = f" ({self.eps_basis_source})" if self.eps_basis_source else ""
            lines.append(
                f"| Scenario{basis_label} | EPS Basis | Multiple | Implied Price | vs Spot |"
            )
            lines.append("| --- | ---: | ---: | ---: | ---: |")
            for sc in self.scenarios:
                lines.append(
                    f"| {sc.name} | ${sc.eps_basis:,.2f} | {sc.multiple:.1f}x "
                    f"| ${sc.implied_price:,.2f} | {sc.upside_pct:+.1f}% |"
                )
        return "\n".join(lines)


def _detect_recent_stock_split(
    ticker: yf.Ticker,
    *,
    lookback_days: int = 180,
) -> tuple[str, float] | None:
    """Return (YYYY-MM-DD, ratio) if a stock split occurred within lookback_days."""
    try:
        splits = ticker.splits
        if splits is None or len(splits) == 0:
            return None
        last_dt = splits.index[-1]
        last_ratio = _safe_float(splits.iloc[-1])
        if last_ratio is None or last_ratio <= 0 or last_ratio == 1.0:
            return None
        now_utc = datetime.now(UTC)
        dt_py = (
            last_dt.to_pydatetime() if hasattr(last_dt, "to_pydatetime") else last_dt
        )
        if dt_py.tzinfo is None:
            dt_py = dt_py.replace(tzinfo=UTC)
        else:
            dt_py = dt_py.astimezone(UTC)
        if (now_utc - dt_py).days <= lookback_days:
            return dt_py.strftime("%Y-%m-%d"), last_ratio
    except Exception:
        return None
    return None


def compute_deterministic_valuation(
    symbol: str,
    *,
    price: float | None,
    info: dict[str, Any],
    bear_multiple: float | None = None,
    base_multiple: float | None = None,
    bull_multiple: float | None = None,
    eps_override: float | None = None,
    recent_split: tuple[str, float] | None = None,
) -> DeterministicValuationSnapshot | None:
    """Compute currency-guarded valuation ratios and 3-scenario targets in Python."""
    spot = _safe_float(price)
    if spot is None or spot <= 0:
        spot = _safe_float(info.get("currentPrice") or info.get("regularMarketPrice"))
    if spot is None or spot <= 0:
        return None

    currency = str(info.get("currency") or "USD").upper()
    fin_currency = str(info.get("financialCurrency") or currency).upper()
    mismatch = currency != fin_currency

    mcap = _safe_float(info.get("marketCap") or info.get("MarketCapitalization"))
    total_debt = _safe_float(info.get("totalDebt"))
    total_cash = _safe_float(info.get("totalCash"))
    ebitda = _safe_float(info.get("ebitda") or info.get("EBITDA"))
    revenue = _safe_float(info.get("totalRevenue") or info.get("RevenueTTM"))
    fcf = _safe_float(info.get("freeCashflow"))
    eps_ttm = _safe_float(info.get("trailingEps") or info.get("EPS"))
    eps_fwd = _safe_float(info.get("forwardEps"))

    trailing_pe = _safe_float(info.get("trailingPE") or info.get("PERatio"))
    if trailing_pe is None and eps_ttm and eps_ttm > 0:
        trailing_pe = spot / eps_ttm

    forward_pe = _safe_float(info.get("forwardPE") or info.get("ForwardPE"))
    if forward_pe is None and eps_fwd and eps_fwd > 0:
        forward_pe = spot / eps_fwd

    ev: float | None = None
    net_debt: float | None = None
    ev_ebitda: float | None = None
    ev_rev: float | None = None
    fcf_yield: float | None = None
    nd_ebitda: float | None = None

    if not mismatch:
        if total_debt is not None and total_cash is not None:
            net_debt = total_debt - total_cash
        if mcap is not None and mcap > 0:
            if net_debt is not None:
                ev = mcap + net_debt
            else:
                ev = _safe_float(info.get("enterpriseValue"))
            if fcf is not None:
                fcf_yield = fcf / mcap
        if ev is not None and ev > 0:
            if ebitda is not None and ebitda > 0:
                ev_ebitda = ev / ebitda
            if revenue is not None and revenue > 0:
                ev_rev = ev / revenue
        if net_debt is not None and ebitda is not None and ebitda > 0:
            nd_ebitda = net_debt / ebitda

    # Build deterministic 3-scenario valuation matrix anchored to Forward/TTM EPS,
    # with an explicit sanity guard against recent stock splits and extreme Yahoo outliers.
    override_val = _safe_float(eps_override)
    eps_basis_source = ""
    eps_sanity_note: str | None = None
    recent_split_note: str | None = None
    eps_basis: float | None = None
    use_trailing_anchor = False

    if recent_split is not None:
        split_date, split_ratio = recent_split
        ratio_label = (
            f"{int(split_ratio)}:1"
            if float(split_ratio).is_integer()
            else f"{split_ratio:.2f}:1"
        )
        recent_split_note = (
            f"{symbol.strip().upper()} executed a {ratio_label} stock split on "
            f"{split_date}. Upstream Yahoo forwardEps / price targets and historical "
            "SEC XBRL per-share EPS may mix pre-split and post-split bases — rely on "
            "share-count-invariant metrics (Market Cap, EV/EBITDA, EV/Rev, FCF Yield) "
            "and TTM split-adjusted EPS instead of unverified forward EPS."
        )

    if override_val is not None and override_val > 0:
        eps_basis = override_val
        eps_basis_source = "Custom EPS Override"
    elif (
        recent_split is not None
        and eps_ttm is not None
        and eps_ttm > 0
        and eps_fwd is not None
        and (eps_fwd / eps_ttm > 1.5 or eps_fwd / eps_ttm < 0.65)
    ):
        eps_basis = eps_ttm
        eps_basis_source = "TTM EPS (split-guarded)"
        use_trailing_anchor = True
        eps_sanity_note = (
            f"Recent stock split detected and Yahoo forwardEps (${eps_fwd:,.2f}) "
            f"diverges {eps_fwd / eps_ttm:.2f}x from TTM EPS (${eps_ttm:,.2f}); "
            "anchored scenarios to split-adjusted TTM EPS to avoid split distortion."
        )
    elif eps_fwd is not None and eps_fwd > 0:
        if eps_ttm is not None and eps_ttm > 0:
            fwd_ratio = eps_fwd / eps_ttm
            if fwd_ratio > 2.5 or fwd_ratio < 0.35:
                eps_basis = eps_ttm
                eps_basis_source = "TTM EPS fallback"
                use_trailing_anchor = True
                eps_sanity_note = (
                    f"Yahoo forwardEps (${eps_fwd:,.2f}) diverges {fwd_ratio:.2f}x "
                    f"from TTM EPS (${eps_ttm:,.2f}); "
                    "fell back to TTM EPS for scenario anchoring."
                )
            else:
                eps_basis = eps_fwd
                eps_basis_source = "Forward EPS"
                if fwd_ratio > 1.5 or fwd_ratio < 0.65:
                    eps_sanity_note = (
                        f"Forward EPS (${eps_fwd:,.2f}) implies "
                        f"{(fwd_ratio - 1.0) * 100:+.0f}% vs TTM EPS "
                        f"(${eps_ttm:,.2f}); verify consensus growth assumptions."
                    )
        else:
            eps_basis = eps_fwd
            eps_basis_source = "Forward EPS"
    elif eps_ttm is not None and eps_ttm > 0:
        eps_basis = eps_ttm
        eps_basis_source = "TTM EPS"
        use_trailing_anchor = True

    scenarios: list[ValuationScenario] = []
    if eps_basis is not None and eps_basis > 0:
        anchor_mult = (
            (trailing_pe or (spot / eps_basis))
            if use_trailing_anchor
            else (forward_pe or trailing_pe)
        )
        if anchor_mult is None or anchor_mult <= 0:
            anchor_mult = 20.0
        # Allow low-multiple cyclicals (e.g. memory/commodities at 5-7x peak earnings)
        # to anchor near their actual multiple rather than forcing an 8x floor that
        # fabricates artificial +30% to +200% upside.
        clamped_base = min(max(anchor_mult, 4.0), 45.0)
        b_mult = _safe_float(bear_multiple) or round(clamped_base * 0.80, 1)
        m_mult = _safe_float(base_multiple) or round(clamped_base * 1.00, 1)
        u_mult = _safe_float(bull_multiple) or round(clamped_base * 1.20, 1)

        for label, mult, eps_scale in (
            ("Bear", b_mult, 0.92),
            ("Base", m_mult, 1.00),
            ("Bull", u_mult, 1.08),
        ):
            sc_eps = round(eps_basis * eps_scale, 2)
            implied = round(sc_eps * mult, 2)
            upside = round(((implied - spot) / spot) * 100.0, 1)
            scenarios.append(
                ValuationScenario(
                    name=label,
                    eps_basis=sc_eps,
                    multiple=mult,
                    implied_price=implied,
                    upside_pct=upside,
                )
            )

    return DeterministicValuationSnapshot(
        symbol=symbol.strip().upper(),
        price=spot,
        currency=currency,
        financial_currency=fin_currency,
        currency_mismatch=mismatch,
        market_cap=mcap,
        enterprise_value=ev,
        total_debt=total_debt,
        total_cash=total_cash,
        net_debt=net_debt,
        ebitda=ebitda,
        revenue_ttm=revenue,
        free_cash_flow=fcf,
        eps_ttm=eps_ttm,
        eps_forward=eps_fwd,
        trailing_pe=trailing_pe,
        forward_pe=forward_pe,
        ev_to_ebitda=ev_ebitda,
        ev_to_revenue=ev_rev,
        fcf_yield=fcf_yield,
        net_debt_to_ebitda=nd_ebitda,
        revenue_growth=_safe_float(info.get("revenueGrowth")),
        earnings_growth=_safe_float(info.get("earningsGrowth")),
        gross_margin=_safe_float(info.get("grossMargins")),
        operating_margin=_safe_float(info.get("operatingMargins")),
        recent_split_note=recent_split_note,
        eps_basis_source=eps_basis_source,
        eps_sanity_note=eps_sanity_note,
        scenarios=tuple(scenarios),
    )


def _fetch_valuation_sync(
    symbol: str,
    bear_multiple: float | None = None,
    base_multiple: float | None = None,
    bull_multiple: float | None = None,
    eps_override: float | None = None,
) -> DeterministicValuationSnapshot | None:
    clean_symbol = symbol.strip().upper()
    ticker = yf.Ticker(clean_symbol)
    info = ticker.info or {}
    recent_split = _detect_recent_stock_split(ticker)
    return compute_deterministic_valuation(
        clean_symbol,
        price=None,
        info=info,
        bear_multiple=bear_multiple,
        base_multiple=base_multiple,
        bull_multiple=bull_multiple,
        eps_override=eps_override,
        recent_split=recent_split,
    )


def create_valuation_tools() -> list[typing.Any]:
    """Create deterministic Python valuation calculator tool for agents."""

    @tool
    async def compute_valuation_model(
        symbol: str,
        bear_multiple: float | None = None,
        base_multiple: float | None = None,
        bull_multiple: float | None = None,
        eps_override: float | None = None,
    ) -> str:
        """Compute exact EV/EBITDA, FCF Yield, Net Debt/EBITDA, and Bear/Base/Bull targets in Python.

        Use this tool instead of performing valuation arithmetic in prose. Supports
        custom Bear/Base/Bull P/E multiples and forward EPS overrides for sensitivity
        analysis while guarding against ADR currency mismatches.

        Args:
            symbol: US stock ticker symbol (e.g., "NVDA", "AAPL")
            bear_multiple: Optional custom Bear-case P/E multiple
            base_multiple: Optional custom Base-case P/E multiple
            bull_multiple: Optional custom Bull-case P/E multiple
            eps_override: Optional custom forward EPS ($) basis
        """
        clean_symbol = symbol.strip().upper()
        try:
            snap = await asyncio.to_thread(
                _fetch_valuation_sync,
                clean_symbol,
                bear_multiple,
                base_multiple,
                bull_multiple,
                eps_override,
            )
            if snap is None:
                return f"Deterministic valuation unavailable for {clean_symbol}."
            today = datetime.now(UTC).strftime("%Y-%m-%d")
            asof = datetime.now(UTC).strftime("%Y-%m-%dT%H:%MZ")
            source_line = (
                f"Source: python_valuation_engine [VAL-{clean_symbol}-{today}] "
                f"asof {asof}"
            )
            return f"{snap.render_prompt_block()}\n\n{source_line}"
        except Exception as exc:
            logger.warning(
                "compute_valuation_model_failed", symbol=clean_symbol, error=str(exc)
            )
            return f"Deterministic valuation unavailable for {clean_symbol}: {exc}"

    return [compute_valuation_model]
