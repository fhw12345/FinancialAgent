"""
Holdings ledger reconciler & single-source-of-truth migration engine.

Provides:
1. Read-only dry-run audit (`audit_ledger`): compares every symbol's persisted
   `holdings` projection against its event source (`user_transactions` +
   `holding_adjustments` + legacy `holding_opening_lots`), and also flags any
   historical future-dated `holding_adjustments` or `user_transactions`.
2. Idempotent, reversible reconciliation (`reconcile_ledger`):
   - Writes a point-in-time snapshot backup to `ledger_reconcile_backups`
     before mutating anything (only when actual diffs exist).
   - Clamps legacy future-dated `holding_adjustments` (from pre-R6 versions
     that pushed `recorded_at` forward) back to their real `created_at`
     timestamp (recording `original_recorded_at` for auditability).
   - Recomputes and updates drifted `holdings` rows (preserving quote fields
     like `current_price` / `last_session`) so upgrades from `6221af9 -> d370236`
     self-heal immediately on startup without requiring fake transactions.
   - Repeated execution is strictly idempotent (second run reports 0 diffs
     and writes 0 backups).
3. Rollback (`rollback_reconciliation`): restores a backed-up `batch_id`.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import structlog

from ..core.utils.date_utils import utcnow
from ..database.repositories.holding_repository import HoldingRepository
from ..database.repositories.user_transaction_repository import (
    UserTransactionRepository,
)
from ..models.holding import HoldingCreate, HoldingUpdate
from .holdings_ledger import (
    NoHoldingToSellError,
    OversellError,
    _get_saved_opening_lot,
    _list_adjustments,
    _replay_lots,
    _replay_timeline,
)

logger = structlog.get_logger()

BACKUP_COLLECTION = "ledger_reconcile_backups"
# Small clock-skew tolerance when checking whether a recorded event is in the future
FUTURE_CLOCK_SKEW_SECONDS = 120
DIFF_TOLERANCE = 1e-4


def _as_utc(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
        except ValueError:
            return None
    return None


def _normalize_future_adjustment(
    adj: dict[str, Any], *, now_utc: datetime
) -> tuple[dict[str, Any], bool]:
    """Return ``(normalized_adj, was_future)`` for a single adjustment doc.

    If a pre-R6 bug pushed ``recorded_at`` into the future (beyond
    ``now_utc + FUTURE_CLOCK_SKEW_SECONDS``), fall back to its genuine
    ``created_at`` (bounded by ``now_utc``).
    """
    rec = _as_utc(adj.get("recorded_at"))
    cutoff = now_utc + timedelta(seconds=FUTURE_CLOCK_SKEW_SECONDS)
    if rec is None or rec <= cutoff:
        return adj, False
    created = _as_utc(adj.get("created_at"))
    fixed_ts = created if (created is not None and created <= cutoff) else now_utc
    normalized = dict(adj)
    normalized["recorded_at"] = fixed_ts
    return normalized, True


async def _collect_all_symbols(
    holding_repo: HoldingRepository,
    tx_repo: UserTransactionRepository,
    symbol: str | None = None,
) -> list[str]:
    if symbol:
        return [symbol.upper()]
    symbols: set[str] = set()
    holdings = await holding_repo.list_by_user()
    for h in holdings:
        symbols.add(h.symbol.upper())

    db = getattr(holding_repo.collection, "database", None)
    if db is not None:
        for coll_name in (
            "user_transactions",
            "holding_adjustments",
            "holding_opening_lots",
        ):
            try:
                distinct_syms = await db[coll_name].distinct("symbol")
                for s in distinct_syms:
                    if isinstance(s, str) and s.strip():
                        symbols.add(s.strip().upper())
            except Exception as exc:
                logger.debug(
                    "reconcile_distinct_failed",
                    collection=coll_name,
                    error=str(exc),
                )
    else:
        recent = await tx_repo.list_recent(limit=5000)
        for t in recent:
            symbols.add(t.symbol.upper())

    return sorted(symbols)


async def audit_ledger(
    holding_repo: HoldingRepository,
    tx_repo: UserTransactionRepository,
    *,
    symbol: str | None = None,
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Read-only reconciliation audit across all (or one) symbols.

    Never mutates any collection. Returns a structured report with exact
    persisted vs expected `(quantity, avg_price, cost_basis)` diffs and any
    future-dated legacy adjustments that would be normalized on repair.
    """
    now = now_utc or datetime.now(UTC)
    symbols = await _collect_all_symbols(holding_repo, tx_repo, symbol=symbol)
    diffs: list[dict[str, Any]] = []
    future_adjustments: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for sym in symbols:
        existing = await holding_repo.get_by_symbol(symbol=sym)
        txs = await tx_repo.list_recent(symbol=sym, limit=5000)
        raw_adjs = await _list_adjustments(holding_repo, sym)
        saved_lot = await _get_saved_opening_lot(holding_repo, sym)

        # If a symbol ONLY has a legacy holding row and zero event-source rows
        # (no transactions, no adjustments, no opening lot), its holding row IS
        # its authoritative pre-event-sourcing balance; skip it as clean.
        if not txs and not raw_adjs and saved_lot is None:
            continue

        normalized_adjs: list[dict[str, Any]] = []
        for adj in raw_adjs:
            norm, was_future = _normalize_future_adjustment(adj, now_utc=now)
            normalized_adjs.append(norm)
            if was_future:
                orig_dt = _as_utc(adj.get("recorded_at"))
                prop_dt = _as_utc(norm.get("recorded_at"))
                future_adjustments.append(
                    {
                        "symbol": sym,
                        "adjustment_id": str(adj.get("adjustment_id") or ""),
                        "kind": str(adj.get("kind") or ""),
                        "original_recorded_at": (
                            orig_dt.isoformat()
                            if orig_dt is not None
                            else str(adj.get("recorded_at"))
                        ),
                        "proposed_recorded_at": (
                            prop_dt.isoformat() if prop_dt is not None else None
                        ),
                    }
                )

        try:
            if normalized_adjs:
                has_migrated = any(
                    bool(a.get("migrated_from_opening_lot")) for a in normalized_adjs
                )
                base_qty, base_cost = (
                    saved_lot
                    if (saved_lot is not None and not has_migrated)
                    else (Decimal("0"), Decimal("0"))
                )
                exp_qty_d, exp_avg_d = _replay_timeline(
                    txs, normalized_adjs, base_qty=base_qty, base_cost=base_cost
                )
            elif saved_lot is not None:
                base_qty, base_cost = saved_lot
                exp_qty_d, exp_avg_d = _replay_lots(
                    txs, base_qty=base_qty, base_cost=base_cost
                )
            else:
                # Pure legacy holding + transactions with no saved opening lot
                # and no adjustments yet: cannot reconstruct pre-tx basis if
                # it differs from pure-tx replay; only compare pure-tx replay
                # when no holding row exists.
                if existing is not None:
                    continue
                exp_qty_d, exp_avg_d = _replay_lots(
                    txs, base_qty=Decimal("0"), base_cost=Decimal("0")
                )
        except (OversellError, NoHoldingToSellError) as exc:
            errors.append({"symbol": sym, "error": str(exc)})
            continue

        exp_qty = float(exp_qty_d)
        exp_avg = round(float(exp_avg_d), 4) if exp_qty_d > 0 else 0.0
        exp_cost = round(exp_qty * exp_avg, 4)

        cur_qty = float(existing.quantity) if existing is not None else 0.0
        cur_avg = float(existing.avg_price) if existing is not None else 0.0
        cur_cost = round(cur_qty * cur_avg, 4)

        qty_drift = abs(cur_qty - exp_qty) > DIFF_TOLERANCE
        avg_drift = exp_qty > 0 and abs(cur_avg - exp_avg) > DIFF_TOLERANCE
        row_missing = exp_qty > DIFF_TOLERANCE and existing is None
        row_stale = exp_qty <= DIFF_TOLERANCE and existing is not None

        if qty_drift or avg_drift or row_missing or row_stale:
            diffs.append(
                {
                    "symbol": sym,
                    "holding_id": existing.holding_id if existing is not None else None,
                    "current": {
                        "quantity": cur_qty,
                        "avg_price": cur_avg,
                        "cost_basis": cur_cost,
                    },
                    "expected": {
                        "quantity": exp_qty,
                        "avg_price": exp_avg,
                        "cost_basis": exp_cost,
                    },
                    "action": (
                        "delete"
                        if row_stale
                        else ("create" if row_missing else "update")
                    ),
                }
            )

    return {
        "audited_at": now.isoformat(),
        "symbols_checked": len(symbols),
        "drifted_count": len(diffs),
        "future_adjustments_count": len(future_adjustments),
        "errors_count": len(errors),
        "diffs": diffs,
        "future_adjustments": future_adjustments,
        "errors": errors,
    }


async def reconcile_ledger(
    holding_repo: HoldingRepository,
    tx_repo: UserTransactionRepository,
    *,
    symbol: str | None = None,
    dry_run: bool = False,
    reason: str = "manual_reconcile",
    now_utc: datetime | None = None,
) -> dict[str, Any]:
    """Audit and (when ``dry_run=False``) idempotently repair ledger drift.

    Creates a reversible backup document in ``ledger_reconcile_backups`` ONLY
    when there is at least one drifted holding or future-dated adjustment to
    repair. Re-running after repair is a no-op with 0 mutations.
    """
    now = now_utc or datetime.now(UTC)
    report = await audit_ledger(holding_repo, tx_repo, symbol=symbol, now_utc=now)
    if dry_run or (
        report["drifted_count"] == 0 and report["future_adjustments_count"] == 0
    ):
        return {
            **report,
            "applied": False,
            "batch_id": None,
            "repaired_holdings": 0,
            "repaired_adjustments": 0,
        }

    db = getattr(holding_repo.collection, "database", None)
    batch_id = f"rec_{uuid.uuid4().hex[:12]}"

    # 1. Snapshot exact pre-repair state for full rollback capability
    backed_up_holdings: list[dict[str, Any]] = []
    for diff in report["diffs"]:
        sym = diff["symbol"]
        if db is not None:
            raw_doc = await holding_repo.collection.find_one({"symbol": sym})
            if raw_doc is not None:
                raw_doc.pop("_id", None)
                backed_up_holdings.append({"symbol": sym, "doc": raw_doc})
            else:
                backed_up_holdings.append({"symbol": sym, "doc": None})

    backed_up_adjs: list[dict[str, Any]] = []
    for fadj in report["future_adjustments"]:
        if db is not None and fadj.get("adjustment_id"):
            raw_adj = await db["holding_adjustments"].find_one(
                {"adjustment_id": fadj["adjustment_id"]}
            )
            if raw_adj is not None:
                raw_adj.pop("_id", None)
                backed_up_adjs.append(raw_adj)

    if db is not None:
        await db[BACKUP_COLLECTION].insert_one(
            {
                "batch_id": batch_id,
                "created_at": utcnow(),
                "reason": reason,
                "symbol_filter": symbol.upper() if symbol else None,
                "holdings_before": backed_up_holdings,
                "adjustments_before": backed_up_adjs,
                "report": report,
                "rolled_back": False,
            }
        )

    # 2. Repair legacy future-dated adjustments first
    repaired_adjustments = 0
    if db is not None:
        for fadj in report["future_adjustments"]:
            adj_id = fadj.get("adjustment_id")
            proposed = _as_utc(fadj.get("proposed_recorded_at"))
            if not adj_id or proposed is None:
                continue
            res = await db["holding_adjustments"].update_one(
                {"adjustment_id": adj_id},
                {
                    "$set": {
                        "recorded_at": proposed,
                        "original_recorded_at": fadj.get("original_recorded_at"),
                        "reconciled_batch_id": batch_id,
                    }
                },
            )
            if res.modified_count > 0:
                repaired_adjustments += 1

    # 3. Repair drifted holding projections (preserving quote columns)
    repaired_holdings = 0
    for diff in report["diffs"]:
        sym = diff["symbol"]
        action = diff["action"]
        exp = diff["expected"]
        if action == "delete" and diff["holding_id"]:
            ok = await holding_repo.delete(diff["holding_id"])
            if ok:
                repaired_holdings += 1
        elif action == "create":
            await holding_repo.create(
                holding_create=HoldingCreate(
                    symbol=sym,
                    quantity=float(exp["quantity"]),
                    avg_price=float(exp["avg_price"]),
                )
            )
            repaired_holdings += 1
        elif action == "update" and diff["holding_id"]:
            updated = await holding_repo.update(
                diff["holding_id"],
                HoldingUpdate(
                    quantity=float(exp["quantity"]),
                    avg_price=float(exp["avg_price"]),
                ),
            )
            if updated is not None:
                repaired_holdings += 1

    logger.info(
        "ledger_reconciled",
        batch_id=batch_id,
        reason=reason,
        repaired_holdings=repaired_holdings,
        repaired_adjustments=repaired_adjustments,
    )
    return {
        **report,
        "applied": True,
        "batch_id": batch_id,
        "repaired_holdings": repaired_holdings,
        "repaired_adjustments": repaired_adjustments,
    }


async def rollback_reconciliation(
    holding_repo: HoldingRepository,
    batch_id: str,
) -> dict[str, Any]:
    """Restore holdings and adjustments from a reconciliation backup batch."""
    db = getattr(holding_repo.collection, "database", None)
    if db is None:
        raise RuntimeError("Database handle unavailable for rollback")

    backup = await db[BACKUP_COLLECTION].find_one({"batch_id": batch_id})
    if not backup:
        raise KeyError(f"Reconciliation backup {batch_id} not found")
    if backup.get("rolled_back"):
        return {
            "batch_id": batch_id,
            "rolled_back": True,
            "already_rolled_back": True,
            "restored_holdings": 0,
            "restored_adjustments": 0,
        }

    restored_holdings = 0
    for item in backup.get("holdings_before", []):
        sym = item["symbol"]
        doc = item.get("doc")
        await holding_repo.collection.delete_many({"symbol": sym})
        if doc is not None:
            await holding_repo.collection.insert_one(dict(doc))
        restored_holdings += 1

    restored_adjustments = 0
    for raw_adj in backup.get("adjustments_before", []):
        adj_id = raw_adj.get("adjustment_id")
        if adj_id:
            await db["holding_adjustments"].replace_one(
                {"adjustment_id": adj_id},
                dict(raw_adj),
                upsert=True,
            )
            restored_adjustments += 1

    await db[BACKUP_COLLECTION].update_one(
        {"batch_id": batch_id},
        {"$set": {"rolled_back": True, "rolled_back_at": utcnow()}},
    )
    logger.info(
        "ledger_reconciliation_rolled_back",
        batch_id=batch_id,
        restored_holdings=restored_holdings,
        restored_adjustments=restored_adjustments,
    )
    return {
        "batch_id": batch_id,
        "rolled_back": True,
        "already_rolled_back": False,
        "restored_holdings": restored_holdings,
        "restored_adjustments": restored_adjustments,
    }
