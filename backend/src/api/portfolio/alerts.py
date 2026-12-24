"""Proactive Portfolio Anomaly Alerts API."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from ...database.mongodb import MongoDB
from ...services.portfolio_alerts import scan_portfolio_alerts
from ..dependencies.storage import get_mongodb

router = APIRouter()


@router.get("/alerts")
async def get_portfolio_alerts(
    request: Request,
    mongodb: MongoDB = Depends(get_mongodb),
) -> dict[str, Any]:
    """Return active zero-LLM-cost portfolio anomaly alerts."""
    dm = getattr(request.app.state, "data_manager", None)
    return await scan_portfolio_alerts(mongodb, data_manager=dm)


@router.post("/alerts/check")
async def check_portfolio_alerts(
    request: Request,
    mongodb: MongoDB = Depends(get_mongodb),
) -> dict[str, Any]:
    """Trigger an immediate re-scan of portfolio anomaly alerts."""
    dm = getattr(request.app.state, "data_manager", None)
    return await scan_portfolio_alerts(mongodb, data_manager=dm)
