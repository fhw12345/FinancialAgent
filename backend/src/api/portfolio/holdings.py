"""
Portfolio holdings and summary endpoints.

Holdings and summary are derived from the local ``holdings`` collection.

Includes direct holdings management and price refresh endpoints.
"""

import asyncio
import inspect
import typing

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status

from ...database.repositories.holding_repository import HoldingRepository
from ...database.repositories.user_transaction_repository import (
    UserTransactionRepository,
)
from ...models.holding import Holding, HoldingCreate, HoldingUpdate
from ..dependencies.portfolio_deps import get_holding_repository
from ..dependencies.rate_limit import limiter
from ..schemas.portfolio_models import (
    HoldingResponse,
    PortfolioSummaryResponse,
)
from .user_transactions import get_user_tx_repo

logger = structlog.get_logger()

router = APIRouter()

# Wrap quote fetch with a hard timeout so a slow vendor never blocks POST.
QUOTE_TIMEOUT_SECONDS = 3.0


@router.get("/holdings", response_model=list[HoldingResponse])
@limiter.limit("30/minute")
async def get_holdings(
    request: Request,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
) -> list[HoldingResponse]:
    """List portfolio holdings from local MongoDB.

    Each row is enriched in parallel with a live quote so `day_change_percent`
    and the latest `current_price` reflect *now* rather than the value persisted
    on the last POST/PATCH/refresh. DataManager has redis cache (~30s on quotes)
    so repeated GETs don't hammer the upstream vendor."""
    holdings = await holding_repo.list_by_user()

    # Parallel enrichment, persist=False — GET is read-only, mutating mongo on
    # every dashboard render would cause write amplification + churn the
    # last_price_update timestamps that the "Last updated" UI watches.
    if holdings:
        await asyncio.gather(
            *(_enrich_with_quote(request, h, persist=False) for h in holdings)
        )

    logger.info("Holdings retrieved from MongoDB", count=len(holdings))
    return [HoldingResponse.from_holding(h) for h in holdings]


@router.get("/summary", response_model=PortfolioSummaryResponse)
@limiter.limit("30/minute")
async def get_portfolio_summary(
    request: Request,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
) -> PortfolioSummaryResponse:
    """Aggregate portfolio summary from local holdings using live quotes.

    Enriches holdings in parallel (same cached quote snapshot as GET /holdings)
    so row market values, table total, and hero Net Equity never disagree.
    Holdings still lacking a live price fall back to cost_basis (zero P/L)
    rather than $0 market value (-100% phantom loss).
    """
    holdings = await holding_repo.list_by_user()
    if holdings:
        await asyncio.gather(
            *(_enrich_with_quote(request, h, persist=False) for h in holdings)
        )

    total_cost_basis = sum(h.cost_basis or 0.0 for h in holdings)
    total_market_value = sum(
        h.market_value if h.market_value is not None else (h.cost_basis or 0.0)
        for h in holdings
    )
    total_unrealized_pl = total_market_value - total_cost_basis
    total_unrealized_pl_pct = (
        (total_unrealized_pl / total_cost_basis * 100.0)
        if total_cost_basis > 0
        else 0.0
    )

    return PortfolioSummaryResponse(
        holdings_count=len(holdings),
        total_cost_basis=total_cost_basis,
        total_market_value=total_market_value,
        total_unrealized_pl=total_unrealized_pl,
        total_unrealized_pl_pct=total_unrealized_pl_pct,
    )


# ---------------------------------------------------------------------------
# Mutations: POST / PATCH / DELETE
# ---------------------------------------------------------------------------


async def _enrich_with_quote(
    request: Request,
    holding: Holding,
    *,
    persist: bool = False,
    holding_repo: HoldingRepository | None = None,
) -> Holding:
    """Best-effort: fetch live quote via DataManager, populate live fields.

    Failures are swallowed — caller still gets the inserted holding back.
    Bounded by QUOTE_TIMEOUT_SECONDS so a slow vendor cannot block POST.

    When `persist=True` and a `holding_repo` is provided, also writes the
    fetched price back to mongo via `repo.update_price` so subsequent GETs
    show the same number (otherwise the in-memory enrichment is response-only).
    """
    dm = getattr(request.app.state, "data_manager", None)
    if dm is None:
        return holding
    try:
        quote = await asyncio.wait_for(
            dm.get_quote(holding.symbol), timeout=QUOTE_TIMEOUT_SECONDS
        )
        from ...services.data_manager.extended_quotes import (
            enrich_quote_with_24h_sessions,
        )

        redis = getattr(request.app.state, "redis_cache", None)
        await asyncio.wait_for(
            enrich_quote_with_24h_sessions(quote, redis_cache=redis),
            timeout=QUOTE_TIMEOUT_SECONDS,
        )
        price = float(getattr(quote, "price", 0) or 0)
        if price <= 0:
            return holding
        session = getattr(quote, "session", None)
        change_pct = getattr(quote, "change_percent", None)
        # AV branch returns change_percent as str ("0.4232") — yfinance/finnhub
        # paths return float. Coerce to float, fall through to None on garbage.
        if change_pct is not None and not isinstance(change_pct, (int, float)):
            try:
                change_pct = float(str(change_pct).rstrip("%"))
            except (TypeError, ValueError):
                change_pct = None
        holding.current_price = price
        holding.market_value = holding.quantity * price
        holding.unrealized_pl = holding.market_value - holding.cost_basis
        holding.unrealized_pl_pct = (
            (holding.unrealized_pl / holding.cost_basis * 100.0)
            if holding.cost_basis > 0
            else 0.0
        )
        if session:
            holding.last_session = session
        if change_pct is not None:
            holding.day_change_percent = float(change_pct)
        # W3.18 — copy ext-hours companion fields when present.
        ext_price = getattr(quote, "ext_hours_price", None)
        if ext_price is not None:
            holding.ext_hours_price = float(ext_price)
            holding.ext_hours_session = getattr(quote, "ext_hours_session", None)
            ext_pct = getattr(quote, "ext_hours_change_percent", None)
            holding.ext_hours_change_percent = (
                float(ext_pct) if ext_pct is not None else None
            )
            holding.ext_hours_asof = getattr(quote, "ext_hours_asof", None)
        if persist and holding_repo is not None:
            try:
                await holding_repo.update_price(
                    holding.holding_id, price, session=session
                )
            except Exception as e:
                logger.warning(
                    "holding_price_persist_failed",
                    symbol=holding.symbol,
                    error=str(e),
                )
    except (TimeoutError, Exception) as e:
        logger.warning(
            "holding_quote_enrichment_failed",
            symbol=holding.symbol,
            error=str(e),
        )
    return holding


def _current_utc_timestamp() -> typing.Any:
    """Return the genuine current UTC timestamp for manual adjustments.

    Never forge or push adjustment timestamps into the future based on
    existing transactions; causality is determined by authentic timestamps
    and ``created_at`` tie-breakers in ``_replay_timeline``.
    """
    from datetime import UTC, datetime

    return datetime.now(UTC)


@router.post("/holdings", response_model=HoldingResponse)
@limiter.limit("60/minute")
async def create_or_merge_holding(
    request: Request,
    payload: HoldingCreate,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
    tx_repo: UserTransactionRepository = Depends(get_user_tx_repo),
) -> HoldingResponse:
    """
    Create a new holding, or merge into an existing row for the same symbol.

    Merge formula (weighted-average cost):
        new_qty = existing_qty + incoming_qty
        new_avg = (existing_qty * existing_avg + incoming_qty * incoming_avg) / new_qty

    avg_price is REQUIRED at the API layer (the model marks it optional but the
    repo crashes on None — see CHANGELOG v0.13.x). Pydantic validation enforces
    `quantity > 0` and (when present) `avg_price > 0` from the model.
    """
    if payload.avg_price is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="avg_price is required",
        )

    symbol = payload.symbol.upper()
    # RACE: read-modify-write here is not transactional. Acceptable for the
    # single-user local tool; two near-simultaneous POSTs for the same symbol
    # could both miss each other and the second one would 500 on the unique
    # index. Document and tolerate.
    existing = await holding_repo.get_by_symbol(symbol=symbol)
    if existing is not None:
        new_qty = existing.quantity + payload.quantity
        new_avg = (
            existing.quantity * existing.avg_price
            + payload.quantity * payload.avg_price
        ) / new_qty
        merged = await holding_repo.update(
            existing.holding_id,
            HoldingUpdate(quantity=new_qty, avg_price=new_avg),
        )
        if merged is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Merge update returned no row",
            )
        merged = await _enrich_with_quote(
            request, merged, persist=True, holding_repo=holding_repo
        )
        if inspect.iscoroutinefunction(
            getattr(holding_repo, "append_adjustment", None)
        ):
            # If this existing holding originated BEFORE holding_adjustments and
            # has no saved opening lot yet, snapshot its pre-tx opening lot once
            # so switching into timeline replay never loses pre-existing shares.
            lister = getattr(holding_repo, "list_adjustments", None)
            existing_adjs = (
                await lister(symbol) if inspect.iscoroutinefunction(lister) else []
            )
            get_lot = getattr(holding_repo, "get_opening_lot", None)
            existing_lot = (
                await get_lot(symbol) if inspect.iscoroutinefunction(get_lot) else None
            )
            if (
                not existing_adjs
                and existing_lot is None
                and inspect.iscoroutinefunction(
                    getattr(holding_repo, "set_opening_lot", None)
                )
            ):
                from decimal import Decimal

                from ...services.holdings_ledger import _infer_base_anchor

                list_txs = getattr(tx_repo, "list_recent", None)
                prior_txs = (
                    await list_txs(symbol=symbol, limit=5000)
                    if inspect.iscoroutinefunction(list_txs)
                    else []
                )
                base_qty, base_cost = _infer_base_anchor(
                    Decimal(str(existing.quantity)),
                    Decimal(str(existing.avg_price)),
                    prior_txs,
                )
                base_avg = (
                    round(float(base_cost / base_qty), 4) if base_qty > 0 else 0.0
                )
                await holding_repo.set_opening_lot(symbol, float(base_qty), base_avg)
            ts = _current_utc_timestamp()
            await holding_repo.append_adjustment(
                symbol,
                kind="add_manual",
                quantity=payload.quantity,
                avg_price=payload.avg_price,
                recorded_at=ts,
            )
        elif inspect.iscoroutinefunction(
            getattr(holding_repo, "set_opening_lot", None)
        ):
            get_lot = getattr(holding_repo, "get_opening_lot", None)
            existing_lot = (
                await get_lot(symbol) if inspect.iscoroutinefunction(get_lot) else None
            )
            if existing_lot is not None:
                l_qty, l_avg = existing_lot
                tot_l_qty = l_qty + payload.quantity
                tot_l_avg = (
                    l_qty * l_avg + payload.quantity * payload.avg_price
                ) / tot_l_qty
                await holding_repo.set_opening_lot(symbol, tot_l_qty, tot_l_avg)
            else:
                await holding_repo.set_opening_lot(symbol, new_qty, new_avg)
        logger.info(
            "Holding merged",
            symbol=symbol,
            new_quantity=new_qty,
            new_avg_price=round(new_avg, 4),
        )
        return HoldingResponse.from_holding(merged)

    # New row
    payload_with_upper = HoldingCreate(
        symbol=symbol, quantity=payload.quantity, avg_price=payload.avg_price
    )
    created = await holding_repo.create(holding_create=payload_with_upper)
    if inspect.iscoroutinefunction(getattr(holding_repo, "append_adjustment", None)):
        ts = _current_utc_timestamp()
        await holding_repo.append_adjustment(
            symbol,
            kind="add_manual",
            quantity=payload.quantity,
            avg_price=payload.avg_price,
            recorded_at=ts,
        )
    elif inspect.iscoroutinefunction(getattr(holding_repo, "set_opening_lot", None)):
        await holding_repo.set_opening_lot(symbol, payload.quantity, payload.avg_price)
    created = await _enrich_with_quote(
        request, created, persist=True, holding_repo=holding_repo
    )
    return HoldingResponse.from_holding(created)


@router.patch("/holdings/{holding_id}", response_model=HoldingResponse)
@limiter.limit("60/minute")
async def update_holding(
    request: Request,
    holding_id: str,
    payload: HoldingUpdate,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
    tx_repo: UserTransactionRepository = Depends(get_user_tx_repo),
) -> HoldingResponse:
    """Partial update — quantity and/or avg_price. cost_basis recalcs in repo.

    Recomputes the persisted opening lot anchor so subsequent transaction
    create/edit/delete replays preserve the user's manual basis adjustment.
    """
    if payload.quantity is None and payload.avg_price is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one of quantity, avg_price required",
        )
    updated = await holding_repo.update(holding_id, payload)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Holding {holding_id} not found",
        )
    if inspect.iscoroutinefunction(getattr(holding_repo, "append_adjustment", None)):
        ts = _current_utc_timestamp()
        await holding_repo.append_adjustment(
            updated.symbol,
            kind="set_position",
            quantity=updated.quantity,
            avg_price=updated.avg_price,
            recorded_at=ts,
        )
    elif inspect.iscoroutinefunction(getattr(holding_repo, "set_opening_lot", None)):
        from decimal import Decimal

        from ...services.holdings_ledger import _infer_base_anchor

        list_txs = getattr(tx_repo, "list_recent", None)
        prior_txs = (
            await list_txs(symbol=updated.symbol, limit=5000)
            if inspect.iscoroutinefunction(list_txs)
            else []
        )
        base_qty, base_cost = _infer_base_anchor(
            Decimal(str(updated.quantity)),
            Decimal(str(updated.avg_price)),
            prior_txs,
        )
        base_avg = round(float(base_cost / base_qty), 4) if base_qty > 0 else 0.0
        await holding_repo.set_opening_lot(updated.symbol, float(base_qty), base_avg)
    updated = await _enrich_with_quote(
        request, updated, persist=True, holding_repo=holding_repo
    )
    return HoldingResponse.from_holding(updated)


@router.get("/holdings/{holding_id}/delete-impact")
@limiter.limit("60/minute")
async def get_holding_delete_impact(
    request: Request,
    holding_id: str,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
    tx_repo: UserTransactionRepository = Depends(get_user_tx_repo),
) -> dict[str, typing.Any]:
    """Return exact cascade counts before a user confirms permanent deletion."""
    holding = await holding_repo.get(holding_id)
    if holding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Holding {holding_id} not found",
        )
    txs = await tx_repo.list_recent(symbol=holding.symbol, limit=5000)
    lister = getattr(holding_repo, "list_adjustments", None)
    adjs = (
        await lister(holding.symbol)
        if inspect.iscoroutinefunction(lister)
        else []
    )
    return {
        "holding_id": holding.holding_id,
        "symbol": holding.symbol,
        "quantity": holding.quantity,
        "avg_price": holding.avg_price,
        "transaction_count": len(txs),
        "adjustment_count": len(adjs) if isinstance(adjs, list) else 0,
    }


@router.delete("/holdings/{holding_id}", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit("60/minute")
async def delete_holding(
    request: Request,
    holding_id: str,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
    tx_repo: UserTransactionRepository = Depends(get_user_tx_repo),
) -> None:
    """Hard delete — cascades to user_transactions, opening_lots, and adjustments
    for the same symbol so the ledger and holdings never drift apart."""
    holding = await holding_repo.get(holding_id)
    if holding is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Holding {holding_id} not found",
        )
    removed_tx = await tx_repo.delete_by_symbol(holding.symbol)
    if inspect.iscoroutinefunction(getattr(holding_repo, "delete_opening_lot", None)):
        await holding_repo.delete_opening_lot(holding.symbol)
    if inspect.iscoroutinefunction(getattr(holding_repo, "delete_adjustments", None)):
        await holding_repo.delete_adjustments(holding.symbol)
    ok = await holding_repo.delete(holding_id)
    if not ok:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Holding {holding_id} not found",
        )
    logger.info(
        "holding_deleted_with_cascade",
        holding_id=holding_id,
        symbol=holding.symbol,
        removed_transactions=removed_tx,
    )


@router.get("/ledger/audit")
@limiter.limit("30/minute")
async def get_ledger_audit(
    request: Request,
    symbol: str | None = None,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
    tx_repo: UserTransactionRepository = Depends(get_user_tx_repo),
) -> dict[str, typing.Any]:
    """Read-only reconciliation audit comparing holdings vs event source."""
    from ...services.holdings_reconciler import audit_ledger

    return await audit_ledger(holding_repo, tx_repo, symbol=symbol)


@router.post("/ledger/reconcile")
@limiter.limit("10/minute")
async def post_ledger_reconcile(
    request: Request,
    symbol: str | None = None,
    dry_run: bool = True,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
    tx_repo: UserTransactionRepository = Depends(get_user_tx_repo),
) -> dict[str, typing.Any]:
    """Dry-run or apply idempotent ledger reconciliation with rollback backup."""
    from ...services.holdings_reconciler import reconcile_ledger

    return await reconcile_ledger(
        holding_repo,
        tx_repo,
        symbol=symbol,
        dry_run=dry_run,
        reason="api_reconcile",
    )


@router.post("/ledger/reconcile/{batch_id}/rollback")
@limiter.limit("10/minute")
async def post_ledger_rollback(
    request: Request,
    batch_id: str,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
) -> dict[str, typing.Any]:
    """Roll back a prior ledger reconciliation batch using its saved backup."""
    from ...services.holdings_reconciler import rollback_reconciliation

    try:
        return await rollback_reconciliation(holding_repo, batch_id)
    except KeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc


@router.post("/holdings/refresh-prices")
@limiter.limit("10/minute")
async def refresh_holding_prices(
    request: Request,
    holding_repo: HoldingRepository = Depends(get_holding_repository),
) -> dict[str, typing.Any]:
    """Manually refresh current_price + market_value + P&L for every holding.

    Same logic as the nightly cron (`scripts/refresh_holding_prices.py`),
    but on-demand from the dashboard's [Refresh Prices] button. Each symbol
    is fetched concurrently via DataManager (Finnhub → AV → yfinance).
    """
    dm = getattr(request.app.state, "data_manager", None)
    if dm is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="DataManager unavailable",
        )

    holdings = await holding_repo.list_by_user()
    if not holdings:
        return {"refreshed": 0, "failed": 0, "total": 0}

    sem = asyncio.Semaphore(8)

    async def _refresh_one(h: Holding) -> bool:
        async with sem:
            try:
                await dm.invalidate_quote(h.symbol)
                quote = await asyncio.wait_for(
                    dm.get_quote(h.symbol), timeout=QUOTE_TIMEOUT_SECONDS
                )
                from ...services.data_manager.extended_quotes import (
                    enrich_quote_with_24h_sessions,
                )

                redis = getattr(request.app.state, "redis_cache", None)
                await asyncio.wait_for(
                    enrich_quote_with_24h_sessions(quote, redis_cache=redis),
                    timeout=QUOTE_TIMEOUT_SECONDS,
                )
                price = float(getattr(quote, "price", 0) or 0)
                if price <= 0:
                    return False
                session = getattr(quote, "session", None)
                await holding_repo.update_price(h.holding_id, price, session=session)
                return True
            except Exception as e:
                logger.warning(
                    "holding_price_refresh_failed", symbol=h.symbol, error=str(e)
                )
                return False

    results = await asyncio.gather(*(_refresh_one(h) for h in holdings))
    refreshed = sum(1 for r in results if r)
    failed = len(results) - refreshed
    logger.info(
        "holdings_manual_refresh_done",
        refreshed=refreshed,
        failed=failed,
        total=len(holdings),
    )
    return {"refreshed": refreshed, "failed": failed, "total": len(holdings)}
