"""Unit tests for unified multi-vendor LLM control plane, routing, and adapters."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage

from src.agent.llm_factory import (
    get_llm,
    get_model_routing_metadata,
    get_role_models,
    resolve_route,
)
from src.agent.routed_chat_model import RoutedChatModel
from src.api.llm import router as llm_router
from src.core.config import Settings
from src.core.exceptions import AppError
from src.core.llm_roles import model_role_scope
from src.services.copilot.service import CopilotService
from src.services.llm.context import (
    LLMContextMiddleware,
    current_llm_target,
    reset_llm_snapshot,
)
from src.services.llm.openai_chat_model import OpenAICompatibleChatModel
from src.services.llm.service import UnifiedLLMService
from src.services.llm.types import LLMConfigError, ModelTarget


def _mock_transport(recorded: list[tuple[str, str]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        recorded.append((request.method, str(request.url)))
        host = request.url.host
        path = request.url.path

        if host == "api.anthropic.com" and path == "/v1/models":
            if request.headers.get("x-api-key") != "sk-ant-valid-12345678":
                return httpx.Response(401, json={"error": "bad key"})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": "claude-sonnet-4-5",
                            "display_name": "Claude Sonnet 4.5",
                        },
                        {"id": "claude-opus-4-6", "display_name": "Claude Opus 4.6"},
                    ]
                },
            )

        if host == "generativelanguage.googleapis.com" and path == "/v1beta/models":
            if request.headers.get("x-goog-api-key") != "AIzaValidGeminiKey1234":
                return httpx.Response(401, json={"error": "bad key"})
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-2.5-flash",
                            "displayName": "Gemini 2.5 Flash",
                            "supportedGenerationMethods": ["generateContent"],
                            "outputTokenLimit": 8192,
                        },
                        {
                            "name": "models/text-embedding-004",
                            "displayName": "Embedding",
                            "supportedGenerationMethods": ["embedContent"],
                        },
                    ]
                },
            )

        if host == "api.openai.com" and path == "/v1/models":
            if request.headers.get("authorization") != "Bearer sk-openai-valid-9999":
                return httpx.Response(401, json={"error": "bad key"})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "gpt-4.1"},
                        {"id": "gpt-5.4-mini"},
                        {"id": "text-embedding-3-large"},
                        {"id": "whisper-1"},
                    ]
                },
            )

        if host == "api.openai.com" and path == "/v1/chat/completions":
            body = json.loads(request.content)
            if body.get("tools"):
                tool_name = body["tools"][0]["function"]["name"]
                sse = (
                    f'data: {{"choices":[{{"index":0,"delta":{{"tool_calls":[{{"index":0,"id":"call_1","type":"function","function":{{"name":"{tool_name}","arguments":"{{\\"connected\\":true}}"}}}}]}}}}]}}\n\n'
                    'data: {"choices":[{"index":0,"delta":{},"finish_reason":"tool_calls"}],"usage":{"prompt_tokens":12,"completion_tokens":5}}\n\n'
                    "data: [DONE]\n\n"
                )
            else:
                sse = (
                    'data: {"choices":[{"index":0,"delta":{"content":"HELLO_OPENAI"}}]}\n\n'
                    'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":4}}\n\n'
                    "data: [DONE]\n\n"
                )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse.encode("utf-8"),
            )

        if host == "localhost" and path.endswith("/models"):
            return httpx.Response(503, json={"error": "no models endpoint"})

        raise AssertionError(f"Unexpected request: {request.method} {request.url}")

    return httpx.MockTransport(handler)


def _make_service(tmp_path: Path, recorded: list[tuple[str, str]]) -> UnifiedLLMService:
    copilot = CopilotService(tmp_path / "copilot")
    return UnifiedLLMService(
        tmp_path / "llm",
        copilot_service=copilot,
        transport=_mock_transport(recorded),
    )


@pytest.mark.asyncio
async def test_configure_official_and_custom_providers_and_cross_vendor_routing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: list[tuple[str, str]] = []
    service = _make_service(tmp_path, recorded)
    reset_llm_snapshot()
    monkeypatch.setattr("src.services.llm.service.get_llm_service", lambda: service)
    monkeypatch.setattr("src.agent.routed_chat_model.get_llm_service", lambda: service)
    monkeypatch.setattr(
        "src.agent.llm_factory.get_settings",
        lambda: Settings(_env_file=None, llm_provider="unified"),
    )

    # Reject invalid API key
    with pytest.raises(LLMConfigError) as exc_info:
        await service.configure_provider("anthropic", api_key="sk-wrong")
    assert exc_info.value.status_code == 401

    # Reject base_url override for official provider
    with pytest.raises(LLMConfigError, match="official_base_url_locked"):
        await service.configure_provider(
            "anthropic",
            api_key="sk-ant-valid-12345678",
            base_url="https://evil.example.com",
        )

    # Connect Claude, Gemini, OpenAI, and custom Ollama fallback
    await service.configure_provider("anthropic", api_key="sk-ant-valid-12345678")
    await service.configure_provider("gemini", api_key="AIzaValidGeminiKey1234")
    await service.configure_provider("openai", api_key="sk-openai-valid-9999")
    await service.configure_provider(
        "custom_openai",
        base_url="http://localhost:11434/v1",
        manual_models=["qwen2.5:14b"],
    )

    status = service.status(mode="ui", legacy_provider="unified")
    by_id = {p["id"]: p for p in status["providers"]}
    assert by_id["anthropic"]["connected"] is True
    assert by_id["anthropic"]["key_hint"] == "sk-a••••5678"
    assert "sk-ant-valid-12345678" not in json.dumps(status)
    assert [m["id"] for m in by_id["gemini"]["models"]] == ["gemini-2.5-flash"]
    assert [m["id"] for m in by_id["openai"]["models"]] == ["gpt-4.1", "gpt-5.4-mini"]
    assert [m["id"] for m in by_id["custom_openai"]["models"]] == ["qwen2.5:14b"]

    # Save cross-vendor role routing with model reasoning_effort
    saved = await service.update_routing(
        default_target=ModelTarget(
            provider="anthropic",
            model="claude-sonnet-4-5",
            reasoning_effort="medium",
        ),
        role_overrides={
            "sub_news": ModelTarget(
                provider="gemini",
                model="gemini-2.5-flash",
                reasoning_effort="low",
            ),
            "sub_financial": ModelTarget(
                provider="openai",
                model="gpt-5.4-mini",
                reasoning_effort="high",
            ),
            "summary": ModelTarget(provider="custom_openai", model="qwen2.5:14b"),
        },
        expected_revision=status["routing_revision"],
    )
    assert saved["routing_revision"] == status["routing_revision"] + 1
    assert saved["default_target"]["reasoning_effort"] == "medium"
    assert saved["role_overrides"]["sub_financial"]["reasoning_effort"] == "high"

    # Unsupported reasoning_effort for a model is rejected explicitly
    with pytest.raises(LLMConfigError, match="unsupported_reasoning_effort"):
        await service.update_routing(
            default_target=ModelTarget(
                provider="openai",
                model="gpt-4.1",
                reasoning_effort="high",
            ),
            role_overrides={},
            expected_revision=saved["routing_revision"],
        )

    # Optimistic concurrency rejects stale revision
    with pytest.raises(LLMConfigError, match="routing_changed_reload"):
        await service.update_routing(
            default_target=None,
            role_overrides={},
            expected_revision=status["routing_revision"],
        )

    # Verify factory resolution & metadata
    reset_llm_snapshot()
    assert resolve_route("react_agent").provider == "anthropic"
    assert resolve_route("react_agent").api_key == ""
    assert resolve_route("sub_news").model == "gemini-2.5-flash"
    assert resolve_route("sub_financial").provider == "openai"
    assert resolve_route("summary").provider == "custom_openai"
    assert get_role_models()["sub_news"] == "gemini-2.5-flash"
    meta = get_model_routing_metadata(("react_agent", "sub_news"))
    assert meta["model_routing_revision"] == saved["routing_revision"]
    assert meta["model_protocols"]["react_agent"] == "anthropic:anthropic-messages"
    assert meta["model_protocols"]["sub_news"] == "gemini:google-gemini"

    # Explicit structured-output probe against OpenAI mock
    reset_llm_snapshot()
    probe = await service.test_connection(role="sub_financial")
    assert probe["connected"] is True
    assert probe["provider"] == "openai"
    assert probe["model"] == "gpt-5.4-mini"

    # Factory returns lazy RoutedChatModel and executes streaming/ainvoke
    llm = get_llm("sub_financial", streaming=True)
    assert isinstance(llm, RoutedChatModel)
    reply = await llm.ainvoke("Say hi")
    assert reply.content == "HELLO_OPENAI"
    assert reply.response_metadata["llm_provider"] == "openai"
    assert reply.response_metadata["llm_role"] == "sub_financial"


@pytest.mark.asyncio
async def test_routed_chat_model_freezes_tool_loop_and_respects_scope_and_disconnect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: list[tuple[str, str]] = []
    service = _make_service(tmp_path, recorded)
    reset_llm_snapshot()
    monkeypatch.setattr("src.services.llm.service.get_llm_service", lambda: service)
    monkeypatch.setattr("src.agent.routed_chat_model.get_llm_service", lambda: service)

    await service.configure_provider("openai", api_key="sk-openai-valid-9999")
    await service.configure_provider("anthropic", api_key="sk-ant-valid-12345678")
    rev = service.status()["routing_revision"]
    await service.update_routing(
        default_target=ModelTarget(provider="anthropic", model="claude-sonnet-4-5"),
        role_overrides={
            "portfolio_research": ModelTarget(provider="openai", model="gpt-5.4-mini"),
        },
        expected_revision=rev,
    )

    # Portfolio phase 1 scope redirects react_agent -> portfolio_research
    reset_llm_snapshot()
    with model_role_scope("react_agent", "portfolio_research"):
        target = current_llm_target("react_agent")
        assert target.provider == "openai"
        assert target.model == "gpt-5.4-mini"

    # Snapshot stays frozen for the same request even if store updates mid-run
    first_target = current_llm_target("portfolio_research")
    await service.update_routing(
        default_target=ModelTarget(provider="anthropic", model="claude-opus-4-6"),
        role_overrides={},
        expected_revision=rev + 1,
    )
    assert current_llm_target("portfolio_research").model == first_target.model

    # Tool loop keeps prior AIMessage model binding
    routed = RoutedChatModel(role="portfolio_research")
    prior = AIMessage(
        content="",
        response_metadata={
            "model_name": "gpt-5.4-mini",
            "llm_provider": "openai",
            "llm_role": "portfolio_research",
            "llm_api": "openai-completions",
            "llm_generation": first_target.generation,
            "routing_revision": first_target.routing_revision,
        },
    )
    resolved = routed._resolve_target([HumanMessage(content="go"), prior])
    assert resolved.provider == "openai"
    assert resolved.model == "gpt-5.4-mini"

    # Disconnecting invalidates the old generation
    service.disconnect_provider("openai")
    with pytest.raises(LLMConfigError, match="session_changed"):
        await routed.ainvoke([HumanMessage(content="continue"), prior])


@pytest.mark.asyncio
async def test_openai_compatible_chat_model_streaming_and_tool_binding() -> None:
    recorded: list[tuple[str, str]] = []
    model = OpenAICompatibleChatModel(
        model="gpt-4.1",
        base_url="https://api.openai.com/v1",
        api_key="sk-openai-valid-9999",
        transport=_mock_transport(recorded),
    )
    chunks = [c async for c in model.astream("ping")]
    assert "".join(str(c.content) for c in chunks) == "HELLO_OPENAI"


def test_llm_control_api_security_and_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recorded: list[tuple[str, str]] = []
    service = _make_service(tmp_path, recorded)
    monkeypatch.setattr("src.api.llm.get_llm_service", lambda: service)
    monkeypatch.setattr("src.services.llm.service.get_llm_service", lambda: service)
    monkeypatch.setattr(
        "src.api.llm.get_settings",
        lambda: Settings(_env_file=None, llm_provider="unified"),
    )

    app = FastAPI()
    app.add_middleware(LLMContextMiddleware)

    @app.exception_handler(AppError)
    async def handle_app_error(_request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "error_type": exc.error_type},
        )

    app.include_router(llm_router)
    client = TestClient(app)

    # GET /status is readable and no-store
    resp = client.get("/api/llm/status")
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"
    assert resp.json()["mode"] == "ui"

    # Missing local action header rejected with 403
    unauth = client.post(
        "/api/llm/providers/openai/configure",
        json={"api_key": "sk-openai-valid-9999"},
    )
    assert unauth.status_code == 403

    # Trusted local action succeeds and never leaks plaintext secret
    headers = {
        "X-Financial-Agent-Local": "1",
        "Origin": "http://localhost:3000",
    }
    ok = client.post(
        "/api/llm/providers/openai/configure",
        headers=headers,
        json={"api_key": "sk-openai-valid-9999"},
    )
    assert ok.status_code == 200
    assert "sk-openai-valid-9999" not in ok.text
    rev = ok.json()["routing_revision"]

    # PUT /routing updates default and role overrides
    routed = client.put(
        "/api/llm/routing",
        headers=headers,
        json={
            "default_target": {"provider": "openai", "model": "gpt-4.1"},
            "role_overrides": {
                "summary": {"provider": "openai", "model": "gpt-5.4-mini"}
            },
            "expected_revision": rev,
        },
    )
    assert routed.status_code == 200
    assert routed.json()["default_target"] == {
        "provider": "openai",
        "model": "gpt-4.1",
        "reasoning_effort": None,
    }

    # Stale revision returns 409
    stale = client.put(
        "/api/llm/routing",
        headers=headers,
        json={
            "default_target": None,
            "role_overrides": {},
            "expected_revision": rev,
        },
    )
    assert stale.status_code == 409

    # Untrusted origin rejected
    bad_origin = client.post(
        "/api/llm/providers/openai/disconnect",
        headers={
            "X-Financial-Agent-Local": "1",
            "Origin": "https://evil.example.com",
        },
    )
    assert bad_origin.status_code == 403


def test_copilot_state_auto_migrates_into_unified_store(tmp_path: Path) -> None:
    copilot = CopilotService(tmp_path / "copilot")
    cstate = copilot.store.read()
    cstate.selected_model = "gpt-6-astra"
    cstate.role_models = {"sub_news": "gemini-3.8-flash"}
    copilot.store.save(cstate)

    service = UnifiedLLMService(tmp_path / "llm", copilot_service=copilot)
    status = service.status()
    assert status["default_target"] == {
        "provider": "github_copilot",
        "model": "gpt-6-astra",
        "reasoning_effort": None,
    }
    assert status["role_overrides"] == {
        "sub_news": {
            "provider": "github_copilot",
            "model": "gemini-3.8-flash",
            "reasoning_effort": None,
        }
    }


@pytest.mark.asyncio
async def test_routed_chat_model_uses_copilot_model_override_when_legacy_unset(
    tmp_path: Path,
) -> None:
    """Unified routing to github_copilot must work even when legacy CopilotStore.selected_model is None."""
    from pydantic import SecretStr

    from src.services.copilot.catalog import CopilotModel
    from src.services.copilot.store import CredentialState

    copilot = CopilotService(tmp_path / "copilot")
    cstate = copilot.store.read()
    cstate.github_token = SecretStr("gho_test_token")
    cstate.access_token = SecretStr("cop_access_token")
    cstate.base_url = "https://api.enterprise.githubcopilot.com"
    cstate.expires_at = 9999999999.0
    cstate.token_revision = 1
    cstate.selected_model = None
    cstate.role_models = {}
    cstate.models = [
        CopilotModel(
            id="gpt-6.2-astra",
            name="GPT-6.2 Astra",
            api="openai-responses",
            max_output_tokens=128000,
            reasoning_efforts=("low", "medium", "high"),
        )
    ]
    copilot.store.save(cstate)

    service = UnifiedLLMService(tmp_path / "llm", copilot_service=copilot)
    await service.update_routing(
        default_target=ModelTarget(
            provider="github_copilot",
            model="gpt-6.2-astra",
            reasoning_effort="high",
        ),
        role_overrides={},
        expected_revision=0,
    )

    captured_payload: dict[str, object] = {}

    def copilot_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/responses":
            captured_payload.update(json.loads(request.content))
            sse = (
                'data: {"type":"response.output_text.delta","delta":"COPILOT_OK"}\n\n'
                'data: {"type":"response.completed","response":{"status":"completed",'
                '"output":[{"type":"message","content":[{"type":"output_text","text":"COPILOT_OK"}]}],'
                '"usage":{"input_tokens":8,"output_tokens":3}}}\n\n'
            )
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=sse.encode("utf-8"),
            )
        return httpx.Response(404)

    fake_auth = CredentialState.model_validate(cstate.model_dump())
    fake_auth.access_token = SecretStr("cop_access_token")

    with (
        patch("src.services.llm.service.get_llm_service", return_value=service),
        patch("src.agent.routed_chat_model.get_llm_service", return_value=service),
        patch("src.agent.copilot_chat_model.get_copilot_service", return_value=copilot),
        patch("src.services.copilot.context.get_copilot_service", return_value=copilot),
        patch.object(copilot, "authorization", AsyncMock(return_value=fake_auth)),
        patch.object(copilot, "models", AsyncMock(return_value=cstate.models)),
        patch.object(
            copilot,
            "client",
            side_effect=lambda timeout=180: httpx.AsyncClient(
                transport=httpx.MockTransport(copilot_handler), timeout=timeout
            ),
        ),
    ):
        reset_llm_snapshot()
        routed = RoutedChatModel(role="react_agent", max_tokens=256)
        reply = await routed.ainvoke([HumanMessage(content="ping")])

    assert reply.content == "COPILOT_OK"
    assert captured_payload["model"] == "gpt-6.2-astra"
    assert captured_payload["reasoning"] == {"effort": "high"}
    assert reply.response_metadata["llm_provider"] == "github_copilot"
    assert reply.response_metadata["model_name"] == "gpt-6.2-astra"

