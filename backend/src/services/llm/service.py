"""Unified LLM control-plane service: provider auth, catalogs, routing, and probing."""

from __future__ import annotations

import asyncio
import time
from contextlib import AbstractContextManager, nullcontext
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal
from uuid import uuid4

import httpx
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import BaseModel, SecretStr

from ...core.llm_roles import BALANCED_MODELS, ROLE_LABELS, ROLE_MODEL_FIELDS
from ..copilot.protocol import CopilotError
from ..copilot.service import CopilotService, get_copilot_service
from .adapters import (
    build_provider_chat_model,
    fetch_provider_catalog,
    merge_provider_models,
)
from .circuit_breaker import get_circuit_breaker
from .context import LLMRoutingSnapshot, current_llm_target, probe_target
from .store import LLMStore
from .types import (
    ALL_PROVIDERS,
    CUSTOM_PROVIDERS,
    OFFICIAL_API_KEY_PROVIDERS,
    OFFICIAL_BASE_URLS,
    LLMConfigError,
    LLMStoreState,
    ModelDescriptor,
    ModelTarget,
    ProviderId,
    ProviderRecord,
    ReasoningEffort,
    normalize_custom_base_url,
    provider_public_summary,
    validate_model_id,
)


class ConnectionCheckResult(BaseModel):
    connected: bool


class UnifiedLLMService:
    """Single-worker service managing all official and custom LLM providers."""

    def __init__(
        self,
        directory: Path,
        *,
        copilot_service: CopilotService | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.store = LLMStore(directory)
        self._copilot_override = copilot_service
        self.transport = transport
        self._lock = asyncio.Lock()

    @property
    def copilot(self) -> CopilotService:
        return self._copilot_override or get_copilot_service()

    def _migrate_copilot_if_needed(self, state: LLMStoreState) -> LLMStoreState:
        if state.migrated_copilot:
            return state
        copilot_state = self.copilot.store.read()
        has_existing = bool(
            state.routing.default_target or state.routing.role_overrides
        )
        if not has_existing and copilot_state.selected_model:
            state.routing.default_target = ModelTarget(
                provider="github_copilot", model=copilot_state.selected_model
            )
            for role, model_id in copilot_state.role_models.items():
                if role in ROLE_MODEL_FIELDS:
                    state.routing.role_overrides[role] = ModelTarget(
                        provider="github_copilot", model=model_id
                    )
        state.migrated_copilot = True
        self.store.save(state)
        return state

    def _read_state(self) -> LLMStoreState:
        state = self.store.read()
        if not state.migrated_copilot:
            state = self._migrate_copilot_if_needed(state)
        return state

    def _copilot_models(self) -> list[ModelDescriptor]:
        cstate = self.copilot.store.read()
        return [
            ModelDescriptor(
                id=m.id,
                name=m.name,
                provider="github_copilot",
                vendor=m.vendor,
                api=m.api,
                max_output_tokens=m.max_output_tokens,
                reasoning_efforts=list(m.reasoning_efforts),
                source="discovered",
            )
            for m in cstate.models
        ]

    def _copilot_connected(self) -> bool:
        cstate = self.copilot.store.read()
        return bool(
            cstate.github_token.get_secret_value()
            and cstate.access_token.get_secret_value()
        )

    def _provider_models(
        self, state: LLMStoreState, provider: ProviderId
    ) -> list[ModelDescriptor]:
        if provider == "github_copilot":
            return self._copilot_models()
        return list(state.provider_record(provider).models)

    def _is_connected(self, state: LLMStoreState, provider: ProviderId) -> bool:
        if provider == "github_copilot":
            return self._copilot_connected()
        return state.provider_record(provider).configured

    def build_snapshot(self) -> LLMRoutingSnapshot:
        state = self._read_state()
        cstate = self.copilot.store.read()
        connected: set[ProviderId] = set()
        generations: dict[ProviderId, str] = {}
        models: dict[tuple[ProviderId, str], ModelDescriptor] = {}

        for pid in ALL_PROVIDERS:
            if pid == "github_copilot":
                generations[pid] = cstate.generation
                if self._copilot_connected():
                    connected.add(pid)
                for m in self._copilot_models():
                    models[(pid, m.id)] = m
            else:
                rec = state.provider_record(pid)
                generations[pid] = rec.generation
                if rec.configured:
                    connected.add(pid)
                for m in rec.models:
                    models[(pid, m.id)] = m

        role_fallbacks = {
            role: tuple(targets)
            for role, targets in state.routing.role_fallbacks.items()
            if targets
        }

        return LLMRoutingSnapshot(
            default_target=state.routing.default_target,
            role_overrides=MappingProxyType(dict(state.routing.role_overrides)),
            routing_revision=state.routing.routing_revision,
            generations=MappingProxyType(generations),
            connected=frozenset(connected),
            models=MappingProxyType(models),
            role_fallbacks=MappingProxyType(role_fallbacks),
        )

    def status(self, *, mode: str = "ui", legacy_provider: str = "") -> dict[str, Any]:
        state = self._read_state()
        copilot_status = self.copilot.status()
        providers_payload: list[dict[str, Any]] = []
        all_models: list[dict[str, Any]] = []

        for pid in ALL_PROVIDERS:
            if pid == "github_copilot":
                models = self._copilot_models()
                cstate = self.copilot.store.read()
                rec = state.provider_record(pid)
                providers_payload.append(
                    provider_public_summary(
                        pid,
                        ProviderRecord(
                            generation=cstate.generation,
                            configured=bool(copilot_status["authenticated"]),
                            base_url=cstate.base_url,
                            models=models,
                            catalog_at=cstate.catalog_at,
                            last_verified_model=rec.last_verified_model,
                            last_verified_at=rec.last_verified_at,
                        ),
                        auth_type="device_oauth",
                        extra={
                            "github_authorized": copilot_status["github_authorized"],
                            "authenticated": copilot_status["authenticated"],
                            "login": copilot_status["login"],
                        },
                    )
                )
                if copilot_status["authenticated"]:
                    all_models.extend(m.model_dump(mode="json") for m in models)
            else:
                rec = state.provider_record(pid)
                auth_type: Literal["api_key", "device_oauth", "custom_endpoint"] = (
                    "api_key"
                    if pid in OFFICIAL_API_KEY_PROVIDERS
                    else "custom_endpoint"
                )
                providers_payload.append(
                    provider_public_summary(
                        pid,
                        rec,
                        auth_type=auth_type,
                        official_base_url=OFFICIAL_BASE_URLS.get(pid),
                    )
                )
                if rec.configured:
                    all_models.extend(m.model_dump(mode="json") for m in rec.models)

        breaker = get_circuit_breaker()
        circuit_by_provider = breaker.provider_health_map()
        for entry in providers_payload:
            pid_str = str(entry.get("id") or "")
            entry["circuit"] = circuit_by_provider.get(
                pid_str,
                {
                    "state": "closed",
                    "open_models": [],
                    "half_open_models": [],
                    "total_failures": 0,
                    "cooldown_remaining_s": 0.0,
                },
            )

        return {
            "mode": mode,
            "legacy_provider": legacy_provider,
            "providers": providers_payload,
            "available_models": all_models,
            "default_target": (
                state.routing.default_target.model_dump(mode="json")
                if state.routing.default_target
                else None
            ),
            "role_overrides": {
                role: target.model_dump(mode="json")
                for role, target in state.routing.role_overrides.items()
            },
            "role_fallbacks": {
                role: [t.model_dump(mode="json") for t in targets]
                for role, targets in state.routing.role_fallbacks.items()
                if targets
            },
            "circuit_breakers": breaker.snapshot(),
            "routing_revision": state.routing.routing_revision,
            "roles": [
                {"id": role, "label": label} for role, label in ROLE_LABELS.items()
            ],
            "recommended_copilot_roles": dict(BALANCED_MODELS),
        }

    async def configure_provider(
        self,
        provider: ProviderId,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        manual_models: list[str] | None = None,
        refresh: bool = True,
    ) -> dict[str, Any]:
        if provider == "github_copilot":
            raise LLMConfigError("use_device_oauth_for_copilot", 422)
        async with self._lock:
            state = self._read_state()
            rec = state.provider_record(provider)

            if provider in OFFICIAL_API_KEY_PROVIDERS:
                if base_url is not None and base_url.strip():
                    raise LLMConfigError("official_base_url_locked", 422)
                key_value = (
                    api_key.strip()
                    if api_key is not None
                    else rec.api_key.get_secret_value()
                )
                if not key_value:
                    raise LLMConfigError("api_key_required", 422)
                rec.api_key = SecretStr(key_value)
                rec.base_url = OFFICIAL_BASE_URLS[provider]
                rec.configured = True
                rec.generation = uuid4().hex
            elif provider in CUSTOM_PROVIDERS:
                resolved_url = (
                    normalize_custom_base_url(base_url)
                    if base_url is not None
                    else rec.base_url
                )
                if not resolved_url:
                    raise LLMConfigError("base_url_required", 422)
                rec.base_url = resolved_url
                if api_key is not None:
                    rec.api_key = SecretStr(api_key.strip())
                rec.configured = True
                rec.generation = uuid4().hex

            if manual_models is not None:
                rec.manual_models = sorted(
                    {validate_model_id(mid) for mid in manual_models if mid.strip()}
                )

            discovered: list[ModelDescriptor] = []
            if refresh:
                try:
                    discovered = await fetch_provider_catalog(
                        provider, rec, transport=self.transport
                    )
                except LLMConfigError:
                    if provider in OFFICIAL_API_KEY_PROVIDERS or not rec.manual_models:
                        raise
            else:
                discovered = [m for m in rec.models if m.source == "discovered"]

            rec.models = merge_provider_models(provider, discovered, rec.manual_models)
            rec.catalog_at = time.time()
            self.store.save(state)
            return self.status()

    async def refresh_models(self, provider: ProviderId) -> dict[str, Any]:
        if provider == "github_copilot":
            try:
                await self.copilot.models(refresh=True)
            except CopilotError as exc:
                raise LLMConfigError(exc.code, exc.status_code) from None
            return self.status()
        async with self._lock:
            state = self._read_state()
            rec = state.provider_record(provider)
            if not rec.configured:
                raise LLMConfigError(f"provider_not_connected:{provider}", 422)
            discovered = await fetch_provider_catalog(
                provider, rec, transport=self.transport
            )
            rec.models = merge_provider_models(provider, discovered, rec.manual_models)
            rec.catalog_at = time.time()
            self.store.save(state)
            return self.status()

    def disconnect_provider(self, provider: ProviderId) -> dict[str, Any]:
        if provider == "github_copilot":
            self.copilot.logout()
        state = self._read_state()
        state.providers[provider] = ProviderRecord(generation=uuid4().hex)
        state.routing.routing_revision += 1
        self.store.save(state)
        return self.status()

    async def update_routing(
        self,
        *,
        default_target: ModelTarget | None,
        role_overrides: dict[str, ModelTarget],
        expected_revision: int,
        role_fallbacks: dict[str, list[ModelTarget]] | None = None,
    ) -> dict[str, Any]:
        if set(role_overrides) - ROLE_MODEL_FIELDS.keys():
            raise LLMConfigError("unknown_model_role", 422)
        if role_fallbacks is not None:
            if set(role_fallbacks) - ROLE_MODEL_FIELDS.keys():
                raise LLMConfigError("unknown_model_role", 422)
            for _role, fb_list in role_fallbacks.items():
                if len(fb_list) > 2:
                    raise LLMConfigError("too_many_fallbacks", 422)
        async with self._lock:
            state = self._read_state()
            if expected_revision != state.routing.routing_revision:
                raise LLMConfigError("routing_changed_reload", 409)
            targets = list(role_overrides.values()) + (
                [default_target] if default_target is not None else []
            )
            if role_fallbacks is not None:
                for fb_list in role_fallbacks.values():
                    targets.extend(fb_list)
            for target in targets:
                if not self._is_connected(state, target.provider):
                    raise LLMConfigError(
                        f"provider_not_connected:{target.provider}", 422
                    )
                catalog = {
                    m.id: m for m in self._provider_models(state, target.provider)
                }
                descriptor = catalog.get(target.model)
                if descriptor is None:
                    raise LLMConfigError(
                        f"model_not_available:{target.provider}/{target.model}", 422
                    )
                if target.reasoning_effort is not None and (
                    target.reasoning_effort not in descriptor.reasoning_efforts
                ):
                    raise LLMConfigError(
                        f"unsupported_reasoning_effort:{target.provider}/{target.model}:{target.reasoning_effort}",
                        422,
                    )
            state.routing.default_target = default_target
            state.routing.role_overrides = dict(role_overrides)
            if role_fallbacks is not None:
                state.routing.role_fallbacks = {
                    role: list(fb_list)
                    for role, fb_list in role_fallbacks.items()
                    if fb_list
                }
            state.routing.routing_revision += 1
            self.store.save(state)
            return self.status()

    def build_chat_model(
        self,
        *,
        provider: ProviderId,
        model: str,
        role: str,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        streaming: bool = False,
        timeout: float = 180.0,
        reasoning_effort: ReasoningEffort | None = None,
    ) -> BaseChatModel:
        state = self._read_state()
        return build_provider_chat_model(
            provider=provider,
            rec=state.provider_record(provider),
            model=model,
            role=role,
            temperature=temperature,
            max_tokens=max_tokens,
            streaming=streaming,
            timeout=timeout,
            reasoning_effort=reasoning_effort,
            transport=self.transport,
        )

    async def test_connection(
        self,
        *,
        provider: ProviderId | None = None,
        model: str | None = None,
        role: str = "simple_chat",
    ) -> dict[str, Any]:
        """Execute one explicit bounded structured-output probe (uses allowance)."""
        ctx: AbstractContextManager[None] = (
            probe_target(provider, model, role)
            if provider is not None and model is not None
            else nullcontext()
        )
        with ctx:
            target = current_llm_target(role)
            if target.provider == "github_copilot":
                from ...agent.copilot_chat_model import (
                    test_connection as test_copilot_connection,
                )

                try:
                    result = await test_copilot_connection(
                        model_id=target.model,
                        role=target.role,
                        reasoning_effort=target.reasoning_effort,
                    )
                except CopilotError as exc:
                    raise LLMConfigError(exc.code, exc.status_code) from None
                self._record_verified(target.provider, target.model)
                return {
                    "connected": True,
                    "provider": target.provider,
                    "model": result["model"],
                    "role": target.role,
                    "protocol": result["protocol"],
                    "reasoning_effort": target.reasoning_effort,
                    "routing_revision": target.routing_revision,
                }

            chat_model = self.build_chat_model(
                provider=target.provider,
                model=target.model,
                role=target.role,
                temperature=0.0,
                max_tokens=512,
                streaming=False,
                timeout=60.0,
                reasoning_effort=target.reasoning_effort,
            )
            try:
                raw = await chat_model.with_structured_output(
                    ConnectionCheckResult
                ).ainvoke(
                    "Connection check only. Return connected=true using the supplied schema/tool. Do not call any other tools."
                )
                validated = ConnectionCheckResult.model_validate(raw)
            except LLMConfigError:
                raise
            except Exception as exc:
                raise LLMConfigError(
                    f"connection_check_failed:{type(exc).__name__}", 503
                ) from None

            if not validated.connected:
                raise LLMConfigError("connection_check_failed", 503)

            self._record_verified(target.provider, target.model)
            return {
                "connected": True,
                "provider": target.provider,
                "model": target.model,
                "role": target.role,
                "protocol": target.api,
                "reasoning_effort": target.reasoning_effort,
                "routing_revision": target.routing_revision,
            }

    def _record_verified(self, provider: ProviderId, model: str) -> None:
        state = self._read_state()
        rec = state.provider_record(provider)
        rec.last_verified_model = model
        rec.last_verified_at = time.time()
        self.store.save(state)


@lru_cache(maxsize=1)
def get_llm_service() -> UnifiedLLMService:
    from ...core.config import get_settings

    return UnifiedLLMService(Path(get_settings().llm_state_dir))
