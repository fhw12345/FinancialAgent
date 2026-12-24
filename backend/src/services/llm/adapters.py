"""Provider-specific chat model construction and catalog fetching helpers."""

from __future__ import annotations

from typing import Any

import httpx
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import SecretStr

from .catalogs import (
    fetch_json_catalog,
    merge_manual_models,
    parse_anthropic_models,
    parse_gemini_models,
    parse_openai_models,
)
from .openai_chat_model import OpenAICompatibleChatModel
from .types import (
    OFFICIAL_BASE_URLS,
    APIProtocol,
    LLMConfigError,
    ModelDescriptor,
    ProviderId,
    ProviderRecord,
    ReasoningEffort,
)


def build_provider_chat_model(
    *,
    provider: ProviderId,
    rec: ProviderRecord,
    model: str,
    role: str,
    temperature: float = 0.7,
    max_tokens: int = 4096,
    streaming: bool = False,
    timeout: float = 180.0,
    reasoning_effort: ReasoningEffort | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> BaseChatModel:
    if provider == "github_copilot":
        from ...agent.copilot_chat_model import CopilotChatModel

        return CopilotChatModel(
            role=role,
            max_tokens=max_tokens,
            streaming=streaming,
            timeout=timeout,
            reasoning_effort=reasoning_effort,
            model_override=model,
        )

    if not rec.configured:
        raise LLMConfigError(f"provider_not_connected:{provider}", 422)

    if provider in ("anthropic", "custom_anthropic"):
        base_url = (
            OFFICIAL_BASE_URLS["anthropic"] if provider == "anthropic" else rec.base_url
        )
        secret = rec.api_key.get_secret_value() or "custom-endpoint"
        anthropic_kwargs: dict[str, Any] = {
            "default_headers": {"anthropic-beta": "prompt-caching-2024-07-31"}
        }
        if reasoning_effort in ("low", "medium", "high", "xhigh", "max"):
            anthropic_kwargs["effort"] = reasoning_effort
        return ChatAnthropic(
            model=model,
            temperature=temperature,
            max_tokens_to_sample=max_tokens,
            streaming=streaming,
            base_url=base_url.rstrip("/"),
            api_key=SecretStr(secret),
            timeout=timeout,
            stop=None,
            **anthropic_kwargs,
        )

    if provider == "gemini":
        gemini_kwargs: dict[str, Any] = {}
        if reasoning_effort in ("minimal", "low", "medium", "high"):
            gemini_kwargs["thinking_level"] = reasoning_effort
        return ChatGoogleGenerativeAI(
            model=model,
            google_api_key=rec.api_key,
            temperature=temperature,
            max_output_tokens=max_tokens,
            timeout=timeout,
            **gemini_kwargs,
        )

    if provider in ("openai", "custom_openai"):
        base_url = (
            OFFICIAL_BASE_URLS["openai"] if provider == "openai" else rec.base_url
        )
        return OpenAICompatibleChatModel(
            model=model,
            base_url=base_url,
            api_key=rec.api_key,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
            streaming=streaming,
            reasoning_effort=reasoning_effort,
            provider_label=provider,
            transport=transport,
        )

    raise LLMConfigError(f"unsupported_provider:{provider}", 422)


async def fetch_provider_catalog(
    provider: ProviderId,
    rec: ProviderRecord,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[ModelDescriptor]:
    secret = rec.api_key.get_secret_value()
    if provider in ("anthropic", "custom_anthropic"):
        base = (
            OFFICIAL_BASE_URLS["anthropic"] if provider == "anthropic" else rec.base_url
        ).rstrip("/")
        headers = {
            "anthropic-version": "2023-06-01",
            "Accept": "application/json",
        }
        if secret:
            headers["x-api-key"] = secret
        url = f"{base}/models" if base.endswith("/v1") else f"{base}/v1/models"
        data = await fetch_json_catalog(url, headers=headers, transport=transport)
        return parse_anthropic_models(data, provider=provider)

    if provider == "gemini":
        base = OFFICIAL_BASE_URLS["gemini"].rstrip("/")
        data = await fetch_json_catalog(
            f"{base}/v1beta/models",
            headers={"Accept": "application/json", "x-goog-api-key": secret},
            params={"pageSize": "200"},
            transport=transport,
        )
        return parse_gemini_models(data)

    if provider in ("openai", "custom_openai"):
        base = (
            OFFICIAL_BASE_URLS["openai"] if provider == "openai" else rec.base_url
        ).rstrip("/")
        headers = {"Accept": "application/json"}
        if secret:
            headers["Authorization"] = f"Bearer {secret}"
        data = await fetch_json_catalog(
            f"{base}/models", headers=headers, transport=transport
        )
        return parse_openai_models(data, provider=provider)

    raise LLMConfigError(f"unsupported_provider:{provider}", 422)


def merge_provider_models(
    provider: ProviderId,
    discovered: list[ModelDescriptor],
    manual_ids: list[str],
) -> list[ModelDescriptor]:
    api_map: dict[ProviderId, tuple[APIProtocol, str]] = {
        "anthropic": ("anthropic-messages", "Anthropic"),
        "gemini": ("google-gemini", "Google"),
        "openai": ("openai-completions", "OpenAI"),
        "custom_openai": ("openai-completions", "Custom OpenAI"),
        "custom_anthropic": ("anthropic-messages", "Custom Anthropic"),
        "github_copilot": ("openai-responses", "GitHub Copilot"),
    }
    api, vendor = api_map[provider]
    return merge_manual_models(
        discovered, manual_ids, provider=provider, api=api, vendor=vendor
    )
