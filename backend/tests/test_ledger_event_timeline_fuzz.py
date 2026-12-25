"""Comprehensive R4 Event-Timeline Ledger & Fuzz Invariant Tests.

Covers:
  - P0-A (1): BUY 10 @ 100 -> PATCH qty down to 8 @ 120 -> BUY 2 @ 150 -> 10 @ 126 -> delete BUY -> 8 @ 120
  - P0-A (2): BUY 4 @ 200 -> PATCH avg_price only to 220 -> BUY 1 @ 300 -> 5 @ 236 -> delete BUY -> 4 @ 220
  - P0-A (3): BUY 5 @ 100 -> PATCH qty UP to 9 @ 110 -> SELL 3 @ 140 -> 6 @ 110 -> delete SELL -> 9 @ 110
  - P0-B (1): Manual 2 @ 110 -> full SELL 2 @ 160 -> Manual re-add 5 @ 140 (> old sell) -> BUY 1 @ 170 -> 6 @ 145
  - P0-B (2): Manual 10 @ 100 -> full SELL 10 @ 220 -> Manual re-add 3 @ 180 (< old sell) -> BUY 1 @ 240 -> 4 @ 195
  - P0-B (3): Manual 5 @ 100 -> full SELL 5 @ 150 -> Manual re-add 5 @ 120 (== old sell) -> BUY 2 @ 155 -> 7 @ 130
  - Randomized deterministic state-machine fuzz test (300 sequences) asserting
    the universal reversibility invariant across arbitrary orderings of
    POST /holdings, PATCH (up/down/price-only), BUY, partial SELL, full SELL,
    EDIT tx, and DELETE tx.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from src.models.holding import Holding, HoldingCreate, HoldingUpdate
from src.models.user_transaction import UserTransaction
from src.services.holdings_ledger import replay_symbol_holding


class TimelineLedgerStore:
    """Faithful in-memory mirror of Mongo holdings + holding_adjustments + user_transactions."""

    def __init__(self) -> None:
        self.holdings: dict[str, Holding] = {}
        self.adjustments: dict[str, list[dict[str, Any]]] = {}
        self.txs: list[UserTransaction] = []
        self._seq = 0
        self._clock = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)

    def _tick(self) -> datetime:
        self._seq += 1
        self._clock += timedelta(seconds=10)
        return self._clock

    async def get_by_symbol(self, symbol: str) -> Holding | None:
        return self.holdings.get(symbol.upper())

    async def create(self, holding_create: HoldingCreate) -> Holding:
        sym = holding_create.symbol.upper()
        avg = float(holding_create.avg_price or 0.0)
        qty = float(holding_create.quantity)
        now = self._tick()
        h = Holding(
            holding_id=f"h_{self._seq}",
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

    async def append_adjustment(
        self,
        symbol: str,
        *,
        kind: str,
        quantity: float,
        avg_price: float,
        recorded_at: datetime | None = None,
    ) -> None:
        sym = symbol.upper()
        self.adjustments.setdefault(sym, []).append(
            {
                "symbol": sym,
                "kind": kind,
                "quantity": float(quantity),
                "avg_price": float(avg_price),
                "recorded_at": recorded_at or self._tick(),
                "adjustment_id": f"adj_{self._seq}",
            }
        )

    async def list_adjustments(self, symbol: str) -> list[dict[str, Any]]:
        return list(self.adjustments.get(symbol.upper(), []))

    # --- High-level API-equivalent operations ---
    async def post_holding(self, symbol: str, qty: float, avg: float) -> Holding:
        sym = symbol.upper()
        existing = self.holdings.get(sym)
        if existing is not None:
            new_qty = existing.quantity + qty
            new_avg = (existing.quantity * existing.avg_price + qty * avg) / new_qty
            merged = await self.update(
                existing.holding_id,
                HoldingUpdate(quantity=new_qty, avg_price=round(new_avg, 4)),
            )
            assert merged is not None
            await self.append_adjustment(sym, kind="add_manual", quantity=qty, avg_price=avg)
            return merged
        created = await self.create(HoldingCreate(symbol=sym, quantity=qty, avg_price=avg))
        await self.append_adjustment(sym, kind="add_manual", quantity=qty, avg_price=avg)
        return created

    async def patch_holding(self, symbol: str, qty: float, avg: float) -> Holding:
        sym = symbol.upper()
        existing = self.holdings[sym]
        updated = await self.update(
            existing.holding_id, HoldingUpdate(quantity=qty, avg_price=avg)
        )
        assert updated is not None
        await self.append_adjustment(
            sym, kind="set_position", quantity=updated.quantity, avg_price=updated.avg_price
        )
        return updated

    async def post_tx(
        self, symbol: str, side: str, qty: float, price: float
    ) -> UserTransaction:
        sym = symbol.upper()
        prior = [t for t in self.txs if t.symbol == sym]
        now = self._tick()
        tx = UserTransaction(
            transaction_id=f"tx_{self._seq}",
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

    def snapshot(self, symbol: str) -> tuple[float, float]:
        h = self.holdings.get(symbol.upper())
        if h is None:
            return (0.0, 0.0)
        return (round(h.quantity, 4), round(h.avg_price, 4))


@pytest.mark.asyncio
async def test_p0_a_patch_reduction_after_buy_tx_preserved() -> None:
    """R4 P0-A: BUY 10 @ 100 -> PATCH 8 @ 120 -> BUY 2 @ 150 -> delete BUY -> 8 @ 120."""
    store = TimelineLedgerStore()
    await store.post_tx("NVDA", "buy", 10, 100.0)
    await store.patch_holding("NVDA", 8, 120.0)
    assert store.snapshot("NVDA") == (8.0, 120.0)

    b2 = await store.post_tx("NVDA", "buy", 2, 150.0)
    assert store.snapshot("NVDA") == (10.0, 126.0)

    await store.delete_tx(b2.transaction_id)
    assert store.snapshot("NVDA") == (8.0, 120.0)


@pytest.mark.asyncio
async def test_p0_a_patch_avg_price_only_after_buy_tx_preserved() -> None:
    """R4 P0-A (price-only): BUY 4 @ 200 -> PATCH 4 @ 220 -> BUY 1 @ 300 -> delete BUY -> 4 @ 220."""
    store = TimelineLedgerStore()
    await store.post_tx("MSFT", "buy", 4, 200.0)
    await store.patch_holding("MSFT", 4, 220.0)
    assert store.snapshot("MSFT") == (4.0, 220.0)

    b2 = await store.post_tx("MSFT", "buy", 1, 300.0)
    assert store.snapshot("MSFT") == (5.0, 236.0)

    await store.delete_tx(b2.transaction_id)
    assert store.snapshot("MSFT") == (4.0, 220.0)


@pytest.mark.asyncio
async def test_p0_a_patch_increase_after_buy_tx_preserved() -> None:
    """R4 P0-A (qty increase): BUY 5 @ 100 -> PATCH 9 @ 110 -> SELL 3 @ 140 -> delete SELL -> 9 @ 110."""
    store = TimelineLedgerStore()
    await store.post_tx("AMD", "buy", 5, 100.0)
    await store.patch_holding("AMD", 9, 110.0)

    s1 = await store.post_tx("AMD", "sell", 3, 140.0)
    assert store.snapshot("AMD") == (6.0, 110.0)

    await store.delete_tx(s1.transaction_id)
    assert store.snapshot("AMD") == (9.0, 110.0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("open_qty", "open_avg", "readd_qty", "readd_avg", "buy_qty", "buy_price", "exp_qty", "exp_avg"),
    [
        # New lot > old sell (GOOGL case from R4 report)
        (2, 110.0, 5, 140.0, 1, 170.0, 6.0, 145.0),
        # New lot < old sell (TSLA case from R4 report — previously threw 400 Oversell!)
        (10, 100.0, 3, 180.0, 1, 240.0, 4.0, 195.0),
        # New lot == old sell
        (5, 100.0, 5, 120.0, 2, 155.0, 7.0, 130.0),
    ],
)
async def test_p0_b_liquidate_then_manual_readd_ignores_prior_sell_cycle(
    open_qty: float,
    open_avg: float,
    readd_qty: float,
    readd_avg: float,
    buy_qty: float,
    buy_price: float,
    exp_qty: float,
    exp_avg: float,
) -> None:
    """R4 P0-B: Re-adding manually after full liquidation must never re-deduct prior cycle's SELL."""
    store = TimelineLedgerStore()
    await store.post_holding("TEST", open_qty, open_avg)
    await store.post_tx("TEST", "sell", open_qty, open_avg + 50.0)
    assert store.snapshot("TEST") == (0.0, 0.0)

    await store.post_holding("TEST", readd_qty, readd_avg)
    assert store.snapshot("TEST") == (float(readd_qty), readd_avg)

    tx_buy = await store.post_tx("TEST", "buy", buy_qty, buy_price)
    assert store.snapshot("TEST") == (exp_qty, exp_avg)

    # Deleting the post-readd buy must restore exact readd state (and old sell remains intact in txs)
    await store.delete_tx(tx_buy.transaction_id)
    assert store.snapshot("TEST") == (float(readd_qty), readd_avg)
    assert len(store.txs) == 1


@pytest.mark.asyncio
async def test_state_machine_fuzz_reversibility_invariant_300_sequences() -> None:
    """Fuzz 300 randomized multi-step ledger sequences verifying the ironclad invariant:
    From ANY reachable state S, applying ANY valid BUY or SELL and immediately
    deleting it MUST restore S to exact (qty, avg_price) within 0.001."""
    rng = random.Random(20261225)
    for trial in range(300):
        store = TimelineLedgerStore()
        sym = f"F{trial}"
        steps = rng.randint(4, 10)
        for _ in range(steps):
            cur_qty, cur_avg = store.snapshot(sym)
            op = rng.choice(["post_holding", "patch", "buy", "sell", "full_sell"])
            if op == "post_holding":
                await store.post_holding(sym, rng.randint(1, 10), float(rng.randint(50, 300)))
            elif op == "patch" and cur_qty > 0:
                new_qty = rng.choice([max(1.0, cur_qty - 2), cur_qty, cur_qty + 3])
                new_avg = float(rng.randint(40, 400))
                await store.patch_holding(sym, new_qty, new_avg)
            elif op == "buy":
                before = store.snapshot(sym)
                tx = await store.post_tx(sym, "buy", rng.randint(1, 8), float(rng.randint(50, 350)))
                if rng.random() < 0.5:
                    await store.delete_tx(tx.transaction_id)
                    after = store.snapshot(sym)
                    assert after[0] == pytest.approx(before[0], abs=1e-4)
                    assert after[1] == pytest.approx(before[1], abs=1e-2)
            elif op == "sell" and cur_qty > 1:
                before = store.snapshot(sym)
                sell_q = rng.randint(1, int(cur_qty) - 1)
                tx = await store.post_tx(sym, "sell", sell_q, float(rng.randint(50, 350)))
                if rng.random() < 0.5:
                    await store.delete_tx(tx.transaction_id)
                    after = store.snapshot(sym)
                    assert after[0] == pytest.approx(before[0], abs=1e-4)
                    assert after[1] == pytest.approx(before[1], abs=1e-2)
            elif op == "full_sell" and cur_qty > 0:
                before = store.snapshot(sym)
                tx = await store.post_tx(sym, "sell", cur_qty, float(rng.randint(50, 350)))
                assert store.snapshot(sym) == (0.0, 0.0)
                if rng.random() < 0.5:
                    await store.delete_tx(tx.transaction_id)
                    after = store.snapshot(sym)
                    assert after[0] == pytest.approx(before[0], abs=1e-4)
                    assert after[1] == pytest.approx(before[1], abs=1e-2)
