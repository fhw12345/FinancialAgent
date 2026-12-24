"""Proactive Portfolio Anomaly Scanner (zero LLM cost).

Scans user holdings + PortfolioSettings + ThesisLedger against live market
quotes (including pre/post/overnight prints) to surface actionable alerts:
1. Large single-day / extended-hours move (|change_pct| >= 5%).
2. Position weight breaching user's configured ``max_position_pct`` cap.
3. Live price crossing a historical ``thesis_ledger`` ``bear_target`` or
   ``bull_target`` threshold.

Returns concise bilingual alerts so the Portfolio Dashboard can display a
dismissible alert banner with one-click deep re-evaluation buttons.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any, Literal

import structlog
from pydantic import BaseModel

from ..database.repositories.holding_repository import HoldingRepository
from .thesis_ledger import ThesisEntry, ThesisLedgerService

logger = structlog.get_logger(__name__)

LARGE_MOVE_PCT = 5.0
Severity = Literal["high", "medium", "info"]


class PortfolioAlert(BaseModel):
    alert_id: str
    symbol: str
    kind: Literal[
        "price_spike",
        "price_drop",
        "cap_breach",
        "bull_target_hit",
        "bear_target_breached",
    ]
    severity: Severity
    title_zh: str
    title_en: str
    detail_zh: str
    detail_en: str
    metric_value: float | None = None
    created_at: str


def evaluate_holding_alerts(
    *,
    holdings: list[dict[str, Any]],
    total_equity: float,
    max_position_pct: float | None,
    latest_thesis_by_symbol: dict[str, ThesisEntry],
    now_iso: str,
) -> list[PortfolioAlert]:
    """Pure deterministic alert evaluation (easy to unit-test without network)."""
    alerts: list[PortfolioAlert] = []
    for h in holdings:
        sym = str(h.get("symbol") or "").upper()
        if not sym:
            continue
        price = h.get("current_price")
        prev_close = h.get("previous_close")
        change_pct = h.get("change_pct")
        market_value = float(h.get("market_value") or 0.0)

        if (
            change_pct is None
            and isinstance(price, int | float)
            and isinstance(prev_close, int | float)
            and prev_close > 0
        ):
            change_pct = (
                (float(price) - float(prev_close)) / float(prev_close)
            ) * 100.0

        # 1. Sharp daily move (>= 5%)
        if isinstance(change_pct, int | float) and abs(change_pct) >= LARGE_MOVE_PCT:
            is_up = change_pct > 0
            alerts.append(
                PortfolioAlert(
                    alert_id=f"move:{sym}:{now_iso[:10]}",
                    symbol=sym,
                    kind="price_spike" if is_up else "price_drop",
                    severity="high" if abs(change_pct) >= 8.0 else "medium",
                    title_zh=(
                        f"{sym} 单日大涨 {change_pct:+.1f}%"
                        if is_up
                        else f"{sym} 单日急跌 {change_pct:+.1f}%"
                    ),
                    title_en=(
                        f"{sym} surged {change_pct:+.1f}% today"
                        if is_up
                        else f"{sym} dropped {change_pct:+.1f}% today"
                    ),
                    detail_zh=(
                        f"现价 ${float(price):,.2f}，触发 ±{LARGE_MOVE_PCT:.0f}% 异动阈值，"
                        "建议复核催化或止盈/止损计划。"
                        if isinstance(price, int | float)
                        else "触发大幅异动阈值，建议即时深度复核。"
                    ),
                    detail_en=(
                        f"Trading at ${float(price):,.2f} (breached "
                        f"±{LARGE_MOVE_PCT:.0f}% alert band); consider re-evaluating "
                        "catalysts or stops."
                        if isinstance(price, int | float)
                        else "Breached ±5% move threshold."
                    ),
                    metric_value=round(float(change_pct), 2),
                    created_at=now_iso,
                )
            )

        # 2. Single-position concentration cap breach
        if (
            max_position_pct is not None
            and max_position_pct > 0
            and total_equity > 0
            and market_value > 0
        ):
            weight_pct = (market_value / total_equity) * 100.0
            if weight_pct > max_position_pct + 0.5:
                alerts.append(
                    PortfolioAlert(
                        alert_id=f"cap:{sym}:{now_iso[:10]}",
                        symbol=sym,
                        kind="cap_breach",
                        severity=(
                            "high" if weight_pct > max_position_pct * 1.25 else "medium"
                        ),
                        title_zh=(
                            f"{sym} 仓位占比 {weight_pct:.1f}% 超过上限 "
                            f"{max_position_pct:.0f}%"
                        ),
                        title_en=(
                            f"{sym} weight {weight_pct:.1f}% exceeds "
                            f"{max_position_pct:.0f}% cap"
                        ),
                        detail_zh=(
                            f"当前市值 ${market_value:,.0f}（总权益 "
                            f"${total_equity:,.0f}），超出风控红线 "
                            f"{weight_pct - max_position_pct:.1f} 个百分点。"
                        ),
                        detail_en=(
                            f"Market value ${market_value:,.0f} of "
                            f"${total_equity:,.0f} equity "
                            f"(+{weight_pct - max_position_pct:.1f}pp over mandate)."
                        ),
                        metric_value=round(weight_pct, 2),
                        created_at=now_iso,
                    )
                )

        # 3. Historical Thesis Ledger target crossing
        thesis = latest_thesis_by_symbol.get(sym)
        if thesis is not None and isinstance(price, int | float) and price > 0:
            p_val = float(price)
            if thesis.bull_target and p_val >= thesis.bull_target:
                alerts.append(
                    PortfolioAlert(
                        alert_id=f"bull:{sym}:{thesis.thesis_id}",
                        symbol=sym,
                        kind="bull_target_hit",
                        severity="info",
                        title_zh=(
                            f"{sym} 已触达历史研报乐观目标价 "
                            f"${thesis.bull_target:,.2f}"
                        ),
                        title_en=(
                            f"{sym} reached thesis bull target "
                            f"${thesis.bull_target:,.2f}"
                        ),
                        detail_zh=(
                            f"现价 ${p_val:,.2f} ≥ 乐观情景价，"
                            "建议评估是否分批落袋或上调目标价。"
                        ),
                        detail_en=(
                            f"Current price ${p_val:,.2f} ≥ bull target; consider "
                            "trimming or refreshing valuation."
                        ),
                        metric_value=round(p_val, 2),
                        created_at=now_iso,
                    )
                )
            elif thesis.bear_target and p_val <= thesis.bear_target:
                alerts.append(
                    PortfolioAlert(
                        alert_id=f"bear:{sym}:{thesis.thesis_id}",
                        symbol=sym,
                        kind="bear_target_breached",
                        severity="high",
                        title_zh=(
                            f"{sym} 跌破历史研报悲观警戒位 "
                            f"${thesis.bear_target:,.2f}"
                        ),
                        title_en=(
                            f"{sym} broke thesis bear floor "
                            f"${thesis.bear_target:,.2f}"
                        ),
                        detail_zh=(
                            f"现价 ${p_val:,.2f} ≤ 悲观下沿，"
                            "建议立即做 v4 深度重估核验逻辑是否证伪。"
                        ),
                        detail_en=(
                            f"Current price ${p_val:,.2f} ≤ bear floor; run a v4-deep "
                            "re-check to verify thesis validity."
                        ),
                        metric_value=round(p_val, 2),
                        created_at=now_iso,
                    )
                )

    severity_rank = {"high": 0, "medium": 1, "info": 2}
    alerts.sort(key=lambda a: (severity_rank.get(a.severity, 9), a.symbol))
    return alerts


async def scan_portfolio_alerts(
    mongodb: Any,
    data_manager: Any | None = None,
) -> dict[str, Any]:
    """Scan current user holdings and thesis ledger for proactive alerts."""
    now_iso = datetime.now(UTC).isoformat()
    if mongodb is None:
        return {"alerts": [], "count": 0, "checked_at": now_iso}

    holding_repo = HoldingRepository(mongodb.get_collection("holdings"))
    holdings_models = await holding_repo.list_by_user()
    if not holdings_models:
        return {"alerts": [], "count": 0, "checked_at": now_iso}

    settings_doc = await mongodb.get_collection("user_settings").find_one({}) or {}
    cash_balance = float(settings_doc.get("cash_balance") or 0.0)
    max_pos_pct = settings_doc.get("max_position_pct")

    # Fetch live quotes concurrently (best-effort)
    sem = asyncio.Semaphore(8)

    async def _quote(sym: str) -> tuple[str, Any]:
        if data_manager is None:
            return sym, None
        async with sem:
            try:
                return sym, await data_manager.get_quote(sym)
            except Exception:
                return sym, None

    quotes_list = await asyncio.gather(*(_quote(h.symbol) for h in holdings_models))
    quote_map = {sym: q for sym, q in quotes_list if q is not None}

    enriched_holdings: list[dict[str, Any]] = []
    invested_total = 0.0
    for h in holdings_models:
        q = quote_map.get(h.symbol)
        fallback_price = getattr(h, "last_price", None) or h.avg_price or 0
        live_price = (
            float(getattr(q, "price", 0) or 0)
            if q is not None
            else float(fallback_price)
        )
        prev_close = (
            float(getattr(q, "previous_close", 0) or 0) if q is not None else 0.0
        )
        chg_pct = getattr(q, "change_percent", None) if q is not None else None
        mv = live_price * float(h.quantity) if live_price > 0 else 0.0
        invested_total += mv
        enriched_holdings.append(
            {
                "symbol": h.symbol,
                "quantity": float(h.quantity),
                "current_price": live_price if live_price > 0 else None,
                "previous_close": prev_close if prev_close > 0 else None,
                "change_pct": (
                    float(chg_pct) if isinstance(chg_pct, int | float) else None
                ),
                "market_value": mv,
            }
        )

    total_equity = invested_total + cash_balance

    # Load latest thesis per held symbol
    latest_thesis: dict[str, ThesisEntry] = {}
    try:
        recent_entries = await ThesisLedgerService(mongodb).get_recent(limit=50)
        for entry in recent_entries:
            if entry.symbol not in latest_thesis:
                latest_thesis[entry.symbol] = entry
    except Exception as exc:
        logger.debug("portfolio_alerts_thesis_load_skipped", error=str(exc))

    alerts = evaluate_holding_alerts(
        holdings=enriched_holdings,
        total_equity=total_equity,
        max_position_pct=float(max_pos_pct) if max_pos_pct is not None else None,
        latest_thesis_by_symbol=latest_thesis,
        now_iso=now_iso,
    )
    return {
        "alerts": [a.model_dump(mode="json") for a in alerts],
        "count": len(alerts),
        "checked_at": now_iso,
    }
