"""Local Run Trace & Cost Observability API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from ..services.run_trace import get_run_trace, list_run_traces

router = APIRouter(prefix="/api/traces", tags=["traces"])


@router.get("")
async def get_traces(
    request: Request,
    limit: int = Query(default=30, ge=1, le=100),
    entry_point: str | None = Query(default=None, max_length=64),
) -> dict[str, Any]:
    """Return recent agent run traces and aggregate cost/latency KPIs."""
    mongodb = getattr(request.app.state, "mongodb", None)
    return await list_run_traces(mongodb, limit=limit, entry_point=entry_point)


@router.get("/{run_id}")
async def get_trace_detail(run_id: str, request: Request) -> dict[str, Any]:
    """Return full LLM & tool waterfall spans for a single agent run."""
    mongodb = getattr(request.app.state, "mongodb", None)
    doc = await get_run_trace(mongodb, run_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Trace not found")
    return doc
