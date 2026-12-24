"""Regression tests for Bug Bash Batch 1:
- #01 P0: Notes-only / non-financial edits never drift holding avg_price;
  buy/sell edit & delete replay chronologically preserving opening lots.
- #05 P1: Negative-baseline QoQ / YoY growth never prints misleading '+160.8%'
  when cash outflow widens.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from src.models.holding import Holding, HoldingCreate, HoldingUpdate
from src.models.user_transaction import UserTransaction, UserTransactionUpdate
from src.services.holdings_ledger import (
    OversellError,
    apply_transaction,
    financial_fields_changed,
    replay_symbol_holding,
)
from src.shared.formatters import calculate_qoq_growth


class _InMemoryHoldingRepo:
    def __init__(self) -> None:
        self.rows: dict[str, Holding] = {}
        self._seq = 0

    async def get_by_symbol(self, *, symbol: str) -> Holding | None:
        return self.rows.get(symbol.upper())

    async def create(self, *, holding_create: HoldingCreate) -> Holding:
        self._seq += 1
        now = datetime.now(UTC)
        h = Holding(
            holding_id=f"h_{self._seq}",
            symbol=holding_create.symbol.upper(),
            quantity=holding_create.quantity,
            avg_price=holding_create.avg_price or 0.0,
            cost_basis=holding_create.quantity * (holding_create.avg_price or 0.0),
            created_at=now,
            updated_at=now,
        )
        self.rows[h.symbol] = h
        return h

    async def update(
        self, holding_id: str, update: HoldingUpdate
    ) -> Holding | None:
        for sym, h in list(self.rows.items()):
            if h.holding_id == holding_id:
                new_qty = update.quantity if update.quantity is not None else h.quantity
                new_avg = (
                    update.avg_price if update.avg_price is not None else h.avg_price
                )
                updated = h.model_copy(
                    update={
                        "quantity": new_qty,
                        "avg_price": new_avg,
                        "cost_basis": new_qty * new_avg,
                    }
                )
                self.rows[sym] = updated
                return updated
        return None

    async def delete(self, holding_id: str) -> bool:
        for sym, h in list(self.rows.items()):
            if h.holding_id == holding_id:
                del self.rows[sym]
                return True
        return False


def _mk_tx(
    tx_id: str,
    symbol: str,
    side: str,
    qty: float,
    price: float,
    offset_min: int = 0,
    notes: str | None = None,
) -> UserTransaction:
    t = datetime(2026, 12, 24, 9, 0, tzinfo=UTC) + timedelta(minutes=offset_min)
    return UserTransaction(
        transaction_id=tx_id,
        symbol=symbol,
        side=side,  # type: ignore[arg-type]
        quantity=qty,
        price=price,
        total_amount=round(qty * price, 4),
        executed_at=t,
        notes=notes,
        created_at=t,
        updated_at=t,
    )


@pytest.mark.asyncio
async def test_notes_only_edit_and_delete_preserve_opening_lot_cost() -> None:
    """Exact Bug #01 repro: 10 AAPL @ $100 opening lot + BUY 10 @ $200 = 20 @ $150.
    Editing notes must keep avg=$150; deleting BUY 10 @ $200 must restore 10 @ $100.
    """
    repo: Any = _InMemoryHoldingRepo()
    await repo.create(
        holding_create=HoldingCreate(symbol="AAPL", quantity=10, avg_price=100.0)
    )
    tx_buy = _mk_tx("tx_1", "AAPL", "buy", 10, 200.0, offset_min=5)
    await apply_transaction(tx_buy, repo, sign=1)

    h = await repo.get_by_symbol(symbol="AAPL")
    assert h is not None
    assert h.quantity == 20.0
    assert h.avg_price == 150.0

    # Non-financial edit check
    upd = UserTransactionUpdate(notes="仅改备注")
    assert financial_fields_changed(tx_buy, upd) is False

    # Even if replay runs on an edit with identical financials, avg remains $150
    tx_buy_edited = tx_buy.model_copy(update={"notes": "仅改备注"})
    qty, avg = await replay_symbol_holding(
        "AAPL", prior_txs=[tx_buy], new_txs=[tx_buy_edited], holding_repo=repo
    )
    assert qty == 20.0
    assert avg == 150.0

    # Deleting the BUY 10 @ $200 restores exact opening lot 10 @ $100 (NOT $175!)
    qty2, avg2 = await replay_symbol_holding(
        "AAPL", prior_txs=[tx_buy_edited], new_txs=[], holding_repo=repo
    )
    assert qty2 == 10.0
    assert avg2 == 100.0


@pytest.mark.asyncio
async def test_sell_and_delete_sell_preserves_original_cost_basis() -> None:
    """Exact Bug #01 second repro: SELL 1 share at high price then undo SELL
    must restore original avg_price (not blend in the sell price).
    """
    repo: Any = _InMemoryHoldingRepo()
    await repo.create(
        holding_create=HoldingCreate(symbol="NVDA", quantity=3, avg_price=226.67)
    )
    tx_sell = _mk_tx("tx_s1", "NVDA", "sell", 1, 285.83, offset_min=10)
    await apply_transaction(tx_sell, repo, sign=1)

    h = await repo.get_by_symbol(symbol="NVDA")
    assert h is not None
    assert h.quantity == 2.0
    assert h.avg_price == 226.67

    # Undo (delete) the sell -> must restore 3 shares @ 226.67 (NOT 246.39!)
    qty, avg = await replay_symbol_holding(
        "NVDA", prior_txs=[tx_sell], new_txs=[], holding_repo=repo
    )
    assert qty == 3.0
    assert avg == 226.67


@pytest.mark.asyncio
async def test_replay_rejects_oversell_edit() -> None:
    repo: Any = _InMemoryHoldingRepo()
    tx_buy = _mk_tx("tx_b1", "MSFT", "buy", 5, 400.0, offset_min=1)
    await apply_transaction(tx_buy, repo, sign=1)
    tx_sell = _mk_tx("tx_s1", "MSFT", "sell", 2, 420.0, offset_min=2)
    await apply_transaction(tx_sell, repo, sign=1)

    bad_sell = tx_sell.model_copy(update={"quantity": 10})
    with pytest.raises(OversellError):
        await replay_symbol_holding(
            "MSFT",
            prior_txs=[tx_buy, tx_sell],
            new_txs=[tx_buy, bad_sell],
            holding_repo=repo,
            dry_run=True,
        )


def test_negative_baseline_qoq_growth_never_misleads() -> None:
    """Bug #05: FCF -$36.4M -> -$95.0M must state outflow widened, not '+160.8%'."""
    widened = calculate_qoq_growth(-95_000_000, -36_400_000)
    assert "Outflow widened" in widened
    assert "$58.6M" in widened
    assert not widened.startswith("+")

    narrowed = calculate_qoq_growth(-20_000_000, -40_000_000)
    assert "Outflow narrowed" in narrowed
    assert "$20.0M" in narrowed

    turned_pos = calculate_qoq_growth(15_000_000, -10_000_000)
    assert "Turned positive" in turned_pos

    turned_neg = calculate_qoq_growth(-15_000_000, 10_000_000)
    assert "Turned negative" in turned_neg

    # Positive baseline remains standard percentage
    assert calculate_qoq_growth(105, 100) == "+5.0%"
    assert calculate_qoq_growth(98, 100) == "-2.0%"
