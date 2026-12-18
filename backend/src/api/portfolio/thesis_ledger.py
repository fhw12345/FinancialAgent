"""Read endpoint for persisted Deep Research Thesis Ledger entries."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query

from ...database.mongodb import MongoDB
from ...services.thesis_ledger import ThesisLedgerService
from ..dependencies.storage import get_mongodb

router = APIRouter()


@router.get("/thesis-ledger")
async def list_thesis_ledger(
    symbol: str | None = Query(default=None, description="Optional US ticker filter"),
    limit: int = Query(default=20, ge=1, le=100),
    mongodb: MongoDB = Depends(get_mongodb),
) -> dict[str, Any]:
    """Return recent Deep Research thesis records (newest first)."""
    entries = await ThesisLedgerService(mongodb).get_recent(symbol=symbol, limit=limit)
    return {
        "entries": [entry.model_dump(mode="json") for entry in entries],
        "count": len(entries),
    }
