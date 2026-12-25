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
    # When executed_at is omitted or matches the current minute (default modal
    # submission), ensure the new transaction timestamps strictly AFTER the
    # latest manual adjustment (POST /holdings or PATCH /holdings/{id}) so
    # chronological timeline replay never misorders a post-adjustment trade.
    lister = getattr(holding_repo, "list_adjustments", None)
    if callable(lister):
        try:
            from datetime import UTC, datetime, timedelta

            adjs = await lister(payload.symbol.upper())
            if isinstance(adjs, list) and adjs:
                now_utc = datetime.now(UTC)
                latest_adj_utc: datetime | None = None
                for adj in adjs:
                    rec = adj.get("recorded_at")
                    if isinstance(rec, datetime):
                        r_utc = (
                            rec if rec.tzinfo is not None else rec.replace(tzinfo=UTC)
                        )
                        if latest_adj_utc is None or r_utc > latest_adj_utc:
                            latest_adj_utc = r_utc
                if latest_adj_utc is not None:
                    eff_exec = payload.executed_at
                    if eff_exec is None:
                        if latest_adj_utc >= now_utc:
                            payload = payload.model_copy(
                                update={
                                    "executed_at": latest_adj_utc
                                    + timedelta(microseconds=1000)
                                }
                            )
                    else:
                        exec_utc = (
                            eff_exec
                            if eff_exec.tzinfo is not None
                            else eff_exec.replace(tzinfo=UTC)
                        )
                        # UI datetime-local strips seconds (truncates to minute),
                        # so a tx entered right after a manual adjustment lands up
                        # to 60s before latest_adj_utc even though it happened after.
                        if (
                            latest_adj_utc - timedelta(seconds=90)
                            <= exec_utc
                            <= latest_adj_utc
                        ):
                            payload = payload.model_copy(
                                update={
                                    "executed_at": latest_adj_utc
                                    + timedelta(microseconds=1000)
                                }
                            )
        except Exception as exc:
            logger.debug("adjustment_timestamp_alignment_skipped", error=str(exc))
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
