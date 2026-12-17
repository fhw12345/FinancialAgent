"""Model catalog discovery and filtering for official and custom LLM providers."""

from __future__ import annotations

import re
from typing import Any

import httpx

from .types import (
    APIProtocol,
    LLMConfigError,
    ModelDescriptor,
    ProviderId,
    validate_model_id,
)

_OPENAI_EXCLUDE_TOKENS = (
    "embedding",
    "whisper",
    "tts",
    "dall-e",
    "moderation",
    "babbage",
    "davinci",
    "transcribe",
    "realtime",
    "audio",
    "image",
    "sora",
    "search",
    "codex-mini",
)


def _check_catalog_response(response: httpx.Response) -> dict[str, Any]:
    if response.status_code >= 400:
        mapping = {
            401: ("invalid_credentials", 401),
            403: ("account_or_model_not_permitted", 403),
            429: ("rate_limited", 429),
        }
        code, status = mapping.get(response.status_code, ("upstream_unavailable", 503))
        raise LLMConfigError(code, status)
    if response.is_redirect:
        raise LLMConfigError("redirect_rejected", 503)
    try:
        payload = response.json()
    except ValueError:
        raise LLMConfigError("invalid_model_catalog") from None
    if not isinstance(payload, dict):
        raise LLMConfigError("invalid_model_catalog")
    return payload


def parse_anthropic_models(
    raw: dict[str, Any], *, provider: ProviderId = "anthropic"
) -> list[ModelDescriptor]:
    rows = raw.get("data")
    if not isinstance(rows, list):
        raise LLMConfigError("invalid_model_catalog")
    models: dict[str, ModelDescriptor] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw_id = row.get("id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            continue
        try:
            model_id = validate_model_id(raw_id)
        except LLMConfigError:
            continue
        display_name = row.get("display_name") or row.get("name") or model_id
        efforts = (
            ["low", "medium", "high", "max"]
            if re.search(r"claude-(?:opus|sonnet|3-7|4)", model_id, re.IGNORECASE)
            else []
        )
        models[model_id] = ModelDescriptor(
            id=model_id,
            name=str(display_name),
            provider=provider,
            vendor="Anthropic" if provider == "anthropic" else "Custom Anthropic",
            api="anthropic-messages",
            max_output_tokens=16384,
            reasoning_efforts=efforts,
            source="discovered",
        )
    return sorted(models.values(), key=lambda m: m.id)


def parse_gemini_models(raw: dict[str, Any]) -> list[ModelDescriptor]:
    rows = raw.get("models")
    if not isinstance(rows, list):
        raise LLMConfigError("invalid_model_catalog")
    models: dict[str, ModelDescriptor] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        name_field = row.get("name")
        if not isinstance(name_field, str):
            continue
        model_id = name_field.removeprefix("models/")
        if not model_id.startswith("gemini-"):
            continue
        lower = model_id.lower()
        if any(
            skip in lower
            for skip in (
                "embedding",
                "imagen",
                "veo",
                "tts",
                "aqa",
                "robotics",
                "native-audio",
            )
        ):
            continue
        methods = row.get("supportedGenerationMethods") or []
        if isinstance(methods, list) and methods and "generateContent" not in methods:
            continue
        try:
            model_id = validate_model_id(model_id)
        except LLMConfigError:
            continue
        limit = row.get("outputTokenLimit", 8192)
        if not isinstance(limit, int) or not 16 <= limit <= 200000:
            limit = 8192
        display = row.get("displayName") or model_id
        efforts = (
            ["minimal", "low", "medium", "high"]
            if re.match(r"^gemini-(?:2\.5|3|4)", model_id, re.IGNORECASE)
            else []
        )
        models[model_id] = ModelDescriptor(
            id=model_id,
            name=str(display),
            provider="gemini",
            vendor="Google",
            api="google-gemini",
            max_output_tokens=limit,
            reasoning_efforts=efforts,
            source="discovered",
        )
    return sorted(models.values(), key=lambda m: m.id)


def parse_openai_models(
    raw: dict[str, Any], *, provider: ProviderId = "openai"
) -> list[ModelDescriptor]:
    rows = raw.get("data")
    if not isinstance(rows, list):
        raise LLMConfigError("invalid_model_catalog")
    models: dict[str, ModelDescriptor] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        raw_id = row.get("id")
        if not isinstance(raw_id, str) or not raw_id.strip():
            continue
        lower = raw_id.lower()
        if provider == "openai":
            if any(tok in lower for tok in _OPENAI_EXCLUDE_TOKENS):
                continue
            if not re.match(r"^(gpt-[456]|o[134](?:[.-]|$)|chatgpt-)", lower):
                continue
        try:
            model_id = validate_model_id(raw_id)
        except LLMConfigError:
            continue
        display = row.get("name") or model_id
        efforts = (
            ["low", "medium", "high"]
            if re.match(r"^(?:o[134](?:[.-]|$)|gpt-[56](?:[.-]|$))", lower)
            else []
        )
        models[model_id] = ModelDescriptor(
            id=model_id,
            name=str(display),
            provider=provider,
            vendor="OpenAI" if provider == "openai" else "Custom OpenAI",
            api="openai-completions",
            max_output_tokens=16384,
            reasoning_efforts=efforts,
            source="discovered",
        )
    return sorted(models.values(), key=lambda m: m.id)


def merge_manual_models(
    discovered: list[ModelDescriptor],
    manual_ids: list[str],
    *,
    provider: ProviderId,
    api: APIProtocol,
    vendor: str,
) -> list[ModelDescriptor]:
    merged: dict[str, ModelDescriptor] = {m.id: m for m in discovered}
    for raw_id in manual_ids:
        model_id = validate_model_id(raw_id)
        if model_id not in merged:
            merged[model_id] = ModelDescriptor(
                id=model_id,
                name=model_id,
                provider=provider,
                vendor=vendor,
                api=api,
                max_output_tokens=16384,
                reasoning_efforts=["low", "medium", "high"],
                source="manual",
            )
    return sorted(merged.values(), key=lambda m: m.id)


async def fetch_json_catalog(
    url: str,
    *,
    headers: dict[str, str],
    params: dict[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(
            transport=transport,
            timeout=20.0,
            follow_redirects=False,
        ) as client:
            response = await client.get(url, headers=headers, params=params)
            return _check_catalog_response(response)
    except LLMConfigError:
        raise
    except httpx.TimeoutException:
        raise LLMConfigError("upstream_timeout") from None
    except httpx.TransportError:
        raise LLMConfigError("upstream_unavailable") from None
