"""
Portfolio analysis admin endpoints:
- GET/PUT /api/admin/portfolio/settings  — user-set cash + risk + max position
- POST    /api/admin/portfolio/trigger-analysis?flow=holdings|picks
- GET     /api/admin/portfolio/status/{run_id}
- GET     /api/admin/portfolio/universe/sectors

Background tasks live in-process via FastAPI BackgroundTasks. Per-button
idempotency: re-trigger of the same flow while it's running returns the
existing run doc (no second task spawned).
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ValidationError

from ..core.utils.date_utils import utcnow
from ..data.sector_universe import list_sectors
from ..database.mongodb import MongoDB
from ..database.repositories.agent_run_repository import AgentRunRepository
from ..models.agent_run import AgentRun
from ..models.portfolio_analysis import (
    AnalysisRun,
    PortfolioSettings,
    PortfolioSettingsUpdate,
)
from ..services.agent_run_service import PORTFOLIO_RUN_LEASE, AgentRunService
from ..services.decision_policy.control import mutation
from .dependencies.rate_limit import limiter
from .dependencies.run_deps import (
    get_agent_run_repository,
    get_agent_run_service,
)
from .dependencies.storage import get_mongodb

logger = structlog.get_logger()

router = APIRouter(prefix="/api/admin/portfolio", tags=["portfolio-admin"])


# ---------- Settings ----------


@router.get("/settings", response_model=PortfolioSettings | None)
@limiter.limit("60/minute")
async def get_settings(
    request: Request, mongodb: MongoDB = Depends(get_mongodb)
) -> PortfolioSettings | None:
    doc = await mongodb.get_collection("user_settings").find_one({})
    if not doc:
        return None
    doc.pop("_id", None)
    try:
        return PortfolioSettings(**doc)
    except ValidationError:
        # Stored doc is partial / invalid — surface as "unset" so frontend
        # disables buttons until user resaves.
        logger.warning("user_settings_invalid_in_db", doc=doc)
        return None


@router.put("/settings", response_model=PortfolioSettings)
@limiter.limit("60/minute")
async def put_settings(
    request: Request,
    payload: PortfolioSettingsUpdate,
    mongodb: MongoDB = Depends(get_mongodb),
) -> PortfolioSettings:
    # Strict: all fields required at PUT (PRD: ALL REQUIRED, no defaults).
    if (
        payload.cash_balance is None
        or payload.risk_tolerance is None
        or payload.max_position_pct is None
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="cash_balance, risk_tolerance, max_position_pct are all required",
        )
    try:
        validated = PortfolioSettings(
            cash_balance=payload.cash_balance,
            risk_tolerance=payload.risk_tolerance,
            max_position_pct=payload.max_position_pct,
        )
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=e.errors()
        ) from e
    async with mutation(mongodb):
        await mongodb.get_collection("user_settings").replace_one(
            {}, validated.model_dump(), upsert=True
        )
    return validated


# ---------- Universe sectors ----------


@router.get("/universe/sectors")
@limiter.limit("60/minute")
async def get_universe_sectors(request: Request) -> dict[str, Any]:
    """Return localized sectors, sub-industries, counts, and curated themes."""
    from ..data.sector_labels import (
        CURATED_THEMES,
        INDUSTRY_LABELS_ZH,
        SECTOR_LABELS_ZH,
    )
    from ..data.sector_universe import load_universe

    by_sector = list_sectors()
    sector_counts: dict[str, int] = {}
    industry_counts: dict[str, int] = {}
    for row in load_universe():
        sector_counts[row.sector] = sector_counts.get(row.sector, 0) + 1
        industry_counts[row.industry] = industry_counts.get(row.industry, 0) + 1

    return {
        "sectors": list(by_sector.keys()),
        "industries_by_sector": by_sector,
        "sector_labels_zh": SECTOR_LABELS_ZH,
        "industry_labels_zh": INDUSTRY_LABELS_ZH,
        "sector_counts": sector_counts,
        "industry_counts": industry_counts,
        "themes": CURATED_THEMES,
    }


# ---------- Trigger + status ----------


class TriggerRequest(BaseModel):
    sectors: list[str] | None = None  # optional when industries supplied
    industries: list[str] | None = None  # optional sub-industry / theme filter
    strategy: str | None = None  # "balanced" | "momentum" | "pullback"
    exclude_holdings: bool = False  # optionally skip symbols already held
    rotate_recent: bool = False  # skip recently screened picks to surface fresh names
    language: str | None = None  # optional preferred output language ("zh-CN" | "en")


async def _get_legacy_run(mongodb: MongoDB, run_id: str) -> AnalysisRun | None:
    collection = mongodb.get_collection("analysis_runs")
    now = utcnow()
    await collection.update_one(
        {
            "run_id": run_id,
            "status": "running",
            "started_at": {"$lte": now - PORTFOLIO_RUN_LEASE},
        },
        {
            "$set": {
                "status": "error",
                "finished_at": now,
                "message": "Legacy run lease expired before completion",
            }
        },
    )
    doc = await collection.find_one({"run_id": run_id})
    if not doc:
        return None
    doc.pop("_id", None)
    try:
        return AnalysisRun(**doc)
    except ValidationError:
        return None


def _to_analysis_run(run: AgentRun) -> AnalysisRun:
    status_map = {
        "pending": "pending",
        "running": "running",
        "waiting_for_input": "running",
        "completed": "done",
        "failed": "error",
        "cancelled": "error",
    }
    return AnalysisRun(
        run_id=run.portfolio_key or run.run_id,
        agent_run_id=run.run_id,
        status=status_map[run.status],
        started_at=run.started_at,
        finished_at=run.finished_at,
        message=run.metadata.get("message") or run.error_message,
        result_count=run.metadata.get("result_count"),
        sectors=run.metadata.get("sectors"),
    )


async def _run_holdings_flow(
    run_service: AgentRunService,
    run_id: str,
    app: Any,
    settings: PortfolioSettings,
    language: str | None = None,
) -> None:
    from ..agent.portfolio.flows import run_analyze_holdings

    try:
        running = await run_service.transition_portfolio(
            run_id,
            status="running",
        )
        if running is None:
            raise RuntimeError("Could not transition holdings run to running")
        from ..services.decision_policy.context import assessment_run

        with assessment_run(run_id):
            result = await run_analyze_holdings(app, settings, language=language)
        if result.get("research_failed"):
            await run_service.transition_portfolio(
                run_id,
                status="failed",
                error_code="HOLDINGS_RESEARCH_EMPTY",
                error_message=str(result.get("message") or "Research failed"),
                metadata={
                    "message": result.get("message"),
                    "result_count": result.get("result_count"),
                },
            )
            return
        await run_service.transition_portfolio(
            run_id,
            status="completed",
            metadata={
                "message": result.get("message"),
                "result_count": result.get("result_count"),
            },
        )
    except Exception as e:
        logger.error("holdings_flow_failed", error=str(e))
        from ..services.portfolio_progress import portfolio_progress_hub

        portfolio_progress_hub.finish_run(
            "holdings", status="error", message=f"{type(e).__name__}: {str(e)[:200]}"
        )
        await run_service.transition_portfolio(
            run_id,
            status="failed",
            error_code="HOLDINGS_FLOW_ERROR",
            error_message=f"{type(e).__name__}: {str(e)[:200]}",
        )


async def _run_picks_flow(
    run_service: AgentRunService,
    run_id: str,
    app: Any,
    settings: PortfolioSettings,
    sectors: list[str],
    language: str | None = None,
    *,
    industries: list[str] | None = None,
    strategy: str | None = None,
    exclude_holdings: bool = False,
    rotate_recent: bool = False,
) -> None:
    from ..agent.portfolio.flows import run_today_picks

    try:
        running = await run_service.transition_portfolio(
            run_id,
            status="running",
        )
        if running is None:
            raise RuntimeError("Could not transition picks run to running")
        from ..services.decision_policy.context import assessment_run

        with assessment_run(run_id):
            result = await run_today_picks(
                app,
                settings,
                sectors,
                language=language,
                industries=industries,
                strategy=strategy,
                exclude_holdings=exclude_holdings,
                rotate_recent=rotate_recent,
            )
        if result.get("research_failed"):
            await run_service.transition_portfolio(
                run_id,
                status="failed",
                error_code="PICKS_RESEARCH_EMPTY",
                error_message=str(result.get("message") or "Picks research failed"),
                metadata={
                    "message": result.get("message"),
                    "result_count": result.get("result_count"),
                    "sectors": sectors,
                },
            )
            return
        await run_service.transition_portfolio(
            run_id,
            status="completed",
            metadata={
                "message": result.get("message"),
                "result_count": result.get("result_count"),
                "sectors": sectors,
            },
        )
    except Exception as e:
        logger.error("picks_flow_failed", error=str(e))
        from ..services.portfolio_progress import portfolio_progress_hub

        portfolio_progress_hub.finish_run(
            "picks", status="error", message=f"{type(e).__name__}: {str(e)[:200]}"
        )
        await run_service.transition_portfolio(
            run_id,
            status="failed",
            error_code="PICKS_FLOW_ERROR",
            error_message=f"{type(e).__name__}: {str(e)[:200]}",
            metadata={"sectors": sectors},
        )


async def _run_single_symbol_flow(
    run_service: AgentRunService,
    run_id: str,
    app: Any,
    settings: PortfolioSettings,
    symbol: str,
    language: str | None = None,
) -> None:
    """W2.1+W2.2 background runner for the unified single-symbol flow."""
    from ..agent.portfolio.flows import run_single_symbol

    try:
        running = await run_service.transition_portfolio(
            run_id,
            status="running",
        )
        if running is None:
            raise RuntimeError("Could not transition symbol run to running")
        from ..services.decision_policy.context import assessment_run

        with assessment_run(run_id):
            result = await run_single_symbol(app, symbol, settings, language=language)
        if result.get("research_failed"):
            await run_service.transition_portfolio(
                run_id,
                status="failed",
                error_code="SINGLE_SYMBOL_RESEARCH_EMPTY",
                error_message=str(result.get("message") or "Research failed"),
                metadata={
                    "message": result.get("message"),
                    "result_count": result.get("result_count"),
                },
            )
            return
        await run_service.transition_portfolio(
            run_id,
            status="completed",
            metadata={
                "message": result.get("message"),
                "result_count": result.get("result_count"),
            },
        )
    except Exception as e:
        logger.error("single_symbol_flow_failed", symbol=symbol, error=str(e))
        from ..services.portfolio_progress import portfolio_progress_hub

        portfolio_progress_hub.finish_run(
            f"single_{symbol}",
            status="error",
            message=f"{type(e).__name__}: {str(e)[:200]}",
        )
        await run_service.transition_portfolio(
            run_id,
            status="failed",
            error_code="SINGLE_SYMBOL_FLOW_ERROR",
            error_message=f"{type(e).__name__}: {str(e)[:200]}",
        )


@router.post("/trigger-analysis", response_model=AnalysisRun)
@limiter.limit("30/minute")
async def trigger_analysis(
    request: Request,
    background_tasks: BackgroundTasks,
    flow: str,  # query param: 'holdings' | 'picks' | 'single_symbol'
    symbol: str | None = None,  # required when flow='single_symbol'
    payload: TriggerRequest | None = None,
    mongodb: MongoDB = Depends(get_mongodb),
    run_repository: AgentRunRepository = Depends(get_agent_run_repository),
    run_service: AgentRunService = Depends(get_agent_run_service),
) -> AnalysisRun:
    if flow not in ("holdings", "picks", "single_symbol"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="flow must be 'holdings', 'picks', or 'single_symbol'",
        )
    normalized_symbol = symbol.strip().upper() if symbol else None
    if flow == "single_symbol":
        if not normalized_symbol:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="single_symbol flow requires ?symbol=TICKER",
            )

    # Idempotency: per-flow run id (single_symbol gets a per-symbol id so two
    # different symbols can run concurrently)
    run_key = f"single_{normalized_symbol}" if flow == "single_symbol" else flow
    legacy = await _get_legacy_run(mongodb, run_key)
    if legacy is not None and legacy.status == "running":
        return legacy

    # Settings must be saved
    settings_doc = await mongodb.get_collection("user_settings").find_one({})
    if not settings_doc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Save portfolio settings (cash, risk, max position) before triggering analysis",
        )
    settings_doc.pop("_id", None)
    try:
        settings = PortfolioSettings(**settings_doc)
    except ValidationError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Settings invalid: {e}",
        ) from e

    metadata = {"sectors": (payload.sectors if (flow == "picks" and payload) else None)}
    run, created = await run_service.create_portfolio_run(
        portfolio_key=run_key,
        metadata={key: value for key, value in metadata.items() if value is not None},
    )
    if not created:
        return _to_analysis_run(run)

    # Immediately clear prior run's buffered progress events for this run_key
    # before returning HTTP 200 so the frontend never sees stale symbols/clock
    # from the previous run while the background task is warming up.
    from ..services.portfolio_progress import portfolio_progress_hub

    portfolio_progress_hub.start_run(run_key, run.run_id, [])

    req_language = payload.language if payload else None
    if flow == "picks":
        sectors = (payload.sectors if payload else None) or []
        industries = (payload.industries if payload else None) or []
        strategy = payload.strategy if payload else None
        exclude_holdings = bool(payload.exclude_holdings) if payload else False
        rotate_recent = bool(payload.rotate_recent) if payload else False
        background_tasks.add_task(
            _run_picks_flow,
            run_service,
            run.run_id,
            request.app,
            settings,
            sectors,
            req_language,
            industries=industries,
            strategy=strategy,
            exclude_holdings=exclude_holdings,
            rotate_recent=rotate_recent,
        )
    elif flow == "single_symbol":
        assert normalized_symbol is not None
        background_tasks.add_task(
            _run_single_symbol_flow,
            run_service,
            run.run_id,
            request.app,
            settings,
            normalized_symbol,
            req_language,
        )
    else:
        background_tasks.add_task(
            _run_holdings_flow,
            run_service,
            run.run_id,
            request.app,
            settings,
            req_language,
        )

    return _to_analysis_run(run)


@router.get("/status/{run_id}", response_model=AnalysisRun | None)
@limiter.limit("120/minute")
async def get_status(
    request: Request,
    run_id: str,
    mongodb: MongoDB = Depends(get_mongodb),
    run_repository: AgentRunRepository = Depends(get_agent_run_repository),
) -> AnalysisRun | None:
    if run_id not in ("holdings", "picks") and not run_id.startswith("single_"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="run_id must be 'holdings', 'picks', or 'single_<TICKER>'",
        )
    await run_repository.release_stale_portfolio_claim(run_id, now=utcnow())
    run = await run_repository.get_latest_by_portfolio_key(run_id)
    if run is not None:
        return _to_analysis_run(run)
    return await _get_legacy_run(mongodb, run_id)


@router.get("/progress/{run_id}")
@limiter.limit("120/minute")
async def get_progress_snapshot(
    request: Request,
    run_id: str,
) -> dict[str, Any]:
    """Return buffered progress events for a portfolio run (active or recently finished)."""
    if run_id not in ("holdings", "picks") and not run_id.startswith("single_"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="run_id must be 'holdings', 'picks', or 'single_<TICKER>'",
        )
    from ..services.portfolio_progress import portfolio_progress_hub

    return {"run_id": run_id, "events": portfolio_progress_hub.snapshot(run_id)}


@router.get("/stream/{run_id}")
async def stream_progress(
    request: Request,
    run_id: str,
) -> StreamingResponse:
    """Real-time SSE stream of step-by-step progress for a portfolio run."""
    if run_id not in ("holdings", "picks") and not run_id.startswith("single_"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="run_id must be 'holdings', 'picks', or 'single_<TICKER>'",
        )
    from ..services.portfolio_progress import portfolio_progress_hub

    async def _gen() -> AsyncGenerator[str, None]:
        queue = portfolio_progress_hub.subscribe(run_id)
        try:
            for item in portfolio_progress_hub.snapshot(run_id):
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
                if item.get("type") == "portfolio_done":
                    return
            while True:
                if await request.is_disconnected():
                    return
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
                if item.get("type") == "portfolio_done":
                    return
        finally:
            portfolio_progress_hub.unsubscribe(run_id, queue)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
