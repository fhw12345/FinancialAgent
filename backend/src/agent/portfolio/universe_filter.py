"""Dynamic strategy- & risk-adaptive selector for Today's Picks.

Eliminates the static "always top-8 mega-caps" behavior by:
1. Never short-circuiting on small sectors (<=50 stocks) — always evaluates
   recent OHLCV price action (5d / 20d return, 30d drawdown, volume surge).
2. Supporting three explicit user-facing strategies:
   - ``balanced`` (default): 50% top liquid leaders + 50% highest-momentum
     movers/breakouts (daily fresh mix, not fixed top-8 mega-caps).
   - ``momentum``: ranked by composite 20d + 5d momentum & volume acceleration
     to surface institutional inflows and breakout winners.
   - ``pullback``: ranked by 30d pullback depth with recent 5d stabilization
     among liquid mid/large-cap names to find oversold mean-reversion setups.
3. Optional exclusion of current holdings and/or recently picked symbols
   (rotation) so repeated runs explore fresh opportunities instead of
   recycling the exact same tickers every day.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Literal

import structlog

from ...models.portfolio_analysis import SectorUniverseRow

logger = structlog.get_logger(__name__)

MAX_FINALISTS = 50
MAX_OHLCV_SCAN = 40  # bound live OHLCV calls so pre-filter stays fast (<6s)

PicksStrategy = Literal["balanced", "momentum", "pullback"]


@dataclass(frozen=True)
class _StockSignal:
    row: SectorUniverseRow
    ret_5d: float | None
    ret_20d: float | None
    drawdown_30d: float | None  # negative % off 30d high, e.g. -0.14
    vol_ratio: float | None  # recent 3d avg vol / 20d avg vol


async def _fetch_signal(row: SectorUniverseRow, data_manager: Any) -> _StockSignal:
    """Compute short-term momentum, pullback depth, and volume ratio from daily bars."""
    if data_manager is None:
        return _StockSignal(row, None, None, None, None)
    try:
        bars = await data_manager.get_ohlcv(row.symbol, "daily", outputsize="compact")
        if not bars or len(bars) < 6:
            return _StockSignal(row, None, None, None, None)
        # bars are newest-first
        latest_close = float(bars[0].close)
        if latest_close <= 0:
            return _StockSignal(row, None, None, None, None)

        close_5d = float(bars[min(5, len(bars) - 1)].close)
        ret_5d = (latest_close - close_5d) / close_5d if close_5d > 0 else None

        close_20d = float(bars[min(21, len(bars) - 1)].close)
        ret_20d = (latest_close - close_20d) / close_20d if close_20d > 0 else None

        window_30 = bars[: min(30, len(bars))]
        high_30 = max(float(getattr(b, "high", b.close) or b.close) for b in window_30)
        drawdown_30d = (
            (latest_close - high_30) / high_30 if high_30 > 0 else None
        )

        vols = [float(getattr(b, "volume", 0) or 0) for b in bars[:20]]
        recent_vol = sum(vols[:3]) / max(1, len(vols[:3]))
        base_vol = sum(vols) / max(1, len(vols))
        vol_ratio = recent_vol / base_vol if base_vol > 0 else None

        return _StockSignal(row, ret_5d, ret_20d, drawdown_30d, vol_ratio)
    except Exception as exc:
        logger.debug("signal_fetch_failed", symbol=row.symbol, error=str(exc))
        return _StockSignal(row, None, None, None, None)


async def _scan_signals(
    rows: list[SectorUniverseRow],
    data_manager: Any,
) -> list[_StockSignal]:
    sem = asyncio.Semaphore(10)

    async def _one(r: SectorUniverseRow) -> _StockSignal:
        async with sem:
            return await _fetch_signal(r, data_manager)

    return list(await asyncio.gather(*(_one(r) for r in rows)))


def _momentum_score(sig: _StockSignal) -> float:
    if sig.ret_20d is None and sig.ret_5d is None:
        return float("-inf")
    r20 = sig.ret_20d if sig.ret_20d is not None else 0.0
    r5 = sig.ret_5d if sig.ret_5d is not None else 0.0
    vol_boost = min(max((sig.vol_ratio or 1.0) - 1.0, -0.3), 1.0) * 0.04
    return r20 * 0.65 + r5 * 0.35 + vol_boost


def _pullback_score(sig: _StockSignal) -> float:
    """Favor meaningful 30d pullbacks (-6% to -35%) that are stabilizing on 5d."""
    if sig.drawdown_30d is None:
        return float("-inf")
    depth = -sig.drawdown_30d  # positive number, e.g. 0.15 for -15% off high
    if depth < 0.03:
        # Near highs -> not a pullback candidate
        return -1.0 + depth
    # Peak preference around 10%-28% pullback; penalize falling knives (>45% crash)
    depth_score = depth if depth <= 0.30 else max(0.0, 0.60 - depth)
    stabilize_bonus = max(min(sig.ret_5d or 0.0, 0.08), -0.08) * 0.8
    return depth_score + stabilize_bonus


def _select_scan_pool(
    rows: list[SectorUniverseRow],
    *,
    strategy: PicksStrategy,
    cap: int,
) -> list[SectorUniverseRow]:
    """Choose up to MAX_OHLCV_SCAN liquid names across market-cap tiers so
    mid-cap dynamic opportunities get scanned alongside mega-cap leaders."""
    if len(rows) <= MAX_OHLCV_SCAN:
        return list(rows)
    by_cap = sorted(rows, key=lambda r: r.market_cap_b, reverse=True)
    if strategy == "balanced":
        # Top 20 leaders + 20 mid-cap challengers evenly sampled from ranks 21..N
        leaders = by_cap[:20]
        rest = by_cap[20:]
        stride = max(1, len(rest) // 20)
        challengers = rest[::stride][:20]
        return leaders + challengers
    # For momentum/pullback, sample broadly across top 80% of the sector
    top_n = min(len(by_cap), max(cap * 6, MAX_OHLCV_SCAN))
    if top_n <= MAX_OHLCV_SCAN:
        return by_cap[:top_n]
    stride = max(1, len(by_cap) // MAX_OHLCV_SCAN)
    return by_cap[::stride][:MAX_OHLCV_SCAN]


async def filter_by_risk(
    rows: list[SectorUniverseRow],
    risk_tolerance: str,
    data_manager: Any,
    *,
    strategy: PicksStrategy | None = None,
    limit: int = MAX_FINALISTS,
    exclude_symbols: set[str] | None = None,
) -> list[SectorUniverseRow]:
    """Select dynamic candidates adapted to strategy + risk tolerance.

    When ``exclude_symbols`` is provided (e.g. current holdings or recently
    screened symbols on a "refresh batch" click), excluded tickers are moved
    to fallback priority so fresh names surface first without ever returning
    an empty list if the sector is tiny.
    """
    if not rows:
        return []

    excluded = {s.upper() for s in (exclude_symbols or set())}
    preferred = [r for r in rows if r.symbol.upper() not in excluded]
    fallback = [r for r in rows if r.symbol.upper() in excluded]
    working = preferred if len(preferred) >= min(limit, len(rows)) else rows

    eff_strategy: PicksStrategy
    if strategy in ("balanced", "momentum", "pullback"):
        eff_strategy = strategy
    else:
        risk = (risk_tolerance or "moderate").lower()
        eff_strategy = "momentum" if risk == "aggressive" else "balanced"

    scan_pool = _select_scan_pool(working, strategy=eff_strategy, cap=limit)
    signals = await _scan_signals(scan_pool, data_manager)
    has_live_signals = any(
        s.ret_20d is not None or s.drawdown_30d is not None for s in signals
    )

    out: list[SectorUniverseRow] = []
    seen: set[str] = set()

    def _append_unique(items: list[SectorUniverseRow]) -> None:
        for item in items:
            if item.symbol not in seen and len(out) < limit:
                seen.add(item.symbol)
                out.append(item)

    if not has_live_signals:
        # Offline / unit-test fallback: interleave leaders and mid-cap names
        by_cap = sorted(working, key=lambda r: r.market_cap_b, reverse=True)
        half = max(1, limit // 2)
        leaders = by_cap[:half]
        mid_caps = by_cap[half:]
        _append_unique(leaders)
        _append_unique(mid_caps)
    elif eff_strategy == "momentum":
        ranked = sorted(signals, key=_momentum_score, reverse=True)
        _append_unique([s.row for s in ranked])
    elif eff_strategy == "pullback":
        ranked = sorted(signals, key=_pullback_score, reverse=True)
        _append_unique([s.row for s in ranked])
    else:
        # balanced: half top liquid leaders (by market cap) + half strongest
        # dynamic momentum movers (which naturally surfaces non-mega-cap risers)
        leader_quota = max(1, limit // 2)
        by_cap = sorted(working, key=lambda r: r.market_cap_b, reverse=True)
        by_mom = sorted(signals, key=_momentum_score, reverse=True)
        _append_unique(by_cap[:leader_quota])
        _append_unique([s.row for s in by_mom])
        _append_unique(by_cap[leader_quota:])

    if len(out) < limit and fallback:
        _append_unique(
            sorted(fallback, key=lambda r: r.market_cap_b, reverse=True)
        )

    return out[:limit]
