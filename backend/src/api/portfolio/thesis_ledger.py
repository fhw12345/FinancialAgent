"""Read & performance-backfill endpoint for Deep Research Thesis Ledger entries."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, Query, Request

from ...database.mongodb import MongoDB
from ...services.thesis_ledger import ThesisEntry, ThesisLedgerService
from ..dependencies.storage import get_mongodb

router = APIRouter()


def _evaluate_direction_hit(action: str, return_pct: float | None) -> bool | None:
    """Return whether a directional call matched realized drift.

    - BUY: hit if realized return >= +1.0%
    - SELL: hit if realized return <= -1.0%
    - HOLD: hit if realized return stayed within [-6.0%, +6.0%]
    """
    if return_pct is None:
        return None
    act = (action or "").upper()
    if act == "BUY":
        return return_pct >= 1.0
    if act == "SELL":
        return return_pct <= -1.0
    if act == "HOLD":
        return -6.0 <= return_pct <= 6.0
    return None


def _compute_target_progress(
    entry: ThesisEntry, current_price: float | None
) -> float | None:
    """Progress (0..100+%) from anchor_price toward base_target when meaningfully separated."""
    if (
        current_price is None
        or entry.anchor_price is None
        or entry.base_target is None
        or entry.anchor_price <= 0
    ):
        return None
    denom = entry.base_target - entry.anchor_price
    # Skip when anchor_price and base_target are practically identical (< 2% gap)
    if abs(denom) < max(0.5, entry.anchor_price * 0.02):
        return None
    pct = ((current_price - entry.anchor_price) / denom) * 100.0
    return round(max(-200.0, min(300.0, pct)), 1)


async def _fetch_live_prices(
    data_manager: Any, symbols: list[str]
) -> dict[str, float]:
    """Fetch current prices for unique symbols concurrently (best-effort)."""
    if data_manager is None or not symbols:
        return {}
    sem = asyncio.Semaphore(8)

    async def _one(sym: str) -> tuple[str, float | None]:
        async with sem:
            try:
                quote = await data_manager.get_quote(sym)
                price = float(getattr(quote, "price", 0) or 0)
                return sym, (price if price > 0 else None)
            except Exception:
                return sym, None

    results = await asyncio.gather(*(_one(s) for s in symbols))
    return {s: p for s, p in results if p is not None}


@router.get("/thesis-ledger")
async def list_thesis_ledger(
    request: Request,
    symbol: str | None = Query(default=None, description="Optional US ticker filter"),
    limit: int = Query(default=30, ge=1, le=100),
    live_prices: bool = Query(
        default=True, description="Backfill live prices & realized return vs anchor"
    ),
    mongodb: MongoDB = Depends(get_mongodb),
) -> dict[str, Any]:
    """Return Deep Research thesis records enriched with live realized performance."""
    entries = await ThesisLedgerService(mongodb).get_recent(symbol=symbol, limit=limit)
    unique_syms = sorted({e.symbol for e in entries if e.symbol})
    data_manager = getattr(request.app.state, "data_manager", None)
    prices = (
        await _fetch_live_prices(data_manager, unique_syms)
        if live_prices and unique_syms
        else {}
    )

    enriched: list[dict[str, Any]] = []
    returns: list[float] = []
    hits = 0
    evaluated = 0
    by_action: dict[str, dict[str, int]] = {}

    for entry in entries:
        row = entry.model_dump(mode="json")
        cur_price = prices.get(entry.symbol)
        ret_pct: float | None = None
        if (
            cur_price is not None
            and entry.anchor_price is not None
            and entry.anchor_price > 0
        ):
            ret_pct = round(
                ((cur_price - entry.anchor_price) / entry.anchor_price) * 100.0, 2
            )
            returns.append(ret_pct)
        hit = _evaluate_direction_hit(entry.action, ret_pct)
        if hit is not None:
            evaluated += 1
            if hit:
                hits += 1
            act_bucket = by_action.setdefault(entry.action, {"total": 0, "hits": 0})
            act_bucket["total"] += 1
            if hit:
                act_bucket["hits"] += 1
        row["current_price"] = round(cur_price, 2) if cur_price is not None else None
        row["realized_return_pct"] = ret_pct
        row["direction_hit"] = hit
        row["target_progress_pct"] = _compute_target_progress(entry, cur_price)
        enriched.append(row)

    win_rate_pct = round((hits / evaluated) * 100.0, 1) if evaluated > 0 else None
    avg_return_pct = round(sum(returns) / len(returns), 2) if returns else None

    return {
        "entries": enriched,
        "count": len(enriched),
        "summary": {
            "total": len(enriched),
            "evaluated": evaluated,
            "hits": hits,
            "win_rate_pct": win_rate_pct,
            "avg_return_pct": avg_return_pct,
            "by_action": by_action,
        },
    }
