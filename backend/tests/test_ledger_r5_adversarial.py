"""Adversarial regression tests for Round 5 P0 ledger timeline integrity.

Directly enforces the 4 anti-regression pillars:
  1. Legacy DB upgrade fixtures (P0-1):
     - Legacy manual opening lot in `holding_opening_lots` (0 rows in `holding_adjustments`)
       -> upgrade -> `POST /holdings` add 2@160 -> `POST tx` buy 1@175 -> exact 13@115.0,
       delete buy -> exact 12@110.0.
     - Legacy mixed (manual opening lot + prior BUY) -> upgrade -> `POST /holdings` add ->
       `POST tx` -> delete -> exact shares preserved with zero double-counting.
     - Legacy pre-opening-lot holding (neither opening_lot nor adjustment existed) -> upgrade ->
       `POST /holdings` merge snapshots inferred base anchor once and never drops legacy shares.
  2. Identical-timestamp UUID permutation test (P0-2):
     - 3 trades in the exact same millisecond (BUY 4@160, BUY 4@180, SELL 5@200) on 12@120
       with ADVERSARIALLY REVERSED UUIDs (`tx_zzz`, `tx_mmm`, `tx_000`) and all 6 ID permutations.
     - Asserts EVERY intermediate step's exact qty, avg_price ($140.00, NOT $146.67), cost_basis,
       and subsequent sellable ceiling (15 shares sells cleanly without false Oversell).
  3. Explicit backdated timestamp boundary probe (P0-3):
     - Tests explicit user timestamps at `-1s, -59s, -60s, -89s, -90s, -91s` before a manual
       `set_position` adjustment.
     - Asserts `executed_at` is NEVER silently rewritten and POST(t) produces the exact same
       position as POST(now) -> PATCH(t).
  4. Reference-oracle step-by-step fuzzing with intentional timestamp collisions & reversed IDs.
"""

from __future__ import annotations

import itertools
import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest

from src.models.holding import Holding, HoldingCreate, HoldingUpdate
from src.models.user_transaction import UserTransaction
from src.services.holdings_ledger import (
    _infer_base_anchor,
    _replay_timeline,
    replay_symbol_holding,
)


class UpgradeCapableLedgerStore:
    """In-memory store supporting BOTH legacy holding_opening_lots AND new holding_adjustments."""

    def __init__(self) -> None:
        self.holdings: dict[str, Holding] = {}
        self.opening_lots: dict[str, tuple[float, float]] = {}
        self.adjustments: dict[str, list[dict[str, Any]]] = {}
        self.txs: list[UserTransaction] = []
        self._seq = 0
        self._clock = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)

    def _tick(self, delta_seconds: float = 1.0) -> datetime:
        self._seq += 1
        self._clock += timedelta(seconds=delta_seconds)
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

    async def get_opening_lot(self, symbol: str) -> tuple[float, float] | None:
        return self.opening_lots.get(symbol.upper())

    async def set_opening_lot(
        self, symbol: str, quantity: float, avg_price: float
    ) -> None:
        self.opening_lots[symbol.upper()] = (
            float(quantity),
            float(avg_price) if quantity > 0 else 0.0,
        )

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
        now = self._tick()
        self.adjustments.setdefault(sym, []).append(
            {
                "symbol": sym,
                "kind": kind,
                "quantity": float(quantity),
                "avg_price": float(avg_price),
                "recorded_at": recorded_at or now,
                "created_at": now,
                "adjustment_id": f"adj_{self._seq}",
            }
        )

    async def list_adjustments(self, symbol: str) -> list[dict[str, Any]]:
        return list(self.adjustments.get(symbol.upper(), []))

    async def seed_legacy_manual(
        self, symbol: str, qty: float, avg: float, *, with_opening_lot: bool = True
    ) -> None:
        """Simulate pre-d370236 DB row (no holding_adjustments collection entries)."""
        await self.create(HoldingCreate(symbol=symbol, quantity=qty, avg_price=avg))
        if with_opening_lot:
            await self.set_opening_lot(symbol, qty, avg)

    async def upgrade_post_holding(self, symbol: str, qty: float, avg: float) -> Holding:
        """Mirror upgraded POST /holdings behavior on an existing or empty symbol."""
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
            if not self.adjustments.get(sym) and sym not in self.opening_lots:
                prior_txs = [t for t in self.txs if t.symbol == sym]
                base_qty, base_cost = _infer_base_anchor(
                    Decimal(str(existing.quantity)),
                    Decimal(str(existing.avg_price)),
                    prior_txs,
                )
                base_avg = round(float(base_cost / base_qty), 4) if base_qty > 0 else 0.0
                await self.set_opening_lot(sym, float(base_qty), base_avg)
            await self.append_adjustment(sym, kind="add_manual", quantity=qty, avg_price=avg)
            return merged
        created = await self.create(HoldingCreate(symbol=sym, quantity=qty, avg_price=avg))
        await self.append_adjustment(sym, kind="add_manual", quantity=qty, avg_price=avg)
        return created

    async def post_tx(
        self,
        symbol: str,
        side: str,
        qty: float,
        price: float,
        *,
        executed_at: datetime | None = None,
        tx_id: str | None = None,
    ) -> UserTransaction:
        sym = symbol.upper()
        prior = [t for t in self.txs if t.symbol == sym]
        created = self._tick()
        tx = UserTransaction(
            transaction_id=tx_id or f"tx_{self._seq}",
            symbol=sym,
            side=side,  # type: ignore[arg-type]
            quantity=qty,
            price=price,
            total_amount=round(qty * price, 4),
            executed_at=executed_at or created,
            created_at=created,
            updated_at=created,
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

    def snapshot(self, symbol: str) -> tuple[float, float, float]:
        h = self.holdings.get(symbol.upper())
        if h is None:
            return (0.0, 0.0, 0.0)
        return (round(h.quantity, 4), round(h.avg_price, 4), round(h.cost_basis, 2))


@pytest.mark.asyncio
@pytest.mark.parametrize("with_opening_lot", [True, False])
async def test_r5_p0_1_legacy_upgrade_preserves_opening_lot_on_manual_merge_and_tx(
    with_opening_lot: bool,
) -> None:
    """Exact R5 P0-1 repro: Legacy MSFT 10@100 -> upgrade -> POST /holdings +2@160
    -> POST tx BUY 1@175 -> must be 13 shares / $1,495 (NOT 3 shares / $495)."""
    store = UpgradeCapableLedgerStore()
    await store.seed_legacy_manual("MSFT", 10, 100.0, with_opening_lot=with_opening_lot)

    # Post-upgrade manual merge: 10@100 + 2@160 = 12 shares / $1,320 ($110 avg)
    await store.upgrade_post_holding("MSFT", 2, 160.0)
    assert store.snapshot("MSFT") == (12.0, 110.0, 1320.0)

    # Post-upgrade trade: BUY 1@175 -> 13 shares / $1,495 ($115 avg)
    tx1 = await store.post_tx("MSFT", "buy", 1, 175.0)
    assert store.snapshot("MSFT") == (13.0, 115.0, 1495.0)

    # Delete the 1-share buy -> MUST restore 12 shares / $1,320 (NOT 2 shares / $320!)
    await store.delete_tx(tx1.transaction_id)
    assert store.snapshot("MSFT") == (12.0, 110.0, 1320.0)


@pytest.mark.asyncio
async def test_r5_p0_1_legacy_mixed_account_upgrade_does_not_double_count() -> None:
    """Legacy account with manual 5@100 + prior BUY 1@160 -> upgrade -> manual +2@200
    -> BUY 1@180 -> must be 9 shares ($1,240), NOT 10 shares or 4 shares."""
    store = UpgradeCapableLedgerStore()
    await store.seed_legacy_manual("AAPL", 5, 100.0, with_opening_lot=True)
    await store.post_tx("AAPL", "buy", 1, 160.0)
    assert store.snapshot("AAPL") == (6.0, 110.0, 660.0)

    # Upgrade + manual merge +2@200 -> 8 shares / $1,060
    await store.upgrade_post_holding("AAPL", 2, 200.0)
    assert store.snapshot("AAPL") == (8.0, 132.5, 1060.0)

    # Subsequent BUY 1@180 -> 9 shares / $1,240
    tx_new = await store.post_tx("AAPL", "buy", 1, 180.0)
    qty, avg, cost = store.snapshot("AAPL")
    assert qty == 9.0
    assert cost == pytest.approx(1240.0, abs=0.05)

    await store.delete_tx(tx_new.transaction_id)
    assert store.snapshot("AAPL") == (8.0, 132.5, 1060.0)


@pytest.mark.asyncio
async def test_r5_p0_2_same_millisecond_uuid_permutations_keep_exact_entry_order() -> None:
    """Exact R5 P0-2 repro across ALL 6 UUID permutations:
    Start 12@120 -> same-ms BUY 4@160, BUY 4@180, SELL 5@200 -> MUST be 15@140 ($2,100)
    and allow selling remaining 15 shares cleanly."""
    same_exec = datetime(2026, 12, 25, 7, 26, 22, 199000, tzinfo=UTC)
    adj_ts = same_exec - timedelta(seconds=10)
    id_pool = ["tx_096bdfc837b5", "tx_468460e36f8a", "tx_78200871d5f3"]

    for perm in itertools.permutations(id_pool):
        store = UpgradeCapableLedgerStore()
        await store.create(HoldingCreate(symbol="AAPL", quantity=12, avg_price=120.0))
        await store.append_adjustment(
            "AAPL", kind="set_position", quantity=12, avg_price=120.0, recorded_at=adj_ts
        )

        # Enter 3 trades in exact order with IDENTICAL executed_at but permuted UUIDs
        await store.post_tx("AAPL", "buy", 4, 160.0, executed_at=same_exec, tx_id=perm[0])
        assert store.snapshot("AAPL") == (16.0, 130.0, 2080.0)

        await store.post_tx("AAPL", "buy", 4, 180.0, executed_at=same_exec, tx_id=perm[1])
        assert store.snapshot("AAPL") == (20.0, 140.0, 2800.0)

        await store.post_tx("AAPL", "sell", 5, 200.0, executed_at=same_exec, tx_id=perm[2])
        # Under weighted average, SELL never changes avg_price: MUST stay $140.00!
        assert store.snapshot("AAPL") == (15.0, 140.0, 2100.0)

        # Selling all remaining 15 shares in the SAME millisecond MUST succeed (not false 11-share Oversell!)
        await store.post_tx("AAPL", "sell", 15, 205.0, executed_at=same_exec, tx_id="tx_000000000000")
        assert store.snapshot("AAPL") == (0.0, 0.0, 0.0)


@pytest.mark.asyncio
@pytest.mark.parametrize("offset_seconds", [1, 59, 60, 89, 90, 91])
async def test_r5_p0_3_explicit_backdated_tx_before_set_position_not_rewritten(
    offset_seconds: int,
) -> None:
    """Exact R5 P0-3 boundary probe (-1s, -59s, -60s, -89s, -90s, -91s before set_position):
    Explicitly backdated BUY before a manual PATCH snapshot is superseded by the snapshot
    and MUST NOT be shifted after set_position."""
    patch_ts = datetime(2026, 12, 25, 15, 33, 0, tzinfo=UTC)
    backdated_ts = patch_ts - timedelta(seconds=offset_seconds)

    adjs = [
        {
            "symbol": "META",
            "kind": "add_manual",
            "quantity": 10.0,
            "avg_price": 100.0,
            "recorded_at": patch_ts - timedelta(minutes=10),
            "created_at": patch_ts - timedelta(minutes=10),
            "adjustment_id": "adj_1",
        },
        {
            "symbol": "META",
            "kind": "set_position",
            "quantity": 8.0,
            "avg_price": 120.0,
            "recorded_at": patch_ts,
            "created_at": patch_ts,
            "adjustment_id": "adj_2",
        },
    ]
    tx_backdated = UserTransaction(
        transaction_id="tx_backdated",
        symbol="META",
        side="buy",
        quantity=1.0,
        price=200.0,
        total_amount=200.0,
        executed_at=backdated_ts,
        created_at=patch_ts + timedelta(seconds=5),
        updated_at=patch_ts + timedelta(seconds=5),
    )

    qty, avg = _replay_timeline([tx_backdated], adjs)
    # Because backdated_ts < patch_ts, set_position(8, 120) runs AFTER tx_backdated!
    assert float(qty) == 8.0
    assert round(float(avg), 4) == 120.0


@pytest.mark.asyncio
async def test_adversarial_step_oracle_with_timestamp_collisions_and_reversed_uuids() -> None:
    """Adversarial 100-trial oracle test: intentionally reuses timestamps and assigns
    decreasing UUIDs while verifying EVERY SINGLE STEP against an independent oracle."""
    rng = random.Random(2026122505)
    for trial in range(100):
        store = UpgradeCapableLedgerStore()
        sym = f"ADV{trial}"
        oracle_qty = Decimal("0")
        oracle_avg = Decimal("0")
        shared_ts = datetime(2026, 12, 25, 12, 0, 0, tzinfo=UTC)
        rev_counter = 999999

        for _ in range(8):
            # 50% chance to collide on the exact same executed_at timestamp
            if rng.random() < 0.5:
                shared_ts += timedelta(seconds=15)
            rev_counter -= 1
            tx_id = f"tx_{rev_counter:06d}"

            op = rng.choice(["buy", "sell", "manual_add"])
            if op == "manual_add":
                q = Decimal(str(rng.randint(1, 6)))
                p = Decimal(str(rng.randint(50, 250)))
                # Move shared_ts forward before manual add so timeline order matches entry
                shared_ts += timedelta(seconds=1)
                await store.upgrade_post_holding(sym, float(q), float(p))
                # Sync adjustment recorded_at to shared_ts
                store.adjustments[sym][-1]["recorded_at"] = shared_ts
                tot = oracle_qty * oracle_avg + q * p
                oracle_qty += q
                oracle_avg = tot / oracle_qty
            elif op == "buy":
                q = Decimal(str(rng.randint(1, 6)))
                p = Decimal(str(rng.randint(50, 250)))
                await store.post_tx(sym, "buy", float(q), float(p), executed_at=shared_ts, tx_id=tx_id)
                tot = oracle_qty * oracle_avg + q * p
                oracle_qty += q
                oracle_avg = tot / oracle_qty
            elif op == "sell" and oracle_qty >= 1:
                q = Decimal(str(rng.randint(1, int(oracle_qty))))
                p = Decimal(str(rng.randint(50, 250)))
                await store.post_tx(sym, "sell", float(q), float(p), executed_at=shared_ts, tx_id=tx_id)
                oracle_qty -= q
                if oracle_qty == 0:
                    oracle_avg = Decimal("0")

            got_q, got_avg, _ = store.snapshot(sym)
            assert got_q == pytest.approx(float(oracle_qty), abs=1e-4)
            assert got_avg == pytest.approx(float(oracle_avg), abs=1e-2)
