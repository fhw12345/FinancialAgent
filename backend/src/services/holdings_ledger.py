"""
Holdings ledger — applies a UserTransaction to the holdings collection.

BUY → qty += new_qty, avg_price = weighted average of existing + new lot
SELL → qty -= new_qty; deletes the row when qty hits 0; oversell raises OversellError

For transaction edits & deletes:
- Editing non-financial fields (`notes`, `executed_at` when order unchanged)
  NEVER mutates holdings.
- Editing financial fields (`quantity`, `price`, `total_amount`) or deleting a
  transaction replays all transactions for that symbol chronologically from a
  clean anchor (the initial holding cost basis prior to recorded transactions),
  eliminating the reverse-buy / reverse-sell cost-basis drift bug.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import structlog

from ..database.repositories.holding_repository import HoldingRepository
from ..models.holding import HoldingCreate, HoldingUpdate
from ..models.user_transaction import UserTransaction

logger = structlog.get_logger()


class OversellError(ValueError):
    """Raised when a SELL would push holding qty below zero."""


class NoHoldingToSellError(ValueError):
    """Raised when trying to SELL a symbol the user does not hold."""


def _to_utc_iso(value: Any) -> str:
    if isinstance(value, datetime):
        dt = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return dt.astimezone(UTC).isoformat()
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            dt = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
            return dt.astimezone(UTC).isoformat()
        except ValueError:
            return value
    return ""


def _tx_sort_key(tx: UserTransaction) -> tuple[str, str, str]:
    exec_iso = _to_utc_iso(tx.executed_at)
    created_iso = _to_utc_iso(tx.created_at)
    return (exec_iso, created_iso, tx.transaction_id)


def _replay_timeline(
    txs: list[UserTransaction],
    adjustments: list[dict[str, Any]],
    *,
    base_qty: Decimal = Decimal("0"),
    base_cost: Decimal = Decimal("0"),
) -> tuple[Decimal, Decimal]:
    """Chronologically replay merged manual adjustments + user transactions.

    Supported adjustment kinds:
    - ``add_manual`` (``POST /holdings``): adds ``(qty, avg)`` via weighted average
    - ``set_position`` (``PATCH /holdings/{id}``): sets exact ``(qty, avg)`` at that instant

    Deterministic ordering contract (P0-2):
    Events are sorted by ``(effective_ts, recorded_or_created_ts, kind_order, id)``
    so simultaneous timestamps (e.g. multiple trades entered in the same minute)
    ALWAYS replay in exact real entry order (``created_at`` / ``recorded_at``)
    and NEVER depend on random UUIDs.
    """
    events: list[tuple[tuple[str, str, int, str], str, Any]] = []
    for adj in adjustments:
        ts_iso = _to_utc_iso(adj.get("recorded_at"))
        created_iso = _to_utc_iso(adj.get("created_at") or adj.get("recorded_at"))
        adj_id = str(adj.get("adjustment_id") or "")
        events.append(((ts_iso, created_iso, 0, adj_id), "adj", adj))
    for tx in txs:
        exec_iso = _to_utc_iso(tx.executed_at)
        created_iso = _to_utc_iso(tx.created_at)
        events.append(
            ((exec_iso or created_iso, created_iso, 1, tx.transaction_id), "tx", tx)
        )

    events.sort(key=lambda item: item[0])

    qty = base_qty
    avg = (base_cost / base_qty) if base_qty > 0 else Decimal("0")

    for _, etype, payload in events:
        if etype == "adj":
            kind = str(payload.get("kind") or "")
            adj_qty = Decimal(str(payload.get("quantity") or 0))
            adj_avg = Decimal(str(payload.get("avg_price") or 0))
            if kind == "set_position":
                qty = max(Decimal("0"), adj_qty)
                avg = adj_avg if qty > 0 else Decimal("0")
            elif kind == "add_manual":
                if adj_qty > 0:
                    total_cost = qty * avg + adj_qty * adj_avg
                    qty = qty + adj_qty
                    avg = total_cost / qty if qty > 0 else Decimal("0")
            continue

        tx_item: UserTransaction = payload
        tx_qty = Decimal(str(tx_item.quantity))
        tx_price = Decimal(str(tx_item.price))
        if tx_item.side == "buy":
            total_cost = qty * avg + tx_qty * tx_price
            qty = qty + tx_qty
            avg = total_cost / qty if qty > 0 else Decimal("0")
        else:
            if qty <= 0:
                raise NoHoldingToSellError(
                    f"Cannot sell {tx_item.symbol}: no existing holding"
                )
            new_qty = qty - tx_qty
            if new_qty < 0:
                raise OversellError(
                    f"Cannot sell {tx_item.quantity} {tx_item.symbol}: "
                    f"only {float(qty)} held"
                )
            qty = new_qty
            if qty == 0:
                avg = Decimal("0")

    return qty, avg


async def _list_adjustments(
    holding_repo: HoldingRepository, symbol: str
) -> list[dict[str, Any]]:
    lister = getattr(holding_repo, "list_adjustments", None)
    if not callable(lister):
        return []
    try:
        items = await lister(symbol)
    except Exception:
        return []
    return list(items) if isinstance(items, list) else []


def _replay_lots(
    txs: list[UserTransaction],
    *,
    base_qty: Decimal = Decimal("0"),
    base_cost: Decimal = Decimal("0"),
) -> tuple[Decimal, Decimal]:
    """Chronologically replay buy/sell transactions and return ``(qty, avg_price)``.

    Raises ``OversellError`` / ``NoHoldingToSellError`` if any step sells more
    shares than currently held.
    """
    qty = base_qty
    avg = (base_cost / base_qty) if base_qty > 0 else Decimal("0")

    for tx in sorted(txs, key=_tx_sort_key):
        tx_qty = Decimal(str(tx.quantity))
        tx_price = Decimal(str(tx.price))
        if tx.side == "buy":
            total_cost = qty * avg + tx_qty * tx_price
            qty = qty + tx_qty
            avg = total_cost / qty if qty > 0 else Decimal("0")
        else:
            if qty <= 0:
                raise NoHoldingToSellError(
                    f"Cannot sell {tx.symbol}: no existing holding"
                )
            new_qty = qty - tx_qty
            if new_qty < 0:
                raise OversellError(
                    f"Cannot sell {tx.quantity} {tx.symbol}: only {float(qty)} held"
                )
            qty = new_qty
            if qty == 0:
                avg = Decimal("0")
    return qty, avg


def _infer_base_anchor(
    existing_qty: Decimal,
    existing_avg: Decimal,
    prior_txs: list[UserTransaction],
) -> tuple[Decimal, Decimal]:
    """Infer pre-transaction opening lot ``(base_qty, base_cost)``.

    Handles both pure-transaction holdings (base_qty == 0) and holdings where
    the user first added a manual opening lot (e.g. 10 AAPL @ $100) and later
    recorded BUY/SELL transactions on top of it.
    """
    if not prior_txs:
        return existing_qty, existing_qty * existing_avg

    ordered = sorted(prior_txs, key=_tx_sort_key)
    net_tx_qty = sum(
        (
            Decimal(str(t.quantity)) if t.side == "buy" else -Decimal(str(t.quantity))
            for t in ordered
        ),
        Decimal("0"),
    )
    base_qty = existing_qty - net_tx_qty
    if base_qty <= 0:
        return Decimal("0"), Decimal("0")

    # Solve exact linear mapping: replay(base_qty, base_avg) -> final_avg.
    # For any non-zero surviving position with no full wipeout mid-way,
    # final_cost = scale * base_cost + const_cost, so sampling at base_avg = 0
    # and base_avg = 1 recovers the exact original base_avg algebraically!
    try:
        q0, a0 = _replay_lots(ordered, base_qty=base_qty, base_cost=Decimal("0"))
        q1, a1 = _replay_lots(ordered, base_qty=base_qty, base_cost=base_qty)
    except (OversellError, NoHoldingToSellError):
        return base_qty, base_qty * existing_avg

    if q0 <= 0 or q1 <= 0:
        return base_qty, base_qty * existing_avg

    cost0 = q0 * a0
    cost1 = q1 * a1
    slope = cost1 - cost0
    target_cost = existing_qty * existing_avg
    if slope > Decimal("1e-9"):
        solved_base_avg = (target_cost - cost0) / slope
        if solved_base_avg >= 0:
            return base_qty, base_qty * solved_base_avg

    return base_qty, base_qty * existing_avg


async def _get_saved_opening_lot(
    holding_repo: HoldingRepository, symbol: str
) -> tuple[Decimal, Decimal] | None:
    getter = getattr(holding_repo, "get_opening_lot", None)
    if not callable(getter):
        return None
    try:
        lot = await getter(symbol)
    except Exception:
        return None
    if lot is None:
        return None
    qty, avg = lot
    if qty < 0:
        return None
    q_dec = Decimal(str(qty))
    return q_dec, q_dec * Decimal(str(avg)) if q_dec > 0 else Decimal("0")


async def _save_opening_lot(
    holding_repo: HoldingRepository,
    symbol: str,
    base_qty: Decimal,
    base_cost: Decimal,
) -> None:
    setter = getattr(holding_repo, "set_opening_lot", None)
    if not callable(setter) or base_qty < 0:
        return
    try:
        avg = round(float(base_cost / base_qty), 4) if base_qty > 0 else 0.0
        await setter(symbol, float(base_qty), avg)
    except Exception:
        return


async def replay_symbol_holding(
    symbol: str,
    *,
    prior_txs: list[UserTransaction],
    new_txs: list[UserTransaction],
    holding_repo: HoldingRepository,
    dry_run: bool = False,
) -> tuple[float, float]:
    """Recompute and persist ``symbol``'s holding from ``new_txs``.

    Uses persisted manual opening lots (when present) or infers from
    ``prior_txs`` + current holding row so even a full liquidation of a
    manually-created position can be edited or undone without data loss.
    """
    existing = await holding_repo.get_by_symbol(symbol=symbol)
    adjustments = await _list_adjustments(holding_repo, symbol)
    saved_lot = await _get_saved_opening_lot(holding_repo, symbol)

    if adjustments:
        # Chronological timeline mode: ALWAYS include any legacy persisted
        # opening lot (from pre-timeline versions) as base_qty/base_cost unless
        # it was already explicitly migrated into holding_adjustments.
        has_migrated_legacy = any(
            bool(adj.get("migrated_from_opening_lot")) for adj in adjustments
        )
        if saved_lot is not None and not has_migrated_legacy:
            base_qty, base_cost = saved_lot
        else:
            base_qty, base_cost = Decimal("0"), Decimal("0")

        final_qty, final_avg = _replay_timeline(
            new_txs, adjustments, base_qty=base_qty, base_cost=base_cost
        )
        qty_f = float(final_qty)
        avg_f = round(float(final_avg), 4) if final_qty > 0 else 0.0
        if dry_run:
            return qty_f, avg_f
        if final_qty <= 0:
            if existing is not None:
                await holding_repo.delete(existing.holding_id)
                logger.info("holding_deleted_from_replay", symbol=symbol)
            return 0.0, 0.0
        if existing is None:
            await holding_repo.create(
                holding_create=HoldingCreate(
                    symbol=symbol, quantity=qty_f, avg_price=avg_f
                )
            )
            logger.info(
                "holding_created_from_replay",
                symbol=symbol,
                qty=qty_f,
                avg_price=avg_f,
            )
        else:
            await holding_repo.update(
                existing.holding_id,
                HoldingUpdate(quantity=qty_f, avg_price=avg_f),
            )
            logger.info(
                "holding_replayed_from_txs",
                symbol=symbol,
                new_qty=qty_f,
                new_avg=avg_f,
            )
        return qty_f, avg_f

    if saved_lot is not None:
        base_qty, base_cost = saved_lot
    elif existing is not None:
        base_qty, base_cost = _infer_base_anchor(
            Decimal(str(existing.quantity)),
            Decimal(str(existing.avg_price)),
            prior_txs,
        )
    else:
        # Holding was previously liquidated and no opening lot was saved.
        # Verify whether pure transaction history alone could have produced >=0;
        # if prior_txs starts with a SELL (net negative without opening lot),
        # refuse silent destructive deletion/edit instead of losing the shares.
        base_qty, base_cost = Decimal("0"), Decimal("0")
        if prior_txs:
            try:
                _replay_lots(prior_txs, base_qty=Decimal("0"), base_cost=Decimal("0"))
            except (OversellError, NoHoldingToSellError) as exc:
                raise OversellError(
                    f"Cannot reverse {symbol}: original pre-liquidation opening "
                    f"cost basis is missing ({exc}). Re-add holding manually."
                ) from exc

    final_qty, final_avg = _replay_lots(new_txs, base_qty=base_qty, base_cost=base_cost)
    qty_f = float(final_qty)
    avg_f = round(float(final_avg), 4) if final_qty > 0 else 0.0

    if dry_run:
        return qty_f, avg_f

    if final_qty <= 0:
        if saved_lot is None:
            await _save_opening_lot(holding_repo, symbol, base_qty, base_cost)
        if existing is not None:
            await holding_repo.delete(existing.holding_id)
            logger.info("holding_deleted_from_replay", symbol=symbol)
        return 0.0, 0.0

    if saved_lot is None:
        await _save_opening_lot(holding_repo, symbol, base_qty, base_cost)

    if existing is None:
        await holding_repo.create(
            holding_create=HoldingCreate(symbol=symbol, quantity=qty_f, avg_price=avg_f)
        )
        logger.info(
            "holding_created_from_replay",
            symbol=symbol,
            qty=qty_f,
            avg_price=avg_f,
        )
    else:
        await holding_repo.update(
            existing.holding_id,
            HoldingUpdate(quantity=qty_f, avg_price=avg_f),
        )
        logger.info(
            "holding_replayed_from_txs",
            symbol=symbol,
            new_qty=qty_f,
            new_avg=avg_f,
        )
    return qty_f, avg_f


async def apply_transaction(
    tx: UserTransaction, repo: HoldingRepository, *, sign: int = 1
) -> None:
    """
    Apply `tx` to holdings. sign=1 forward (create), sign=-1 reverse (legacy).

    Raises OversellError / NoHoldingToSellError when the math goes negative.
    """
    if sign not in (1, -1):
        raise ValueError("sign must be 1 or -1")

    direction = tx.side  # "buy" or "sell"
    delta = tx.quantity if direction == "buy" else -tx.quantity
    delta *= sign

    existing = await repo.get_by_symbol(symbol=tx.symbol)

    if existing is None:
        if delta <= 0:
            raise NoHoldingToSellError(
                f"Cannot {direction} {tx.symbol}: no existing holding"
            )
        # If no opening lot exists yet, explicitly record a 0.0 pure-tx baseline
        # so subsequent liquidation + undo never misclassifies this BUY as a
        # manual opening lot and doubles share counts on replay.
        saved = await _get_saved_opening_lot(repo, tx.symbol)
        if saved is None and direction == "buy" and sign == 1:
            await _save_opening_lot(repo, tx.symbol, Decimal("0"), Decimal("0"))
        await repo.create(
            holding_create=HoldingCreate(
                symbol=tx.symbol, quantity=delta, avg_price=tx.price
            )
        )
        logger.info(
            "holding_created_from_tx", symbol=tx.symbol, qty=delta, price=tx.price
        )
        return

    new_qty = float(Decimal(str(existing.quantity)) + Decimal(str(delta)))
    if new_qty < 0:
        raise OversellError(
            f"Cannot sell {tx.quantity} {tx.symbol}: only {existing.quantity} held"
        )
    if new_qty == 0:
        # Only snapshot pre-liquidation lot when caller provided prior_txs to
        # compute the true pre-tx opening anchor; never blindly store the full
        # liquidated balance as an opening lot (which doubles pure-tx BUYs).
        await repo.delete(existing.holding_id)
        logger.info("holding_deleted_from_tx", symbol=tx.symbol)
        return

    if delta > 0:
        new_cost = (existing.quantity * existing.avg_price) + (delta * tx.price)
        new_avg = new_cost / new_qty
        await repo.update(
            existing.holding_id,
            HoldingUpdate(quantity=new_qty, avg_price=round(new_avg, 4)),
        )
        logger.info(
            "holding_updated_from_buy",
            symbol=tx.symbol,
            new_qty=new_qty,
            new_avg=round(new_avg, 4),
        )
    else:
        await repo.update(existing.holding_id, HoldingUpdate(quantity=new_qty))
        logger.info(
            "holding_updated_from_sell",
            symbol=tx.symbol,
            new_qty=new_qty,
            avg_unchanged=existing.avg_price,
        )


def financial_fields_changed(old: UserTransaction, payload: Any) -> bool:
    """Return True only if an edit changes quantity, price, or total_amount."""
    if payload.quantity is not None and Decimal(str(payload.quantity)) != Decimal(
        str(old.quantity)
    ):
        return True
    if payload.price is not None and Decimal(str(payload.price)) != Decimal(
        str(old.price)
    ):
        return True
    if payload.total_amount is not None and Decimal(
        str(payload.total_amount)
    ) != Decimal(str(old.total_amount)):
        return True
    return False
