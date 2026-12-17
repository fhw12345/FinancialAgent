"""Local-only API for configuring optional market data source API keys."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from ..services.data_sources import DataSourceId, get_data_sources_service
from .copilot import local_action, no_store
from .dependencies.rate_limit import limiter

router = APIRouter(
    prefix="/api/data-sources",
    tags=["data-sources"],
    dependencies=[Depends(no_store)],
)


class UpdateDataSourceKeyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str = Field(default="", max_length=512)


@router.get("/status")
async def get_status() -> dict[str, Any]:
    return get_data_sources_service().status()


@router.put("/{source_id}", dependencies=[Depends(local_action)])
@limiter.limit("30/minute")
async def configure_source(
    source_id: DataSourceId,
    body: UpdateDataSourceKeyRequest,
    request: Request,
) -> dict[str, Any]:
    svc = get_data_sources_service()
    result = svc.set_key(source_id, body.api_key)
    svc.apply_to_app(request.app)
    return result


@router.delete("/{source_id}", dependencies=[Depends(local_action)])
@limiter.limit("30/minute")
async def clear_source(
    source_id: DataSourceId,
    request: Request,
) -> dict[str, Any]:
    svc = get_data_sources_service()
    result = svc.set_key(source_id, "")
    svc.apply_to_app(request.app)
    return result


@router.post("/{source_id}/test", dependencies=[Depends(local_action)])
@limiter.limit("10/minute")
async def test_source(
    source_id: DataSourceId,
    request: Request,
) -> dict[str, Any]:
    return await get_data_sources_service().test_source(source_id)
