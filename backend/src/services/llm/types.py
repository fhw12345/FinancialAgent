"""Shared types, validation rules, and safe errors for unified LLM management."""

from __future__ import annotations

import re
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from ...core.exceptions import AppError

ProviderId = Literal[
    "anthropic",
    "gemini",
    "github_copilot",
    "openai",
    "custom_openai",
    "custom_anthropic",
]

APIProtocol = Literal[
    "anthropic-messages",
    "google-gemini",
    "openai-responses",
    "openai-completions",
]

ALL_PROVIDERS: tuple[ProviderId, ...] = (
    "anthropic",
    "gemini",
    "github_copilot",
    "openai",
    "custom_openai",
    "custom_anthropic",
)

OFFICIAL_API_KEY_PROVIDERS: frozenset[ProviderId] = frozenset(
    {"anthropic", "gemini", "openai"}
)
CUSTOM_PROVIDERS: frozenset[ProviderId] = frozenset(
    {"custom_openai", "custom_anthropic"}
)

OFFICIAL_BASE_URLS: dict[str, str] = {
    "anthropic": "https://api.anthropic.com",
    "gemini": "https://generativelanguage.googleapis.com",
    "openai": "https://api.openai.com/v1",
}

PROVIDER_LABELS: dict[ProviderId, str] = {
    "anthropic": "Anthropic (Claude)",
    "gemini": "Google Gemini",
    "github_copilot": "GitHub Copilot",
    "openai": "OpenAI",
    "custom_openai": "Custom OpenAI-Compatible",
    "custom_anthropic": "Custom Anthropic-Compatible",
}

MODEL_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_.:/@-]{1,160}$")


class LLMConfigError(AppError):
    """Redacted LLM control-plane/runtime error. Never includes secrets or prompts."""

    error_type = "llm_error"

    def __init__(self, code: str, status: int = 503) -> None:
        super().__init__(f"LLM: {code}")
        self.code = code
        self.status_code = status


class ModelDescriptor(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1, max_length=160)
    name: str = Field(min_length=1, max_length=200)
    provider: ProviderId
    vendor: str = ""
    api: APIProtocol
    max_output_tokens: int = Field(default=16384, ge=16, le=200000)
    reasoning_efforts: list[str] = Field(default_factory=list)
    source: Literal["discovered", "manual"] = "discovered"


ReasoningEffort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"]


class ModelTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: ProviderId
    model: str = Field(min_length=1, max_length=160)
    reasoning_effort: ReasoningEffort | None = None


class ProviderRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    generation: str = Field(default_factory=lambda: uuid4().hex)
    configured: bool = False
    api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    base_url: str = ""
    models: list[ModelDescriptor] = Field(default_factory=list)
    manual_models: list[str] = Field(default_factory=list)
    catalog_at: float = 0.0
    last_verified_model: str | None = None
    last_verified_at: float | None = None


class RoutingConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    routing_revision: int = 0
    default_target: ModelTarget | None = None
    role_overrides: dict[str, ModelTarget] = Field(default_factory=dict)
    role_fallbacks: dict[str, list[ModelTarget]] = Field(default_factory=dict)


class LLMStoreState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    revision: int = 0
    migrated_copilot: bool = False
    providers: dict[str, ProviderRecord] = Field(default_factory=dict)
    routing: RoutingConfig = Field(default_factory=RoutingConfig)

    def provider_record(self, provider: ProviderId) -> ProviderRecord:
        record = self.providers.get(provider)
        if record is None:
            record = ProviderRecord()
            self.providers[provider] = record
        return record

    def private_json(self) -> str:
        """For private local SQLite persistence ONLY. Never serialize to API/logs."""
        data = self.model_dump(mode="json")
        for pid, record in self.providers.items():
            if pid in data["providers"]:
                data["providers"][pid]["api_key"] = record.api_key.get_secret_value()
        import json

        return json.dumps(data)


def mask_secret(secret: str) -> str:
    """Return a non-reversible hint for UI display (never leaks short secrets)."""
    cleaned = secret.strip()
    if not cleaned:
        return ""
    if len(cleaned) <= 8:
        return "••••"
    return f"{cleaned[:4]}••••{cleaned[-4:]}"


def validate_model_id(model_id: str) -> str:
    cleaned = model_id.strip()
    if not cleaned or not MODEL_ID_PATTERN.fullmatch(cleaned):
        raise LLMConfigError("invalid_model_id", 422)
    return cleaned


def normalize_custom_base_url(raw: str) -> str:
    """Validate and normalize a user-supplied custom endpoint URL."""
    cleaned = raw.strip().rstrip("/")
    if not cleaned:
        raise LLMConfigError("base_url_required", 422)
    parsed = urlsplit(cleaned)
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.netloc
        or not parsed.hostname
    ):
        raise LLMConfigError("invalid_base_url", 422)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise LLMConfigError("invalid_base_url", 422)
    if len(cleaned) > 512:
        raise LLMConfigError("invalid_base_url", 422)
    return cleaned


def provider_public_summary(
    provider: ProviderId,
    record: ProviderRecord,
    *,
    auth_type: Literal["api_key", "device_oauth", "custom_endpoint"],
    official_base_url: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    secret = record.api_key.get_secret_value()
    payload: dict[str, Any] = {
        "id": provider,
        "label": PROVIDER_LABELS[provider],
        "auth_type": auth_type,
        "configured": record.configured,
        "connected": record.configured,
        "key_hint": mask_secret(secret) if secret else "",
        "base_url": record.base_url or official_base_url or "",
        "models": [m.model_dump(mode="json") for m in record.models],
        "manual_models": list(record.manual_models),
        "catalog_at": record.catalog_at,
        "last_verified_model": record.last_verified_model,
        "last_verified_at": record.last_verified_at,
    }
    if extra:
        payload.update(extra)
    return payload
