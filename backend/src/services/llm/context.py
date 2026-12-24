"""Immutable per-request unified LLM routing snapshot, inherited by async tasks."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, replace
from types import MappingProxyType

from starlette.types import ASGIApp, Receive, Scope, Send

from ...core.llm_roles import ROLE_MODEL_FIELDS, effective_role
from .types import (
    APIProtocol,
    LLMConfigError,
    ModelDescriptor,
    ModelTarget,
    ProviderId,
    ReasoningEffort,
)


@dataclass(frozen=True)
class ResolvedTarget:
    provider: ProviderId
    model: str
    role: str
    api: APIProtocol
    generation: str
    routing_revision: int
    reasoning_effort: ReasoningEffort | None = None


@dataclass(frozen=True)
class LLMRoutingSnapshot:
    default_target: ModelTarget | None
    role_overrides: Mapping[str, ModelTarget]
    routing_revision: int
    generations: Mapping[ProviderId, str]
    connected: frozenset[ProviderId]
    models: Mapping[tuple[ProviderId, str], ModelDescriptor]
    role_fallbacks: Mapping[str, tuple[ModelTarget, ...]] = MappingProxyType({})


_snapshot_var: ContextVar[LLMRoutingSnapshot | None] = ContextVar(
    "unified_llm_snapshot", default=None
)


def reset_llm_snapshot() -> None:
    """Clear the cached ContextVar snapshot (for tests and request boundaries)."""
    _snapshot_var.set(None)


def llm_routing_snapshot() -> LLMRoutingSnapshot:
    snapshot = _snapshot_var.get()
    if snapshot is None:
        from .service import get_llm_service

        snapshot = get_llm_service().build_snapshot()
        _snapshot_var.set(snapshot)
    return snapshot


def _resolve_single_target(
    snapshot: LLMRoutingSnapshot, target: ModelTarget, resolved_role: str
) -> ResolvedTarget:
    if target.provider not in snapshot.connected:
        raise LLMConfigError(f"provider_not_connected:{target.provider}", 422)
    descriptor = snapshot.models.get((target.provider, target.model))
    if descriptor is None:
        raise LLMConfigError(
            f"model_not_available:{target.provider}/{target.model}", 422
        )
    effort = target.reasoning_effort
    if effort is not None and (
        not descriptor.reasoning_efforts or effort not in descriptor.reasoning_efforts
    ):
        raise LLMConfigError(
            f"unsupported_reasoning_effort:{target.provider}/{target.model}:{effort}",
            422,
        )
    return ResolvedTarget(
        provider=target.provider,
        model=target.model,
        role=resolved_role,
        api=descriptor.api,
        generation=snapshot.generations.get(target.provider, ""),
        routing_revision=snapshot.routing_revision,
        reasoning_effort=effort,
    )


def current_llm_target(role: str = "simple_chat") -> ResolvedTarget:
    resolved_role = effective_role(role)
    if resolved_role not in ROLE_MODEL_FIELDS:
        raise LLMConfigError("unknown_model_role", 422)
    snapshot = llm_routing_snapshot()
    target = snapshot.role_overrides.get(resolved_role) or snapshot.default_target
    if target is None:
        raise LLMConfigError("no_default_model_configured", 422)
    return _resolve_single_target(snapshot, target, resolved_role)


def current_llm_fallback_targets(role: str = "simple_chat") -> list[ResolvedTarget]:
    """Resolve configured cross-vendor fallback targets for ``role``.

    Invalid/disconnected fallbacks are skipped silently at runtime so a stale
    secondary provider never breaks a healthy primary call.
    """
    resolved_role = effective_role(role)
    snapshot = llm_routing_snapshot()
    raw_fallbacks = snapshot.role_fallbacks.get(resolved_role) or ()
    resolved: list[ResolvedTarget] = []
    for candidate in raw_fallbacks:
        try:
            resolved.append(_resolve_single_target(snapshot, candidate, resolved_role))
        except LLMConfigError:
            continue
    return resolved


@contextmanager
def probe_target(
    provider: ProviderId, model: str, role: str = "simple_chat"
) -> Iterator[None]:
    """Temporary request-local override for explicit connection testing only."""
    if role not in ROLE_MODEL_FIELDS:
        raise LLMConfigError("unknown_model_role", 422)
    snapshot = llm_routing_snapshot()
    if provider not in snapshot.connected:
        raise LLMConfigError(f"provider_not_connected:{provider}", 422)
    if (provider, model) not in snapshot.models:
        raise LLMConfigError(f"model_not_available:{provider}/{model}", 422)
    updated_overrides = {
        **snapshot.role_overrides,
        role: ModelTarget(provider=provider, model=model),
    }
    token = _snapshot_var.set(
        replace(snapshot, role_overrides=MappingProxyType(updated_overrides))
    )
    try:
        yield
    finally:
        _snapshot_var.reset(token)


class LLMContextMiddleware:
    """Reset unified LLM routing snapshot per HTTP request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        token = _snapshot_var.set(None)
        try:
            await self.app(scope, receive, send)
        finally:
            _snapshot_var.reset(token)
