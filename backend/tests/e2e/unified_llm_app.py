"""Real app/Chat/storage + recorded multi-vendor official/custom LLM transport."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import httpx
from fastapi.responses import JSONResponse
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk

from src.agent import copilot_chat_model, routed_chat_model
from src.api import copilot as copilot_api
from src.api import llm as llm_api
from src.core.config import get_settings
from src.main import app
from src.services.cache_warming_service import CacheWarmingService
from src.services.copilot import context as copilot_context
from src.services.copilot.service import CopilotService
from src.services.llm import service as llm_service_mod
from src.services.llm.context import reset_llm_snapshot
from src.services.llm.service import UnifiedLLMService
from src.services.llm.types import LLMConfigError, ProviderId
from tests.copilot_chat_fixtures import chat_sse, chat_tool
from tests.copilot_fixtures import sse, text_output

approved = False
mode = "normal"
recorded_requests: list[dict[str, Any]] = []


def _openai_sse(text: str, *, tool_name: str | None = None) -> httpx.Response:
    if tool_name:
        body = (
            f'data: {{"choices":[{{"index":0,"delta":{{"tool_calls":[{{"index":0,"id":"call_oai","type":"function","function":{{"name":"{tool_name}","arguments":"{{\\"connected\\":true}}"}}}}]}}}}]}}\n\n'
            'data: {"choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":14,"completion_tokens":6}}\n\n'
            "data: [DONE]\n\n"
        )
    else:
        body = (
            f'data: {{"choices":[{{"index":0,"delta":{{"content":"{text}"}}}}]}}\n\n'
            'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":15,"completion_tokens":8}}\n\n'
            "data: [DONE]\n\n"
        )
    return httpx.Response(
        200,
        headers={"content-type": "text/event-stream"},
        content=body.encode("utf-8"),
    )


def recorded_transport(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    path = request.url.path
    recorded_requests.append({"method": request.method, "host": host, "path": path})

    # GitHub Copilot OAuth & API
    if path == "/login/device/code":
        return httpx.Response(
            200,
            json={
                "device_code": "fake-device-secret",
                "user_code": "UNIFIED-88",
                "verification_uri": "https://github.com/login/device",
                "expires_in": 900,
                "interval": 1,
            },
        )
    if path == "/login/oauth/access_token":
        return httpx.Response(
            200,
            json={"access_token": "fake-gh-secret"}
            if approved
            else {"error": "authorization_pending"},
        )
    if path == "/copilot_internal/v2/token":
        return httpx.Response(
            200, json={"token": "fake-cp-secret", "expires_at": time.time() + 3600}
        )
    if host.endswith("githubcopilot.com") and path == "/models":
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "id": "gpt-6-astra",
                        "name": "Copilot GPT-6 Astra",
                        "vendor": "OpenAI",
                        "model_picker_enabled": True,
                        "policy": {"state": "enabled"},
                        "supported_endpoints": ["/responses"],
                        "capabilities": {"supports": {"tool_calls": True}},
                    },
                    {
                        "id": "gemini-3.8-flash",
                        "name": "Copilot Gemini 3.8 Flash",
                        "vendor": "Google",
                        "model_picker_enabled": True,
                        "policy": {"state": "enabled"},
                        "supported_endpoints": ["/chat/completions"],
                        "capabilities": {"supports": {"tool_calls": True}},
                    },
                ]
            },
        )
    if host.endswith("githubcopilot.com") and path == "/responses":
        body = json.loads(request.content)
        if any(t.get("name") == "ConnectionResult" for t in body.get("tools", [])):
            return sse(
                [
                    {
                        "type": "function_call",
                        "id": "fc_conn",
                        "call_id": "call_conn",
                        "name": "ConnectionResult",
                        "arguments": '{"connected":true}',
                        "status": "completed",
                    }
                ]
            )
        return sse(
            text_output("UNIFIED_COPILOT_CHAT_OK"),
            deltas=[
                {"type": "response.output_text.delta", "delta": "UNIFIED_COPILOT_CHAT_OK"}
            ],
        )
    if host.endswith("githubcopilot.com") and path == "/chat/completions":
        body = json.loads(request.content)
        if body.get("tools"):
            return chat_tool(body["tools"][0]["function"]["name"], {"connected": True})
        return chat_sse([{"content": "UNIFIED_COPILOT_GEMINI_OK"}])

    # Official Anthropic /v1/models
    if host == "api.anthropic.com" and path == "/v1/models":
        if request.headers.get("x-api-key") != "sk-ant-e2e-valid-9876":
            return httpx.Response(401, json={"error": "invalid_api_key"})
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "claude-sonnet-4-5", "display_name": "Claude Sonnet 4.5"},
                    {"id": "claude-opus-4-6", "display_name": "Claude Opus 4.6"},
                ]
            },
        )

    # Official Gemini /v1beta/models
    if host == "generativelanguage.googleapis.com" and path == "/v1beta/models":
        if request.headers.get("x-goog-api-key") != "AIzaE2EValidGeminiKey":
            return httpx.Response(401, json={"error": "invalid_api_key"})
        return httpx.Response(
            200,
            json={
                "models": [
                    {
                        "name": "models/gemini-2.5-pro",
                        "displayName": "Gemini 2.5 Pro",
                        "supportedGenerationMethods": ["generateContent"],
                        "outputTokenLimit": 8192,
                    },
                    {
                        "name": "models/gemini-2.5-flash",
                        "displayName": "Gemini 2.5 Flash",
                        "supportedGenerationMethods": ["generateContent"],
                        "outputTokenLimit": 8192,
                    },
                ]
            },
        )

    # Official OpenAI /v1/models and /v1/chat/completions
    if host == "api.openai.com" and path == "/v1/models":
        if request.headers.get("authorization") != "Bearer sk-openai-e2e-valid-4321":
            return httpx.Response(401, json={"error": "invalid_api_key"})
        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "gpt-4.1"},
                    {"id": "gpt-5.4-mini"},
                    {"id": "text-embedding-3-small"},
                ]
            },
        )
    if host == "api.openai.com" and path == "/v1/chat/completions":
        if mode == "limited":
            return httpx.Response(429, json={"error": "rate_limited"})
        body = json.loads(request.content)
        recorded_requests[-1]["model"] = body.get("model")
        if body.get("tools"):
            return _openai_sse("", tool_name=body["tools"][0]["function"]["name"])
        return _openai_sse(f"UNIFIED_OPENAI_OK:{body.get('model')}")

    # Custom Ollama / OpenAI-compatible endpoint
    if host == "ollama.local" and path == "/v1/models":
        return httpx.Response(503, json={"error": "models_endpoint_disabled"})
    if host == "ollama.local" and path == "/v1/chat/completions":
        body = json.loads(request.content)
        recorded_requests[-1]["model"] = body.get("model")
        if body.get("tools"):
            return _openai_sse("", tool_name=body["tools"][0]["function"]["name"])
        return _openai_sse(f"UNIFIED_CUSTOM_OK:{body.get('model')}")

    raise AssertionError(f"Unexpected external request: {request.method} {request.url}")


class RecordedSDKModel(BaseChatModel):
    """Deterministic BaseChatModel for Anthropic/Gemini SDK calls in E2E."""

    provider_name: str
    model_name: str

    @property
    def _llm_type(self) -> str:
        return self.provider_name

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self.bind(tools=tools, **kwargs)

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        provider_name = self.provider_name
        model_name = self.model_name

        class _Structured:
            async def ainvoke(self, _prompt: Any, **_kw: Any) -> Any:
                recorded_requests.append(
                    {
                        "method": "SDK_STRUCTURED",
                        "host": provider_name,
                        "path": "/structured",
                        "model": model_name,
                    }
                )
                return schema.model_validate({"connected": True})

        return _Structured()

    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
        raise NotImplementedError

    async def _agenerate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
        from langchain_core.outputs import ChatGeneration, ChatResult

        recorded_requests.append(
            {
                "method": "SDK_CHAT",
                "host": self.provider_name,
                "path": "/chat",
                "model": self.model_name,
            }
        )
        raw_input = " ".join(str(getattr(m, "content", "")) for m in (messages or []))
        for marker in (
            "UNIFIED_OPENAI_OK:gpt-5.4-mini",
            "UNIFIED_ANTHROPIC_OK:claude-opus-4-6",
            "UNIFIED_ANTHROPIC_OK:claude-sonnet-4-5",
            "UNIFIED_GEMINI_OK:gemini-2.5-flash",
            "UNIFIED_CUSTOM_OK:qwen2.5:14b",
        ):
            if marker in raw_input:
                text = marker
                break
        else:
            text = f"UNIFIED_{self.provider_name.upper()}_OK:{self.model_name}"
        msg = AIMessage(
            content=text,
            response_metadata={"model_name": self.model_name, "finish_reason": "stop"},
            usage_metadata={"input_tokens": 11, "output_tokens": 7, "total_tokens": 18},
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _astream(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
        from langchain_core.outputs import ChatGenerationChunk

        recorded_requests.append(
            {
                "method": "SDK_STREAM",
                "host": self.provider_name,
                "path": "/stream",
                "model": self.model_name,
            }
        )
        text = f"UNIFIED_{self.provider_name.upper()}_OK:{self.model_name}"
        yield ChatGenerationChunk(
            message=AIMessageChunk(
                content=text,
                response_metadata={"model_name": self.model_name, "finish_reason": "stop"},
                usage_metadata={"input_tokens": 11, "output_tokens": 7, "total_tokens": 18},
            )
        )


class RecordedUnifiedLLMService(UnifiedLLMService):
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
        reasoning_effort: Any = None,
    ) -> BaseChatModel:
        if provider in ("anthropic", "gemini"):
            rec = self._read_state().provider_record(provider)
            if not rec.configured:
                raise LLMConfigError(f"provider_not_connected:{provider}", 422)
            return RecordedSDKModel(provider_name=provider, model_name=model)
        return super().build_chat_model(
            provider=provider,
            model=model,
            role=role,
            temperature=temperature,
            max_tokens=max_tokens,
            streaming=streaming,
            timeout=timeout,
            reasoning_effort=reasoning_effort,
        )


settings = get_settings()
transport = httpx.MockTransport(recorded_transport)
copilot_svc = CopilotService(Path(settings.copilot_state_dir), transport=transport)
unified_svc = RecordedUnifiedLLMService(
    Path(settings.llm_state_dir),
    copilot_service=copilot_svc,
    transport=transport,
)

copilot_api.get_copilot_service = lambda: copilot_svc
copilot_context.get_copilot_service = lambda: copilot_svc
copilot_chat_model.get_copilot_service = lambda: copilot_svc
llm_api.get_llm_service = lambda: unified_svc
llm_service_mod.get_llm_service = lambda: unified_svc
routed_chat_model.get_llm_service = lambda: unified_svc


async def skip_warming(self: Any, symbols: Any = None) -> dict[str, str]:
    return {"status": "skipped", "reason": "recorded_unified_llm_e2e"}


CacheWarmingService.warm_startup_cache = skip_warming  # type: ignore[method-assign]


@app.middleware("http")
async def no_market_widgets(request: Any, call_next: Any) -> Any:
    if request.url.path == "/api/market/market-movers":
        return JSONResponse(
            {"top_gainers": [], "top_losers": [], "most_actively_traded": []}
        )
    return await call_next(request)


@app.post("/api/test/llm/reset")
async def reset_e2e() -> dict[str, bool]:
    global approved, mode
    approved = False
    mode = "normal"
    recorded_requests.clear()
    reset_llm_snapshot()
    if getattr(app.state, "redis", None) and getattr(app.state.redis, "client", None):
        await app.state.redis.client.flushdb()
    copilot_svc.logout()
    for pid in (
        "anthropic",
        "gemini",
        "openai",
        "custom_openai",
        "custom_anthropic",
    ):
        unified_svc.disconnect_provider(pid)
    state = unified_svc.store.read()
    state.routing.default_target = None
    state.routing.role_overrides = {}
    state.routing.routing_revision += 1
    unified_svc.store.save(state)
    return {"reset": True}


@app.post("/api/test/llm/approve-copilot")
async def approve_copilot() -> dict[str, bool]:
    global approved
    approved = True
    return {"approved": True}


@app.post("/api/test/llm/mode/{value}")
async def set_mode(value: str) -> dict[str, str]:
    global mode
    assert value in ("normal", "limited")
    mode = value
    return {"mode": mode}


@app.get("/api/test/llm/evidence")
async def get_evidence() -> dict[str, Any]:
    return {"requests": recorded_requests}
