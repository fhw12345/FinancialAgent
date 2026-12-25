"""
User-entered transactions endpoints.
GET / POST / PATCH / DELETE under /api/portfolio/transactions.

Each create/update/delete also reverse-and-forward applies to the holdings
collection so the two stay in lockstep.
"""

from __future__ import annotations

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status

from ...database.mongodb import MongoDB
from ...database.repositories.holding_repository import HoldingRepository
from ...database.repositories.user_transaction_repository import (
    UserTransactionRepository,
)
from ...models.user_transaction import (
    UserTransaction,
    UserTransactionCreate,
    UserTransactionUpdate,
)
from ...services.decision_policy.control import ledger_write
from ...services.holdings_ledger import (
    NoHoldingToSellError,
    OversellError,
    financial_fields_changed,
    replay_symbol_holding,
)
from ..dependencies.portfolio_deps import get_holding_repository
from ..dependencies.rate_limit import limiter
from ..dependencies.storage import get_mongodb

logger = structlog.get_logger()

router = APIRouter()


def get_user_tx_repo(
    mongodb: MongoDB = Depends(get_mongodb),
) -> UserTransactionRepository:
    return UserTransactionRepository(mongodb.get_collection("user_transactions"))


@router.get("/user-transactions", response_model=list[UserTransaction])
@limiter.limit("60/minute")
async def list_user_transactions(
    request: Request,
    symbol: str | None = None,
    limit: int = 50,
    repo: UserTransactionRepository = Depends(get_user_tx_repo),
) -> list[UserTransaction]:
    """Return user-entered transactions newest first."""
    return await repo.list_recent(symbol=symbol, limit=limit)


@router.get("/user-transactions/sellable-at")
@limiter.limit("60/minute")
async def get_sellable_at(
    request: Request,
    symbol: str,
    at: str | None = None,
    exclude_transaction_id: str | None = None,
    repo: UserTransactionRepository = Depends(get_user_tx_repo),
    holding_repo: HoldingRepository = Depends(get_holding_repository),
) -> dict[str, object]:
    """Return exact sellable shares of ``symbol`` at a specific UTC timestamp.

    Replays the authoritative timeline up to ``at`` (inclusive) so the UI can
    display accurate historical sellable quantities when users backdate a SELL.
    """
    from datetime import UTC, datetime
    from decimal import Decimal

    from ...services.holdings_ledger import (
        _get_saved_opening_lot,
        _list_adjustments,
        _replay_lots,
        _replay_timeline,
        _to_utc_iso,
    )

    sym = symbol.upper().strip()
    target_iso: str | None = None
    if at:
        try:
            parsed = datetime.fromisoformat(at.replace("Z", "+00:00"))
            dt_utc = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
            target_iso = dt_utc.astimezone(UTC).isoformat()
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail=f"Invalid timestamp: {at}"
            ) from exc

    all_txs = await repo.list_recent(symbol=sym, limit=5000)
    txs = []
    for t in all_txs:
        if exclude_transaction_id is not None and (
            t.transaction_id == exclude_transaction_id
        ):
            continue
        if target_iso is not None and (
            _to_utc_iso(t.executed_at or t.created_at) > target_iso
        ):
            continue
        txs.append(t)
    adjs = await _list_adjustments(holding_repo, sym)
    if target_iso is not None:
        adjs = [
            a
            for a in adjs
            if _to_utc_iso(a.get("recorded_at") or a.get("created_at")) <= target_iso
        ]
    saved_lot = await _get_saved_opening_lot(holding_repo, sym)
    existing = await holding_repo.get_by_symbol(symbol=sym)

    if not txs and not adjs and saved_lot is None:
        avail = float(existing.quantity) if existing is not None else 0.0
        return {"symbol": sym, "at": target_iso, "sellable_shares": avail}

    try:
        if adjs:
            has_migrated = any(bool(a.get("migrated_from_opening_lot")) for a in adjs)
            base_qty, base_cost = (
                saved_lot
                if (saved_lot is not None and not has_migrated)
                else (Decimal("0"), Decimal("0"))
            )
            qty_d, _ = _replay_timeline(
                txs, adjs, base_qty=base_qty, base_cost=base_cost
            )
        else:
            base_qty, base_cost = (
                saved_lot if saved_lot is not None else (Decimal("0"), Decimal("0"))
            )
            qty_d, _ = _replay_lots(txs, base_qty=base_qty, base_cost=base_cost)
        return {
            "symbol": sym,
            "at": target_iso,
            "sellable_shares": max(0.0, float(qty_d)),
        }
    except (OversellError, NoHoldingToSellError):
        return {"symbol": sym, "at": target_iso, "sellable_shares": 0.0}


async def _best_effort_refresh_symbol_quote(
    request: Request,
    symbol: str,
    holding_repo: HoldingRepository,
) -> None:
    """Persist a fresh quote on newly-created or replayed holdings so summary
    and rows agree immediately without requiring a manual Refresh Prices click.
    """
    from .holdings import _enrich_with_quote

    try:
        h = await holding_repo.get_by_symbol(symbol=symbol)
        if h is not None and h.current_price is None:
            await _enrich_with_quote(
                request,
                h,
                persist=True,
                holding_repo=holding_repo,
            )
    except Exception:
        return


@router.post(
    "/user-transactions",
    response_model=UserTransaction,
    status_code=status.HTTP_201_CREATED,
)
@limiter.limit("60/minute")
@ledger_write
async def create_user_transaction(
    request: Request,
    payload: UserTransactionCreate,
    repo: UserTransactionRepository = Depends(get_user_tx_repo),
    holding_repo: HoldingRepository = Depends(get_holding_repository),
) -> UserTransaction:
    """Record a new user-entered buy/sell. Auto-syncs holdings collection."""
    if payload.portfolio_order_id is not None:
        raise HTTPException(
            status_code=409,
            detail="AI/legacy orders cannot authorize trades in Stage A; record this actual trade independently.",
        )
    prior_txs = await repo.list_recent(symbol=payload.symbol.upper(), limit=5000)
    # Never forge, shift, or rewrite execution timestamps. Default-now
    # submissions receive exact server UTC time in repo.create(), while explicit
    # user-entered historical timestamps are preserved verbatim.
    tx = await repo.create(payload)
    try:
        await replay_symbol_holding(
            tx.symbol,
            prior_txs=prior_txs,
            new_txs=[*prior_txs, tx],
            holding_repo=holding_repo,
        )
    except (OversellError, NoHoldingToSellError) as e:
        # Roll back the transaction so we don't have an orphan
        await repo.delete(tx.transaction_id)
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        await repo.delete(tx.transaction_id)
        logger.error("tx_holding_apply_failed", error=str(e))
        raise HTTPException(
            status_code=500,
            detail=f"Failed to apply transaction to holdings: {e}",
        ) from e
    await _best_effort_refresh_symbol_quote(request, tx.symbol, holding_repo)
    return tx


@router.patch("/user-transactions/{transaction_id}", response_model=UserTransaction)
@limiter.limit("60/minute")
@ledger_write
async def update_user_transaction(
    request: Request,
    transaction_id: str,
    payload: UserTransactionUpdate,
    repo: UserTransactionRepository = Depends(get_user_tx_repo),
    holding_repo: HoldingRepository = Depends(get_holding_repository),
) -> UserTransaction:
    """Edit an existing transaction. Reverse-applies the old version, then forward-applies the new."""
    if (
        payload.quantity is None
        and payload.price is None
        and payload.total_amount is None
        and payload.executed_at is None
        and payload.notes is None
    ):
        raise HTTPException(
            status_code=422, detail="At least one field must be provided"
        )

    old = await repo.get(transaction_id)
    if old is None:
        raise HTTPException(
            status_code=404, detail=f"Transaction {transaction_id} not found"
        )

    # Non-financial edits (e.g. notes-only or timestamp-only tweak) must NOT
    # reverse/re-apply holdings — that caused cost-basis drift.
    needs_replay = financial_fields_changed(old, payload) or (
        payload.executed_at is not None and payload.executed_at != old.executed_at
    )
    if not needs_replay:
        new = await repo.update(transaction_id, payload)
        if new is None:
            raise HTTPException(status_code=404, detail="Transaction vanished mid-edit")
        return new

    # Snapshot all transactions for this symbol BEFORE updating so we can
    # infer any pre-transaction opening lot and replay chronologically.
    prior_txs = await repo.list_recent(symbol=old.symbol, limit=5000)
    eff_qty = payload.quantity if payload.quantity is not None else old.quantity
    eff_price = payload.price if payload.price is not None else old.price
    eff_total = (
        payload.total_amount
        if payload.total_amount is not None
        else round(eff_qty * eff_price, 4)
    )
    eff_exec = (
        payload.executed_at if payload.executed_at is not None else old.executed_at
    )
    candidate_tx = old.model_copy(
        update={
            "quantity": eff_qty,
            "price": eff_price,
            "total_amount": eff_total,
            "executed_at": eff_exec,
            "notes": payload.notes if payload.notes is not None else old.notes,
        }
    )
    new_txs = [
        candidate_tx if t.transaction_id == transaction_id else t for t in prior_txs
    ]

    # Validate replay first before mutating either collection.
    try:
        await replay_symbol_holding(
            old.symbol,
            prior_txs=prior_txs,
            new_txs=new_txs,
            holding_repo=holding_repo,
            dry_run=True,
        )
    except (OversellError, NoHoldingToSellError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    new = await repo.update(transaction_id, payload)
    if new is None:
        raise HTTPException(status_code=404, detail="Transaction vanished mid-edit")

    await replay_symbol_holding(
        old.symbol,
        prior_txs=prior_txs,
        new_txs=new_txs,
        holding_repo=holding_repo,
    )
    await _best_effort_refresh_symbol_quote(request, old.symbol, holding_repo)
    return new


@router.delete(
    "/user-transactions/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT
)
@limiter.limit("60/minute")
@ledger_write
async def delete_user_transaction(
    request: Request,
    transaction_id: str,
    repo: UserTransactionRepository = Depends(get_user_tx_repo),
    holding_repo: HoldingRepository = Depends(get_holding_repository),
) -> None:
    """Delete a transaction and reverse its effect on holdings."""
    tx = await repo.get(transaction_id)
    if tx is None:
        raise HTTPException(
            status_code=404, detail=f"Transaction {transaction_id} not found"
        )
    prior_txs = await repo.list_recent(symbol=tx.symbol, limit=5000)
    remaining_txs = [t for t in prior_txs if t.transaction_id != transaction_id]
    try:
        await replay_symbol_holding(
            tx.symbol,
            prior_txs=prior_txs,
            new_txs=remaining_txs,
            holding_repo=holding_repo,
            dry_run=True,
        )
    except (OversellError, NoHoldingToSellError) as e:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot delete: would leave holdings inconsistent ({e})",
        ) from e

    await repo.delete(transaction_id)
    await replay_symbol_holding(
        tx.symbol,
        prior_txs=prior_txs,
        new_txs=remaining_txs,
        holding_repo=holding_repo,
    )
    await _best_effort_refresh_symbol_quote(request, tx.symbol, holding_repo)
