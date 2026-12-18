"""Thesis Ledger — persistent cross-session investment thesis memory.

Records every structured Deep Research verdict in MongoDB (`thesis_ledger`)
with its anchor price, action, conviction, risk level, key insight, scenario
targets, and top verified/contested concerns.

When the same US stock is analyzed again later, the ledger renders a concise
retrospective block showing:
- Prior thesis date, stance, conviction, and anchor price
- Actual realized price return since that call
- Key prior thesis takeaway & contested risks to explicitly re-evaluate
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import structlog
from pydantic import BaseModel, Field

logger = structlog.get_logger()

COLLECTION_NAME = "thesis_ledger"


class ThesisEntry(BaseModel):
    """Single persisted Deep Research thesis record."""

    thesis_id: str
    symbol: str
    run_id: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    action: str
    conviction: str
    risk_level: str
    anchor_price: float | None = None
    bear_target: float | None = None
    base_target: float | None = None
    bull_target: float | None = None
    key_insight: str
    key_concerns: list[str] = Field(default_factory=list)
    chat_id: str = ""
    message_id: str = ""


class ThesisLedgerService:
    """MongoDB-backed Thesis Ledger with deterministic retrospective rendering."""

    def __init__(self, database: Any) -> None:
        self._coll = database.get_collection(COLLECTION_NAME)

    async def record_verdict(
        self,
        *,
        symbol: str,
        run_id: str,
        verdict: dict[str, Any],
        anchor_price: float | None = None,
        bear_target: float | None = None,
        base_target: float | None = None,
        bull_target: float | None = None,
        chat_id: str = "",
        message_id: str = "",
    ) -> ThesisEntry | None:
        """Persist a structured Deep Research verdict (idempotent by run_id)."""
        action = str(verdict.get("action") or "").upper()
        if action not in {"BUY", "HOLD", "SELL"}:
            return None

        clean_symbol = symbol.strip().upper()
        concerns: list[str] = []
        for item in verdict.get("concern_assessments") or []:
            if not isinstance(item, dict):
                continue
            cid = str(item.get("concern_id") or "")
            status = str(item.get("assessment") or "")
            reason = str(item.get("reasoning") or "")[:180]
            if cid and reason:
                concerns.append(f"[{cid} · {status}] {reason}")

        entry = ThesisEntry(
            thesis_id=f"thesis_{run_id}",
            symbol=clean_symbol,
            run_id=run_id,
            action=action,
            conviction=str(verdict.get("conviction") or "MEDIUM").upper(),
            risk_level=str(verdict.get("risk_level") or "MODERATE").upper(),
            anchor_price=anchor_price,
            bear_target=bear_target,
            base_target=base_target,
            bull_target=bull_target,
            key_insight=str(verdict.get("key_insight") or "").strip()[:500],
            key_concerns=concerns[:5],
            chat_id=chat_id,
            message_id=message_id,
        )
        doc = entry.model_dump(mode="python")
        await self._coll.update_one(
            {"thesis_id": entry.thesis_id},
            {"$set": doc},
            upsert=True,
        )
        logger.info(
            "thesis_ledger_recorded",
            symbol=clean_symbol,
            run_id=run_id,
            action=entry.action,
            anchor_price=anchor_price,
        )
        return entry

    async def get_recent(
        self,
        symbol: str | None = None,
        *,
        limit: int = 5,
    ) -> list[ThesisEntry]:
        """Fetch most recent thesis entries, optionally filtered by symbol."""
        query: dict[str, Any] = {}
        if symbol:
            query["symbol"] = symbol.strip().upper()
        cursor = self._coll.find(query).sort("created_at", -1).limit(max(1, limit))
        docs = await cursor.to_list(length=max(1, limit))
        entries: list[ThesisEntry] = []
        for doc in docs:
            if not isinstance(doc, dict):
                continue
            cleaned = {k: v for k, v in doc.items() if k != "_id"}
            try:
                entries.append(ThesisEntry.model_validate(cleaned))
            except Exception as exc:
                logger.debug("thesis_ledger_parse_skipped", error=str(exc))
        return entries


def render_thesis_history_block(
    symbol: str,
    entries: list[ThesisEntry],
    *,
    current_price: float | None = None,
) -> str:
    """Render prior thesis memory + realized performance since prior calls."""
    if not entries:
        return ""

    clean_symbol = symbol.strip().upper()
    lines = [
        f"### Historical Thesis Ledger ({clean_symbol} · Prior Calls & Realized Drift)",
        "Explicitly evaluate whether prior thesis assumptions played out or broke, "
        "and explain what changed if your stance shifts:",
    ]
    for entry in entries[:3]:
        dt_str = (
            entry.created_at.strftime("%Y-%m-%d")
            if isinstance(entry.created_at, datetime)
            else str(entry.created_at)[:10]
        )
        perf_str = ""
        if (
            entry.anchor_price is not None
            and entry.anchor_price > 0
            and current_price is not None
            and current_price > 0
        ):
            pct = ((current_price - entry.anchor_price) / entry.anchor_price) * 100.0
            perf_str = (
                f" · Anchor ${entry.anchor_price:,.2f} -> Now ${current_price:,.2f} "
                f"({pct:+.1f}%)"
            )
        elif entry.anchor_price is not None and entry.anchor_price > 0:
            perf_str = f" · Anchor ${entry.anchor_price:,.2f}"

        target_str = ""
        if entry.bear_target and entry.base_target and entry.bull_target:
            target_str = (
                f" · Scenarios: Bear ${entry.bear_target:,.0f} / "
                f"Base ${entry.base_target:,.0f} / Bull ${entry.bull_target:,.0f}"
            )

        lines.append(
            f"- **[{dt_str}] {entry.action} ({entry.conviction} conviction, "
            f"{entry.risk_level} risk)**{perf_str}{target_str}"
        )
        if entry.key_insight:
            lines.append(f"  - Prior Key Insight: {entry.key_insight}")
        for concern in entry.key_concerns[:2]:
            lines.append(f"  - Prior Risk Check: {concern}")
    return "\n".join(lines)
