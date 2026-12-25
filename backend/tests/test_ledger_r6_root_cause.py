"""
Round 6 Root-Cause Ledger Tests:
1. Executed ledger rejects future executed_at on both POST and PATCH (no future
   contamination of adjustments or subsequent default-now trades).
2. Zero timestamp fabrication: manual PATCH/POST never pushes adjustment
   recorded_at into the future, and default-now trades never inherit a future
   adjustment timestamp.
3. Three-version upgrade & self-healing reconciliation (6221af9 -> d370236 -> R6):
   - Simulates a holding corrupted by d370236 (showing 3 shares @ $165 instead of
     13 shares @ $115 when opening lot 10 @ $100 was ignored).
   - Verifies read-only audit reports the exact diff without mutating.
   - Verifies reconcile_ledger repairs holdings + clamps legacy future
     adjustments, writes a reversible backup, is 100% idempotent on repeat runs,
     and supports clean rollback.
4. Cascade delete completeness: delete_holding returns accurate delete-impact
   and removes holdings + user_transactions + holding_opening_lots +
   holding_adjustments so re-adding the same symbol has zero ghost records.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError
from starlette.requests import Request

from src.api.portfolio.holdings import (
    create_or_merge_holding,
    delete_holding,
    get_holding_delete_impact,
    update_holding,
)
from src.api.portfolio.user_transactions import (
    create_user_transaction,
    get_sellable_at,
)
from src.models.holding import Holding, HoldingCreate, HoldingUpdate
from src.models.user_transaction import (
    UserTransaction,
    UserTransactionCreate,
    UserTransactionUpdate,
)
from src.services.holdings_reconciler import (
    BACKUP_COLLECTION,
    audit_ledger,
    reconcile_ledger,
    rollback_reconciliation,
)


class _FakeCollection:
    """Minimal async Mongo collection double supporting reconciler, backups, and ledger_write."""

    def __init__(self, db: _FakeDB, name: str) -> None:
        self.database = db
        self.name = name
        self.full_name = f"test_db.{name}"
        self.docs: list[dict[str, Any]] = []

    def _get_nested(self, doc: dict[str, Any], path: str) -> tuple[bool, Any]:
        cur: Any = doc
        for part in path.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return False, None
        return True, cur

    def _set_nested(self, doc: dict[str, Any], path: str, value: Any) -> None:
        parts = path.split(".")
        cur = doc
        for part in parts[:-1]:
            if part not in cur or not isinstance(cur[part], dict):
                cur[part] = {}
            cur = cur[part]
        cur[parts[-1]] = value

    def _unset_nested(self, doc: dict[str, Any], path: str) -> None:
        parts = path.split(".")
        cur = doc
        for part in parts[:-1]:
            if not isinstance(cur, dict) or part not in cur:
                return
            cur = cur[part]
        if isinstance(cur, dict):
            cur.pop(parts[-1], None)

    def _matches(self, doc: dict[str, Any], filt: dict[str, Any]) -> bool:
        for k, v in filt.items():
            exists, actual = self._get_nested(doc, k)
            if isinstance(v, dict) and "$exists" in v:
                if bool(exists) != bool(v["$exists"]):
                    return False
            elif not exists or actual != v:
                return False
        return True

    async def find_one(self, filt: dict[str, Any]) -> dict[str, Any] | None:
        for d in self.docs:
            if self._matches(d, filt):
                return dict(d)
        return None

    async def insert_one(self, doc: dict[str, Any]) -> None:
        self.docs.append(dict(doc))

    async def delete_many(self, filt: dict[str, Any]) -> Any:
        before = len(self.docs)
        self.docs = [d for d in self.docs if not self._matches(d, filt)]
        res = MagicMock()
        res.deleted_count = before - len(self.docs)
        return res

    async def update_one(
        self, filt: dict[str, Any], update: dict[str, Any], upsert: bool = False
    ) -> Any:
        res = MagicMock()
        for d in self.docs:
            if self._matches(d, filt):
                for k, v in update.get("$set", {}).items():
                    self._set_nested(d, k, v)
                for k, v in update.get("$inc", {}).items():
                    _, cur = self._get_nested(d, k)
                    self._set_nested(d, k, (cur or 0) + v)
                for k in update.get("$unset", {}):
                    self._unset_nested(d, k)
                res.modified_count = 1
                return res
        if upsert:
            new_doc: dict[str, Any] = {
                k: v for k, v in filt.items() if not isinstance(v, dict)
            }
            for k, v in update.get("$setOnInsert", {}).items():
                self._set_nested(new_doc, k, v)
            for k, v in update.get("$set", {}).items():
                self._set_nested(new_doc, k, v)
            for k, v in update.get("$inc", {}).items():
                _, cur = self._get_nested(new_doc, k)
                self._set_nested(new_doc, k, (cur or 0) + v)
            self.docs.append(new_doc)
            res.modified_count = 1
            return res
        res.modified_count = 0
        return res

    async def replace_one(
        self, filt: dict[str, Any], doc: dict[str, Any], upsert: bool = False
    ) -> Any:
        for i, d in enumerate(self.docs):
            if self._matches(d, filt):
                self.docs[i] = dict(doc)
                return MagicMock(modified_count=1)
        if upsert:
            self.docs.append(dict(doc))
        return MagicMock(modified_count=1)

    async def distinct(self, field: str) -> list[Any]:
        seen: list[Any] = []
        for d in self.docs:
            val = d.get(field)
            if val is not None and val not in seen:
                seen.append(val)
        return seen


class _FakeDB:
    def __init__(self) -> None:
        self._colls: dict[str, _FakeCollection] = {}

    def __getitem__(self, name: str) -> _FakeCollection:
        if name not in self._colls:
            self._colls[name] = _FakeCollection(self, name)
        return self._colls[name]

    def get_collection(self, name: str) -> _FakeCollection:
        return self[name]


class _InMemoryHoldingRepo:
    def __init__(self, db: _FakeDB) -> None:
        self.db = db
        self.collection = db["holdings"]

    async def list_by_user(self, user_id: str | None = None) -> list[Holding]:
        return [Holding(**d) for d in self.collection.docs]

    async def get(self, holding_id: str) -> Holding | None:
        d = await self.collection.find_one({"holding_id": holding_id})
        return Holding(**d) if d else None

    async def get_by_symbol(
        self, user_id: str | None = None, symbol: str = ""
    ) -> Holding | None:
        d = await self.collection.find_one({"symbol": symbol.upper()})
        return Holding(**d) if d else None

    async def create(
        self, user_id: str | None = None, holding_create: HoldingCreate | None = None
    ) -> Holding:
        assert holding_create is not None and holding_create.avg_price is not None
        now = datetime.now(UTC)
        h = Holding(
            holding_id=f"holding_{uuid.uuid4().hex[:12]}",
            symbol=holding_create.symbol.upper(),
            quantity=holding_create.quantity,
            avg_price=holding_create.avg_price,
            cost_basis=holding_create.quantity * holding_create.avg_price,
            created_at=now,
            updated_at=now,
        )
        await self.collection.insert_one(h.model_dump())
        return h

    async def update(
        self, holding_id: str, holding_update: HoldingUpdate
    ) -> Holding | None:
        for d in self.collection.docs:
            if d["holding_id"] == holding_id:
                if holding_update.quantity is not None:
                    d["quantity"] = holding_update.quantity
                if holding_update.avg_price is not None:
                    d["avg_price"] = holding_update.avg_price
                d["cost_basis"] = d["quantity"] * d["avg_price"]
                d["updated_at"] = datetime.now(UTC)
                return Holding(**d)
        return None

    async def delete(self, holding_id: str) -> bool:
        res = await self.collection.delete_many({"holding_id": holding_id})
        return bool(res.deleted_count > 0)

    async def get_opening_lot(self, symbol: str) -> tuple[float, float] | None:
        doc = await self.db["holding_opening_lots"].find_one({"symbol": symbol.upper()})
        if not doc:
            return None
        return float(doc["quantity"]), float(doc["avg_price"])

    async def set_opening_lot(
        self, symbol: str, quantity: float, avg_price: float
    ) -> None:
        await self.db["holding_opening_lots"].update_one(
            {"symbol": symbol.upper()},
            {
                "$set": {
                    "symbol": symbol.upper(),
                    "quantity": float(quantity),
                    "avg_price": float(avg_price) if quantity > 0 else 0.0,
                }
            },
            upsert=True,
        )

    async def delete_opening_lot(self, symbol: str) -> None:
        await self.db["holding_opening_lots"].delete_many({"symbol": symbol.upper()})
        await self.db["holding_adjustments"].delete_many({"symbol": symbol.upper()})

    async def delete_adjustments(self, symbol: str) -> None:
        await self.db["holding_adjustments"].delete_many({"symbol": symbol.upper()})

    async def append_adjustment(
        self,
        symbol: str,
        *,
        kind: str,
        quantity: float,
        avg_price: float,
        recorded_at: datetime | None = None,
        created_at: datetime | None = None,
    ) -> None:
        now = datetime.now(UTC)
        await self.db["holding_adjustments"].insert_one(
            {
                "symbol": symbol.upper(),
                "kind": kind,
                "quantity": float(quantity),
                "avg_price": float(avg_price) if quantity > 0 else 0.0,
                "recorded_at": recorded_at or now,
                "created_at": created_at or now,
                "adjustment_id": f"adj_{uuid.uuid4().hex[:12]}",
            }
        )

    async def list_adjustments(self, symbol: str) -> list[dict[str, Any]]:
        return [
            dict(d)
            for d in self.db["holding_adjustments"].docs
            if d["symbol"] == symbol.upper()
        ]


class _InMemoryTxRepo:
    def __init__(self, db: _FakeDB) -> None:
        self.db = db
        self.collection = db["user_transactions"]

    async def create(self, payload: UserTransactionCreate) -> UserTransaction:
        now = datetime.now(UTC)
        tx = UserTransaction(
            transaction_id=f"tx_{uuid.uuid4().hex[:12]}",
            symbol=payload.symbol.upper(),
            side=payload.side,
            quantity=payload.quantity,
            price=payload.price,
            total_amount=(
                payload.total_amount
                if payload.total_amount is not None
                else round(payload.quantity * payload.price, 4)
            ),
            executed_at=payload.executed_at or now,
            notes=payload.notes,
            portfolio_order_id=payload.portfolio_order_id,
            created_at=now,
            updated_at=now,
        )
        await self.collection.insert_one(tx.model_dump())
        return tx

    async def get(self, transaction_id: str) -> UserTransaction | None:
        d = await self.collection.find_one({"transaction_id": transaction_id})
        return UserTransaction(**d) if d else None

    async def list_recent(
        self, symbol: str | None = None, limit: int = 50
    ) -> list[UserTransaction]:
        items = [
            UserTransaction(**d)
            for d in self.collection.docs
            if symbol is None or d["symbol"] == symbol.upper()
        ]
        items.sort(key=lambda t: t.executed_at, reverse=True)
        return items[:limit]

    async def delete(self, transaction_id: str) -> bool:
        res = await self.collection.delete_many({"transaction_id": transaction_id})
        return bool(res.deleted_count > 0)

    async def delete_by_symbol(self, symbol: str) -> int:
        res = await self.collection.delete_many({"symbol": symbol.upper()})
        return int(res.deleted_count)


def _dummy_request() -> Request:
    app = MagicMock()
    app.state = MagicMock()
    app.state.data_manager = None
    scope: dict[str, Any] = {
        "type": "http",
        "method": "POST",
        "path": "/api/portfolio/test",
        "headers": [],
        "query_string": b"",
        "client": ("127.0.0.1", 12345),
        "app": app,
    }
    return Request(scope)


def test_r6_p0_1_rejects_future_executed_at_on_create_and_update() -> None:
    """Executed ledger must reject future dates on both POST and PATCH."""
    five_days_ahead = datetime.now(UTC) + timedelta(days=5)
    with pytest.raises(ValidationError, match="future"):
        UserTransactionCreate(
            symbol="IBM",
            side="buy",
            quantity=3,
            price=110.0,
            executed_at=five_days_ahead,
        )

    with pytest.raises(ValidationError, match="future"):
        UserTransactionUpdate(executed_at=five_days_ahead)

    # Past and minor clock-skew (+60s) timestamps remain valid
    minor_skew = datetime.now(UTC) + timedelta(seconds=60)
    ok_create = UserTransactionCreate(
        symbol="IBM", side="buy", quantity=3, price=110.0, executed_at=minor_skew
    )
    assert ok_create.executed_at is not None


@pytest.mark.asyncio
async def test_r6_p0_1_legacy_future_adjustment_does_not_contaminate_new_trades() -> None:
    """Even if a legacy DB had a future-dated adjustment, default-now trades NEVER
    shift to the future, and reconcile_ledger clamps the legacy future adjustment."""
    db = _FakeDB()
    h_repo = _InMemoryHoldingRepo(db)
    t_repo = _InMemoryTxRepo(db)
    req = _dummy_request()

    now = datetime.now(UTC)
    future_ts = now + timedelta(days=5)
    # Seed a legacy holding + a pre-R6 corrupted future adjustment (as in R6 P0-1)
    h = await h_repo.create(
        holding_create=HoldingCreate(symbol="IBM", quantity=3, avg_price=115.0)
    )
    await h_repo.append_adjustment(
        "IBM",
        kind="set_position",
        quantity=3.0,
        avg_price=115.0,
        recorded_at=future_ts,
        created_at=now - timedelta(minutes=2),
    )

    # 1. Reconciler detects and clamps the future adjustment with backup
    audit_before = await audit_ledger(h_repo, t_repo)
    assert audit_before["future_adjustments_count"] == 1

    rec = await reconcile_ledger(h_repo, t_repo, dry_run=False, reason="test_future")
    assert rec["applied"] is True
    assert rec["repaired_adjustments"] == 1
    assert rec["batch_id"] is not None

    # 2. Recording a default-now trade MUST stay at genuine now (never +5 days)
    tx = await create_user_transaction(
        req,
        UserTransactionCreate(symbol="IBM", side="buy", quantity=1, price=150.0),
        repo=t_repo,
        holding_repo=h_repo,
    )
    assert abs((tx.executed_at - datetime.now(UTC)).total_seconds()) < 10

    # 3. Manual PATCH also stays at genuine now (never pushed ahead)
    await update_holding(
        req,
        h.holding_id,
        HoldingUpdate(quantity=4.0, avg_price=125.0),
        holding_repo=h_repo,
        tx_repo=t_repo,
    )
    adjs = await h_repo.list_adjustments("IBM")
    for adj in adjs:
        assert adj["recorded_at"] <= datetime.now(UTC) + timedelta(seconds=10)


@pytest.mark.asyncio
async def test_r6_p0_2_three_version_upgrade_self_heals_idempotently_with_rollback() -> None:
    """Exact 3-version upgrade simulation (6221af9 -> d370236 -> R6):
    1. 6221af9 created AAPL 10 @ $100 (stored in holding_opening_lots).
    2. d370236 added manual +2 @ $160 and bought 1 @ $175, but bugged replay
       dropped the 10-share opening lot and persisted AAPL as 3 @ $165 ($495).
    3. R6 startup reconciler audits, backs up, heals AAPL to 13 @ $115 ($1495)
       WITHOUT any new user transaction; second run is 100% idempotent; rollback
       restores the exact pre-repair snapshot."""
    db = _FakeDB()
    h_repo = _InMemoryHoldingRepo(db)
    t_repo = _InMemoryTxRepo(db)

    t0 = datetime.now(UTC) - timedelta(hours=2)
    t1 = datetime.now(UTC) - timedelta(hours=1)
    # 6221af9 opening lot: 10 @ $100
    await h_repo.set_opening_lot("AAPL", 10.0, 100.0)
    # d370236 manual merge +2 @ $160
    await h_repo.append_adjustment(
        "AAPL", kind="add_manual", quantity=2.0, avg_price=160.0, recorded_at=t0
    )
    # d370236 BUY 1 @ $175
    await t_repo.create(
        UserTransactionCreate(
            symbol="AAPL", side="buy", quantity=1.0, price=175.0, executed_at=t1
        )
    )
    # d370236 corrupted holdings snapshot: 3 @ $165 ($495) instead of 13 @ $115 ($1495)
    corrupted = await h_repo.create(
        holding_create=HoldingCreate(symbol="AAPL", quantity=3.0, avg_price=165.0)
    )
    # Preserve quote column to ensure reconciler never wipes current_price
    db["holdings"].docs[0]["current_price"] = 210.0

    # Dry-run audit sees exact drift and mutates nothing
    dry = await audit_ledger(h_repo, t_repo)
    assert dry["drifted_count"] == 1
    assert dry["diffs"][0]["symbol"] == "AAPL"
    assert dry["diffs"][0]["current"]["quantity"] == pytest.approx(3.0)
    assert dry["diffs"][0]["expected"]["quantity"] == pytest.approx(13.0)
    assert dry["diffs"][0]["expected"]["cost_basis"] == pytest.approx(1495.0)
    still_corrupted = await h_repo.get(corrupted.holding_id)
    assert still_corrupted is not None and still_corrupted.quantity == 3.0

    # Apply reconciliation -> immediately heals to 13 @ $115 without any fake tx
    applied = await reconcile_ledger(
        h_repo, t_repo, dry_run=False, reason="startup_upgrade_reconcile"
    )
    assert applied["applied"] is True
    assert applied["repaired_holdings"] == 1
    batch_id = applied["batch_id"]
    assert batch_id is not None

    healed = await h_repo.get_by_symbol(symbol="AAPL")
    assert healed is not None
    assert healed.quantity == pytest.approx(13.0)
    assert healed.avg_price == pytest.approx(115.0)
    assert healed.cost_basis == pytest.approx(1495.0)
    assert healed.current_price == pytest.approx(210.0)

    # Idempotency: running reconcile a second time produces 0 diffs & 0 new backups
    backups_after_first = len(db[BACKUP_COLLECTION].docs)
    second = await reconcile_ledger(
        h_repo, t_repo, dry_run=False, reason="startup_upgrade_reconcile"
    )
    assert second["applied"] is False
    assert second["drifted_count"] == 0
    assert len(db[BACKUP_COLLECTION].docs) == backups_after_first

    # Rollback restores exact pre-repair snapshot
    rb = await rollback_reconciliation(h_repo, batch_id)
    assert rb["rolled_back"] is True
    assert rb["restored_holdings"] == 1
    restored = await h_repo.get_by_symbol(symbol="AAPL")
    assert restored is not None
    assert restored.quantity == pytest.approx(3.0)
    assert restored.avg_price == pytest.approx(165.0)


@pytest.mark.asyncio
async def test_r6_p1_delete_impact_and_full_cascade_cleanup() -> None:
    """Delete impact reports exact tx & adjustment counts; delete_holding clears
    ALL 4 collections so re-creating the symbol has zero ghost adjustments."""
    db = _FakeDB()
    h_repo = _InMemoryHoldingRepo(db)
    t_repo = _InMemoryTxRepo(db)
    req = _dummy_request()

    created = await create_or_merge_holding(
        req,
        HoldingCreate(symbol="MSFT", quantity=2.0, avg_price=300.0),
        holding_repo=h_repo,
        tx_repo=t_repo,
    )
    await create_user_transaction(
        req,
        UserTransactionCreate(symbol="MSFT", side="buy", quantity=2.0, price=320.0),
        repo=t_repo,
        holding_repo=h_repo,
    )

    impact = await get_holding_delete_impact(
        req, created.holding_id, holding_repo=h_repo, tx_repo=t_repo
    )
    assert impact["symbol"] == "MSFT"
    assert impact["transaction_count"] == 1
    assert impact["adjustment_count"] == 1

    await delete_holding(req, created.holding_id, holding_repo=h_repo, tx_repo=t_repo)
    assert await h_repo.get_by_symbol(symbol="MSFT") is None
    assert await t_repo.list_recent(symbol="MSFT") == []
    assert await h_repo.list_adjustments("MSFT") == []
    assert await h_repo.get_opening_lot("MSFT") is None


@pytest.mark.asyncio
async def test_r6_sellable_at_reports_exact_historical_share_count() -> None:
    """get_sellable_at replays up to the requested timestamp accurately."""
    db = _FakeDB()
    h_repo = _InMemoryHoldingRepo(db)
    t_repo = _InMemoryTxRepo(db)
    req = _dummy_request()

    t1 = datetime.now(UTC) - timedelta(minutes=10)
    t2 = datetime.now(UTC) - timedelta(minutes=5)
    t3 = datetime.now(UTC) - timedelta(minutes=2)

    await create_user_transaction(
        req,
        UserTransactionCreate(
            symbol="NVDA", side="buy", quantity=10.0, price=100.0, executed_at=t1
        ),
        repo=t_repo,
        holding_repo=h_repo,
    )
    await create_user_transaction(
        req,
        UserTransactionCreate(
            symbol="NVDA", side="buy", quantity=5.0, price=120.0, executed_at=t3
        ),
        repo=t_repo,
        holding_repo=h_repo,
    )

    at_t2 = await get_sellable_at(
        req, symbol="NVDA", at=t2.isoformat(), repo=t_repo, holding_repo=h_repo
    )
    assert at_t2["sellable_shares"] == pytest.approx(10.0)

    at_now = await get_sellable_at(
        req,
        symbol="NVDA",
        at=datetime.now(UTC).isoformat(),
        repo=t_repo,
        holding_repo=h_repo,
    )
    assert at_now["sellable_shares"] == pytest.approx(15.0)
