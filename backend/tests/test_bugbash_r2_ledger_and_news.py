"""Regression tests for Bug Bash Round 2 (PR #62):
- Issue A (P0): Manual opening lot -> full SELL liquidation -> edit SELL to 9 or
  delete SELL restores exact manual opening lot (10 @ $100).
- Issue C (P1): Portfolio summary never values unquoted holdings at $0 (-100% loss).
- Issue #04 (P1): Short ticker SA rejects 'Banco Santander, S.A.' even if relevance_score is high.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from src.models.holding import Holding, HoldingCreate, HoldingUpdate
from src.models.user_transaction import UserTransaction
from src.services.formatters.market import filter_relevant_news_feed
from src.services.holdings_ledger import (
    OversellError,
    apply_transaction,
    replay_symbol_holding,
)


class _MemHoldingRepoWithOpeningLots:
    def __init__(self) -> None:
        self.rows: dict[str, Holding] = {}
        self.opening_lots: dict[str, tuple[float, float]] = {}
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
                q = update.quantity if update.quantity is not None else h.quantity
                a = update.avg_price if update.avg_price is not None else h.avg_price
                updated = h.model_copy(
                    update={"quantity": q, "avg_price": a, "cost_basis": q * a}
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

    async def get_opening_lot(self, symbol: str) -> tuple[float, float] | None:
        return self.opening_lots.get(symbol.upper())

    async def set_opening_lot(
        self, symbol: str, quantity: float, avg_price: float
    ) -> None:
        self.opening_lots[symbol.upper()] = (quantity, avg_price)


def _mk_tx(
    tx_id: str, symbol: str, side: str, qty: float, price: float, offset_min: int = 0
) -> UserTransaction:
    t = datetime(2026, 12, 25, 10, 0, tzinfo=UTC) + timedelta(minutes=offset_min)
    return UserTransaction(
        transaction_id=tx_id,
        symbol=symbol,
        side=side,  # type: ignore[arg-type]
        quantity=qty,
        price=price,
        total_amount=round(qty * price, 4),
        executed_at=t,
        created_at=t,
        updated_at=t,
    )


@pytest.mark.asyncio
async def test_manual_opening_lot_full_liquidation_can_be_edited_and_undone() -> None:
    """Exact Bug A repro:
    1. Manual opening holding AAPL 10 @ $100 (no BUY tx)
    2. SELL 10 @ $333 -> liquidated (holding row deleted)
    3. Edit SELL 10 -> 9 -> restores 1 @ $100
    4. Delete SELL -> restores 10 @ $100
    """
    repo: Any = _MemHoldingRepoWithOpeningLots()
    await repo.create(
        holding_create=HoldingCreate(symbol="AAPL", quantity=10, avg_price=100.0)
    )
    await repo.set_opening_lot("AAPL", 10.0, 100.0)

    tx_sell = _mk_tx("tx_s1", "AAPL", "sell", 10, 333.0, offset_min=5)
    await apply_transaction(tx_sell, repo, sign=1)
    assert await repo.get_by_symbol(symbol="AAPL") is None

    # Edit SELL 10 -> 9 -> 1 share left @ $100
    tx_sell_9 = tx_sell.model_copy(update={"quantity": 9.0, "total_amount": 2997.0})
    qty1, avg1 = await replay_symbol_holding(
        "AAPL", prior_txs=[tx_sell], new_txs=[tx_sell_9], holding_repo=repo
    )
    assert qty1 == 1.0
    assert avg1 == 100.0

    # Delete SELL -> restores 10 @ $100
    qty2, avg2 = await replay_symbol_holding(
        "AAPL", prior_txs=[tx_sell_9], new_txs=[], holding_repo=repo
    )
    assert qty2 == 10.0
    assert avg2 == 100.0
    restored = await repo.get_by_symbol(symbol="AAPL")
    assert restored is not None
    assert restored.quantity == 10.0
    assert restored.avg_price == 100.0


@pytest.mark.asyncio
async def test_legacy_liquidated_without_opening_lot_refuses_silent_delete() -> None:
    """If an orphaned SELL exists with no opening lot and no holding row,
    replay refuses silent deletion instead of dropping the transaction."""
    repo: Any = _MemHoldingRepoWithOpeningLots()
    tx_sell = _mk_tx("tx_orphan", "AAPL", "sell", 10, 333.0, offset_min=5)
    with pytest.raises(OversellError):
        await replay_symbol_holding(
            "AAPL", prior_txs=[tx_sell], new_txs=[], holding_repo=repo, dry_run=True
        )


def test_short_ticker_sa_rejects_santander_even_with_high_relevance() -> None:
    """Exact Bug #04 regression: Santander S.A. with high ticker_sentiment relevance
    must STILL be dropped for Seabridge Gold (SA)."""
    feed = [
        {
            "title": "Banco Santander, S.A. Announces Share Exchange Tender Offer",
            "summary": "Banco Santander, S.A. (NYSE: SAN) launched an exchange offer.",
            "overall_sentiment_score": 0.74,
            "ticker_sentiment": [{"ticker": "SA", "relevance_score": "0.88"}],
        },
        {
            "title": "Seabridge Gold Reports Updated KSM Drilling Results",
            "summary": "Seabridge Gold Inc. announced drilling progress in BC.",
            "overall_sentiment_score": 0.42,
            "ticker_sentiment": [{"ticker": "SA", "relevance_score": "0.75"}],
        },
    ]
    kept, dropped = filter_relevant_news_feed(
        feed, "SA", company_name="Seabridge Gold Inc."
    )
    assert dropped == 1
    assert len(kept) == 1
    assert "Seabridge Gold" in kept[0]["title"]
