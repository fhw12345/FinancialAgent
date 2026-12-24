"""Unit tests for Phase 2: ProviderCircuitBreaker, cross-vendor fallback, and RunTrace."""

from __future__ import annotations

from typing import Any

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from src.agent.routed_chat_model import RoutedChatModel
from src.services.llm.circuit_breaker import (
    ProviderCircuitBreaker,
    get_circuit_breaker,
)
from src.services.llm.context import (
    LLMRoutingSnapshot,
    ResolvedTarget,
    _snapshot_var,
)
from src.services.llm.types import ModelDescriptor, ModelTarget
from src.services.run_trace import (
    RunTraceRecorder,
    estimate_llm_cost_usd,
    run_trace_scope,
    trace_node_scope,
)


def test_circuit_breaker_trips_cools_down_and_recovers() -> None:
    now = [100.0]
    breaker = ProviderCircuitBreaker(
        failure_threshold=3, cooldown_seconds=90.0, clock=lambda: now[0]
    )

    assert breaker.allow_request("openai", "gpt-5") is True
    assert breaker.record_failure("openai", "gpt-5", "429 rate limit") == "closed"
    assert breaker.record_failure("openai", "gpt-5", "503 unavailable") == "closed"
    assert breaker.record_failure("openai", "gpt-5", "timeout") == "open"
    assert breaker.get_state("openai", "gpt-5") == "open"
    assert breaker.allow_request("openai", "gpt-5") is False

    # Half-open probe after cooldown
    now[0] += 91.0
    assert breaker.get_state("openai", "gpt-5") == "half_open"
    assert breaker.allow_request("openai", "gpt-5") is True
    # Only one concurrent probe permitted while half-open
    assert breaker.allow_request("openai", "gpt-5") is False

    # Probe succeeds -> circuit closes
    breaker.record_success("openai", "gpt-5")
    assert breaker.get_state("openai", "gpt-5") == "closed"
    assert breaker.allow_request("openai", "gpt-5") is True


def test_circuit_breaker_provider_health_map() -> None:
    now = [10.0]
    breaker = ProviderCircuitBreaker(
        failure_threshold=2, cooldown_seconds=60.0, clock=lambda: now[0]
    )
    breaker.record_failure("anthropic", "claude-sonnet-5", "502 bad gateway")
    breaker.record_failure("anthropic", "claude-sonnet-5", "502 bad gateway")
    health = breaker.provider_health_map()
    assert health["anthropic"]["state"] == "open"
    assert "claude-sonnet-5" in health["anthropic"]["open_models"]
    assert health["anthropic"]["cooldown_remaining_s"] == 60.0


def test_run_trace_recorder_aggregates_spans_tokens_cost_and_cache() -> None:
    cost, src = estimate_llm_cost_usd("claude-sonnet-5", 1_000_000, 100_000)
    assert src == "catalog_estimate"
    assert cost == pytest.approx(4.5, rel=1e-4)

    h_cost, h_src = estimate_llm_cost_usd("gpt-6.3-astra", 100_000, 20_000)
    assert h_src == "heuristic_estimate"
    assert h_cost > 0

    recorder = RunTraceRecorder(
        run_id="run_test_1",
        entry_point="portfolio_holdings",
        symbols=["NVDA", "MSFT"],
    )
    with run_trace_scope(recorder), trace_node_scope(node="technical", symbol="NVDA"):
        recorder.record_llm_span(
            role="sub_technical",
            provider="openai",
            model="gpt-5.4-mini",
            duration_ms=1200,
            input_tokens=5000,
            output_tokens=1000,
            fallback_used=True,
            fallback_from="anthropic/claude-sonnet-5",
            fallback_reason="429 rate limit",
        )
        recorder.record_tool_span(
            tool_name="get_quote", duration_ms=120, status="ok", cache_hit=False
        )
        recorder.record_tool_span(
            tool_name="get_quote", duration_ms=0, status="ok", cache_hit=True
        )

    doc = recorder.to_document(status="done")
    assert doc["run_id"] == "run_test_1"
    assert doc["llm_call_count"] == 1
    assert doc["fallback_count"] == 1
    assert doc["input_tokens"] == 5000
    assert doc["output_tokens"] == 1000
    assert doc["total_tokens"] == 6000
    assert doc["estimated_cost_usd"] > 0
    assert doc["tool_cache_hits"] == 1
    assert doc["tool_cache_misses"] == 1
    assert doc["tool_cache_hit_rate"] == 0.5
    assert doc["spans"][0]["node"] == "technical"
    assert doc["spans"][0]["symbol"] == "NVDA"


@pytest.mark.asyncio
async def test_routed_chat_model_falls_back_across_vendors_and_records_trace(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import MappingProxyType

    get_circuit_breaker().reset()
    primary_desc = ModelDescriptor(
        id="claude-sonnet-5",
        name="Claude Sonnet 5",
        provider="anthropic",
        api="anthropic-messages",
    )
    fallback_desc = ModelDescriptor(
        id="gpt-5.6-sol",
        name="GPT 5.6",
        provider="openai",
        api="openai-responses",
    )
    snap = LLMRoutingSnapshot(
        default_target=ModelTarget(provider="anthropic", model="claude-sonnet-5"),
        role_overrides=MappingProxyType({}),
        routing_revision=1,
        generations=MappingProxyType({"anthropic": "genA", "openai": "genB"}),
        connected=frozenset({"anthropic", "openai"}),
        models=MappingProxyType(
            {
                ("anthropic", "claude-sonnet-5"): primary_desc,
                ("openai", "gpt-5.6-sol"): fallback_desc,
            }
        ),
        role_fallbacks=MappingProxyType(
            {
                "simple_chat": (
                    ModelTarget(provider="openai", model="gpt-5.6-sol"),
                )
            }
        ),
    )

    class _FakeDelegate:
        def __init__(self, target: ResolvedTarget) -> None:
            self.target = target

        async def ainvoke(self, messages: Any, **kwargs: Any) -> AIMessage:
            if self.target.provider == "anthropic":
                raise RuntimeError("HTTP 429 rate limit exceeded")
            return AIMessage(
                content="fallback ok",
                usage_metadata={
                    "input_tokens": 1200,
                    "output_tokens": 300,
                    "total_tokens": 1500,
                },
                response_metadata={"model_name": self.target.model},
            )

    model = RoutedChatModel(role="simple_chat")
    monkeypatch.setattr(model, "_verify_generation", lambda target: None)
    monkeypatch.setattr(
        model, "_prepare_delegate", lambda target, kw: _FakeDelegate(target)
    )

    async def _fast_retry(op: Any, **kwargs: Any) -> Any:
        return await op()

    monkeypatch.setattr(
        "src.agent.routed_chat_model.retry_transient_async", _fast_retry
    )

    token = _snapshot_var.set(snap)
    recorder = RunTraceRecorder(
        run_id="run_fb_test", entry_point="workbench_deep", symbols=["AAPL"]
    )
    try:
        with run_trace_scope(recorder):
            result = await model._agenerate([HumanMessage(content="hello")])
    finally:
        _snapshot_var.reset(token)
        get_circuit_breaker().reset()

    msg = result.generations[0].message
    assert msg.content == "fallback ok"
    assert msg.response_metadata["llm_provider"] == "openai"
    assert msg.response_metadata["llm_fallback_used"] is True
    assert msg.response_metadata["llm_fallback_from"] == "anthropic/claude-sonnet-5"

    doc = recorder.to_document(status="done")
    assert doc["llm_call_count"] == 2
    assert doc["llm_error_count"] == 1
    assert doc["fallback_count"] == 1
    assert doc["total_tokens"] == 1500
    assert doc["estimated_cost_usd"] > 0
