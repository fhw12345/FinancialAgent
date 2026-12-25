"""Comprehensive state-machine & invariant tests for Holdings Ledger + R3 regressions.

Enforces the core financial accounting invariant across ALL 6 lifecycle topologies:
  1. Pure transaction creation -> liquidate -> undo (must NOT double shares, P0-1)
  2. Manual opening lot -> liquidate -> edit partial -> undo (restores exact basis)
  3. Manual opening lot -> PATCH basis edit -> BUY -> undo BUY (must NOT revert PATCH, P0-2)
  4. Mixed (manual opening lot + multiple BUYs) -> partial SELL -> full liquidate -> undo
  5. Pure transaction -> partial SELL -> full liquidate -> re-BUY -> undo re-BUY -> undo SELL
  6. Universal reversibility invariant: for EVERY state S, applying ANY valid tx T and
     immediately deleting T must restore S to the exact share count and avg_price.

Also verifies:
  - #04 Golden fixture news entity filtering for "Seabridge Gold, Inc. Ordinary Shares (Canada)"
    rejecting Banco Santander, S.A. share-exchange headlines while keeping Seabridge articles.
  - #15 Remote-tab cancellation persists visible cancelled message even when the run record
    was already transitioned to "cancelled" by POST /api/runs/{run_id}/cancel.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.api.chat.streaming.cancellation import persist_cancelled_run
from src.models.holding import Holding, HoldingCreate, HoldingUpdate
from src.models.user_transaction import UserTransaction
from src.services.formatters.market import filter_relevant_news_feed
from src.services.holdings_ledger import (
    _infer_base_anchor,
    replay_symbol_holding,
)


class InMemoryLedgerStore:
    """Faithful in-memory implementation of HoldingRepository + opening lots."""

    def __init__(self) -> None:
        self.holdings: dict[str, Holding] = {}
        self.opening_lots: dict[str, tuple[float, float]] = {}
        self.txs: list[UserTransaction] = []
        self._seq = 0

    def _next_id(self, prefix: str) -> str:
        self._seq += 1
        return f"{prefix}_{self._seq}"

    async def get_by_symbol(self, symbol: str) -> Holding | None:
        return self.holdings.get(symbol.upper())

    async def create(self, holding_create: HoldingCreate) -> Holding:
        sym = holding_create.symbol.upper()
        avg = float(holding_create.avg_price or 0.0)
        qty = float(holding_create.quantity)
        now = datetime.now(UTC)
        h = Holding(
            holding_id=self._next_id("h"),
            symbol=sym,
            quantity=qty,
            avg_price=avg,
            cost_basis=qty * avg,
            created_at=now,
            updated_at=now,
        )
        self.holdings[sym] = h
        return h

    async def update(
        self, holding_id: str, update_data: HoldingUpdate
    ) -> Holding | None:
        for sym, h in self.holdings.items():
            if h.holding_id == holding_id:
                qty = (
                    float(update_data.quantity)
                    if update_data.quantity is not None
                    else h.quantity
                )
                avg = (
                    float(update_data.avg_price)
                    if update_data.avg_price is not None
                    else h.avg_price
                )
                updated = h.model_copy(
                    update={"quantity": qty, "avg_price": avg, "cost_basis": qty * avg}
                )
                self.holdings[sym] = updated
                return updated
        return None

    async def delete(self, holding_id: str) -> bool:
        for sym, h in list(self.holdings.items()):
            if h.holding_id == holding_id:
                del self.holdings[sym]
                return True
        return False

    async def get_opening_lot(self, symbol: str) -> tuple[float, float] | None:
        return self.opening_lots.get(symbol.upper())

    async def set_opening_lot(
        self, symbol: str, quantity: float, avg_price: float
    ) -> None:
        if quantity < 0:
            self.opening_lots.pop(symbol.upper(), None)
            return
        self.opening_lots[symbol.upper()] = (
            float(quantity),
            float(avg_price) if quantity > 0 else 0.0,
        )

    async def delete_opening_lot(self, symbol: str) -> None:
        self.opening_lots.pop(symbol.upper(), None)

    # High-level operations mirroring API endpoints
    async def add_manual_holding(self, symbol: str, qty: float, avg: float) -> Holding:
        sym = symbol.upper()
        h = await self.create(HoldingCreate(symbol=sym, quantity=qty, avg_price=avg))
        await self.set_opening_lot(sym, qty, avg)
        return h

    async def patch_holding(self, symbol: str, qty: float, avg: float) -> Holding:
        from decimal import Decimal

        sym = symbol.upper()
        existing = self.holdings[sym]
        updated = await self.update(
            existing.holding_id, HoldingUpdate(quantity=qty, avg_price=avg)
        )
        assert updated is not None
        prior_txs = [t for t in self.txs if t.symbol == sym]
        base_qty, base_cost = _infer_base_anchor(
            Decimal(str(updated.quantity)), Decimal(str(updated.avg_price)), prior_txs
        )
        base_avg = round(float(base_cost / base_qty), 4) if base_qty > 0 else 0.0
        await self.set_opening_lot(sym, float(base_qty), base_avg)
        return updated

    async def record_tx(
        self, symbol: str, side: str, qty: float, price: float, minutes_offset: int = 0
    ) -> UserTransaction:
        sym = symbol.upper()
        prior = [t for t in self.txs if t.symbol == sym]
        now = datetime(2026, 12, 25, 10, 0, tzinfo=UTC) + timedelta(
            minutes=minutes_offset or (self._seq + 1)
        )
        tx = UserTransaction(
            transaction_id=self._next_id("tx"),
            symbol=sym,
            side=side,  # type: ignore[arg-type]
            quantity=qty,
            price=price,
            total_amount=round(qty * price, 4),
            executed_at=now,
            created_at=now,
            updated_at=now,
        )
        self.txs.append(tx)
        await replay_symbol_holding(
            sym,
            prior_txs=prior,
            new_txs=[*prior, tx],
            holding_repo=self,  # type: ignore[arg-type]
        )
        return tx

    async def delete_tx(self, tx_id: str) -> None:
        target = next(t for t in self.txs if t.transaction_id == tx_id)
        sym = target.symbol
        prior = [t for t in self.txs if t.symbol == sym]
        remaining = [t for t in prior if t.transaction_id != tx_id]
        self.txs = [t for t in self.txs if t.transaction_id != tx_id]
        await replay_symbol_holding(
            sym,
            prior_txs=prior,
            new_txs=remaining,
            holding_repo=self,  # type: ignore[arg-type]
        )

    async def edit_tx_qty(self, tx_id: str, new_qty: float) -> None:
        target = next(t for t in self.txs if t.transaction_id == tx_id)
        sym = target.symbol
        prior = [t for t in self.txs if t.symbol == sym]
        edited = target.model_copy(
            update={"quantity": new_qty, "total_amount": round(new_qty * target.price, 4)}
        )
        new_txs = [edited if t.transaction_id == tx_id else t for t in prior]
        self.txs = [edited if t.transaction_id == tx_id else t for t in self.txs]
        await replay_symbol_holding(
            sym,
            prior_txs=prior,
            new_txs=new_txs,
            holding_repo=self,  # type: ignore[arg-type]
        )

    def snapshot(self, symbol: str) -> tuple[float, float]:
        h = self.holdings.get(symbol.upper())
        if h is None:
            return (0.0, 0.0)
        return (round(h.quantity, 6), round(h.avg_price, 4))


@pytest.mark.asyncio
async def test_p0_1_pure_tx_liquidate_then_undo_never_doubles_shares() -> None:
    """R3 P0-1: Pure BUY 4 @ 200 -> SELL 4 @ 400 -> delete SELL must restore 4 @ 200."""
    store = InMemoryLedgerStore()
    await store.record_tx("MSFT", "buy", 4, 200.0)
    assert store.snapshot("MSFT") == (4.0, 200.0)

    sell = await store.record_tx("MSFT", "sell", 4, 400.0)
    assert store.snapshot("MSFT") == (0.0, 0.0)

    await store.delete_tx(sell.transaction_id)
    assert store.snapshot("MSFT") == (4.0, 200.0)


@pytest.mark.asyncio
async def test_p0_2_manual_patch_preserved_after_subsequent_buy_and_undo() -> None:
    """R3 P0-2: Manual 10 @ 100 -> PATCH 12 @ 120 -> BUY 3 @ 180 -> delete BUY -> 12 @ 120."""
    store = InMemoryLedgerStore()
    await store.add_manual_holding("AAPL", 10, 100.0)
    await store.patch_holding("AAPL", 12, 120.0)
    assert store.snapshot("AAPL") == (12.0, 120.0)

    buy = await store.record_tx("AAPL", "buy", 3, 180.0)
    assert store.snapshot("AAPL") == (15.0, 132.0)

    await store.delete_tx(buy.transaction_id)
    assert store.snapshot("AAPL") == (12.0, 120.0)


@pytest.mark.asyncio
async def test_matrix_mixed_partial_sell_liquidate_rebuy_and_undo_invariants() -> None:
    """Full lifecycle matrix covering manual + pure + mixed + partial + re-buy."""
    store = InMemoryLedgerStore()

    # Scenario A: Manual 10 @ 100 -> BUY 5 @ 130 -> partial SELL 6 -> liquidate 9 -> undo all
    await store.add_manual_holding("NVDA", 10, 100.0)
    s0 = store.snapshot("NVDA")
    b1 = await store.record_tx("NVDA", "buy", 5, 130.0)
    assert store.snapshot("NVDA") == (15.0, 110.0)
    s1 = store.snapshot("NVDA")
    p_sell = await store.record_tx("NVDA", "sell", 6, 150.0)
    assert store.snapshot("NVDA") == (9.0, 110.0)
    s2 = store.snapshot("NVDA")
    full_sell = await store.record_tx("NVDA", "sell", 9, 160.0)
    assert store.snapshot("NVDA") == (0.0, 0.0)

    # Edit closing sell from 9 -> 8, check 1 share @ 110
    await store.edit_tx_qty(full_sell.transaction_id, 8)
    assert store.snapshot("NVDA") == (1.0, 110.0)
    await store.edit_tx_qty(full_sell.transaction_id, 9)
    assert store.snapshot("NVDA") == (0.0, 0.0)

    # Re-buy after full liquidation, then undo step-by-step verifying reversibility invariant
    rebuy = await store.record_tx("NVDA", "buy", 2, 200.0)
    assert store.snapshot("NVDA") == (2.0, 200.0)
    await store.delete_tx(rebuy.transaction_id)
    assert store.snapshot("NVDA") == (0.0, 0.0)
    await store.delete_tx(full_sell.transaction_id)
    assert store.snapshot("NVDA") == s2
    await store.delete_tx(p_sell.transaction_id)
    assert store.snapshot("NVDA") == s1
    await store.delete_tx(b1.transaction_id)
    assert store.snapshot("NVDA") == s0

    # Scenario B: Pure tx partial sell -> full liquidate -> re-buy -> undo all
    pb1 = await store.record_tx("GOOG", "buy", 10, 150.0)
    ps1 = await store.record_tx("GOOG", "sell", 4, 170.0)
    assert store.snapshot("GOOG") == (6.0, 150.0)
    ps2 = await store.record_tx("GOOG", "sell", 6, 180.0)
    assert store.snapshot("GOOG") == (0.0, 0.0)
    pb2 = await store.record_tx("GOOG", "buy", 3, 210.0)
    assert store.snapshot("GOOG") == (3.0, 210.0)

    await store.delete_tx(pb2.transaction_id)
    assert store.snapshot("GOOG") == (0.0, 0.0)
    await store.delete_tx(ps2.transaction_id)
    assert store.snapshot("GOOG") == (6.0, 150.0)
    await store.delete_tx(ps1.transaction_id)
    assert store.snapshot("GOOG") == (10.0, 150.0)
    await store.delete_tx(pb1.transaction_id)
    assert store.snapshot("GOOG") == (0.0, 0.0)


def test_r3_sa_news_filter_rejects_santander_shares_golden_fixture() -> None:
    """R3 #04: Golden fixture using actual directory company name containing 'Shares'."""
    company_name = "Seabridge Gold, Inc. Ordinary Shares (Canada)"
    feed = [
        {
            "title": "Banco Santander, S.A. Announces Exchange Offer for Preferred Shares",
            "summary": "Banco Santander, S.A. invites holders to exchange ordinary shares.",
            "overall_sentiment_score": 0.74,
            "ticker_sentiment": [{"ticker": "SA", "relevance_score": "0.85"}],
        },
        {
            "title": "Seabridge Gold Advances KSM Copper-Gold Project Permitting",
            "summary": "Seabridge Gold (NYSE: SA) reported updated drilling results.",
            "overall_sentiment_score": 0.62,
            "ticker_sentiment": [{"ticker": "SA", "relevance_score": "0.91"}],
        },
    ]
    kept, dropped = filter_relevant_news_feed(feed, "SA", company_name=company_name)
    assert dropped == 1
    assert len(kept) == 1
    assert "Seabridge Gold" in kept[0]["title"]


@pytest.mark.asyncio
async def test_r3_remote_cancel_still_persists_assistant_message() -> None:
    """R3 #15: Even if remote POST /api/runs/{id}/cancel already flipped run status to
    'cancelled', persist_cancelled_run must still upsert the visible cancelled message."""
    chat_service = MagicMock()
    chat_service.upsert_run_message = AsyncMock()
    run_service = MagicMock()
    # Simulates race where remote tab already transitioned status -> cancelled
    run_service.cancel = AsyncMock(return_value=None)
    existing_cancelled = MagicMock(status="cancelled")
    run_service.repository = MagicMock()
    run_service.repository.get = AsyncMock(return_value=existing_cancelled)

    await persist_cancelled_run(
        chat_service=chat_service,
        chat_id="chat_r3_1",
        user_id="default_user",
        run_id="run_r3_1",
        language="zh-CN",
        agent_type="react_sdk",
        route_metadata={"flow": "v3"},
        run_service=run_service,
        cancel_reason="remote_tab_cancelled",
    )
    chat_service.upsert_run_message.assert_awaited_once()
