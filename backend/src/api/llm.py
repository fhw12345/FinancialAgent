"""Local-only unified LLM provider & role-routing control plane API.

Never returns plaintext API keys, OAuth tokens, or device codes.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from ..core.config import get_settings
from ..services.llm.circuit_breaker import get_circuit_breaker
from ..services.llm.service import get_llm_service
from ..services.llm.types import ModelTarget, ProviderId
from .copilot import local_action, no_store
from .dependencies.rate_limit import limiter

router = APIRouter(prefix="/api/llm", tags=["llm"], dependencies=[Depends(no_store)])


class ConfigureProviderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    api_key: str | None = Field(default=None, max_length=512)
    base_url: str | None = Field(default=None, max_length=512)
    manual_models: list[str] | None = Field(default=None, max_length=50)
    refresh: bool = True


class UpdateRoutingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_target: ModelTarget | None = None
    role_overrides: dict[str, ModelTarget] = Field(default_factory=dict, max_length=25)
    role_fallbacks: dict[str, list[ModelTarget]] | None = Field(
        default=None, max_length=25
    )
    expected_revision: int = Field(ge=0, strict=True)


class ProbeLLMRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: ProviderId | None = None
    model: str | None = Field(default=None, min_length=1, max_length=160)
    role: str = Field(default="simple_chat", min_length=1, max_length=80)


def public_llm_status() -> dict[str, Any]:
    settings = get_settings()
    mode = "ui" if settings.llm_provider == "unified" else "env"
    return get_llm_service().status(mode=mode, legacy_provider=settings.llm_provider)


@router.get("/status")
async def get_status() -> dict[str, Any]:
    return public_llm_status()


@router.post("/providers/{provider}/configure", dependencies=[Depends(local_action)])
@limiter.limit("20/minute")
async def configure_provider(
    provider: ProviderId, body: ConfigureProviderRequest, request: Request
) -> dict[str, Any]:
    await get_llm_service().configure_provider(
        provider,
        api_key=body.api_key,
        base_url=body.base_url,
        manual_models=body.manual_models,
        refresh=body.refresh,
    )
    return public_llm_status()


@router.post(
    "/providers/{provider}/models/refresh", dependencies=[Depends(local_action)]
)
@limiter.limit("20/minute")
async def refresh_provider_models(
    provider: ProviderId, request: Request
) -> dict[str, Any]:
    await get_llm_service().refresh_models(provider)
    return public_llm_status()


@router.post("/providers/{provider}/disconnect", dependencies=[Depends(local_action)])
async def disconnect_provider(provider: ProviderId) -> dict[str, Any]:
    get_llm_service().disconnect_provider(provider)
    return public_llm_status()


@router.put("/routing", dependencies=[Depends(local_action)])
@limiter.limit("20/minute")
async def update_routing(
    body: UpdateRoutingRequest, request: Request
) -> dict[str, Any]:
    await get_llm_service().update_routing(
        default_target=body.default_target,
        role_overrides=body.role_overrides,
        role_fallbacks=body.role_fallbacks,
        expected_revision=body.expected_revision,
    )
    return public_llm_status()


@router.post("/circuit-breakers/reset", dependencies=[Depends(local_action)])
async def reset_circuit_breakers(
    provider: ProviderId | None = None,
) -> dict[str, Any]:
    get_circuit_breaker().reset(provider=provider)
    return public_llm_status()


@router.post("/test", dependencies=[Depends(local_action)])
@limiter.limit("10/minute")
async def probe_connection(
    request: Request, body: ProbeLLMRequest | None = None
) -> dict[str, Any]:
    payload = body or ProbeLLMRequest()
    return await get_llm_service().test_connection(
        provider=payload.provider,
        model=payload.model,
        role=payload.role,
    )
