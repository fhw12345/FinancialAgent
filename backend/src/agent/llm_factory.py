"""Centralized role-based LLM factory."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from langchain_anthropic import ChatAnthropic
from langchain_core.language_models.chat_models import BaseChatModel
from pydantic import SecretStr

from ..core.config import Settings, get_settings
from ..core.exceptions import ConfigurationError
from ..core.llm_roles import ROLE_MODEL_FIELDS

LLMProvider = Literal[
    "unified",
    "maestro",
    "anthropic",
    "copilot_reverse",
    "github_copilot",
    "gemini",
    "openai",
    "custom_openai",
    "custom_anthropic",
]

COPILOT_REVERSE_MODELS: dict[str, str] = {
    "deep_planner": "claude-opus-4.8",
    "react_agent": "claude-sonnet-5",
    "portfolio_decisions": "claude-opus-4.8",
    "verdict": "claude-opus-4.8",
    "sub_technical": "claude-sonnet-5",
    "simple_chat": "claude-haiku-4.5",
    "sub_financial": "gpt-5.6-sol",
    "portfolio_research": "gpt-5.6-sol",
    "sub_debater": "gpt-5.6-sol",
    "sub_news": "claude-sonnet-5",
    "summary": "gpt-5.4-mini",
    "router": "claude-haiku-4.5",
    "eval_judge": "gpt-5.4-mini",
    "translation": "claude-opus-4.8",
    "consistency_check": "claude-haiku-4.5",
}


@dataclass(frozen=True)
class LLMRoute:
    """Resolved endpoint and model for one LLM request."""

    provider: LLMProvider
    base_url: str
    api_key: str
    model: str


def _role_field(role: str) -> str:
    return ROLE_MODEL_FIELDS.get(role, ROLE_MODEL_FIELDS["simple_chat"])


def resolve_model(role: str, settings: Settings | None = None) -> str:
    """Resolve a role to a model for the selected provider."""
    settings = settings or get_settings()

    if settings.llm_provider == "unified":
        from ..services.llm.context import current_llm_target
        from ..services.llm.types import LLMConfigError

        try:
            return current_llm_target(role).model
        except LLMConfigError:
            return "not-configured"

    if settings.llm_provider == "github_copilot":
        from ..services.copilot.context import current_profile

        return current_profile(role).model

    if settings.llm_provider == "maestro":
        return str(getattr(settings, _role_field(role)))

    if settings.llm_provider == "anthropic":
        if not settings.anthropic_model:
            raise ConfigurationError(
                "ANTHROPIC_MODEL is required when LLM_PROVIDER=anthropic"
            )
        return settings.anthropic_model

    if settings.copilot_reverse_model:
        return settings.copilot_reverse_model
    return COPILOT_REVERSE_MODELS.get(
        role,
        COPILOT_REVERSE_MODELS["simple_chat"],
    )


def resolve_route(
    role: str,
    settings: Settings | None = None,
) -> LLMRoute:
    """Resolve provider, endpoint, credentials, and model."""
    settings = settings or get_settings()
    provider = settings.llm_provider
    model = resolve_model(role, settings)

    if provider == "unified":
        # Secrets are resolved only inside the provider adapter at inference time,
        # never exposed through diagnostic routes or agent metadata.
        from ..services.llm.context import current_llm_target
        from ..services.llm.service import get_llm_service
        from ..services.llm.types import OFFICIAL_BASE_URLS, LLMConfigError

        try:
            target = current_llm_target(role)
            svc = get_llm_service()
            if target.provider == "github_copilot":
                base_url = svc.copilot.store.read().base_url
            else:
                rec = svc.store.read().provider_record(target.provider)
                base_url = rec.base_url or OFFICIAL_BASE_URLS.get(target.provider, "")
            return LLMRoute(
                provider=target.provider,
                base_url=base_url,
                api_key="",
                model=target.model,
            )
        except LLMConfigError:
            return LLMRoute(
                provider="unified",
                base_url="",
                api_key="",
                model="not-configured",
            )

    if provider == "github_copilot":
        # OAuth secrets are resolved only inside the native transport, never
        # exposed through diagnostic routes or agent metadata.
        from ..services.copilot.service import get_copilot_service

        return LLMRoute(
            provider=provider,
            base_url=get_copilot_service().store.read().base_url,
            api_key="",
            model=model,
        )

    if provider == "maestro":
        return LLMRoute(
            provider=provider,
            base_url=settings.maestro_base_url,
            api_key=settings.maestro_auth_token,
            model=model,
        )

    if provider == "anthropic":
        if not settings.anthropic_api_key:
            raise ConfigurationError(
                "ANTHROPIC_API_KEY is required when LLM_PROVIDER=anthropic"
            )
        return LLMRoute(
            provider=provider,
            base_url=settings.anthropic_base_url,
            api_key=settings.anthropic_api_key,
            model=model,
        )

    return LLMRoute(
        provider=provider,
        base_url=settings.copilot_reverse_base_url,
        api_key=settings.copilot_reverse_auth_token,
        model=model,
    )


def get_role_models(settings: Settings | None = None) -> dict[str, str]:
    """Return the active model assignment for every role."""
    settings = settings or get_settings()
    return {role: resolve_model(role, settings) for role in ROLE_MODEL_FIELDS}


def get_model_routing_metadata(roles: tuple[str, ...]) -> dict[str, Any]:
    provider = get_settings().llm_provider
    if provider == "unified":
        from ..services.llm.context import current_llm_target, llm_routing_snapshot
        from ..services.llm.types import LLMConfigError

        snapshot = llm_routing_snapshot()
        protocols: dict[str, str] = {}
        for role in roles:
            try:
                target = current_llm_target(role)
                protocols[role] = f"{target.provider}:{target.api}"
            except LLMConfigError:
                protocols[role] = "unconfigured"
        return {
            "model_routing_revision": snapshot.routing_revision,
            "model_protocols": protocols,
        }
    if provider != "github_copilot":
        return {}
    from ..services.copilot.context import current_profile, routing_snapshot

    return {
        "model_routing_revision": routing_snapshot().revision,
        "model_protocols": {role: current_profile(role).api for role in roles},
    }


def get_llm(
    role: str,
    *,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    streaming: bool = False,
    **kwargs: Any,
) -> BaseChatModel:
    """Create a lazy routed/native client or the Anthropic-compatible client."""
    provider = get_settings().llm_provider
    if provider == "unified":
        from .routed_chat_model import RoutedChatModel

        return RoutedChatModel(
            role=role,
            temperature=temperature,
            max_tokens=max_tokens,
            streaming=streaming,
            timeout=float(kwargs.get("timeout", 180)),
        )
    if provider == "github_copilot":
        from .copilot_chat_model import CopilotChatModel

        return CopilotChatModel(
            role=role,
            max_tokens=max_tokens,
            streaming=streaming,
            timeout=float(kwargs.get("timeout", 180)),
        )
    route = resolve_route(role)
    return ChatAnthropic(
        model_name=route.model,
        temperature=temperature,
        max_tokens_to_sample=max_tokens,
        streaming=streaming,
        base_url=route.base_url.rstrip("/"),
        api_key=SecretStr(route.api_key),
        **kwargs,
    )
