"""APIs for shared durable agent runs (read + cross-tab cancel)."""

from fastapi import APIRouter, Depends, HTTPException, Query

from ..database.repositories.agent_run_repository import AgentRunRepository
from ..models.agent_run import AgentRun
from ..services.agent_run_service import AgentRunService
from .chat.streaming.cancellation import request_active_run_cancel
from .dependencies.run_deps import get_agent_run_repository, get_agent_run_service

router = APIRouter(prefix="/api/runs", tags=["agent-runs"])


@router.get("/{run_id}", response_model=AgentRun)
async def get_run(
    run_id: str,
    repository: AgentRunRepository = Depends(get_agent_run_repository),
) -> AgentRun:
    run = await repository.get(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


@router.get("", response_model=list[AgentRun])
async def list_runs(
    chat_id: str = Query(..., min_length=1),
    limit: int = Query(20, ge=1, le=100),
    repository: AgentRunRepository = Depends(get_agent_run_repository),
) -> list[AgentRun]:
    return await repository.list_by_chat(chat_id, limit=limit)


@router.post("/{run_id}/cancel", response_model=AgentRun)
async def cancel_run(
    run_id: str,
    repository: AgentRunRepository = Depends(get_agent_run_repository),
    run_service: AgentRunService = Depends(get_agent_run_service),
) -> AgentRun:
    """Cancel an active agent run from any tab/client and return its latest state."""
    existing = await repository.get(run_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Run not found")
    request_active_run_cancel(run_id)
    if existing.status in ("pending", "running", "waiting_for_input"):
        cancelled = await run_service.cancel(
            run_id, cancel_reason="remote_tab_cancelled"
        )
        if cancelled is not None:
            return cancelled
    latest = await repository.get(run_id)
    return latest or existing
